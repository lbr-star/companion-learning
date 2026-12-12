from django.db.models import Prefetch, QuerySet

from accounts.models import AccountProfile
from accounts.services import role_for
from .models import Enrollment, LearningClass


def visible_classes(user, *, include_inactive=False) -> QuerySet:
    queryset = LearningClass.objects.select_related('owner')
    if not include_inactive:
        queryset = queryset.filter(is_active=True)
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(owner=user)
    if role == 'student':
        return queryset.filter(
            enrollments__student=user,
            enrollments__status=Enrollment.Status.ACTIVE,
        ).distinct()
    if role == 'admin':
        return queryset
    return queryset.none()


def manageable_classes(user) -> QuerySet:
    queryset = LearningClass.objects.select_related('owner')
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(owner=user)
    if role == 'admin':
        return queryset
    return queryset.none()


def manageable_students(user) -> QuerySet:
    queryset = AccountProfile.objects.select_related('user', 'user__wechat_identity').filter(
        role=AccountProfile.Role.STUDENT,
    )
    role = role_for(user)
    enrollments = Enrollment.objects.select_related('learning_class').filter(
        status=Enrollment.Status.ACTIVE,
    )
    if role == 'teacher':
        queryset = queryset.filter(
            user__class_enrollments__learning_class__owner=user,
            user__class_enrollments__status=Enrollment.Status.ACTIVE,
        ).distinct()
        enrollments = enrollments.filter(learning_class__owner=user)
    elif role != 'admin':
        return queryset.none()
    return queryset.prefetch_related(Prefetch(
        'user__class_enrollments',
        queryset=enrollments,
        to_attr='_visible_enrollment_prefetch',
    ))
