from rest_framework import serializers

from courses.models import CourseClass
from courses.selectors import manageable_courses
from courses.serializers import catalog_path_data
from practice.datasets import datasets_map_for_questions
from practice.models import ProgrammingDataset
from practice.serializers import RunCodeSerializer, validate_question_payload
from .services import levels_ready_for_publication
from .models import (
    ChallengeAttempt, ChallengeBadgeAward, ChallengeCampaign, ChallengeLevel, ChallengeQuestion,
)


class ChallengeAttemptSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    student_number = serializers.CharField(source='student.account_profile.student_number', read_only=True)

    class Meta:
        model = ChallengeAttempt
        fields = (
            'id', 'student_id', 'student_name', 'student_number', 'level_id', 'attempt_number',
            'answers', 'result_details', 'score', 'total_score', 'percentage', 'passed',
            'stars', 'points_earned', 'submitted_at',
        )

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.get_username()


class ChallengeCampaignSerializer(serializers.ModelSerializer):
    course_id = serializers.IntegerField(read_only=True)
    course_name = serializers.CharField(source='course.name', read_only=True)
    learning_class_id = serializers.IntegerField(read_only=True)
    learning_class_name = serializers.CharField(source='learning_class.name', read_only=True)
    knowledge_point_id = serializers.IntegerField(read_only=True, allow_null=True)
    knowledge_point_title = serializers.CharField(
        source='knowledge_point.title', read_only=True, default='',
    )
    catalog_path = serializers.SerializerMethodField()
    level_count = serializers.IntegerField(read_only=True, default=0)
    participant_count = serializers.IntegerField(read_only=True, default=0)
    my_completed_levels = serializers.IntegerField(read_only=True, default=0)
    my_stars = serializers.IntegerField(read_only=True, default=0)
    my_points = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = ChallengeCampaign
        fields = (
            'id', 'course_id', 'course_name', 'learning_class_id', 'learning_class_name',
            'knowledge_point_id', 'knowledge_point_title', 'catalog_path',
            'title', 'story', 'two_star_score', 'three_star_score', 'status', 'publication_group', 'archived_at', 'created_at',
            'updated_at', 'level_count', 'participant_count', 'my_completed_levels',
            'my_stars', 'my_points',
        )

    def get_catalog_path(self, obj):
        return catalog_path_data(obj.knowledge_point)


class ChallengeCampaignWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChallengeCampaign
        fields = (
            'course', 'learning_class', 'knowledge_point', 'title', 'story', 'two_star_score',
            'three_star_score', 'status',
        )

    def validate(self, attrs):
        request = self.context['request']
        if self.instance and self.instance.content_source_id and any(
            getattr(self.instance, key) != value for key, value in attrs.items() if key != 'status'
        ):
            raise serializers.ValidationError({'status': ['请在闯关任务中编辑共用内容']})
        course = attrs.get('course', getattr(self.instance, 'course', None))
        learning_class = attrs.get('learning_class', getattr(self.instance, 'learning_class', None))
        if self.instance and (
            course != self.instance.course or learning_class != self.instance.learning_class
        ) and (
            self.instance.status != ChallengeCampaign.Status.DRAFT or self.instance.publication_group
            or self.instance.attempts.exists()
        ):
            raise serializers.ValidationError({'learning_class': ['该闯关的课程和班级已锁定，请使用「发布到其他班级」']})
        knowledge_point = attrs.get(
            'knowledge_point', getattr(self.instance, 'knowledge_point', None),
        )
        two_star = attrs.get('two_star_score', getattr(self.instance, 'two_star_score', 75))
        three_star = attrs.get('three_star_score', getattr(self.instance, 'three_star_score', 90))
        if not course or not manageable_courses(request.user).filter(pk=course.pk).exists():
            raise serializers.ValidationError({'course': ['课程不存在或无权管理']})
        if not learning_class or not CourseClass.objects.filter(
            course=course, learning_class=learning_class, learning_class__is_active=True,
        ).exists():
            raise serializers.ValidationError({'learning_class': ['班级未绑定到该课程或已停用']})
        if knowledge_point and knowledge_point.course_id != course.id:
            raise serializers.ValidationError({'knowledge_point': ['知识点不属于该课程']})
        if two_star > three_star:
            raise serializers.ValidationError({'three_star_score': ['三星分数不能低于二星分数']})
        status = attrs.get('status', getattr(self.instance, 'status', ChallengeCampaign.Status.DRAFT))
        if status == ChallengeCampaign.Status.PUBLISHED:
            if not knowledge_point:
                raise serializers.ValidationError({'knowledge_point': ['发布闯关主题前请选择三级知识点']})
            if not knowledge_point.is_published:
                raise serializers.ValidationError({'knowledge_point': ['只能关联已发布的三级知识点']})
        if status == ChallengeCampaign.Status.PUBLISHED and self.instance is not None:
            if not levels_ready_for_publication(self.instance, lock=attrs.get('status') == ChallengeCampaign.Status.PUBLISHED):
                raise serializers.ValidationError({'status': ['发布前必须至少配置一个关卡，且每关至少有一道题']})
        return attrs


class ChallengePublishToClassesSerializer(serializers.Serializer):
    class_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), min_length=1, max_length=100)

    def validate_class_ids(self, value):
        campaign = self.context['campaign']
        ids = sorted(set(value))
        eligible_ids = set(CourseClass.objects.filter(
            course_id=campaign.course_id, learning_class__is_active=True, learning_class_id__in=ids,
        ).values_list('learning_class_id', flat=True))
        if eligible_ids != set(ids):
            raise serializers.ValidationError('只能发布到已绑定该课程的启用班级')
        return ids


class ChallengeHistorySerializer(ChallengeAttemptSerializer):
    student_number = serializers.CharField(source='student.account_profile.student_number', default='')
    class_name = serializers.CharField(source='class_at_submission.name', default='待核对')
    class_id = serializers.IntegerField(source='class_at_submission_id', allow_null=True)
    level_title = serializers.CharField(source='level.title')
    level_order = serializers.IntegerField(source='level.order')

    class Meta(ChallengeAttemptSerializer.Meta):
        fields = ChallengeAttemptSerializer.Meta.fields + ('class_id', 'class_name', 'level_title', 'level_order')


class ChallengeHistorySummarySerializer(ChallengeHistorySerializer):
    class Meta(ChallengeHistorySerializer.Meta):
        fields = tuple(field for field in ChallengeHistorySerializer.Meta.fields if field not in {'answers', 'result_details'})


class ChallengeHistoryFilterSerializer(serializers.Serializer):
    class_id = serializers.IntegerField(required=False, min_value=0)
    student = serializers.CharField(required=False, max_length=150, allow_blank=True)
    level = serializers.IntegerField(required=False, min_value=1)


class ChallengeLevelSerializer(serializers.ModelSerializer):
    question_count = serializers.IntegerField(read_only=True, default=0)
    attempt_count = serializers.IntegerField(read_only=True, default=0)
    passed = serializers.BooleanField(read_only=True, default=False)
    unlocked = serializers.BooleanField(read_only=True, default=False)
    best_percentage = serializers.DecimalField(
        read_only=True, max_digits=5, decimal_places=2, allow_null=True, default=None,
    )
    best_stars = serializers.IntegerField(read_only=True, default=0)
    max_attempts = serializers.SerializerMethodField()

    class Meta:
        model = ChallengeLevel
        fields = (
            'id', 'campaign_id', 'title', 'story', 'order', 'pass_score', 'max_attempts',
            'points_reward', 'question_count', 'attempt_count', 'passed', 'unlocked',
            'best_percentage', 'best_stars',
        )
        read_only_fields = ('campaign_id',)

    def get_max_attempts(self, obj):
        return 0

    def validate(self, attrs):
        # 闯关失败后允许不限次数重试；字段保留为 0 以兼容已有接口结构。
        attrs['max_attempts'] = 0
        return attrs


class ChallengeQuestionSerializer(serializers.ModelSerializer):
    starter_code = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False, default='',
    )
    datasets = serializers.SerializerMethodField()

    class Meta:
        model = ChallengeQuestion
        fields = (
            'id', 'level_id', 'question_type', 'prompt', 'options', 'correct_answer',
            'answer_config', 'test_cases', 'programming_language', 'starter_code',
            'datasets', 'explanation', 'points', 'order',
        )
        read_only_fields = ('level_id',)

    def get_datasets(self, obj):
        if obj.question_type != ChallengeQuestion.Type.PROGRAMMING or not obj.pk:
            return []
        datasets_map = self.context.get('datasets_map')
        if datasets_map is not None:
            return datasets_map.get(obj.pk, [])
        return datasets_map_for_questions(ProgrammingDataset.OwnerType.CHALLENGE, [obj.pk]).get(obj.pk, [])

    def validate(self, attrs):
        return validate_question_payload(attrs, self.instance)


class StudentChallengeQuestionSerializer(serializers.ModelSerializer):
    answer_format = serializers.SerializerMethodField()
    datasets = serializers.SerializerMethodField()

    class Meta:
        model = ChallengeQuestion
        fields = (
            'id', 'question_type', 'prompt', 'options', 'programming_language',
            'starter_code', 'datasets', 'answer_format', 'points', 'order',
        )

    def get_answer_format(self, obj):
        return 'code' if obj.answer_config.get('strict_code', False) else 'text'

    def get_datasets(self, obj):
        if obj.question_type != ChallengeQuestion.Type.PROGRAMMING or not obj.pk:
            return []
        datasets_map = self.context.get('datasets_map')
        if datasets_map is not None:
            return datasets_map.get(obj.pk, [])
        return datasets_map_for_questions(ProgrammingDataset.OwnerType.CHALLENGE, [obj.pk]).get(obj.pk, [])


class ChallengeRunCodeSerializer(RunCodeSerializer):
    pass


class ChallengeSubmitSerializer(serializers.Serializer):
    answers = serializers.DictField(allow_empty=True)

    def validate_answers(self, value):
        for key, answer in value.items():
            if not isinstance(key, str) or not isinstance(answer, (str, list)):
                raise serializers.ValidationError('作答格式不正确')
            if isinstance(answer, list) and any(not isinstance(item, str) for item in answer):
                raise serializers.ValidationError('多选答案格式不正确')
        return value


class BadgeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChallengeBadgeAward
        fields = ('code', 'title', 'awarded_at')
