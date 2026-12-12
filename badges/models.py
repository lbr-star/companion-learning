from django.conf import settings
from django.db import models

from classes.models import LearningClass
from courses.models import Course, KnowledgePoint


class BadgeAward(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', '有效'
        REVOKED = 'revoked', '已撤销'

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='badge_awards',
    )
    code = models.CharField('奖章代码', max_length=48)
    title = models.CharField('奖章名称', max_length=80)
    category = models.CharField('奖章类别', max_length=20)
    points = models.PositiveSmallIntegerField('获得积分', default=0)
    award_date = models.DateField('归属日期')
    awarded_at = models.DateTimeField('发放时间', auto_now_add=True)
    learning_class = models.ForeignKey(
        LearningClass, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='badge_awards',
    )
    course = models.ForeignKey(
        Course, on_delete=models.SET_NULL, null=True, blank=True, related_name='badge_awards',
    )
    knowledge_point = models.ForeignKey(
        KnowledgePoint, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='badge_awards',
    )
    source_type = models.CharField('来源类型', max_length=40)
    source_id = models.CharField('来源记录', max_length=80, blank=True)
    source_label = models.CharField('获得原因', max_length=240)
    evidence = models.JSONField('发放证据', default=dict, blank=True)
    awarded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='issued_badge_awards',
    )
    status = models.CharField(
        '状态', max_length=12, choices=Status.choices, default=Status.ACTIVE,
    )
    dedupe_key = models.CharField('防重复键', max_length=180, unique=True, null=True, blank=True)
    revoked_at = models.DateTimeField('撤销时间', null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='revoked_badge_awards',
    )
    revoke_reason = models.CharField('撤销原因', max_length=300, blank=True)

    class Meta:
        verbose_name = '奖章发放记录'
        verbose_name_plural = '奖章发放记录'
        ordering = ('-awarded_at', '-id')
        indexes = [
            models.Index(fields=('student', 'status', 'award_date'), name='badge_student_date'),
            models.Index(fields=('learning_class', 'award_date'), name='badge_class_date'),
            models.Index(fields=('course', 'code', 'status'), name='badge_course_code'),
        ]

    def __str__(self):
        return f'{self.student} / {self.title} / {self.award_date}'

