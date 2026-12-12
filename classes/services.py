from django.contrib.auth import get_user_model
from django.db import transaction

from accounts.models import AccountProfile
from .models import Enrollment, LearningClass


STUDENT_OWNED_RELATIONS = (
    'tutoring_follow_ups',
    'wrong_question_tutoring_records',
    'ai_interactions',
    'attendance_badge_awards',
    'attendance_care_deliveries',
    'attendance_leave_requests',
    'attendance_records',
    'badge_awards',
    'challenge_badges',
    'challenge_attempts',
    'evaluation_review_requests',
    'evaluation_results',
    'received_cycle_evaluations',
    'cycle_evaluation_submissions',
    'received_evaluations',
    'given_evaluations',
    'practice_attempts',
    'preview_records',
    'homework_submissions',
    'class_enrollments',
)

STUDENT_REVIEW_RELATIONS = (
    ('graded_homework_submissions', 'graded_by'),
    ('marked_attendance_records', 'marked_by'),
    ('reviewed_attendance_leaves', 'reviewed_by'),
    ('reviewed_cycle_evaluations', 'reviewed_by'),
    ('published_evaluation_results', 'published_by'),
    ('handled_evaluation_reviews', 'reviewed_by'),
)

STUDENT_DELETE_BLOCKERS = (
    ('owned_learning_classes', '负责班级'),
    ('taught_courses', '授课课程'),
    ('created_assignments', '创建的作业'),
    ('created_preview_tasks', '创建的预习'),
    ('created_practices', '创建的练习'),
    ('created_challenges', '创建的闯关'),
    ('created_attendance_sessions', '创建的考勤'),
    ('evaluation_dimensions', '创建的评价维度'),
    ('created_evaluation_cycles', '创建的评价周期'),
    ('evaluation_result_versions', '发布的评价版本'),
    ('evaluation_export_logs', '评价导出记录'),
)


def _delete_storage_file_safely(storage, name):
    try:
        storage.delete(name)
    except Exception:
        # The database deletion has already committed. A failed storage cleanup
        # leaves an orphan for the maintenance job, but must not turn success
        # into a misleading HTTP 500 response.
        return False
    return True


@transaction.atomic
def create_student(*, learning_class: LearningClass, username: str, display_name: str,
                   student_number: str, password: str):
    user = get_user_model().objects.create_user(
        username=username,
        first_name=display_name,
        password=password,
    )
    profile = AccountProfile.objects.create(
        user=user,
        role=AccountProfile.Role.STUDENT,
        status=AccountProfile.Status.ACTIVE,
        student_number=student_number,
        must_change_password=False,
    )
    Enrollment.objects.create(learning_class=learning_class, student=user)
    return profile


def import_students(*, learning_class: LearningClass, rows: list[dict]):
    user_model = get_user_model()
    profiles_by_number = {
        profile.student_number: profile
        for profile in AccountProfile.objects.select_related('user').filter(
            role=AccountProfile.Role.STUDENT,
            student_number__in=[row['student_number'] for row in rows],
        )
    }
    prepared_rows = []
    for row in rows:
        prepared = dict(row)
        if row['student_number'] not in profiles_by_number:
            candidate = user_model(
                username=user_model.normalize_username(row['username']),
                first_name=row['display_name'],
                is_active=True,
            )
            candidate.set_password(row['password'])
            prepared['password_hash'] = candidate.password
        prepared_rows.append(prepared)

    created = 0
    enrolled_existing = 0
    with transaction.atomic():
        existing_enrollments = {
            enrollment.student_id: enrollment
            for enrollment in Enrollment.objects.filter(
                learning_class=learning_class,
                student_id__in=[profile.user_id for profile in profiles_by_number.values()],
            )
        }
        for row in prepared_rows:
            profile = profiles_by_number.get(row['student_number'])
            if profile:
                enrollment = existing_enrollments.get(profile.user_id)
                if enrollment is None:
                    Enrollment.objects.create(
                        learning_class=learning_class,
                        student=profile.user,
                        status=Enrollment.Status.ACTIVE,
                    )
                elif enrollment.status != Enrollment.Status.ACTIVE:
                    enrollment.status = Enrollment.Status.ACTIVE
                    enrollment.save(update_fields=['status'])
                enrolled_existing += 1
                continue
            user = user_model.objects.create(
                username=user_model.normalize_username(row['username']),
                first_name=row['display_name'],
                password=row['password_hash'],
                is_active=True,
            )
            profile = AccountProfile.objects.create(
                user=user,
                role=AccountProfile.Role.STUDENT,
                status=AccountProfile.Status.ACTIVE,
                student_number=row['student_number'],
                must_change_password=False,
            )
            Enrollment.objects.create(learning_class=learning_class, student=user)
            profiles_by_number[row['student_number']] = profile
            created += 1
    return {'created': created, 'enrolled_existing': enrolled_existing, 'total': len(rows)}


@transaction.atomic
def reset_student_password(profile: AccountProfile, new_password: str):
    profile.user.set_password(new_password)
    profile.user.save(update_fields=['password'])
    profile.password_version += 1
    profile.must_change_password = False
    profile.save(update_fields=['password_version', 'must_change_password'])


@transaction.atomic
def set_student_status(profile: AccountProfile, status: str):
    profile.status = status
    profile.user.is_active = status != AccountProfile.Status.DISABLED
    profile.user.save(update_fields=['is_active'])
    profile.save(update_fields=['status'])


@transaction.atomic
def delete_student(profile: AccountProfile):
    if profile.role != AccountProfile.Role.STUDENT:
        raise ValueError('只能删除学生账号')
    user = profile.user

    blockers = [
        label for accessor, label in STUDENT_DELETE_BLOCKERS
        if getattr(user, accessor).exists()
    ]
    if blockers:
        raise ValueError(f'该账号关联教师或管理员数据（{"、".join(blockers)}），不能按学生账号删除')

    # Preserve shared records that only reference this account as a reviewer.
    for accessor, field_name in STUDENT_REVIEW_RELATIONS:
        getattr(user, accessor).update(**{field_name: None})

    # FileField storage is not cleaned up by QuerySet.delete(). Delay physical
    # removal until the database transaction has committed successfully.
    stored_files = [
        (item.file.storage, item.file.name)
        for item in user.owned_files.all()
        if item.file.name
    ]

    for accessor in STUDENT_OWNED_RELATIONS:
        getattr(user, accessor).all().delete()
    user.owned_files.all().delete()
    user.delete()
    for storage, name in stored_files:
        transaction.on_commit(
            lambda storage=storage, name=name: _delete_storage_file_safely(storage, name),
        )
