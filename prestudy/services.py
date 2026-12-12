from django.db import transaction
from django.utils import timezone

from badges.services import award_badge, award_inquisitive_badge
from .models import PreviewRecord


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

