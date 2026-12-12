from django.db.models import QuerySet

from accounts.services import role_for
from classes.models import Enrollment
from .models import PreviewTask


def visible_preview_tasks(user) -> QuerySet:
    queryset = PreviewTask.objects.select_related(
        'course', 'course__teacher', 'learning_class',
        'knowledge_point__task__section', 'created_by',
    )
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(course__teacher=user)
    if role == 'student':
        return queryset.filter(
            status__in=(PreviewTask.Status.PUBLISHED, PreviewTask.Status.CLOSED),
            learning_class__enrollments__student=user,
            learning_class__enrollments__status=Enrollment.Status.ACTIVE,
        ).distinct()
    if role == 'admin':
        return queryset
    return queryset.none()


def manageable_preview_tasks(user) -> QuerySet:
    queryset = PreviewTask.objects.select_related(
        'course', 'learning_class', 'knowledge_point__task__section', 'created_by',
    )
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(course__teacher=user)
    if role == 'admin':
        return queryset
    return queryset.none()

