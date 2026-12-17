from django.utils import timezone
from rest_framework import serializers

from accounts.services import role_for
from courses.models import CourseClass, KnowledgePoint
from courses.serializers import catalog_path_data
from courses.selectors import manageable_courses
from .models import PreviewRecord, PreviewTask


class PreviewRecordSerializer(serializers.ModelSerializer):
    student_id = serializers.IntegerField(read_only=True)
    student_name = serializers.SerializerMethodField()
    student_number = serializers.CharField(
        source='student.account_profile.student_number', read_only=True,
    )
    status_label = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = PreviewRecord
        fields = (
            'id', 'student_id', 'student_name', 'student_number', 'status', 'status_label',
            'progress', 'learning_note', 'question', 'difficulty', 'duration_seconds',
            'started_at', 'completed_at', 'updated_at',
        )

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.get_username()


class PreviewTaskSerializer(serializers.ModelSerializer):
    course_id = serializers.IntegerField(read_only=True)
    learning_class_id = serializers.IntegerField(read_only=True)
    knowledge_point_id = serializers.IntegerField(read_only=True, allow_null=True)
    course_name = serializers.CharField(source='course.name', read_only=True)
    course_code = serializers.CharField(source='course.code', read_only=True)
    learning_class_name = serializers.CharField(source='learning_class.name', read_only=True)
    knowledge_point_title = serializers.CharField(
        source='knowledge_point.title', read_only=True, default='',
    )
    catalog_path = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    student_count = serializers.IntegerField(read_only=True, default=0)
    started_count = serializers.IntegerField(read_only=True, default=0)
    completed_count = serializers.IntegerField(read_only=True, default=0)
    average_progress = serializers.FloatField(read_only=True, default=0)
    question_count = serializers.IntegerField(read_only=True, default=0)
    my_record = serializers.SerializerMethodField()
    can_update = serializers.SerializerMethodField()

    class Meta:
        model = PreviewTask
        fields = (
            'id', 'course_id', 'course_code', 'course_name', 'learning_class_id',
            'learning_class_name', 'knowledge_point_id', 'knowledge_point_title',
            'catalog_path',
            'title', 'instructions', 'resource_url', 'estimated_minutes', 'due_at',
            'status', 'created_by_name', 'created_at', 'updated_at', 'student_count',
            'started_count', 'completed_count', 'average_progress', 'question_count',
            'my_record', 'can_update',
        )

    def get_created_by_name(self, obj):
        return obj.created_by.get_full_name() or obj.created_by.get_username()

    def get_catalog_path(self, obj):
        return catalog_path_data(obj.knowledge_point)

    def _student_record(self, obj):
        request = self.context.get('request')
        if not request or role_for(request.user) != 'student':
            return None
        prefetched = getattr(obj, '_student_record_prefetch', None)
        if prefetched is not None:
            return prefetched[0] if prefetched else None
        return obj.records.select_related(
            'student', 'student__account_profile',
        ).filter(student=request.user).first()

    def get_my_record(self, obj):
        record = self._student_record(obj)
        return PreviewRecordSerializer(record).data if record else None

    def get_can_update(self, obj):
        request = self.context.get('request')
        if not request or role_for(request.user) != 'student':
            return False
        return (
            obj.status == PreviewTask.Status.PUBLISHED
            and (obj.due_at is None or obj.due_at > timezone.now())
        )


class ManagerPreviewTaskSerializer(PreviewTaskSerializer):
    class Meta(PreviewTaskSerializer.Meta):
        fields = PreviewTaskSerializer.Meta.fields + ('publication_group', 'draft_class_ids')


class PreviewTaskWriteSerializer(serializers.ModelSerializer):
    class_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), min_length=1, max_length=100,
        required=False, write_only=True,
    )

    class Meta:
        model = PreviewTask
        fields = (
            'course', 'learning_class', 'knowledge_point', 'title', 'instructions',
            'resource_url', 'estimated_minutes', 'due_at', 'status', 'class_ids',
        )
        extra_kwargs = {'learning_class': {'required': False}}

    def validate(self, attrs):
        request = self.context['request']
        course = attrs.get('course', getattr(self.instance, 'course', None))
        learning_class = attrs.get(
            'learning_class', getattr(self.instance, 'learning_class', None),
        )
        knowledge_point = attrs.get(
            'knowledge_point', getattr(self.instance, 'knowledge_point', None),
        )
        status = attrs.get('status', getattr(self.instance, 'status', PreviewTask.Status.DRAFT))

        if not course or not manageable_courses(request.user).filter(pk=course.pk).exists():
            raise serializers.ValidationError({'course': ['课程不存在或无权管理']})
        ids = attrs.get('class_ids')
        draft = not self.instance or self.instance.status == PreviewTask.Status.DRAFT
        if ids is None and draft and self.instance and 'learning_class' not in attrs:
            ids = self.instance.draft_class_ids
        if ids is None:
            if not learning_class:
                raise serializers.ValidationError({'learning_class': ['请至少选择一个班级']})
            ids = [learning_class.pk]
        ids = list(dict.fromkeys(ids))
        if not draft and 'class_ids' in attrs and status != PreviewTask.Status.PUBLISHED:
            raise serializers.ValidationError({'class_ids': ['已关闭的预习不能追加班级']})
        eligible = {link.learning_class_id: link.learning_class for link in CourseClass.objects.filter(
            course=course, learning_class_id__in=ids, learning_class__is_active=True,
        ).select_related('learning_class')}
        if set(eligible) != set(ids):
            raise serializers.ValidationError({'class_ids': ['只能选择已绑定本课程的启用班级']})
        if draft:
            if 'learning_class' in attrs and learning_class.pk not in ids:
                raise serializers.ValidationError({'class_ids': ['发布班级与所选班级不一致']})
            attrs['learning_class'] = eligible[ids[0]]
        attrs.pop('class_ids', None)
        self.target_class_ids = ids
        if knowledge_point and not KnowledgePoint.objects.filter(
            pk=knowledge_point.pk, course=course,
        ).exists():
            raise serializers.ValidationError({'knowledge_point': ['知识点不属于该课程']})
        if self.instance:
            allowed_transitions = {
                PreviewTask.Status.DRAFT: {
                    PreviewTask.Status.DRAFT, PreviewTask.Status.PUBLISHED,
                    PreviewTask.Status.CLOSED,
                },
                PreviewTask.Status.PUBLISHED: {
                    PreviewTask.Status.PUBLISHED, PreviewTask.Status.CLOSED,
                },
                PreviewTask.Status.CLOSED: {PreviewTask.Status.CLOSED},
            }
            if status not in allowed_transitions[self.instance.status]:
                raise serializers.ValidationError({'status': ['不允许执行该状态变更']})
            if self.instance.status != PreviewTask.Status.DRAFT or self.instance.records.exists():
                locked_fields = {
                    'course': self.instance.course_id,
                    'learning_class': self.instance.learning_class_id,
                    'knowledge_point': self.instance.knowledge_point_id,
                }
                for field, current in locked_fields.items():
                    if field not in attrs:
                        continue
                    candidate = attrs[field]
                    candidate = candidate.pk if hasattr(candidate, 'pk') else candidate
                    if candidate != current:
                        raise serializers.ValidationError({
                            field: ['任务发布或产生学习记录后不能修改课程、班级和知识点'],
                        })
        if status == PreviewTask.Status.PUBLISHED:
            if not knowledge_point:
                raise serializers.ValidationError({'knowledge_point': ['发布预习前请选择三级知识点']})
            if not knowledge_point.task_id:
                raise serializers.ValidationError({'knowledge_point': ['请选择课程三级目录中的知识点']})
            if not knowledge_point.is_published:
                raise serializers.ValidationError({'knowledge_point': ['只能关联已发布的三级知识点']})
        return attrs


class PreviewProgressSerializer(serializers.Serializer):
    progress = serializers.IntegerField(min_value=0, max_value=100)
    learning_note = serializers.CharField(
        required=False, allow_blank=True, max_length=10000, default='',
    )
    question = serializers.CharField(
        required=False, allow_blank=True, max_length=5000, default='',
    )
    difficulty = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=5, default=None,
    )
    session_seconds = serializers.IntegerField(
        required=False, min_value=0, max_value=3600, default=0,
    )

