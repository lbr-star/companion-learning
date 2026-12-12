from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.services import role_for
from .models import BehaviorEvent


def _task_value(value):
    return '' if value is None else str(value)


def _name(user):
    return (user.get_full_name() or user.get_username()) if user else ''


def _number(user):
    if not user:
        return ''
    profile = getattr(user, 'account_profile', None)
    return getattr(profile, 'student_number', '') or getattr(profile, 'teacher_number', '')


@transaction.atomic
def record_behavior_event(*, idempotency_key, actor=None, actor_role='', student=None,
                          course=None, learning_class=None, knowledge_point=None,
                          task_type='', task_id='', task_title='', behavior_type,
                          behavior_label, result_status='', result_summary='', score=None,
                          progress=None, badge_title='', source_app, source_model,
                          source_id, occurred_at=None, metadata=None):
    occurred_at = occurred_at or timezone.now()
    actor_role = actor_role or (role_for(actor) if actor else '') or BehaviorEvent.ActorRole.SYSTEM
    defaults = {
        'actor': actor,
        'actor_role': actor_role,
        'actor_name_snapshot': _name(actor),
        'actor_number_snapshot': _number(actor),
        'student': student,
        'student_name_snapshot': _name(student),
        'student_number_snapshot': _number(student),
        'course': course,
        'course_code_snapshot': course.code if course else '',
        'course_name_snapshot': course.name if course else '',
        'learning_class': learning_class,
        'class_code_snapshot': learning_class.code if learning_class else '',
        'class_name_snapshot': learning_class.name if learning_class else '',
        'knowledge_point': knowledge_point,
        'knowledge_point_code_snapshot': knowledge_point.code if knowledge_point else '',
        'knowledge_point_title_snapshot': knowledge_point.title if knowledge_point else '',
        'task_type': task_type,
        'task_id': _task_value(task_id),
        'task_title': task_title[:200],
        'behavior_type': behavior_type,
        'behavior_label': behavior_label[:120],
        'result_status': result_status[:32],
        'result_summary': result_summary[:500],
        'score': score,
        'progress': progress,
        'badge_title': badge_title[:120],
        'source_app': source_app,
        'source_model': source_model,
        'source_id': _task_value(source_id),
        'metadata': metadata or {},
        'occurred_at': occurred_at,
    }
    event, created = BehaviorEvent.objects.get_or_create(
        idempotency_key=idempotency_key[:220], defaults=defaults,
    )
    if not created:
        changed = []
        for field, value in defaults.items():
            if getattr(event, field) != value:
                setattr(event, field, value)
                changed.append(field)
        if changed:
            event.save(update_fields=changed)

    relation_updates = []
    if student and not event.previous_event_id:
        previous = BehaviorEvent.objects.filter(
            Q(occurred_at__lt=occurred_at)
            | Q(occurred_at=occurred_at, id__lt=event.id),
            student=student,
        ).order_by('-occurred_at', '-id').first()
        if previous:
            event.previous_event = previous
            relation_updates.append('previous_event')
    if student and task_type and task_id and not event.origin_event_id:
        origins = BehaviorEvent.objects.filter(
            actor_role__in=(BehaviorEvent.ActorRole.TEACHER, BehaviorEvent.ActorRole.ADMIN),
            task_type=task_type, task_id=_task_value(task_id), occurred_at__lte=occurred_at,
        ).exclude(pk=event.pk)
        if course:
            origins = origins.filter(course=course)
        if learning_class:
            origins = origins.filter(learning_class=learning_class)
        origin = origins.order_by('-occurred_at', '-id').first()
        if origin:
            event.origin_event = origin
            relation_updates.append('origin_event')
    if relation_updates:
        event.save(update_fields=relation_updates)
    return event


def rebuild_student_behavior_links(batch_size=500):
    """Rebuild previous-event links chronologically after importing historical records."""
    changed = []
    changed_count = 0
    student_ids = BehaviorEvent.objects.exclude(student_id=None).order_by().values_list(
        'student_id', flat=True,
    ).distinct()
    for student_id in student_ids.iterator(chunk_size=200):
        previous_id = None
        events = BehaviorEvent.objects.filter(student_id=student_id).only(
            'id', 'previous_event_id',
        ).order_by('occurred_at', 'id')
        for event in events.iterator(chunk_size=batch_size):
            if event.previous_event_id != previous_id:
                event.previous_event_id = previous_id
                changed.append(event)
            previous_id = event.id
            if len(changed) >= batch_size:
                BehaviorEvent.objects.bulk_update(changed, ('previous_event',), batch_size=batch_size)
                changed_count += len(changed)
                changed.clear()
    if changed:
        BehaviorEvent.objects.bulk_update(changed, ('previous_event',), batch_size=batch_size)
        changed_count += len(changed)
    return changed_count

