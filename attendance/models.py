from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from classes.models import LearningClass
from courses.models import Course, KnowledgePoint


class AttendanceSession(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', '草稿'
        OPEN = 'open', '签到中'
        CLOSED = 'closed', '已结束'

    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name='attendance_sessions')
    learning_class = models.ForeignKey(
        LearningClass, on_delete=models.PROTECT, related_name='attendance_sessions',
    )
    title = models.CharField('考勤标题', max_length=160)
    starts_at = models.DateTimeField('开始时间')
    ends_at = models.DateTimeField('结束时间')
    grace_minutes = models.PositiveSmallIntegerField('迟到宽限（分钟）', default=15)
    knowledge_points = models.ManyToManyField(
        KnowledgePoint, blank=True, related_name='attendance_sessions',
        verbose_name='本节课知识点',
    )
    care_message = models.TextField('迟到关怀内容', blank=True)
    status = models.CharField('状态', max_length=16, choices=Status.choices, default=Status.DRAFT)
    qr_nonce = models.CharField(max_length=64, blank=True, default='')
    qr_version = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_attendance_sessions',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '考勤场次'
        verbose_name_plural = '考勤场次'
        ordering = ('-starts_at', '-id')
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F('starts_at')),
                name='attendance_end_after_start',
            ),
        ]
        indexes = [
            models.Index(fields=('learning_class', 'status', 'starts_at'), name='att_class_status_start'),
            models.Index(fields=('course', 'status'), name='att_course_status'),
        ]

    def __str__(self):
        return f'{self.learning_class} / {self.title}'


class AttendanceRecord(models.Model):
    class Status(models.TextChoices):
        PRESENT = 'present', '出勤'
        LATE = 'late', '迟到'
        LEAVE = 'leave', '请假'
        ABSENT = 'absent', '缺勤'

    class Source(models.TextChoices):
        SELF = 'self', '学生签到'
        TEACHER = 'teacher', '教师补记'
        LEAVE = 'leave', '请假审批'
        SYSTEM = 'system', '系统结算'

    class Channel(models.TextChoices):
        WEB = 'web', '网站签到'
        MINI_QR = 'mini_qr', '小程序扫码'
        TEACHER = 'teacher', '教师补记'
        LEAVE = 'leave', '请假审批'
        SYSTEM = 'system', '系统结算'

    session = models.ForeignKey(AttendanceSession, on_delete=models.CASCADE, related_name='records')
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='attendance_records',
    )
    status = models.CharField('考勤状态', max_length=16, choices=Status.choices)
    source = models.CharField('记录来源', max_length=16, choices=Source.choices)
    check_in_channel = models.CharField(
        '记录渠道', max_length=16, choices=Channel.choices, default=Channel.WEB,
    )
    checked_at = models.DateTimeField('签到时间', null=True, blank=True)
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name='marked_attendance_records',
    )
    note = models.CharField('备注', max_length=300, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '考勤记录'
        verbose_name_plural = '考勤记录'
        constraints = [
            models.UniqueConstraint(fields=('session', 'student'), name='unique_attendance_student'),
        ]
        indexes = [
            models.Index(fields=('student', 'status'), name='att_student_status'),
            models.Index(fields=('session', 'status'), name='att_session_status'),
        ]

    def __str__(self):
        return f'{self.session} / {self.student}'


class AttendanceBadgeAward(models.Model):
    ATTENDANCE_STAR = 'attendance_star'

    attendance_record = models.OneToOneField(
        AttendanceRecord, on_delete=models.CASCADE, related_name='badge_award',
    )
    session = models.ForeignKey(
        AttendanceSession, on_delete=models.CASCADE, related_name='badge_awards',
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='attendance_badge_awards',
    )
    code = models.CharField('奖章代码', max_length=40, default=ATTENDANCE_STAR)
    title = models.CharField('奖章名称', max_length=80, default='出勤小达人')
    awarded_at = models.DateTimeField('发放时间', auto_now_add=True)

    class Meta:
        verbose_name = '考勤奖章'
        verbose_name_plural = '考勤奖章'
        ordering = ('-awarded_at', '-id')
        constraints = [
            models.UniqueConstraint(
                fields=('session', 'student', 'code'), name='unique_attendance_badge_award',
            ),
        ]
        indexes = [
            models.Index(fields=('student', 'awarded_at'), name='att_badge_student_time'),
        ]

    def __str__(self):
        return f'{self.student} / {self.title} / {self.session}'


class AttendanceCareDelivery(models.Model):
    attendance_record = models.OneToOneField(
        AttendanceRecord, on_delete=models.CASCADE, related_name='care_delivery',
    )
    session = models.ForeignKey(
        AttendanceSession, on_delete=models.CASCADE, related_name='care_deliveries',
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='attendance_care_deliveries',
    )
    message = models.TextField('教师关怀内容', blank=True)
    knowledge_points_snapshot = models.JSONField('知识点快照', default=list, blank=True)
    delivered_at = models.DateTimeField('推送时间', auto_now_add=True)
    viewed_at = models.DateTimeField('查看时间', null=True, blank=True)

    class Meta:
        verbose_name = '迟到关怀推送'
        verbose_name_plural = '迟到关怀推送'
        ordering = ('-delivered_at', '-id')
        indexes = [
            models.Index(fields=('student', 'delivered_at'), name='att_care_student_time'),
        ]

    def __str__(self):
        return f'{self.student} / {self.session} / 迟到关怀'


class LeaveRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', '待审核'
        APPROVED = 'approved', '已批准'
        REJECTED = 'rejected', '已驳回'

    session = models.ForeignKey(AttendanceSession, on_delete=models.CASCADE, related_name='leave_requests')
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='attendance_leave_requests',
    )
    reason = models.TextField('请假原因')
    status = models.CharField('审核状态', max_length=16, choices=Status.choices, default=Status.PENDING)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name='reviewed_attendance_leaves',
    )
    reviewed_at = models.DateTimeField('审核时间', null=True, blank=True)
    review_note = models.CharField('审核备注', max_length=300, blank=True)
    created_at = models.DateTimeField('申请时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '考勤请假申请'
        verbose_name_plural = '考勤请假申请'
        ordering = ('-created_at',)
        constraints = [
            models.UniqueConstraint(fields=('session', 'student'), name='unique_attendance_leave'),
        ]
        indexes = [
            models.Index(fields=('session', 'status'), name='att_leave_session_status'),
        ]

    def __str__(self):
        return f'{self.session} / {self.student} / {self.get_status_display()}'

