from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from accounts.services import role_for
from courses.models import CourseClass, KnowledgePoint
from courses.selectors import manageable_courses
from .models import Assignment, Submission


class SubmissionSerializer(serializers.ModelSerializer):
    student_id = serializers.IntegerField(read_only=True)
    student_name = serializers.SerializerMethodField()
    student_number = serializers.CharField(source='student.account_profile.student_number', read_only=True)
    attachment = serializers.SerializerMethodField()
    graded_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Submission
        fields = (
            'id', 'student_id', 'student_name', 'student_number', 'content', 'attachment',
            'status', 'submitted_at', 'updated_at', 'score', 'feedback',
            'graded_by_name', 'graded_at',
        )

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.get_username()

    def get_attachment(self, obj):
        if not obj.attachment_id:
            return None
        return {
            'id': obj.attachment_id,
            'name': obj.attachment.original_name,
            'size': obj.attachment.size,
            'download_url': f'/api/v1/assignments/{obj.assignment_id}/submissions/{obj.student_id}/attachment/',
        }

    def get_graded_by_name(self, obj):
        if not obj.graded_by_id:
            return ''
        return obj.graded_by.get_full_name() or obj.graded_by.get_username()


class AssignmentSerializer(serializers.ModelSerializer):
    course_id = serializers.IntegerField(read_only=True)
    learning_class_id = serializers.IntegerField(read_only=True)
    knowledge_point_id = serializers.IntegerField(read_only=True, allow_null=True)
    course_name = serializers.CharField(source='course.name', read_only=True)
    course_code = serializers.CharField(source='course.code', read_only=True)
    learning_class_name = serializers.CharField(source='learning_class.name', read_only=True)
    knowledge_point_title = serializers.CharField(source='knowledge_point.title', read_only=True, default='')
    created_by_name = serializers.SerializerMethodField()
    submission_count = serializers.IntegerField(read_only=True, default=0)
    graded_count = serializers.IntegerField(read_only=True, default=0)
    my_submission = serializers.SerializerMethodField()
    can_submit = serializers.SerializerMethodField()

    class Meta:
        model = Assignment
        fields = (
            'id', 'course_id', 'course_code', 'course_name', 'learning_class_id',
            'learning_class_name', 'knowledge_point_id', 'knowledge_point_title',
            'title', 'description', 'due_at', 'max_score', 'status',
            'created_by_name', 'created_at', 'updated_at', 'submission_count',
            'graded_count', 'my_submission', 'can_submit',
        )

    def get_created_by_name(self, obj):
        return obj.created_by.get_full_name() or obj.created_by.get_username()

    def _student_submission(self, obj):
        request = self.context.get('request')
        if not request or role_for(request.user) != 'student':
            return None
        cache = getattr(obj, '_student_submission_cache', None)
        if cache is None:
            prefetched = getattr(obj, '_student_submission_prefetch', None)
            cache = prefetched[0] if prefetched else None
            if prefetched is None:
                cache = obj.submissions.select_related(
                    'student', 'student__account_profile', 'attachment', 'graded_by',
                ).filter(student=request.user).first()
            obj._student_submission_cache = cache
        return cache

    def get_my_submission(self, obj):
        submission = self._student_submission(obj)
        return SubmissionSerializer(submission).data if submission else None

    def get_can_submit(self, obj):
        request = self.context.get('request')
        if not request or role_for(request.user) != 'student':
            return False
        submission = self._student_submission(obj)
        if submission and submission.status == Submission.Status.GRADED:
            return False
        return (
            obj.status == Assignment.Status.PUBLISHED
            and (obj.due_at is None or obj.due_at > timezone.now())
        )


class AssignmentWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Assignment
        fields = (
            'course', 'learning_class', 'knowledge_point', 'title', 'description',
            'due_at', 'max_score', 'status',
        )

    def validate(self, attrs):
        request = self.context['request']
        course = attrs.get('course', getattr(self.instance, 'course', None))
        learning_class = attrs.get('learning_class', getattr(self.instance, 'learning_class', None))
        knowledge_point = attrs.get('knowledge_point', getattr(self.instance, 'knowledge_point', None))
        status = attrs.get('status', getattr(self.instance, 'status', Assignment.Status.DRAFT))
        due_at = attrs.get('due_at', getattr(self.instance, 'due_at', None))

        if not course or not manageable_courses(request.user).filter(pk=course.pk).exists():
            raise serializers.ValidationError({'course': ['课程不存在或无权管理']})
        if not learning_class or not CourseClass.objects.filter(
            course=course, learning_class=learning_class, learning_class__is_active=True,
        ).exists():
            raise serializers.ValidationError({'learning_class': ['班级未绑定到该课程或已停用']})
        if knowledge_point and not KnowledgePoint.objects.filter(
            pk=knowledge_point.pk, course=course,
        ).exists():
            raise serializers.ValidationError({'knowledge_point': ['知识点不属于该课程']})
        if (
            status == Assignment.Status.PUBLISHED and due_at and due_at <= timezone.now()
            and (self.instance is None or 'due_at' in attrs or 'status' in attrs)
        ):
            raise serializers.ValidationError({'due_at': ['发布作业的截止时间必须晚于当前时间']})
        return attrs


class GradeSerializer(serializers.Serializer):
    score = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=Decimal('0'))
    feedback = serializers.CharField(required=False, allow_blank=True, default='')

    def validate_score(self, value):
        assignment = self.context['assignment']
        if value > assignment.max_score:
            raise serializers.ValidationError(f'得分不能超过满分 {assignment.max_score}')
        return value


class BatchGradeItemSerializer(GradeSerializer):
    student_id = serializers.IntegerField(min_value=1)


class BatchGradeSerializer(serializers.Serializer):
    grades = BatchGradeItemSerializer(many=True, allow_empty=False)

    def validate_grades(self, value):
        student_ids = [item['student_id'] for item in value]
        if len(student_ids) > 100:
            raise serializers.ValidationError('单次最多批改 100 份作业')
        if len(set(student_ids)) != len(student_ids):
            raise serializers.ValidationError('批量评分中存在重复学生')
        return value
