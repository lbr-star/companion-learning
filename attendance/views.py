from django.contrib.auth import get_user_model
from django.db.models import Count, Prefetch, Q
from rest_framework.views import APIView

from accounts.services import role_for
from classes.models import Enrollment
from core.api import error, success
from core.pagination import paginated_response
from .models import AttendanceRecord, AttendanceSession, LeaveRequest
from .selectors import manageable_attendance_sessions, visible_attendance_sessions
from .serializers import (
    AttendanceMarkSerializer,
    AttendanceRecordSerializer,
    AttendanceSessionSerializer,
    AttendanceSessionWriteSerializer,
    LeaveCreateSerializer,
    LeaveRequestSerializer,
    LeaveReviewSerializer,
)
from .services import (
    check_in,
    close_attendance_session,
    create_qr_token,
    mark_attendance,
    review_leave,
    start_attendance_session,
    verify_qr_token,
)


def manager_required(request):
    return role_for(request.user) in {'admin', 'teacher'}


def invalid(request, serializer, message='请检查提交内容'):
    return error(request, 'invalid_request', message, details=serializer.errors)


def attendance_queryset(user):
    queryset = visible_attendance_sessions(user).annotate(
        student_count=Count(
            'learning_class__enrollments',
            filter=Q(learning_class__enrollments__status=Enrollment.Status.ACTIVE),
            distinct=True,
        ),
        present_count=Count('records', filter=Q(records__status=AttendanceRecord.Status.PRESENT), distinct=True),
        late_count=Count('records', filter=Q(records__status=AttendanceRecord.Status.LATE), distinct=True),
        leave_count=Count('records', filter=Q(records__status=AttendanceRecord.Status.LEAVE), distinct=True),
        absent_count=Count('records', filter=Q(records__status=AttendanceRecord.Status.ABSENT), distinct=True),
        pending_leave_count=Count(
            'leave_requests', filter=Q(leave_requests__status=LeaveRequest.Status.PENDING), distinct=True,
        ),
    ).order_by('-starts_at', '-id')
    if role_for(user) == 'student':
        queryset = queryset.prefetch_related(
            Prefetch(
                'records',
                queryset=AttendanceRecord.objects.select_related(
                    'student', 'student__account_profile', 'marked_by',
                    'badge_award', 'care_delivery',
                ).filter(student=user),
                to_attr='_attendance_record_prefetch',
            ),
            Prefetch(
                'leave_requests',
                queryset=LeaveRequest.objects.select_related(
                    'student', 'student__account_profile', 'reviewed_by',
                ).filter(student=user),
                to_attr='_attendance_leave_prefetch',
            ),
        )
    return queryset


class AttendanceSessionListView(APIView):
    def get(self, request):
        queryset = attendance_queryset(request.user)
        for parameter, field in (
            ('course_id', 'course_id'), ('class_id', 'learning_class_id'), ('status', 'status'),
        ):
            value = request.query_params.get(parameter)
            if value:
                queryset = queryset.filter(**{field: value})
        return paginated_response(
            request, queryset, AttendanceSessionSerializer,
            serializer_context={'request': request},
        )

    def post(self, request):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权创建考勤', status=403)
        serializer = AttendanceSessionWriteSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return invalid(request, serializer)
        session = serializer.save(created_by=request.user)
        session = attendance_queryset(request.user).get(pk=session.pk)
        return success(
            request, AttendanceSessionSerializer(session, context={'request': request}).data,
            '考勤场次已创建', status=201,
        )


class AttendanceSessionDetailView(APIView):
    def get(self, request, session_id):
        session = attendance_queryset(request.user).filter(pk=session_id).first()
        if not session:
            return error(request, 'not_found', '考勤场次不存在', status=404)
        return success(request, AttendanceSessionSerializer(session, context={'request': request}).data)

    def patch(self, request, session_id):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权修改考勤', status=403)
        session = manageable_attendance_sessions(request.user).filter(pk=session_id).first()
        if not session:
            return error(request, 'not_found', '考勤场次不存在或无权管理', status=404)
        if session.status == AttendanceSession.Status.CLOSED:
            return error(request, 'attendance_closed', '已结束的考勤不能编辑', status=409)
        serializer = AttendanceSessionWriteSerializer(
            session, data=request.data, partial=True, context={'request': request},
        )
        if not serializer.is_valid():
            return invalid(request, serializer)
        updated = serializer.save()
        if updated.status == AttendanceSession.Status.CLOSED:
            close_attendance_session(session=updated, closed_by=request.user)
        updated = attendance_queryset(request.user).get(pk=updated.pk)
        return success(
            request, AttendanceSessionSerializer(updated, context={'request': request}).data,
            '考勤场次已更新',
        )

    def delete(self, request, session_id):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权结束考勤', status=403)
        session = manageable_attendance_sessions(request.user).filter(pk=session_id).first()
        if not session:
            return error(request, 'not_found', '考勤场次不存在或无权管理', status=404)
        close_attendance_session(session=session, closed_by=request.user)
        return success(request, message='考勤已结束，未签到学生已结算为缺勤')


class AttendanceCheckInView(APIView):
    allowed_roles = {'student'}

    def post(self, request, session_id):
        session = visible_attendance_sessions(request.user).filter(pk=session_id).first()
        if not session:
            return error(request, 'not_found', '考勤场次不存在', status=404)
        try:
            record, created = check_in(session=session, student=request.user)
        except ValueError as exc:
            return error(request, 'check_in_unavailable', str(exc), status=409)
        record = AttendanceRecord.objects.select_related(
            'student', 'student__account_profile', 'marked_by',
            'badge_award', 'care_delivery',
        ).get(pk=record.pk)
        return success(
            request, AttendanceRecordSerializer(record).data,
            '签到成功' if created else '你已经完成签到',
        )


class AttendanceStartView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, session_id):
        session = manageable_attendance_sessions(request.user).filter(pk=session_id).first()
        if not session:
            return error(request, 'not_found', '考勤场次不存在或无权管理', status=404)
        try:
            session = start_attendance_session(session=session)
        except ValueError as exc:
            return error(request, 'attendance_start_unavailable', str(exc), status=409)
        session = attendance_queryset(request.user).get(pk=session.pk)
        return success(
            request, AttendanceSessionSerializer(session, context={'request': request}).data,
            '已开始上课',
        )


class AttendanceQrView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request, session_id):
        session = manageable_attendance_sessions(request.user).filter(pk=session_id).first()
        if not session:
            return error(request, 'not_found', '考勤场次不存在或无权管理', status=404)
        try:
            token, expires_at = create_qr_token(session)
        except ValueError as exc:
            return error(request, 'qr_unavailable', str(exc), status=409)
        return success(request, {
            'qr_token': token,
            'expires_at': expires_at,
            'refresh_after_seconds': 10,
            'session': {
                'id': session.pk,
                'title': session.title,
                'class_name': session.learning_class.name,
                'ends_at': session.ends_at,
            },
        })


class MiniAttendanceCheckInView(APIView):
    allowed_roles = {'student'}

    def post(self, request):
        token = request.data.get('qr_token')
        if not isinstance(token, str) or not token:
            return error(request, 'invalid_qr', '请扫描课堂签到二维码')
        try:
            session = verify_qr_token(token)
            record, created = check_in(
                session=session,
                student=request.user,
                channel=AttendanceRecord.Channel.MINI_QR,
            )
        except ValueError as exc:
            return error(request, 'check_in_unavailable', str(exc), status=409)
        record = AttendanceRecord.objects.select_related(
            'student', 'student__account_profile', 'marked_by',
            'badge_award', 'care_delivery',
        ).get(pk=record.pk)
        return success(
            request, AttendanceRecordSerializer(record).data,
            '签到成功' if created else '你已经完成签到',
        )


class AttendanceRosterView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request, session_id):
        session = manageable_attendance_sessions(request.user).filter(pk=session_id).first()
        if not session:
            return error(request, 'not_found', '考勤场次不存在或无权管理', status=404)
        enrollments = Enrollment.objects.select_related(
            'student', 'student__account_profile',
        ).filter(
            learning_class=session.learning_class,
            status=Enrollment.Status.ACTIVE,
        ).order_by('student__account_profile__student_number', 'student_id')
        records = {
            item.student_id: item for item in AttendanceRecord.objects.select_related(
                'student', 'student__account_profile', 'marked_by',
                'badge_award', 'care_delivery',
            ).filter(session=session)
        }
        leaves = {
            item.student_id: item for item in LeaveRequest.objects.select_related(
                'student', 'student__account_profile', 'reviewed_by',
            ).filter(session=session)
        }
        rows = []
        for enrollment in enrollments:
            record = records.get(enrollment.student_id)
            leave = leaves.get(enrollment.student_id)
            rows.append({
                'student_id': enrollment.student_id,
                'student_name': enrollment.student.get_full_name() or enrollment.student.get_username(),
                'student_number': enrollment.student.account_profile.student_number,
                'record': AttendanceRecordSerializer(record).data if record else None,
                'leave_request': LeaveRequestSerializer(leave).data if leave else None,
            })
        return success(request, {
            'items': rows,
            'student_count': len(rows),
            'present_count': sum(1 for row in rows if row['record'] and row['record']['status'] == 'present'),
            'late_count': sum(1 for row in rows if row['record'] and row['record']['status'] == 'late'),
            'leave_count': sum(1 for row in rows if row['record'] and row['record']['status'] == 'leave'),
            'absent_count': sum(1 for row in rows if row['record'] and row['record']['status'] == 'absent'),
            'pending_count': sum(1 for row in rows if not row['record']),
        })


class AttendanceRecordDetailView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def patch(self, request, session_id, student_id):
        session = manageable_attendance_sessions(request.user).filter(pk=session_id).first()
        if not session:
            return error(request, 'not_found', '考勤场次不存在或无权管理', status=404)
        serializer = AttendanceMarkSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        student = get_user_model().objects.filter(pk=student_id).first()
        if not student:
            return error(request, 'not_found', '学生不存在', status=404)
        try:
            record = mark_attendance(
                session=session,
                student=student,
                marker=request.user,
                **serializer.validated_data,
            )
        except ValueError as exc:
            return error(request, 'invalid_student', str(exc), status=400)
        record = AttendanceRecord.objects.select_related(
            'student', 'student__account_profile', 'marked_by',
            'badge_award', 'care_delivery',
        ).get(pk=record.pk)
        return success(request, AttendanceRecordSerializer(record).data, '考勤记录已保存')


class LeaveRequestListCreateView(APIView):
    def get(self, request):
        role = role_for(request.user)
        queryset = LeaveRequest.objects.select_related(
            'session', 'session__course', 'session__learning_class',
            'student', 'student__account_profile', 'reviewed_by',
        )
        if role == 'student':
            queryset = queryset.filter(student=request.user)
        elif role == 'teacher':
            queryset = queryset.filter(session__course__teacher=request.user)
        elif role != 'admin':
            queryset = queryset.none()
        session_id = request.query_params.get('session_id')
        if session_id:
            queryset = queryset.filter(session_id=session_id)
        return paginated_response(request, queryset.order_by('-created_at'), LeaveRequestSerializer)

    def post(self, request):
        if role_for(request.user) != 'student':
            return error(request, 'permission_denied', '只有学生可以提交请假申请', status=403)
        serializer = LeaveCreateSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return invalid(request, serializer)
        session = serializer.validated_data['session']
        existing = LeaveRequest.objects.filter(session=session, student=request.user).first()
        if existing and existing.status == LeaveRequest.Status.APPROVED:
            return error(request, 'leave_already_approved', '请假已经批准，不能重复申请', status=409)
        leave, created = LeaveRequest.objects.update_or_create(
            session=session,
            student=request.user,
            defaults={
                'reason': serializer.validated_data['reason'],
                'status': LeaveRequest.Status.PENDING,
                'reviewed_by': None,
                'reviewed_at': None,
                'review_note': '',
            },
        )
        return success(
            request, LeaveRequestSerializer(leave).data,
            '请假申请已提交', status=201 if created else 200,
        )


class LeaveRequestReviewView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def patch(self, request, leave_id):
        leave = LeaveRequest.objects.select_related('session').filter(pk=leave_id).first()
        if not leave or not manageable_attendance_sessions(request.user).filter(pk=leave.session_id).exists():
            return error(request, 'not_found', '请假申请不存在或无权审核', status=404)
        serializer = LeaveReviewSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        try:
            leave = review_leave(
                leave_request=leave,
                reviewer=request.user,
                **serializer.validated_data,
            )
        except ValueError as exc:
            return error(request, 'attendance_closed', str(exc), status=409)
        return success(request, LeaveRequestSerializer(leave).data, '请假申请已处理')

