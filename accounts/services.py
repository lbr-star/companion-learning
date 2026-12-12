from django.core.exceptions import ObjectDoesNotExist
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.db import transaction
from django.utils import timezone

from .models import AccountProfile


@transaction.atomic
def register_teacher(validated_data):
    user = get_user_model().objects.create_user(
        username=validated_data['username'],
        first_name=validated_data['display_name'].strip(),
        password=validated_data['password'],
    )
    profile = AccountProfile.objects.create(
        user=user,
        role=AccountProfile.Role.TEACHER,
        status=AccountProfile.Status.PENDING,
        teacher_number=validated_data['teacher_number'],
    )
    return profile


@transaction.atomic
def approve_teacher_profiles(queryset, approved_by):
    now = timezone.now()
    return queryset.filter(
        role=AccountProfile.Role.TEACHER,
        status=AccountProfile.Status.PENDING,
    ).update(
        status=AccountProfile.Status.ACTIVE,
        approved_at=now,
        approved_by=approved_by,
        updated_at=now,
    )


@transaction.atomic
def reset_teacher_password(profile, new_password):
    profile.user.set_password(new_password)
    profile.user.save(update_fields=['password'])
    profile.password_version += 1
    profile.must_change_password = False
    profile.save(update_fields=['password_version', 'must_change_password', 'updated_at'])


@transaction.atomic
def change_password(request, new_password):
    user = request.user
    user.set_password(new_password)
    user.save(update_fields=['password'])
    profile = profile_for(user)
    if profile:
        profile.password_version += 1
        profile.must_change_password = False
        profile.save(update_fields=['password_version', 'must_change_password', 'updated_at'])
    update_session_auth_hash(request, user)
    return user


def profile_for(user):
    try:
        return user.account_profile
    except ObjectDoesNotExist:
        return None


def role_for(user):
    if user.is_superuser:
        return 'admin'
    profile = profile_for(user)
    return profile.role if profile else None


def can_access(user):
    if not user.is_active:
        return False
    if user.is_superuser:
        return True
    profile = profile_for(user)
    return bool(profile and profile.status == AccountProfile.Status.ACTIVE)


def user_data(user):
    profile = profile_for(user)
    return {
        'id': user.pk,
        'username': user.get_username(),
        'display_name': user.get_full_name() or user.get_username(),
        'role': role_for(user),
        'must_change_password': bool(profile and profile.must_change_password),
    }
