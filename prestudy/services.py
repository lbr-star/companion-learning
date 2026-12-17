from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from badges.services import award_badge, award_inquisitive_badge
from .models import PreviewRecord, PreviewTask


SHARED_FIELDS = ('title', 'instructions', 'resource_url', 'estimated_minutes', 'due_at')


@transaction.atomic
def save_task_publications(*, serializer, teacher):
    data = serializer.validated_data
    class_ids = serializer.target_class_ids
    current = serializer.instance
    status = data.get('status', current.status if current else PreviewTask.Status.DRAFT)
    group = current.publication_group if current else None
    primary_id = data['learning_class'].pk if 'learning_class' in data else current.learning_class_id
    if status == PreviewTask.Status.PUBLISHED and any(pk != primary_id for pk in class_ids):
        group = group or uuid4()
    task = serializer.save(
        publication_group=group,
        draft_class_ids=class_ids if status == PreviewTask.Status.DRAFT and len(class_ids) > 1 else None,
        **({} if current else {'created_by': teacher}),
    )
    if not group:
        return task, []

    siblings = PreviewTask.objects.filter(publication_group=group, course_id=task.course_id)
    changes = {field: getattr(task, field) for field in SHARED_FIELDS if field in data}
    if changes:
        siblings.exclude(pk=task.pk).update(**changes, updated_at=task.updated_at)
    if status != PreviewTask.Status.PUBLISHED:
        return task, []
    existing = set(siblings.values_list('learning_class_id', flat=True))
    new_ids = [pk for pk in class_ids if pk not in existing]
    PreviewTask.objects.bulk_create([
        PreviewTask(
            course_id=task.course_id, learning_class_id=pk, knowledge_point_id=task.knowledge_point_id,
            status=status, created_by=teacher, publication_group=group,
            **{field: getattr(task, field) for field in SHARED_FIELDS},
        ) for pk in new_ids
    ])
    return task, new_ids


@transaction.atomic
def save_preview_progress(*, task, student, validated_data):
    record = PreviewRecord.objects.select_for_update().filter(
        task=task, student=student,
    ).first()
    if record is None:
        record = PreviewRecord(task=task, student=student)

    record.progress = max(record.progress, validated_data['progress'])
    record.learning_note = validated_data['learning_note'].strip()
    record.question = validated_data['question'].strip()
    record.difficulty = validated_data['difficulty']
    record.duration_seconds = min(
        record.duration_seconds + validated_data['session_seconds'], 7 * 24 * 60 * 60,
    )
    if record.progress >= 100:
        record.progress = 100
        record.status = PreviewRecord.Status.COMPLETED
        if record.completed_at is None:
            record.completed_at = timezone.now()
    record.save()
    award_inquisitive_badge(
        student=student, course=task.course, learning_class=task.learning_class,
        knowledge_point=task.knowledge_point, question=record.question,
        source_type='prestudy_question', source_id=record.pk,
        evidence={'task_id': task.pk, 'task_title': task.title},
    )
    if record.status == PreviewRecord.Status.COMPLETED:
        award_badge(
            code='preview_pioneer', student=student, course=task.course,
            learning_class=task.learning_class, knowledge_point=task.knowledge_point,
            source_type='prestudy', source_id=record.pk,
            source_label=f'完整完成预习：{task.title}',
            evidence={'task_id': task.pk, 'progress': record.progress},
            award_date=timezone.localdate(record.completed_at),
        )
    return record

