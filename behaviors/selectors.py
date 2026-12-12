from django.db.models import Q

from accounts.services import role_for
from .models import BehaviorEvent


def manageable_behavior_events(user):
    queryset = BehaviorEvent.objects.select_related(
        'actor', 'actor__account_profile', 'student', 'student__account_profile',
        'course', 'learning_class', 'knowledge_point', 'previous_event', 'origin_event',
    )
    role = role_for(user)
    if role == 'admin':
        return queryset
    if role == 'teacher':
        return queryset.filter(
            Q(course__teacher=user) | Q(learning_class__owner=user) | Q(actor=user),
        ).distinct()
    return queryset.none()

