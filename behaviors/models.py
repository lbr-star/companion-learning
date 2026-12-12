import uuid

from django.conf import settings
from django.db import models

from classes.models import LearningClass
from courses.models import Course, KnowledgePoint


class BehaviorEvent(models.Model):
    class ActorRole(models.TextChoices):
        STUDENT = 'student', '学生'
        TEACHER = 'teacher', '教师'
        ADMIN = 'admin', '管理员'
        SYSTEM = 'system', '系统'

    event_id = models.UUIDField('行为事件ID', default=uuid.uuid4, unique=True, editable=False)
    idempotency_key = models.CharField('幂等键', max_length=220, unique=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='performed_behavior_events', verbose_name='行为主体',
    )
    actor_role = models.CharField('主体类型', max_length=16, choices=ActorRole.choices)
    actor_name_snapshot = models.CharField('行为人姓名快照', max_length=160, blank=True)
    actor_number_snapshot = models.CharField('行为人编号快照', max_length=64, blank=True)
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='learning_behavior_events', verbose_name='关联学生',
    )
    student_name_snapshot = models.CharField('学生姓名快照', max_length=160, blank=True)
    student_number_snapshot = models.CharField('学生学号快照', max_length=64, blank=True)
    course = models.ForeignKey(
        Course, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='behavior_events', verbose_name='课程',
    )
    course_code_snapshot = models.CharField('课程编号快照', max_length=32, blank=True)
    course_name_snapshot = models.CharField('课程名称快照', max_length=120, blank=True)
    learning_class = models.ForeignKey(
        LearningClass, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='behavior_events', verbose_name='班级',
    )
    class_code_snapshot = models.CharField('班级编号快照', max_length=32, blank=True)
    class_name_snapshot = models.CharField('班级名称快照', max_length=100, blank=True)
    knowledge_point = models.ForeignKey(
        KnowledgePoint, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='behavior_events', verbose_name='三级知识点',
    )
    knowledge_point_code_snapshot = models.CharField('知识点编号快照', max_length=48, blank=True)
    knowledge_point_title_snapshot = models.CharField('知识点名称快照', max_length=160, blank=True)
    task_type = models.CharField('任务类型', max_length=40, blank=True)
    task_id = models.CharField('来源任务ID', max_length=64, blank=True)
    task_title = models.CharField('任务名称快照', max_length=200, blank=True)
    behavior_type = models.CharField('行为类型', max_length=64)
    behavior_label = models.CharField('行为名称', max_length=120)
    result_status = models.CharField('行为结果状态', max_length=32, blank=True)
    result_summary = models.CharField('行为结果摘要', max_length=500, blank=True)
    score = models.DecimalField('分数', max_digits=10, decimal_places=2, null=True, blank=True)
    progress = models.PositiveSmallIntegerField('完成度', null=True, blank=True)
    badge_title = models.CharField('奖章', max_length=120, blank=True)
    source_app = models.CharField('来源模块', max_length=40)
    source_model = models.CharField('来源模型', max_length=80)
    source_id = models.CharField('来源记录ID', max_length=64)
    metadata = models.JSONField('扩展数据', default=dict, blank=True)
    previous_event = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='next_events', verbose_name='上一条学生行为',
    )
    origin_event = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='derived_events', verbose_name='来源教师行为',
    )
    occurred_at = models.DateTimeField('行为发生时间')
    created_at = models.DateTimeField('事件入库时间', auto_now_add=True)

    class Meta:
        verbose_name = '行为事件'
        verbose_name_plural = '行为事件'
        ordering = ('-occurred_at', '-id')
        indexes = [
            models.Index(fields=('actor_role', 'occurred_at'), name='beh_role_time'),
            models.Index(fields=('student', 'occurred_at'), name='beh_student_time'),
            models.Index(fields=('course', 'occurred_at'), name='beh_course_time'),
            models.Index(fields=('learning_class', 'occurred_at'), name='beh_class_time'),
            models.Index(fields=('behavior_type', 'occurred_at'), name='beh_type_time'),
            models.Index(fields=('source_app', 'source_model', 'source_id'), name='beh_source'),
        ]

    @property
    def event_code(self):
        return f'BE-{self.event_id.hex.upper()}'

    def __str__(self):
        return f'{self.event_code} / {self.behavior_label}'

