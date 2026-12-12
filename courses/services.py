from django.db import transaction
from rest_framework.exceptions import ValidationError

from .models import Course, CourseSection, CourseTask, KnowledgePoint


@transaction.atomic
def sync_catalog(course: Course):
    sections = list(course.catalog_sections.order_by('order', 'id'))
    grouped_points = []
    for section_index, section in enumerate(sections, start=1):
        if section.order != section_index:
            section.order = section_index
            section.save(update_fields=['order', 'updated_at'])
        tasks = list(section.tasks.order_by('order', 'id'))
        for task_index, task in enumerate(tasks, start=1):
            if task.order != task_index:
                task.order = task_index
                task.save(update_fields=['order', 'updated_at'])
            points = list(task.knowledge_points.order_by('order', 'id'))
            for point_index, point in enumerate(points, start=1):
                grouped_points.append((point, section_index, task_index, point_index))

    for point, _section_index, _task_index, _point_index in grouped_points:
        temporary_code = f'__catalog_tmp_{point.id}'
        if point.code != temporary_code:
            KnowledgePoint.objects.filter(pk=point.pk).update(code=temporary_code)

    for point, section_index, task_index, point_index in grouped_points:
        point.order = point_index
        point.code = f'{section_index}.{task_index}.{point_index}'
        point.save(update_fields=['order', 'code', 'updated_at'])


@transaction.atomic
def create_section(course: Course, title: str):
    section = CourseSection.objects.create(
        course=course,
        title=title,
        order=course.catalog_sections.count() + 1,
    )
    sync_catalog(course)
    return section


@transaction.atomic
def create_task(section: CourseSection, title: str):
    task = CourseTask.objects.create(
        section=section,
        title=title,
        order=section.tasks.count() + 1,
    )
    sync_catalog(section.course)
    return task


@transaction.atomic
def reorder_catalog(course: Course, *, level: str, parent_id: int | None, item_ids: list[int]):
    if len(item_ids) != len(set(item_ids)):
        raise ValidationError({'item_ids': ['排序列表不能包含重复项目']})

    if level == 'section':
        queryset = course.catalog_sections.all()
    elif level == 'task':
        section = course.catalog_sections.filter(pk=parent_id).first()
        if not section:
            raise ValidationError({'parent_id': ['一级目录不存在']})
        queryset = section.tasks.all()
    elif level == 'point':
        task = CourseTask.objects.filter(section__course=course, pk=parent_id).first()
        if not task:
            raise ValidationError({'parent_id': ['二级目录不存在']})
        queryset = task.knowledge_points.all()
    else:
        raise ValidationError({'level': ['排序层级无效']})

    existing_ids = list(queryset.values_list('id', flat=True))
    if set(existing_ids) != set(item_ids) or len(existing_ids) != len(item_ids):
        raise ValidationError({'item_ids': ['必须提交当前层级的全部项目']})
    for order, item_id in enumerate(item_ids, start=1):
        queryset.filter(pk=item_id).update(order=order)
    sync_catalog(course)

