from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers

from accounts.models import AccountProfile
from accounts.services import role_for
from classes.models import Enrollment
from classes.selectors import manageable_classes
from courses.models import CourseClass
from courses.selectors import manageable_courses
from .models import (
    EvaluationCycle,
    EvaluationCycleDimension,
    EvaluationDimension,
    EvaluationResult,
    EvaluationReviewRequest,
    EvaluationScore,
    EvaluationSubmission,
    StudentEvaluation,
)
from .selectors import manageable_dimensions, manageable_cycles
from .services import create_cycle, save_submission


class EvaluationDimensionSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = EvaluationDimension
        fields = (
            'id', 'name', 'description', 'weight', 'max_score', 'created_by_name', 'is_active',
        )
        read_only_fields = ('created_by_name',)

    def get_created_by_name(self, obj):
        return obj.created_by.get_full_name() or obj.created_by.get_username()

    def validate_name(self, value):
        value = value.strip()
        request = self.context['request']
        owner = self.instance.created_by if self.instance else request.user
        queryset = EvaluationDimension.objects.filter(created_by=owner, name=value)
        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError('已存在同名评价维度')
        return value

    def validate(self, attrs):
        owner = self.instance.created_by if self.instance else self.context['request'].user
        is_active = attrs.get('is_active', getattr(self.instance, 'is_active', True))
        weight = attrs.get('weight', getattr(self.instance, 'weight', Decimal('0.00')))
        queryset = EvaluationDimension.objects.filter(created_by=owner, is_active=True)
        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)
        active_weight = queryset.aggregate(total=Sum('weight'))['total'] or Decimal('0.00')
        if is_active and active_weight + weight > Decimal('100.00'):
            raise serializers.ValidationError({'weight': ['启用维度的权重合计不能超过 100%']})
        return attrs

    def create(self, validated_data):
        return EvaluationDimension.objects.create(created_by=self.context['request'].user, **validated_data)


class StudentEvaluationSerializer(serializers.ModelSerializer):
    student_id = serializers.IntegerField(read_only=True)
    student_name = serializers.SerializerMethodField()
    student_number = serializers.CharField(source='student.account_profile.student_number', read_only=True)
    course_id = serializers.IntegerField(read_only=True)
    course_name = serializers.CharField(source='course.name', read_only=True)
    learning_class_id = serializers.IntegerField(read_only=True)
    learning_class_name = serializers.CharField(source='learning_class.name', read_only=True)
    evaluator_name = serializers.SerializerMethodField()
    weighted_score = serializers.SerializerMethodField()

    class Meta:
        model = StudentEvaluation
        fields = (
            'id', 'dimension_id', 'dimension_name', 'weight_snapshot', 'max_score_snapshot',
            'course_id', 'course_name', 'learning_class_id', 'learning_class_name',
            'student_id', 'student_name', 'student_number', 'evaluator_name', 'period',
            'score', 'weighted_score', 'comment', 'created_at', 'updated_at',
        )

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.get_username()

    def get_evaluator_name(self, obj):
        return obj.evaluator.get_full_name() or obj.evaluator.get_username()

    def get_weighted_score(self, obj):
        if not obj.max_score_snapshot:
            return '0.00'
        value = obj.score / obj.max_score_snapshot * obj.weight_snapshot
        return str(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


class StudentEvaluationWriteSerializer(serializers.Serializer):
    dimension_id = serializers.IntegerField()
    course_id = serializers.IntegerField()
    learning_class_id = serializers.IntegerField()
    student_id = serializers.IntegerField()
    period = serializers.CharField(max_length=64)
    score = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=Decimal('0.00'))
    comment = serializers.CharField(required=False, allow_blank=True, max_length=2000, default='')

    def validate(self, attrs):
        user = self.context['request'].user
        dimension = manageable_dimensions(user).filter(pk=attrs['dimension_id'], is_active=True).first()
        if not dimension:
            raise serializers.ValidationError({'dimension_id': ['评价维度不存在或无权使用']})
        course = manageable_courses(user).filter(pk=attrs['course_id'], is_active=True).first()
        if not course:
            raise serializers.ValidationError({'course_id': ['课程不存在或无权管理']})
        learning_class = manageable_classes(user).filter(pk=attrs['learning_class_id'], is_active=True).first()
        if not learning_class or not CourseClass.objects.filter(
            course=course, learning_class=learning_class,
        ).exists():
            raise serializers.ValidationError({'learning_class_id': ['班级未绑定该课程或无权管理']})
        profile = AccountProfile.objects.select_related('user').filter(
            user_id=attrs['student_id'], role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE,
        ).first()
        if not profile or not Enrollment.objects.filter(
            learning_class=learning_class, student_id=attrs['student_id'], status=Enrollment.Status.ACTIVE,
        ).exists():
            raise serializers.ValidationError({'student_id': ['学生不在该班级或账号未启用']})
        if attrs['score'] > dimension.max_score:
            raise serializers.ValidationError({'score': [f'得分不能超过满分 {dimension.max_score}']})
        attrs['period'] = attrs['period'].strip()
        if not attrs['period']:
            raise serializers.ValidationError({'period': ['评价周期不能为空']})
        attrs.update(dimension=dimension, course=course, learning_class=learning_class, student=profile.user)
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        for key in ('dimension_id', 'course_id', 'learning_class_id', 'student_id'):
            validated_data.pop(key)
        dimension = validated_data.pop('dimension')
        lookup = {
            'dimension': dimension,
            'course': validated_data.pop('course'),
            'learning_class': validated_data.pop('learning_class'),
            'student': validated_data.pop('student'),
            'period': validated_data.pop('period'),
        }
        evaluation, _ = StudentEvaluation.objects.update_or_create(
            **lookup,
            defaults={
                **validated_data,
                'evaluator': self.context['request'].user,
                'dimension_name': dimension.name,
                'weight_snapshot': dimension.weight,
                'max_score_snapshot': dimension.max_score,
            },
        )
        return evaluation


class CycleDimensionSerializer(serializers.ModelSerializer):
    class Meta:
        model = EvaluationCycleDimension
        fields = (
            'id', 'name', 'description', 'weight', 'max_score', 'metric_binding',
            'order', 'is_active',
        )


class EvaluationCycleSerializer(serializers.ModelSerializer):
    course_name = serializers.CharField(source='course.name', read_only=True)
    learning_class_name = serializers.CharField(source='learning_class.name', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    dimensions = CycleDimensionSerializer(many=True, read_only=True)

    class Meta:
        model = EvaluationCycle
        fields = (
            'id', 'course_id', 'course_name', 'learning_class_id', 'learning_class_name',
            'title', 'starts_at', 'ends_at', 'status', 'status_label', 'required_peer_count',
            'teacher_weight', 'peer_weight', 'ai_weight', 'practice_score_policy',
            'practice_daily_cap', 'attendance_late_weight', 'partial_credit_enabled',
            'dimensions', 'published_at',
            'created_at', 'updated_at',
        )


class CycleDimensionInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    description = serializers.CharField(max_length=240, required=False, allow_blank=True, default='')
    weight = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal('0.01'), max_value=Decimal('100.00'),
    )
    max_score = serializers.DecimalField(
        max_digits=6, decimal_places=2, min_value=Decimal('0.01'), default=Decimal('100.00'),
    )
    metric_binding = serializers.DictField(
        child=serializers.DecimalField(
            max_digits=5, decimal_places=2, min_value=Decimal('0.00'),
        ),
        required=False, default=dict,
    )


class EvaluationCycleWriteSerializer(serializers.Serializer):
    course_id = serializers.IntegerField()
    learning_class_id = serializers.IntegerField()
    title = serializers.CharField(max_length=120)
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    required_peer_count = serializers.IntegerField(min_value=1, max_value=20, default=3)
    teacher_weight = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal('0'), max_value=Decimal('100'),
        default=Decimal('40'),
    )
    peer_weight = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal('0'), max_value=Decimal('100'),
        default=Decimal('30'),
    )
    ai_weight = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal('0'), max_value=Decimal('100'),
        default=Decimal('30'),
    )
    practice_score_policy = serializers.ChoiceField(
        choices=EvaluationCycle.PracticeScorePolicy.choices,
        default=EvaluationCycle.PracticeScorePolicy.BEST,
    )
    practice_daily_cap = serializers.IntegerField(min_value=0, max_value=50, default=0)
    attendance_late_weight = serializers.DecimalField(
        max_digits=3, decimal_places=2, min_value=Decimal('0'), max_value=Decimal('1'),
        default=Decimal('1.00'),
    )
    partial_credit_enabled = serializers.BooleanField(default=False)
    dimensions = CycleDimensionInputSerializer(many=True, required=False)

    def validate(self, attrs):
        user = self.context['request'].user
        course = manageable_courses(user).filter(pk=attrs['course_id'], is_active=True).first()
        if not course:
            raise serializers.ValidationError({'course_id': ['课程不存在或无权管理']})
        learning_class = manageable_classes(user).filter(
            pk=attrs['learning_class_id'], is_active=True,
        ).first()
        if not learning_class or not CourseClass.objects.filter(
            course=course, learning_class=learning_class,
        ).exists():
            raise serializers.ValidationError({'learning_class_id': ['班级未绑定该课程或无权管理']})
        if attrs['ends_at'] <= attrs['starts_at']:
            raise serializers.ValidationError({'ends_at': ['截止时间必须晚于开始时间']})
        source_total = attrs['teacher_weight'] + attrs['peer_weight'] + attrs['ai_weight']
        if source_total != Decimal('100.00'):
            raise serializers.ValidationError({'teacher_weight': ['三个评价来源的权重合计必须为 100%']})
        dimensions = attrs.get('dimensions')
        if dimensions:
            names = [item['name'].strip() for item in dimensions]
            if len(names) != len(set(names)):
                raise serializers.ValidationError({'dimensions': ['评价维度名称不能重复']})
            dimension_total = sum((item['weight'] for item in dimensions), Decimal('0'))
            if dimension_total != Decimal('100.00'):
                raise serializers.ValidationError({'dimensions': ['评价维度权重合计必须为 100%']})
        attrs.update(course=course, learning_class=learning_class)
        return attrs

    def create(self, validated_data):
        dimensions = validated_data.pop('dimensions', None)
        validated_data.pop('course_id')
        validated_data.pop('learning_class_id')
        return create_cycle(
            user=self.context['request'].user,
            validated_data=validated_data,
            dimensions=dimensions,
        )


class EvaluationScoreSerializer(serializers.ModelSerializer):
    dimension_id = serializers.IntegerField(read_only=True)
    dimension_name = serializers.CharField(source='dimension.name', read_only=True)
    max_score = serializers.DecimalField(
        source='dimension.max_score', max_digits=6, decimal_places=2, read_only=True,
    )

    class Meta:
        model = EvaluationScore
        fields = ('dimension_id', 'dimension_name', 'score', 'max_score', 'comment')


class EvaluationSubmissionSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    student_number = serializers.CharField(source='student.account_profile.student_number', read_only=True)
    evaluator_name = serializers.SerializerMethodField()
    evaluator_number = serializers.SerializerMethodField()
    source_label = serializers.CharField(source='get_source_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    scores = EvaluationScoreSerializer(many=True, read_only=True)

    class Meta:
        model = EvaluationSubmission
        fields = (
            'id', 'cycle_id', 'student_id', 'student_name', 'student_number',
            'evaluator_name', 'evaluator_number', 'source', 'source_label', 'status',
            'status_label', 'overall_comment', 'evidence', 'data_sufficient', 'is_valid',
            'invalid_reason', 'scores', 'submitted_at', 'updated_at',
        )

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.get_username()

    def get_evaluator_name(self, obj):
        if role_for(self.context['request'].user) == 'student' and obj.source == EvaluationSubmission.Source.PEER:
            return None
        return obj.evaluator.get_full_name() or obj.evaluator.get_username()

    def get_evaluator_number(self, obj):
        if role_for(self.context['request'].user) == 'student' and obj.source == EvaluationSubmission.Source.PEER:
            return None
        profile = getattr(obj.evaluator, 'account_profile', None)
        return profile.student_number if profile else None


class EvaluationScoreInputSerializer(serializers.Serializer):
    dimension_id = serializers.IntegerField()
    score = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=Decimal('0'))
    comment = serializers.CharField(max_length=1000, required=False, allow_blank=True, default='')


class CycleSubmissionWriteSerializer(serializers.Serializer):
    source = serializers.ChoiceField(choices=(
        EvaluationSubmission.Source.TEACHER, EvaluationSubmission.Source.PEER,
    ))
    student_id = serializers.IntegerField(required=False)
    student_number = serializers.CharField(max_length=32, required=False)
    scores = EvaluationScoreInputSerializer(many=True)
    overall_comment = serializers.CharField(max_length=3000, required=False, allow_blank=True, default='')

    def validate(self, attrs):
        request = self.context['request']
        cycle = self.context['cycle']
        role = role_for(request.user)
        source = attrs['source']
        if cycle.status in {EvaluationCycle.Status.PUBLISHED, EvaluationCycle.Status.ARCHIVED}:
            raise serializers.ValidationError({'source': ['已发布或归档的周期不能继续评价']})
        if source == EvaluationSubmission.Source.TEACHER:
            if role not in {'teacher', 'admin'}:
                raise serializers.ValidationError({'source': ['只有教师可以提交教师评价']})
            try:
                student_id = attrs['student_id']
            except KeyError as exc:
                raise serializers.ValidationError({'student_id': ['请选择学生']}) from exc
        else:
            now = timezone.now()
            if role != 'student':
                raise serializers.ValidationError({'source': ['学生互评必须由学生账号提交']})
            if cycle.status != EvaluationCycle.Status.OPEN or not cycle.starts_at <= now <= cycle.ends_at:
                raise serializers.ValidationError({'source': ['当前不在互评开放时间内']})
            number = attrs.get('student_number', '').strip()
            profile = AccountProfile.objects.select_related('user').filter(
                student_number=number, role=AccountProfile.Role.STUDENT,
                status=AccountProfile.Status.ACTIVE,
            ).first()
            if not profile:
                raise serializers.ValidationError({'student_number': ['未找到该学号对应的在读学生']})
            student_id = profile.user_id
            if student_id == request.user.id:
                raise serializers.ValidationError({'student_number': ['不能评价自己']})

        enrollment = Enrollment.objects.select_related('student').filter(
            learning_class=cycle.learning_class, student_id=student_id,
            status=Enrollment.Status.ACTIVE,
        ).first()
        if not enrollment:
            raise serializers.ValidationError({'student_id': ['学生不在该评价周期的班级中']})
        if source == EvaluationSubmission.Source.PEER and not Enrollment.objects.filter(
            learning_class=cycle.learning_class, student=request.user,
            status=Enrollment.Status.ACTIVE,
        ).exists():
            raise serializers.ValidationError({'source': ['你不属于该评价周期的班级']})

        dimension_map = {item.id: item for item in cycle.dimensions.filter(is_active=True)}
        supplied = [item['dimension_id'] for item in attrs['scores']]
        if len(supplied) != len(set(supplied)) or set(supplied) != set(dimension_map):
            raise serializers.ValidationError({'scores': ['必须完整填写本周期全部评价维度']})
        for item in attrs['scores']:
            if item['score'] > dimension_map[item['dimension_id']].max_score:
                raise serializers.ValidationError({
                    'scores': [f'{dimension_map[item["dimension_id"]].name}得分超过满分'],
                })
        attrs.update(cycle=cycle, student=enrollment.student, evaluator=request.user)
        return attrs

    def create(self, validated_data):
        for key in ('student_id', 'student_number'):
            validated_data.pop(key, None)
        return save_submission(**validated_data)


class TeacherBatchEvaluationSerializer(serializers.Serializer):
    student_ids = serializers.ListField(
        child=serializers.IntegerField(), min_length=1, max_length=500,
    )
    scores = EvaluationScoreInputSerializer(many=True)
    overall_comment = serializers.CharField(
        max_length=3000, required=False, allow_blank=True, default='',
    )
    overwrite = serializers.BooleanField(required=False, default=False)
    preview = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        cycle = self.context['cycle']
        if cycle.status in {EvaluationCycle.Status.PUBLISHED, EvaluationCycle.Status.ARCHIVED}:
            raise serializers.ValidationError({
                'student_ids': ['已发布或归档的周期不能继续评价'],
            })
        student_ids = attrs['student_ids']
        if len(student_ids) != len(set(student_ids)):
            raise serializers.ValidationError({'student_ids': ['学生列表不能包含重复项']})
        enrollments = list(Enrollment.objects.select_related(
            'student', 'student__account_profile',
        ).filter(
            learning_class=cycle.learning_class,
            student_id__in=student_ids,
            status=Enrollment.Status.ACTIVE,
            student__account_profile__status=AccountProfile.Status.ACTIVE,
        ))
        enrollment_map = {item.student_id: item for item in enrollments}
        missing_ids = [student_id for student_id in student_ids if student_id not in enrollment_map]
        if missing_ids:
            raise serializers.ValidationError({
                'student_ids': [f'学生不在该评价周期班级中：{missing_ids}'],
            })

        dimension_map = {item.id: item for item in cycle.dimensions.filter(is_active=True)}
        supplied = [item['dimension_id'] for item in attrs['scores']]
        if len(supplied) != len(set(supplied)) or set(supplied) != set(dimension_map):
            raise serializers.ValidationError({'scores': ['必须完整填写本周期全部评价维度']})
        for item in attrs['scores']:
            dimension = dimension_map[item['dimension_id']]
            if item['score'] > dimension.max_score:
                raise serializers.ValidationError({
                    'scores': [f'{dimension.name}得分超过满分'],
                })
        attrs['students'] = [enrollment_map[student_id].student for student_id in student_ids]
        return attrs


class EvaluationResultSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    student_number = serializers.CharField(source='student.account_profile.student_number', read_only=True)
    cycle_title = serializers.CharField(source='cycle.title', read_only=True)
    course_name = serializers.CharField(source='cycle.course.name', read_only=True)
    learning_class_name = serializers.CharField(source='cycle.learning_class.name', read_only=True)
    review_request = serializers.SerializerMethodField()

    class Meta:
        model = EvaluationResult
        fields = (
            'id', 'cycle_id', 'cycle_title', 'course_name', 'learning_class_name',
            'student_id', 'student_name', 'student_number', 'teacher_score', 'peer_score',
            'ai_score', 'composite_score', 'dimension_results', 'comments', 'evidence',
            'is_complete', 'is_provisional', 'is_forced_publish', 'publish_reason', 'is_published',
            'version', 'published_at', 'review_request', 'updated_at',
        )

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.get_username()

    def get_review_request(self, obj):
        review = next((
            item for item in obj.review_requests.all() if item.result_version == obj.version
        ), None)
        if not review:
            return None
        return EvaluationReviewRequestSerializer(review).data


class EvaluationReviewRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = EvaluationReviewRequest
        fields = (
            'id', 'result_id', 'result_version', 'reason', 'status', 'response',
            'reviewed_at', 'created_at',
        )
