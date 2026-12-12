import secrets
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from classes.models import Enrollment, LearningClass
from badges.services import award_badge
from .models import (
    AttendanceBadgeAward, AttendanceCareDelivery, AttendanceRecord,
    AttendanceSession, LeaveRequest,
)


QR_TOKEN_SALT = 'attendance.dynamic-qr.v1'


def _knowledge_point_snapshot(session):
    return [
        {
            'id': point.pk,
            'code': point.code,
            'title': point.title,
            'content': point.content,
        }
        for point in session.knowledge_points.filter(is_published=True).order_by('order', 'id')
    ]


def apply_caring_outcome(record):
    if record.status == AttendanceRecord.Status.PRESENT:
        AttendanceBadgeAward.objects.get_or_create(
            attendance_record=record,
            defaults={
                'session': record.session,
                'student': record.student,
                'code': AttendanceBadgeAward.ATTENDANCE_STAR,
                'title': '出勤小达人',
            },
        )
        award_badge(
            code='attendance_achiever',
            student=record.student,
            course=record.session.course,
            learning_class=record.session.learning_class,
            source_type='attendance',
            source_id=record.pk,
            source_label='按时完成课堂签到',
            evidence={'session_id': record.session_id, 'checked_at': record.checked_at.isoformat()},
            award_date=timezone.localdate(record.checked_at),
        )
    elif record.status == AttendanceRecord.Status.LATE:
        AttendanceCareDelivery.objects.get_or_create(
            attendance_record=record,
            defaults={
                'session': record.session,
                'student': record.student,
                'message': record.session.care_message.strip() or (
                    '已经完成签到，别着急。请先查看本节课知识点，跟上课堂节奏。'
                ),
                'knowledge_points_snapshot': _knowledge_point_snapshot(record.session),
            },
        )


@transaction.atomic
def check_in(*, session, student, channel=AttendanceRecord.Channel.WEB):
    session = AttendanceSession.objects.select_for_update().get(pk=session.pk)
    now = timezone.now()
    if session.status != AttendanceSession.Status.OPEN:
        raise ValueError('当前考勤未开放签到')
    if now < session.starts_at:
        raise ValueError('签到尚未开始')
    if now > session.ends_at:
        raise ValueError('签到已经结束')
    if not Enrollment.objects.filter(
        learning_class=session.learning_class,
        student=student,
        status=Enrollment.Status.ACTIVE,
    ).exists():
        raise ValueError('你不属于本次考勤班级')
    leave = LeaveRequest.objects.filter(session=session, student=student).first()
    if leave and leave.status == LeaveRequest.Status.APPROVED:
        raise ValueError('请假已经批准，无需签到')
    existing = AttendanceRecord.objects.filter(session=session, student=student).first()
    if existing:
        if existing.source == AttendanceRecord.Source.SELF:
            apply_caring_outcome(existing)
            return existing, False
        if existing.status == AttendanceRecord.Status.LEAVE:
            raise ValueError('当前记录为请假，不能签到')
    status = (
        AttendanceRecord.Status.PRESENT
        if now <= session.starts_at + timedelta(minutes=session.grace_minutes)
        else AttendanceRecord.Status.LATE
    )
    record, created = AttendanceRecord.objects.update_or_create(
        session=session,
        student=student,
        defaults={
            'status': status,
            'source': AttendanceRecord.Source.SELF,
            'check_in_channel': channel,
            'checked_at': now,
            'marked_by': None,
            'note': '',
        },
    )
    apply_caring_outcome(record)
    return record, created


@transaction.atomic
def mark_attendance(*, session, student, status, marker, note=''):
    if not Enrollment.objects.filter(
        learning_class=session.learning_class,
        student=student,
        status=Enrollment.Status.ACTIVE,
    ).exists():
        raise ValueError('学生不属于本次考勤班级')
    record, _ = AttendanceRecord.objects.select_for_update().update_or_create(
        session=session,
        student=student,
        defaults={
            'status': status,
            'source': AttendanceRecord.Source.TEACHER,
            'check_in_channel': AttendanceRecord.Channel.TEACHER,
            'checked_at': timezone.now() if status in {
                AttendanceRecord.Status.PRESENT, AttendanceRecord.Status.LATE,
            } else None,
            'marked_by': marker,
            'note': note.strip(),
        },
    )
    return record


@transaction.atomic
def close_attendance_session(*, session, closed_by):
    session = AttendanceSession.objects.select_for_update().get(pk=session.pk)
    student_ids = list(Enrollment.objects.filter(
        learning_class=session.learning_class,
        status=Enrollment.Status.ACTIVE,
    ).values_list('student_id', flat=True))
    recorded_ids = set(AttendanceRecord.objects.filter(
        session=session, student_id__in=student_ids,
    ).values_list('student_id', flat=True))
    approved_leave_ids = set(LeaveRequest.objects.filter(
        session=session,
        student_id__in=student_ids,
        status=LeaveRequest.Status.APPROVED,
    ).values_list('student_id', flat=True))
    missing_ids = set(student_ids) - recorded_ids - approved_leave_ids
    AttendanceRecord.objects.bulk_create([
        AttendanceRecord(
            session=session,
            student_id=student_id,
            status=AttendanceRecord.Status.ABSENT,
            source=AttendanceRecord.Source.SYSTEM,
            check_in_channel=AttendanceRecord.Channel.SYSTEM,
            marked_by=closed_by,
            note='场次关闭时自动结算',
        )
        for student_id in missing_ids
    ])
    session.status = AttendanceSession.Status.CLOSED
    session.save(update_fields=('status', 'updated_at'))
    return session


@transaction.atomic
def review_leave(*, leave_request, reviewer, status, review_note=''):
    leave_request = LeaveRequest.objects.select_for_update().select_related(
        'session', 'student',
    ).get(pk=leave_request.pk)
    if leave_request.session.status == AttendanceSession.Status.CLOSED:
        raise ValueError('考勤已结束，不能审核请假')
    leave_request.status = status
    leave_request.reviewed_by = reviewer
    leave_request.reviewed_at = timezone.now()
    leave_request.review_note = review_note.strip()
    leave_request.save(update_fields=(
        'status', 'reviewed_by', 'reviewed_at', 'review_note', 'updated_at',
    ))
    if status == LeaveRequest.Status.APPROVED:
        AttendanceRecord.objects.update_or_create(
            session=leave_request.session,
            student=leave_request.student,
            defaults={
                'status': AttendanceRecord.Status.LEAVE,
                'source': AttendanceRecord.Source.LEAVE,
                'check_in_channel': AttendanceRecord.Channel.LEAVE,
                'checked_at': None,
                'marked_by': reviewer,
                'note': review_note.strip() or '请假审批通过',
            },
        )
    else:
        AttendanceRecord.objects.filter(
            session=leave_request.session,
            student=leave_request.student,
            source=AttendanceRecord.Source.LEAVE,
        ).delete()
    return leave_request


@transaction.atomic
def start_attendance_session(*, session):
    if not settings.QR_ATTENDANCE_ENABLED:
        raise ValueError('动态二维码签到功能尚未启用')
    session = AttendanceSession.objects.select_for_update().get(pk=session.pk)
    LearningClass.objects.select_for_update().get(pk=session.learning_class_id)
    if session.status == AttendanceSession.Status.CLOSED:
        raise ValueError('已结束的考勤不能重新上课')
    now = timezone.now()
    if session.ends_at <= now:
        raise ValueError('结束时间已过，请先修改考勤时间')
    conflict = AttendanceSession.objects.select_for_update().filter(
        learning_class=session.learning_class,
        status=AttendanceSession.Status.OPEN,
    ).exclude(pk=session.pk).exists()
    if conflict:
        raise ValueError('该班级已有正在进行的考勤')
    if session.status == AttendanceSession.Status.DRAFT:
        session.status = AttendanceSession.Status.OPEN
        session.starts_at = now
        session.started_at = now
    elif not session.started_at:
        session.started_at = now
    session.qr_nonce = secrets.token_urlsafe(24)
    session.qr_version += 1
    session.save(update_fields=(
        'status', 'starts_at', 'started_at', 'qr_nonce', 'qr_version', 'updated_at',
    ))
    return session


def create_qr_token(session):
    if session.status != AttendanceSession.Status.OPEN or not session.qr_nonce:
        raise ValueError('请先点击开始上课')
    now = timezone.now()
    if now > session.ends_at:
        raise ValueError('签到时间已经结束')
    slot_seconds = settings.QR_ATTENDANCE_SLOT_SECONDS
    slot = int(now.timestamp()) // slot_seconds
    token = signing.dumps({
        'session_id': session.pk,
        'version': session.qr_version,
        'nonce': session.qr_nonce,
        'slot': slot,
    }, salt=QR_TOKEN_SALT, compress=True)
    slot_end = (slot + 1) * slot_seconds
    return token, timezone.datetime.fromtimestamp(slot_end, tz=timezone.get_current_timezone())


def verify_qr_token(token):
    slot_seconds = settings.QR_ATTENDANCE_SLOT_SECONDS
    try:
        payload = signing.loads(token, salt=QR_TOKEN_SALT, max_age=slot_seconds * 2 + 5)
    except signing.BadSignature as exc:
        raise ValueError('二维码已失效，请重新扫描') from exc
    required = {'session_id', 'version', 'nonce', 'slot'}
    if not isinstance(payload, dict) or not required.issubset(payload):
        raise ValueError('二维码内容无效')
    current_slot = int(timezone.now().timestamp()) // slot_seconds
    if payload['slot'] not in {current_slot, current_slot - 1}:
        raise ValueError('二维码已刷新，请重新扫描')
    session = AttendanceSession.objects.filter(pk=payload['session_id']).first()
    if (
        not session or session.status != AttendanceSession.Status.OPEN
        or session.qr_version != payload['version'] or session.qr_nonce != payload['nonce']
    ):
        raise ValueError('该课堂二维码已失效')
    return session

