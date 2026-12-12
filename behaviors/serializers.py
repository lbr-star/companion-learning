from rest_framework import serializers

from .models import BehaviorEvent


class BehaviorEventFilterSerializer(serializers.Serializer):
    actor_role = serializers.ChoiceField(
        choices=BehaviorEvent.ActorRole.choices, required=False, allow_blank=True,
    )
    actor_id = serializers.IntegerField(required=False, min_value=1)
    student_id = serializers.IntegerField(required=False, min_value=1)
    course_id = serializers.IntegerField(required=False, min_value=1)
    class_id = serializers.IntegerField(required=False, min_value=1)
    knowledge_point_id = serializers.IntegerField(required=False, min_value=1)
    behavior_type = serializers.CharField(required=False, allow_blank=True, max_length=64)
    result_status = serializers.CharField(required=False, allow_blank=True, max_length=32)
    source_app = serializers.CharField(required=False, allow_blank=True, max_length=40)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    search = serializers.CharField(required=False, allow_blank=True, max_length=200, trim_whitespace=True)

    def validate(self, attrs):
        if attrs.get('date_from') and attrs.get('date_to') and attrs['date_from'] > attrs['date_to']:
            raise serializers.ValidationError({'date_to': '结束日期不能早于开始日期'})
        return attrs


class BehaviorEventSerializer(serializers.ModelSerializer):
    event_code = serializers.CharField(read_only=True)
    actor_name = serializers.SerializerMethodField()
    actor_number = serializers.SerializerMethodField()
    student_name = serializers.SerializerMethodField()
    student_number = serializers.SerializerMethodField()
    course_name = serializers.SerializerMethodField()
    class_name = serializers.SerializerMethodField()
    knowledge_point_code = serializers.SerializerMethodField()
    knowledge_point_title = serializers.SerializerMethodField()
    previous_event_code = serializers.SerializerMethodField()
    origin_event_code = serializers.SerializerMethodField()

    class Meta:
        model = BehaviorEvent
        fields = (
            'id', 'event_code', 'actor_id', 'actor_name', 'actor_number', 'actor_role',
            'student_id', 'student_name', 'student_number', 'course_id', 'course_name',
            'learning_class_id', 'class_name', 'knowledge_point_id', 'knowledge_point_code',
            'knowledge_point_title', 'task_type', 'task_id', 'task_title', 'behavior_type',
            'behavior_label', 'result_status', 'result_summary', 'score', 'progress',
            'badge_title', 'source_app', 'source_model', 'source_id', 'metadata',
            'previous_event_code', 'origin_event_code', 'occurred_at', 'created_at',
        )

    @staticmethod
    def _name(user):
        return user.get_full_name() or user.get_username() if user else ''

    @staticmethod
    def _number(user):
        if not user:
            return ''
        profile = getattr(user, 'account_profile', None)
        return (getattr(profile, 'student_number', '') or getattr(profile, 'teacher_number', ''))

    def get_actor_name(self, obj):
        return self._name(obj.actor) or obj.actor_name_snapshot

    def get_actor_number(self, obj):
        return self._number(obj.actor) or obj.actor_number_snapshot

    def get_student_name(self, obj):
        return self._name(obj.student) or obj.student_name_snapshot

    def get_student_number(self, obj):
        return self._number(obj.student) or obj.student_number_snapshot

    def get_course_name(self, obj):
        return obj.course.name if obj.course_id else obj.course_name_snapshot

    def get_class_name(self, obj):
        return obj.learning_class.name if obj.learning_class_id else obj.class_name_snapshot

    def get_knowledge_point_code(self, obj):
        return obj.knowledge_point.code if obj.knowledge_point_id else obj.knowledge_point_code_snapshot

    def get_knowledge_point_title(self, obj):
        return obj.knowledge_point.title if obj.knowledge_point_id else obj.knowledge_point_title_snapshot

    def get_previous_event_code(self, obj):
        return obj.previous_event.event_code if obj.previous_event_id else ''

    def get_origin_event_code(self, obj):
        return obj.origin_event.event_code if obj.origin_event_id else ''

