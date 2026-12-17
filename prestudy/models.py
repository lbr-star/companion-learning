from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from classes.models import LearningClass
from courses.models import Course, KnowledgePoint


class PreviewTask(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', '草稿'
        PUBLISHED = 'published', '已发布'
        CLOSED = 'closed', '已关闭'

    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name='preview_tasks')
    learning_class = models.ForeignKey(
        LearningClass, on_delete=models.PROTECT, related_name='preview_tasks',
    )
    # Keep one editable draft. Published classes each own their records and status.
    draft_class_ids = models.JSONField(null=True, blank=True, editable=False)
    publication_group = models.UUIDField(null=True, editable=False)
    knowledge_point = models.ForeignKey(
        KnowledgePoint, on_delete=models.PROTECT, null=True, blank=True,
        related_name='preview_tasks',
    )
    title = models.CharField('预习标题', max_length=160)
    instructions = models.TextField('预习内容与要求')
    resource_url = models.URLField('学习资料链接', max_length=500, blank=True)
    estimated_minutes = models.PositiveSmallIntegerField(
        '建议时长（分钟）', default=20,
        validators=[MinValueValidator(1), MaxValueValidator(600)],
    )
    due_at = models.DateTimeField('截止时间', null=True, blank=True)
    status = models.CharField(
        '状态', max_length=16, choices=Status.choices, default=Status.DRAFT,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_preview_tasks',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '预习任务'
        verbose_name_plural = '预习任务'
        ordering = ('-created_at', '-id')
        constraints = [
            models.UniqueConstraint(
                fields=('publication_group', 'learning_class'), name='unique_preview_group_class',
            ),
        ]
        indexes = [
            models.Index(fields=('learning_class', 'status', 'due_at'), name='pre_class_status_due'),
            models.Index(fields=('course', 'status'), name='pre_course_status'),
        ]

    def __str__(self):
        return f'{self.course.code} / {self.title}'


class PreviewRecord(models.Model):
    class Status(models.TextChoices):
        IN_PROGRESS = 'in_progress', '进行中'
        COMPLETED = 'completed', '已完成'

    task = models.ForeignKey(PreviewTask, on_delete=models.CASCADE, related_name='records')
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='preview_records',
    )
    status = models.CharField(
        '状态', max_length=16, choices=Status.choices, default=Status.IN_PROGRESS,
    )
    progress = models.PositiveSmallIntegerField(
        '完成进度', default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    learning_note = models.TextField('预习笔记', blank=True)
    question = models.TextField('存在疑问', blank=True)
    difficulty = models.PositiveSmallIntegerField(
        '难度感受', null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    duration_seconds = models.PositiveIntegerField('学习时长（秒）', default=0)
    started_at = models.DateTimeField('开始时间', auto_now_add=True)
    completed_at = models.DateTimeField('完成时间', null=True, blank=True)
    updated_at = models.DateTimeField('最后更新', auto_now=True)

    class Meta:
        verbose_name = '预习记录'
        verbose_name_plural = '预习记录'
        ordering = ('-updated_at',)
        constraints = [
            models.UniqueConstraint(
                fields=('task', 'student'), name='unique_preview_task_student',
            ),
        ]
        indexes = [
            models.Index(fields=('task', 'status'), name='pre_task_record_status'),
            models.Index(fields=('student', 'status'), name='pre_student_status'),
        ]

    def __str__(self):
        return f'{self.task} / {self.student}'

