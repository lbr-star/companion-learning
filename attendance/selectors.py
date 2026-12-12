from django.db.models import QuerySet

from accounts.services import role_for
from classes.models import Enrollment
from .models import AttendanceSession


def visible_attendance_sessions(user) -> QuerySet:
    queryset = AttendanceSession.objects.select_related(
        'course', 'learning_class', 'created_by',
    ).prefetch_related('knowledge_points')
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(course__teacher=user)
    if role == 'student':
        return queryset.filter(
            status__in=(AttendanceSession.Status.OPEN, AttendanceSession.Status.CLOSED),
            learning_class__enrollments__student=user,
            learning_class__enrollments__status=Enrollment.Status.ACTIVE,
        ).distinct()
    if role == 'admin':
        return queryset
    return queryset.none()


def manageable_attendance_sessions(user) -> QuerySet:
    queryset = AttendanceSession.objects.select_related(
        'course', 'learning_class', 'created_by',
    ).prefetch_related('knowledge_points')
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(course__teacher=user)
    if role == 'admin':
        return queryset
    return queryset.none()

