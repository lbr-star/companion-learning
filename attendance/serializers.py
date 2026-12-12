from django.utils import timezone
from rest_framework import serializers

from accounts.services import role_for
from classes.models import Enrollment
from courses.models import CourseClass, KnowledgePoint
from courses.selectors import manageable_courses
from .models import (
    AttendanceBadgeAward, AttendanceCareDelivery, AttendanceRecord,
    AttendanceSession, LeaveRequest,
)


class AttendanceBadgeAwardSerializer(serializers.ModelSerializer):
    class Meta:
        model = AttendanceBadgeAward
        fields = ('id', 'code', 'title', 'awarded_at')


class AttendanceCareDeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = AttendanceCareDelivery
        fields = (
            'id', 'message', 'knowledge_points_snapshot', 'delivered_at', 'viewed_at',
        )


class AttendanceRecordSerializer(serializers.ModelSerializer):
    student_id = serializers.IntegerField(read_only=True)
    student_name = serializers.SerializerMethodField()
    student_number = serializers.CharField(source='student.account_profile.student_number', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    source_label = serializers.CharField(source='get_source_display', read_only=True)
    check_in_channel_label = serializers.CharField(source='get_check_in_channel_display', read_only=True)
    marked_by_name = serializers.SerializerMethodField()
    badge_award = serializers.SerializerMethodField()
    care_delivery = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceRecord
        fields = (
            'id', 'student_id', 'student_name', 'student_number', 'status', 'status_label',
            'source', 'source_label', 'check_in_channel', 'check_in_channel_label',
            'checked_at', 'marked_by_name', 'note', 'badge_award', 'care_delivery',
            'updated_at',
        )

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.get_username()

    def get_marked_by_name(self, obj):
        if not obj.marked_by_id:
            return ''
        return obj.marked_by.get_full_name() or obj.marked_by.get_username()

    def get_badge_award(self, obj):
        award = getattr(obj, 'badge_award', None)
        return AttendanceBadgeAwardSerializer(award).data if award else None

    def get_care_delivery(self, obj):
        delivery = getattr(obj, 'care_delivery', None)
        return AttendanceCareDeliverySerializer(delivery).data if delivery else None


class LeaveRequestSerializer(serializers.ModelSerializer):
    session_title = serializers.CharField(source='session.title', read_only=True)
    student_id = serializers.IntegerField(read_only=True)
    student_name = serializers.SerializerMethodField()
    student_number = serializers.CharField(source='student.account_profile.student_number', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    reviewed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = LeaveRequest
        fields = (
            'id', 'session_id', 'session_title', 'student_id', 'student_name', 'student_number',
            'reason', 'status', 'status_label', 'reviewed_by_name', 'reviewed_at',
            'review_note', 'created_at', 'updated_at',
        )

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.get_username()

    def get_reviewed_by_name(self, obj):
        if not obj.reviewed_by_id:
            return ''
        return obj.reviewed_by.get_full_name() or obj.reviewed_by.get_username()


class AttendanceSessionSerializer(serializers.ModelSerializer):
    course_id = serializers.IntegerField(read_only=True)
    course_name = serializers.CharField(source='course.name', read_only=True)
    learning_class_id = serializers.IntegerField(read_only=True)
    learning_class_name = serializers.CharField(source='learning_class.name', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    student_count = serializers.IntegerField(read_only=True, default=0)
    present_count = serializers.IntegerField(read_only=True, default=0)
    late_count = serializers.IntegerField(read_only=True, default=0)
    leave_count = serializers.IntegerField(read_only=True, default=0)
    absent_count = serializers.IntegerField(read_only=True, default=0)
    pending_leave_count = serializers.IntegerField(read_only=True, default=0)
    my_record = serializers.SerializerMethodField()
    my_leave = serializers.SerializerMethodField()
    can_check_in = serializers.SerializerMethodField()
    knowledge_points = serializers.SerializerMethodField()
    care_message = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceSession
        fields = (
            'id', 'course_id', 'course_name', 'learning_class_id', 'learning_class_name',
            'title', 'starts_at', 'ends_at', 'grace_minutes', 'knowledge_points',
            'care_message', 'status', 'created_by_name',
            'started_at', 'created_at', 'updated_at', 'student_count', 'present_count', 'late_count',
            'leave_count', 'absent_count', 'pending_leave_count', 'my_record', 'my_leave',
            'can_check_in',
        )

    def get_created_by_name(self, obj):
        return obj.created_by.get_full_name() or obj.created_by.get_username()

    def _is_manager(self):
        request = self.context.get('request')
        return bool(request and role_for(request.user) in {'admin', 'teacher'})

    def get_knowledge_points(self, obj):
        if not self._is_manager():
            return []
        return [
            {'id': point.pk, 'code': point.code, 'title': point.title}
            for point in obj.knowledge_points.all()
        ]

    def get_care_message(self, obj):
        return obj.care_message if self._is_manager() else ''

    def _student_record(self, obj):
        request = self.context.get('request')
        if not request or role_for(request.user) != 'student':
            return None
        cache = getattr(obj, '_attendance_record_cache', None)
        if cache is None:
            prefetched = getattr(obj, '_attendance_record_prefetch', None)
            cache = prefetched[0] if prefetched else None
            if prefetched is None:
                cache = obj.records.select_related(
                    'student', 'student__account_profile', 'marked_by',
                ).filter(student=request.user).first()
            obj._attendance_record_cache = cache
        return cache

    def _student_leave(self, obj):
        request = self.context.get('request')
        if not request or role_for(request.user) != 'student':
            return None
        cache = getattr(obj, '_attendance_leave_cache', None)
        if cache is None:
            prefetched = getattr(obj, '_attendance_leave_prefetch', None)
            cache = prefetched[0] if prefetched else None
            if prefetched is None:
                cache = obj.leave_requests.select_related(
                    'student', 'student__account_profile', 'reviewed_by',
                ).filter(student=request.user).first()
            obj._attendance_leave_cache = cache
        return cache

    def get_my_record(self, obj):
        record = self._student_record(obj)
        return AttendanceRecordSerializer(record).data if record else None

    def get_my_leave(self, obj):
        leave = self._student_leave(obj)
        return LeaveRequestSerializer(leave).data if leave else None

    def get_can_check_in(self, obj):
        request = self.context.get('request')
        if not request or role_for(request.user) != 'student' or self._student_record(obj):
            return False
        now = timezone.now()
        return obj.status == AttendanceSession.Status.OPEN and obj.starts_at <= now <= obj.ends_at


class AttendanceSessionWriteSerializer(serializers.ModelSerializer):
    knowledge_point_ids = serializers.PrimaryKeyRelatedField(
        queryset=KnowledgePoint.objects.all(), many=True, source='knowledge_points',
        required=False,
    )
    care_message = serializers.CharField(
        required=False, allow_blank=True, max_length=2000, trim_whitespace=True,
    )

    class Meta:
        model = AttendanceSession
        fields = (
            'course', 'learning_class', 'title', 'starts_at', 'ends_at',
            'grace_minutes', 'knowledge_point_ids', 'care_message', 'status',
        )

    def validate(self, attrs):
        request = self.context['request']
        course = attrs.get('course', getattr(self.instance, 'course', None))
        learning_class = attrs.get('learning_class', getattr(self.instance, 'learning_class', None))
        starts_at = attrs.get('starts_at', getattr(self.instance, 'starts_at', None))
        ends_at = attrs.get('ends_at', getattr(self.instance, 'ends_at', None))
        grace = attrs.get('grace_minutes', getattr(self.instance, 'grace_minutes', 15))
        points = attrs.get('knowledge_points')
        if points is None and self.instance:
            points = list(self.instance.knowledge_points.all())
        if not course or not manageable_courses(request.user).filter(pk=course.pk).exists():
            raise serializers.ValidationError({'course': ['课程不存在或无权管理']})
        if not learning_class or not CourseClass.objects.filter(
            course=course, learning_class=learning_class, learning_class__is_active=True,
        ).exists():
            raise serializers.ValidationError({'learning_class': ['班级未绑定到该课程或已停用']})
        if starts_at and ends_at and ends_at <= starts_at:
            raise serializers.ValidationError({'ends_at': ['结束时间必须晚于开始时间']})
        if grace > 120:
            raise serializers.ValidationError({'grace_minutes': ['迟到宽限不能超过 120 分钟']})
        if points and any(point.course_id != course.pk or not point.is_published for point in points):
            raise serializers.ValidationError({
                'knowledge_point_ids': ['只能选择当前课程中已发布的三级知识点'],
            })
        return attrs


class AttendanceMarkSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=AttendanceRecord.Status.choices)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default='')


class LeaveCreateSerializer(serializers.Serializer):
    session_id = serializers.IntegerField()
    reason = serializers.CharField(max_length=1000)

    def validate(self, attrs):
        request = self.context['request']
        session = AttendanceSession.objects.filter(
            pk=attrs['session_id'],
            status__in=(AttendanceSession.Status.OPEN, AttendanceSession.Status.DRAFT),
            learning_class__enrollments__student=request.user,
            learning_class__enrollments__status=Enrollment.Status.ACTIVE,
        ).first()
        if not session:
            raise serializers.ValidationError({'session_id': ['考勤不存在或当前不可请假']})
        if session.ends_at <= timezone.now():
            raise serializers.ValidationError({'session_id': ['考勤已经结束']})
        attrs['session'] = session
        attrs['reason'] = attrs['reason'].strip()
        return attrs


class LeaveReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=(
        (LeaveRequest.Status.APPROVED, '批准'),
        (LeaveRequest.Status.REJECTED, '驳回'),
    ))
    review_note = serializers.CharField(max_length=300, required=False, allow_blank=True, default='')

