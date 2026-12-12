from django.db.models import QuerySet

from accounts.services import role_for
from classes.models import Enrollment
from .models import Practice


def visible_practices(user) -> QuerySet:
    queryset = Practice.objects.select_related(
        'course', 'course__teacher', 'learning_class',
        'knowledge_point__task__section', 'created_by',
    )
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(course__teacher=user)
    if role == 'student':
        return queryset.filter(
            status__in=(Practice.Status.PUBLISHED, Practice.Status.CLOSED),
            learning_class__enrollments__student=user,
            learning_class__enrollments__status=Enrollment.Status.ACTIVE,
        ).distinct()
    if role == 'admin':
        return queryset
    return queryset.none()


def manageable_practices(user) -> QuerySet:
    queryset = Practice.objects.select_related(
        'course', 'learning_class', 'knowledge_point__task__section', 'created_by',
    )
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(course__teacher=user)
    if role == 'admin':
        return queryset
    return queryset.none()
