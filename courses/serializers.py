from django.db import transaction
from rest_framework import serializers

from accounts.models import AccountProfile
from accounts.services import role_for
from classes.selectors import manageable_classes
from .models import Course, CourseClass, CourseSection, CourseTask, KnowledgePoint


def catalog_path_data(point):
    if not point:
        return None
    task = point.task
    section = task.section if task else None
    if not task or not section:
        return {
            'section_id': None,
            'section_title': '',
            'task_id': None,
            'task_title': '',
            'knowledge_point_id': point.id,
            'knowledge_point_code': point.code,
            'knowledge_point_title': point.title,
            'display_name': f'{point.code} {point.title}',
        }
    return {
        'section_id': section.id,
        'section_title': section.title,
        'task_id': task.id,
        'task_title': task.title,
        'knowledge_point_id': point.id,
        'knowledge_point_code': point.code,
        'knowledge_point_title': point.title,
        'display_name': (
            f'{section.order} {section.title} / '
            f'{section.order}.{task.order} {task.title} / '
            f'{point.code} {point.title}'
        ),
    }


class CourseSerializer(serializers.ModelSerializer):
    teacher_id = serializers.IntegerField(read_only=True)
    teacher_name = serializers.SerializerMethodField()
    class_count = serializers.IntegerField(read_only=True)
    knowledge_point_count = serializers.IntegerField(read_only=True)
    classes = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = (
            'id', 'code', 'name', 'description', 'teacher_id', 'teacher_name',
            'class_count', 'knowledge_point_count', 'classes', 'is_active',
        )

    def get_teacher_name(self, obj):
        return obj.teacher.get_full_name() or obj.teacher.get_username()

    def get_classes(self, obj):
        links = getattr(obj, '_class_links_prefetch', None)
        if links is None:
            links = obj.class_links.select_related('learning_class').all()
        return [
            {'id': link.learning_class_id, 'code': link.learning_class.code, 'name': link.learning_class.name,
             'is_active': link.learning_class.is_active}
            for link in links
        ]


class CourseWriteSerializer(serializers.ModelSerializer):
    teacher_id = serializers.IntegerField(required=False)
    class_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, allow_empty=True,
    )

    class Meta:
        model = Course
        fields = ('code', 'name', 'description', 'teacher_id', 'class_ids', 'is_active')

    def validate(self, attrs):
        request = self.context['request']
        role = role_for(request.user)
        if role == 'teacher':
            attrs['teacher'] = request.user
            attrs.pop('teacher_id', None)
        elif role == 'admin':
            teacher_id = attrs.pop('teacher_id', getattr(self.instance, 'teacher_id', None))
            if teacher_id is None:
                raise serializers.ValidationError({'teacher_id': ['请选择授课教师']})
            profile = AccountProfile.objects.select_related('user').filter(
                user_id=teacher_id,
                role=AccountProfile.Role.TEACHER,
                status=AccountProfile.Status.ACTIVE,
            ).first()
            if not profile:
                raise serializers.ValidationError({'teacher_id': ['授课教师不存在或未启用']})
            attrs['teacher'] = profile.user

        class_ids = attrs.get('class_ids')
        if class_ids is not None:
            unique_ids = list(dict.fromkeys(class_ids))
            classes = list(manageable_classes(request.user).filter(pk__in=unique_ids, is_active=True))
            if len(classes) != len(unique_ids):
                raise serializers.ValidationError({'class_ids': ['包含不存在或无权管理的班级']})
            attrs['learning_classes_to_set'] = classes
            attrs.pop('class_ids', None)
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        classes = validated_data.pop('learning_classes_to_set', [])
        course = Course.objects.create(**validated_data)
        CourseClass.objects.bulk_create([
            CourseClass(course=course, learning_class=learning_class)
            for learning_class in classes
        ])
        return course

    @transaction.atomic
    def update(self, instance, validated_data):
        classes = validated_data.pop('learning_classes_to_set', None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        if classes is not None:
            instance.class_links.all().delete()
            CourseClass.objects.bulk_create([
                CourseClass(course=instance, learning_class=learning_class)
                for learning_class in classes
            ])
        return instance


class KnowledgePointSerializer(serializers.ModelSerializer):
    task_id = serializers.IntegerField(required=True)

    class Meta:
        model = KnowledgePoint
        fields = (
            'id', 'course_id', 'task_id', 'code', 'title', 'content',
            'order', 'periods', 'is_published',
        )
        read_only_fields = ('course_id', 'code', 'order')

    def validate(self, attrs):
        course = self.context.get('course')
        task_id = attrs.pop('task_id', getattr(self.instance, 'task_id', None))
        task = CourseTask.objects.filter(section__course=course, pk=task_id).first()
        if not task:
            raise serializers.ValidationError({'task_id': ['请选择当前课程下的二级目录']})
        attrs['task'] = task
        return attrs


class CourseTaskSerializer(serializers.ModelSerializer):
    knowledge_points = KnowledgePointSerializer(many=True, read_only=True)

    class Meta:
        model = CourseTask
        fields = ('id', 'title', 'order', 'knowledge_points')


class CourseSectionSerializer(serializers.ModelSerializer):
    tasks = CourseTaskSerializer(many=True, read_only=True)

    class Meta:
        model = CourseSection
        fields = ('id', 'title', 'order', 'tasks')


class CatalogTitleSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=160, allow_blank=False, trim_whitespace=True)


class CatalogReorderSerializer(serializers.Serializer):
    level = serializers.ChoiceField(choices=('section', 'task', 'point'))
    parent_id = serializers.IntegerField(required=False, allow_null=True)
    item_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
        max_length=500,
    )
