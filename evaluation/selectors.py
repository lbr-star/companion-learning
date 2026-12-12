from django.db.models import QuerySet

from accounts.services import role_for
from classes.models import Enrollment
from .models import EvaluationCycle, EvaluationDimension, EvaluationResult, StudentEvaluation


def manageable_dimensions(user) -> QuerySet:
    queryset = EvaluationDimension.objects.select_related('created_by')
    if role_for(user) == 'teacher':
        return queryset.filter(created_by=user)
    if role_for(user) == 'admin':
        return queryset
    return queryset.none()


def visible_evaluations(user) -> QuerySet:
    queryset = StudentEvaluation.objects.select_related(
        'dimension', 'course', 'learning_class', 'student__account_profile', 'evaluator',
    )
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(course__teacher=user)
    if role == 'student':
        return queryset.filter(student=user)
    if role == 'admin':
        return queryset
    return queryset.none()


def manageable_cycles(user) -> QuerySet:
    queryset = EvaluationCycle.objects.select_related(
        'course', 'learning_class', 'created_by',
    ).prefetch_related('dimensions')
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(course__teacher=user, learning_class__owner=user)
    if role == 'admin':
        return queryset
    return queryset.none()


def visible_cycles(user) -> QuerySet:
    role = role_for(user)
    if role in {'teacher', 'admin'}:
        return manageable_cycles(user)
    if role == 'student':
        return EvaluationCycle.objects.select_related(
            'course', 'learning_class', 'created_by',
        ).prefetch_related('dimensions').filter(
            learning_class__enrollments__student=user,
            learning_class__enrollments__status=Enrollment.Status.ACTIVE,
        ).exclude(status=EvaluationCycle.Status.DRAFT).distinct()
    return EvaluationCycle.objects.none()


def visible_results(user) -> QuerySet:
    queryset = EvaluationResult.objects.select_related(
        'cycle__course', 'cycle__learning_class', 'student__account_profile', 'published_by',
    )
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(cycle__course__teacher=user, cycle__learning_class__owner=user)
    if role == 'admin':
        return queryset
    if role == 'student':
        return queryset.filter(student=user, is_published=True)
    return queryset.none()
