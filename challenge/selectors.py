from django.db.models import BigIntegerField, OuterRef, Q, QuerySet, Subquery
from django.db.models.functions import Coalesce

from accounts.services import role_for
from classes.models import Enrollment
from .models import ChallengeAttempt, ChallengeCampaign


def visible_campaigns(user) -> QuerySet:
    queryset = ChallengeCampaign.objects.select_related(
        'course', 'learning_class', 'knowledge_point__task__section', 'created_by',
    )
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(course__teacher=user)
    if role == 'student':
        return queryset.filter(
            archived_at__isnull=True,
            status__in=(ChallengeCampaign.Status.PUBLISHED, ChallengeCampaign.Status.CLOSED),
            learning_class__enrollments__student=user,
            learning_class__enrollments__status=Enrollment.Status.ACTIVE,
        ).distinct()
    if role == 'admin':
        return queryset
    return queryset.none()


def manageable_campaigns(user) -> QuerySet:
    queryset = ChallengeCampaign.objects.select_related(
        'course', 'learning_class', 'knowledge_point__task__section', 'created_by',
    )
    role = role_for(user)
    if role == 'teacher':
        return queryset.filter(course__teacher=user)
    if role == 'admin':
        return queryset
    return queryset.none()


def student_search(term):
    return (
        Q(student__username__icontains=term) | Q(student__first_name__icontains=term)
        | Q(student__last_name__icontains=term) | Q(student__account_profile__student_number__icontains=term)
    )


def best_attempts(attempts):
    same_group = ChallengeAttempt.objects.filter(
        publication_id=OuterRef('publication_id'), level_id=OuterRef('level_id'), student_id=OuterRef('student_id'),
    ).alias(
        recorded_class=Coalesce('class_at_submission_id', 0, output_field=BigIntegerField()),
    ).filter(
        recorded_class=Coalesce(OuterRef('class_at_submission_id'), 0, output_field=BigIntegerField()),
    ).order_by('-percentage', '-submitted_at', '-pk')
    return attempts.filter(pk=Subquery(same_group.values('pk')[:1]))


def best_challenge_records(campaign, filters):
    attempts = ChallengeAttempt.objects.filter(publication__in=campaign.task_publications())
    if 'class_id' in filters:
        attempts = attempts.filter(class_at_submission_id=filters['class_id'] or None)
    if filters.get('student'):
        attempts = attempts.filter(student_search(filters['student']))
    if 'level' in filters:
        attempts = attempts.filter(level__order=filters['level'])
    return best_attempts(attempts).select_related('level', 'student', 'student__account_profile', 'class_at_submission')
