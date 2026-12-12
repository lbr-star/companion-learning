from django.db.models import QuerySet

from accounts.services import role_for
from classes.models import Enrollment
from .models import Course


def visible_courses(user, *, include_inactive=False) -> QuerySet:
    queryset = Course.objects.select_related('teacher')
    if not include_inactive:
        queryset = queryset.filter(is_active=True)
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(teacher=user)
    if role == 'student':
        return queryset.filter(
            class_links__learning_class__is_active=True,
            class_links__learning_class__enrollments__student=user,
            class_links__learning_class__enrollments__status=Enrollment.Status.ACTIVE,
        ).distinct()
    if role == 'admin':
        return queryset
    return queryset.none()


def manageable_courses(user) -> QuerySet:
    queryset = Course.objects.select_related('teacher')
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(teacher=user)
    if role == 'admin':
        return queryset
    return queryset.none()
