import hashlib

from django.db.models.signals import post_save
from django.dispatch import receiver

from ai.models import AIInteraction, TutoringFollowUp, WrongQuestionTutoring
from attendance.models import (
    AttendanceBadgeAward, AttendanceCareDelivery, AttendanceRecord, AttendanceSession,
)
from challenge.models import (
    ChallengeAttempt, ChallengeBadgeAward, ChallengeCampaign, ChallengeLevel, ChallengeQuestion,
)
from courses.models import Course, CourseSection, CourseTask, KnowledgePoint
from evaluation.models import (
    EvaluationCycle, EvaluationCycleDimension, EvaluationDimension, EvaluationResult,
    EvaluationSubmission,
)
from homework.models import Assignment, Submission
from practice.models import Attempt, Practice, Question
from prestudy.models import PreviewRecord, PreviewTask
from .models import BehaviorEvent
from .services import record_behavior_event


def _versioned_key(prefix, instance, value, *, include_state=False):
    suffix = value.isoformat() if value else str(instance.pk)
    if include_state:
        state = tuple(
            (field.attname, getattr(instance, field.attname, None))
            for field in instance._meta.concrete_fields
            if field.attname not in {'id', 'created_at', 'updated_at'}
        )
        digest = hashlib.sha256(repr(state).encode('utf-8')).hexdigest()[:16]
        suffix = f'{suffix}:{digest}'
    return f'{prefix}:{instance.pk}:{suffix}'


def capture_attendance_record(instance):
    session = instance.session
    actor = instance.student if instance.source == AttendanceRecord.Source.SELF else instance.marked_by
    role = BehaviorEvent.ActorRole.STUDENT if actor == instance.student else (
        '' if actor else BehaviorEvent.ActorRole.SYSTEM
    )
    label = '学生签到' if instance.source == AttendanceRecord.Source.SELF else '教师记录考勤'
    record_behavior_event(
        idempotency_key=_versioned_key('attendance.record', instance, instance.updated_at),
        actor=actor, actor_role=role, student=instance.student, course=session.course,
        learning_class=session.learning_class, task_type='attendance', task_id=session.pk,
        task_title=session.title, behavior_type='attendance_check_in' if actor == instance.student else 'attendance_mark',
        behavior_label=label, result_status=instance.status,
        result_summary=f'{instance.get_status_display()} · {instance.get_check_in_channel_display()}',
        source_app='attendance', source_model='AttendanceRecord', source_id=instance.pk,
        occurred_at=instance.checked_at or instance.updated_at,
        metadata={'channel': instance.check_in_channel, 'source': instance.source, 'note': instance.note},
    )


def capture_attendance_badge(instance):
    session = instance.session
    record_behavior_event(
        idempotency_key=f'attendance.badge:{instance.pk}',
        actor=instance.student, student=instance.student, course=session.course,
        learning_class=session.learning_class, task_type='attendance', task_id=session.pk,
        task_title=session.title, behavior_type='attendance_badge_awarded',
        behavior_label='获得出勤奖章', result_status='awarded',
        result_summary=f'获得“{instance.title}”奖章', badge_title=instance.title,
        source_app='attendance', source_model='AttendanceBadgeAward',
        source_id=instance.pk, occurred_at=instance.awarded_at,
        metadata={'badge_code': instance.code},
    )


def capture_attendance_care(instance):
    session = instance.session
    record_behavior_event(
        idempotency_key=f'attendance.care:{instance.pk}', actor=None,
        student=instance.student, course=session.course,
        learning_class=session.learning_class, task_type='attendance', task_id=session.pk,
        task_title=session.title, behavior_type='attendance_care_delivered',
        behavior_label='推送迟到关怀', result_status='delivered',
        result_summary=instance.message[:500], source_app='attendance',
        source_model='AttendanceCareDelivery', source_id=instance.pk,
        occurred_at=instance.delivered_at,
        metadata={
            'knowledge_points': [
                {key: point.get(key) for key in ('id', 'code', 'title')}
                for point in instance.knowledge_points_snapshot
            ],
        },
    )


def capture_preview_record(instance):
    task = instance.task
    record_behavior_event(
        idempotency_key=f'prestudy.record:{instance.pk}:started',
        actor=instance.student, student=instance.student, course=task.course,
        learning_class=task.learning_class, knowledge_point=task.knowledge_point,
        task_type='prestudy', task_id=task.pk, task_title=task.title,
        behavior_type='prestudy_started', behavior_label='开始预习',
        result_status='in_progress', result_summary='开始预习任务', progress=0,
        source_app='prestudy', source_model='PreviewRecord', source_id=instance.pk,
        occurred_at=instance.started_at,
    )
    record_behavior_event(
        idempotency_key=f'prestudy.record:{instance.pk}:progress:{instance.progress}',
        actor=instance.student, student=instance.student, course=task.course,
        learning_class=task.learning_class, knowledge_point=task.knowledge_point,
        task_type='prestudy', task_id=task.pk, task_title=task.title,
        behavior_type='prestudy_completed' if instance.status == PreviewRecord.Status.COMPLETED else 'prestudy_progress',
        behavior_label='完成预习' if instance.status == PreviewRecord.Status.COMPLETED else '更新预习进度',
        result_status=instance.status, result_summary=f'预习进度 {instance.progress}%',
        progress=instance.progress, source_app='prestudy', source_model='PreviewRecord',
        source_id=instance.pk, occurred_at=instance.completed_at or instance.updated_at,
        metadata={'duration_seconds': instance.duration_seconds, 'difficulty': instance.difficulty},
    )


def capture_practice_attempt(instance):
    task = instance.practice
    record_behavior_event(
        idempotency_key=f'practice.attempt:{instance.pk}', actor=instance.student,
        student=instance.student, course=task.course, learning_class=task.learning_class,
        knowledge_point=task.knowledge_point, task_type='practice', task_id=task.pk,
        task_title=task.title, behavior_type='practice_submit', behavior_label='提交练习',
        result_status='passed' if instance.passed else 'failed',
        result_summary=f'第 {instance.attempt_number} 次作答 · {instance.percentage}%',
        score=instance.score, progress=100, source_app='practice', source_model='Attempt',
        source_id=instance.pk, occurred_at=instance.submitted_at,
        metadata={'attempt_number': instance.attempt_number, 'percentage': str(instance.percentage)},
    )


def capture_challenge_attempt(instance):
    campaign = instance.level.campaign
    record_behavior_event(
        idempotency_key=f'challenge.attempt:{instance.pk}', actor=instance.student,
        student=instance.student, course=campaign.course, learning_class=campaign.learning_class,
        knowledge_point=campaign.knowledge_point, task_type='challenge', task_id=campaign.pk,
        task_title=f'{campaign.title} / {instance.level.title}', behavior_type='challenge_submit',
        behavior_label='提交闯关', result_status='passed' if instance.passed else 'failed',
        result_summary=f'第 {instance.attempt_number} 次挑战 · {instance.percentage}% · {instance.stars} 星',
        score=instance.score, progress=100 if instance.passed else 0,
        source_app='challenge', source_model='ChallengeAttempt', source_id=instance.pk,
        occurred_at=instance.submitted_at,
        metadata={'attempt_number': instance.attempt_number, 'stars': instance.stars, 'points': instance.points_earned},
    )


def capture_badge(instance):
    campaign = instance.campaign
    record_behavior_event(
        idempotency_key=f'challenge.badge:{instance.pk}', actor=instance.student,
        student=instance.student, course=campaign.course, learning_class=campaign.learning_class,
        knowledge_point=campaign.knowledge_point, task_type='challenge', task_id=campaign.pk,
        task_title=campaign.title, behavior_type='badge_awarded', behavior_label='获得奖章',
        result_status='awarded', result_summary=f'获得“{instance.title}”奖章',
        badge_title=instance.title, source_app='challenge', source_model='ChallengeBadgeAward',
        source_id=instance.pk, occurred_at=instance.awarded_at, metadata={'badge_code': instance.code},
    )


def capture_homework_submission(instance):
    task = instance.assignment
    record_behavior_event(
        idempotency_key=f'homework.submission:{instance.pk}:submitted', actor=instance.student,
        student=instance.student, course=task.course, learning_class=task.learning_class,
        knowledge_point=task.knowledge_point, task_type='homework', task_id=task.pk,
        task_title=task.title, behavior_type='homework_submit', behavior_label='提交作业',
        result_status='submitted', result_summary='已提交作业', progress=100,
        source_app='homework', source_model='Submission', source_id=instance.pk,
        occurred_at=instance.submitted_at, metadata={'has_attachment': bool(instance.attachment_id)},
    )
    if instance.graded_at and instance.graded_by_id:
        record_behavior_event(
            idempotency_key=_versioned_key('homework.grade', instance, instance.graded_at),
            actor=instance.graded_by, student=instance.student, course=task.course,
            learning_class=task.learning_class, knowledge_point=task.knowledge_point,
            task_type='homework', task_id=task.pk, task_title=task.title,
            behavior_type='homework_grade', behavior_label='批改作业',
            result_status='graded', result_summary=f'作业得分 {instance.score}', score=instance.score,
            source_app='homework', source_model='Submission', source_id=instance.pk,
            occurred_at=instance.graded_at,
        )


def capture_ai_interaction(instance):
    student = instance.user
    record_behavior_event(
        idempotency_key=f'ai.interaction:{instance.pk}', actor=student, student=student,
        course=instance.course, knowledge_point=instance.knowledge_point,
        task_type='ai_question', task_id=instance.pk, task_title=instance.question[:200],
        behavior_type='ai_question', behavior_label='AI问答', result_status=instance.status,
        result_summary=instance.question[:500], source_app='ai', source_model='AIInteraction',
        source_id=instance.pk, occurred_at=instance.created_at,
        metadata={'kind': instance.kind, 'provider': instance.provider, 'model': instance.model_name},
    )


def capture_tutoring(instance):
    task = instance.practice
    record_behavior_event(
        idempotency_key=f'ai.tutoring:{instance.pk}', actor=instance.student, student=instance.student,
        course=instance.course, learning_class=task.learning_class,
        knowledge_point=instance.knowledge_point, task_type='practice', task_id=task.pk,
        task_title=task.title, behavior_type='ai_tutoring', behavior_label='AI错题辅导',
        result_status=instance.status, result_summary=f'针对 {instance.wrong_question_count} 道错题进行辅导',
        source_app='ai', source_model='WrongQuestionTutoring', source_id=instance.pk,
        occurred_at=instance.created_at, metadata={'attempt_id': instance.attempt_id},
    )


def capture_follow_up(instance):
    tutoring = instance.tutoring
    task = tutoring.practice
    record_behavior_event(
        idempotency_key=f'ai.followup:{instance.pk}', actor=instance.student, student=instance.student,
        course=tutoring.course, learning_class=task.learning_class,
        knowledge_point=tutoring.knowledge_point, task_type='practice', task_id=task.pk,
        task_title=task.title, behavior_type='ai_follow_up', behavior_label='AI辅导追问',
        result_status=instance.status, result_summary=instance.question[:500],
        source_app='ai', source_model='TutoringFollowUp', source_id=instance.pk,
        occurred_at=instance.created_at,
    )


def capture_evaluation_submission(instance):
    cycle = instance.cycle
    labels = {
        EvaluationSubmission.Source.TEACHER: ('teacher_evaluation', '教师评价'),
        EvaluationSubmission.Source.PEER: ('peer_evaluation', '同伴评价'),
        EvaluationSubmission.Source.AI: ('ai_evaluation', '小叮当评价'),
    }
    behavior_type, label = labels[instance.source]
    record_behavior_event(
        idempotency_key=f'evaluation.submission:{instance.pk}', actor=instance.evaluator,
        student=instance.student, course=cycle.course, learning_class=cycle.learning_class,
        task_type='evaluation', task_id=cycle.pk, task_title=cycle.title,
        behavior_type=behavior_type, behavior_label=label, result_status=instance.status,
        result_summary=instance.overall_comment[:500], source_app='evaluation',
        source_model='EvaluationSubmission', source_id=instance.pk,
        occurred_at=instance.submitted_at or instance.updated_at,
        metadata={'source': instance.source, 'is_valid': instance.is_valid},
    )


def capture_evaluation_result(instance):
    if not instance.is_published or not instance.published_at:
        return
    cycle = instance.cycle
    record_behavior_event(
        idempotency_key=f'evaluation.result:{instance.pk}:v{instance.version}',
        actor=instance.published_by, student=instance.student, course=cycle.course,
        learning_class=cycle.learning_class, task_type='evaluation', task_id=cycle.pk,
        task_title=cycle.title, behavior_type='evaluation_publish', behavior_label='发布评价结果',
        result_status='published', result_summary=f'综合评价 {instance.composite_score}',
        score=instance.composite_score, source_app='evaluation', source_model='EvaluationResult',
        source_id=instance.pk, occurred_at=instance.published_at,
    )


def capture_teacher_task(instance, *, task_type, behavior_label, course, learning_class=None,
                         knowledge_point=None, task_title='', actor=None, task_id=None,
                         occurred_at=None):
    updated_at = (
        occurred_at
        or getattr(instance, 'updated_at', None)
        or getattr(instance, 'created_at', None)
    )
    status = getattr(instance, 'status', '')
    suffix = f' · {instance.get_status_display()}' if status and hasattr(instance, 'get_status_display') else ''
    record_behavior_event(
        idempotency_key=_versioned_key(
            f'{instance._meta.app_label}.{instance._meta.model_name}', instance, updated_at,
            include_state=True,
        ),
        actor=actor, course=course, learning_class=learning_class, knowledge_point=knowledge_point,
        task_type=task_type, task_id=instance.pk if task_id is None else task_id,
        behavior_type=f'{task_type}_configure', behavior_label=behavior_label,
        result_status=status, result_summary=f'{behavior_label}{suffix}',
        source_app=instance._meta.app_label, source_model=instance.__class__.__name__,
        source_id=instance.pk, occurred_at=updated_at,
    )


@receiver(post_save, sender=AttendanceRecord)
def attendance_record_saved(sender, instance, **kwargs):
    capture_attendance_record(instance)


@receiver(post_save, sender=AttendanceBadgeAward)
def attendance_badge_saved(sender, instance, **kwargs):
    capture_attendance_badge(instance)


@receiver(post_save, sender=AttendanceCareDelivery)
def attendance_care_saved(sender, instance, **kwargs):
    capture_attendance_care(instance)


@receiver(post_save, sender=PreviewRecord)
def preview_record_saved(sender, instance, **kwargs):
    capture_preview_record(instance)


@receiver(post_save, sender=Attempt)
def practice_attempt_saved(sender, instance, **kwargs):
    capture_practice_attempt(instance)


@receiver(post_save, sender=ChallengeAttempt)
def challenge_attempt_saved(sender, instance, **kwargs):
    capture_challenge_attempt(instance)


@receiver(post_save, sender=ChallengeBadgeAward)
def badge_saved(sender, instance, **kwargs):
    capture_badge(instance)


@receiver(post_save, sender=Submission)
def homework_submission_saved(sender, instance, **kwargs):
    capture_homework_submission(instance)


@receiver(post_save, sender=AIInteraction)
def ai_interaction_saved(sender, instance, **kwargs):
    capture_ai_interaction(instance)


@receiver(post_save, sender=WrongQuestionTutoring)
def tutoring_saved(sender, instance, **kwargs):
    capture_tutoring(instance)


@receiver(post_save, sender=TutoringFollowUp)
def follow_up_saved(sender, instance, **kwargs):
    capture_follow_up(instance)


@receiver(post_save, sender=EvaluationSubmission)
def evaluation_submission_saved(sender, instance, **kwargs):
    capture_evaluation_submission(instance)


@receiver(post_save, sender=EvaluationResult)
def evaluation_result_saved(sender, instance, **kwargs):
    capture_evaluation_result(instance)


@receiver(post_save, sender=Course)
def course_saved(sender, instance, **kwargs):
    capture_teacher_task(
        instance, task_type='course', behavior_label='配置课程', course=instance,
        task_title=instance.name, actor=instance.teacher,
    )


@receiver(post_save, sender=KnowledgePoint)
def knowledge_point_saved(sender, instance, **kwargs):
    capture_teacher_task(
        instance, task_type='knowledge_point', behavior_label='配置知识点',
        course=instance.course, knowledge_point=instance, task_title=instance.title,
        actor=instance.course.teacher,
    )


@receiver(post_save, sender=CourseSection)
def course_section_saved(sender, instance, **kwargs):
    capture_teacher_task(
        instance, task_type='catalog_section', behavior_label='配置课程章节',
        course=instance.course, task_title=instance.title, actor=instance.course.teacher,
    )


@receiver(post_save, sender=CourseTask)
def course_task_saved(sender, instance, **kwargs):
    capture_teacher_task(
        instance, task_type='catalog_task', behavior_label='配置课程任务',
        course=instance.section.course, task_title=instance.title,
        actor=instance.section.course.teacher,
    )


@receiver(post_save, sender=Question)
def practice_question_saved(sender, instance, **kwargs):
    practice = instance.practice
    capture_teacher_task(
        instance, task_type='practice', behavior_label='配置练习题', course=practice.course,
        learning_class=practice.learning_class, knowledge_point=practice.knowledge_point,
        task_title=f'{practice.title} / {instance.prompt[:120]}', actor=practice.created_by,
        task_id=practice.pk,
    )


@receiver(post_save, sender=ChallengeLevel)
def challenge_level_saved(sender, instance, **kwargs):
    campaign = instance.campaign
    capture_teacher_task(
        instance, task_type='challenge', behavior_label='配置闯关关卡', course=campaign.course,
        learning_class=campaign.learning_class, knowledge_point=campaign.knowledge_point,
        task_title=f'{campaign.title} / {instance.title}', actor=campaign.created_by,
        task_id=campaign.pk,
    )


@receiver(post_save, sender=ChallengeQuestion)
def challenge_question_saved(sender, instance, **kwargs):
    campaign = instance.level.campaign
    capture_teacher_task(
        instance, task_type='challenge', behavior_label='配置闯关题', course=campaign.course,
        learning_class=campaign.learning_class, knowledge_point=campaign.knowledge_point,
        task_title=f'{campaign.title} / {instance.level.title} / {instance.prompt[:100]}',
        actor=campaign.created_by, task_id=campaign.pk,
    )


@receiver(post_save, sender=EvaluationDimension)
def evaluation_dimension_saved(sender, instance, **kwargs):
    capture_teacher_task(
        instance, task_type='evaluation_dimension', behavior_label='配置评价维度',
        course=None, task_title=instance.name, actor=instance.created_by,
    )


@receiver(post_save, sender=EvaluationCycleDimension)
def cycle_dimension_saved(sender, instance, **kwargs):
    cycle = instance.cycle
    capture_teacher_task(
        instance, task_type='evaluation', behavior_label='配置周期评价维度',
        course=cycle.course, learning_class=cycle.learning_class,
        task_title=f'{cycle.title} / {instance.name}', actor=cycle.created_by,
        task_id=cycle.pk,
        occurred_at=instance.updated_at or instance.created_at or cycle.updated_at,
    )


def _register_task(sender, task_type, label, title_field='title'):
    @receiver(post_save, sender=sender, weak=False)
    def handler(sender, instance, **kwargs):
        capture_teacher_task(
            instance, task_type=task_type, behavior_label=label, course=instance.course,
            learning_class=getattr(instance, 'learning_class', None),
            knowledge_point=getattr(instance, 'knowledge_point', None),
            task_title=getattr(instance, title_field, ''), actor=getattr(instance, 'created_by', None),
        )
    return handler


_preview_task_handler = _register_task(PreviewTask, 'prestudy', '配置预习任务')
_practice_handler = _register_task(Practice, 'practice', '配置正式练习')
_challenge_handler = _register_task(ChallengeCampaign, 'challenge', '配置闯关活动')
_assignment_handler = _register_task(Assignment, 'homework', '配置拓展作业')
_attendance_handler = _register_task(AttendanceSession, 'attendance', '配置课堂考勤')
_evaluation_cycle_handler = _register_task(EvaluationCycle, 'evaluation', '配置评价周期')

