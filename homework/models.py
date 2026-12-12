from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from classes.models import LearningClass
from courses.models import Course, KnowledgePoint
from files.models import StoredFile


class Assignment(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', '草稿'
        PUBLISHED = 'published', '已发布'
        CLOSED = 'closed', '已关闭'

    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name='assignments')
    learning_class = models.ForeignKey(
        LearningClass, on_delete=models.PROTECT, related_name='assignments',
    )
    knowledge_point = models.ForeignKey(
        KnowledgePoint, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='assignments',
    )
    title = models.CharField('作业标题', max_length=160)
    description = models.TextField('作业要求')
    due_at = models.DateTimeField('截止时间', null=True, blank=True)
    max_score = models.DecimalField(
        '满分', max_digits=6, decimal_places=2, default=100,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    status = models.CharField(
        '状态', max_length=16, choices=Status.choices, default=Status.DRAFT,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_assignments',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '作业'
        verbose_name_plural = '作业'
        ordering = ('-created_at', '-id')
        indexes = [
            models.Index(fields=('learning_class', 'status', 'due_at'), name='hw_class_status_due'),
            models.Index(fields=('course', 'status'), name='hw_course_status'),
        ]

    def __str__(self):
        return f'{self.course.code} / {self.title}'


class Submission(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = 'submitted', '已提交'
        GRADED = 'graded', '已批改'

    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='submissions')
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='homework_submissions',
    )
    content = models.TextField('提交内容', blank=True)
    attachment = models.ForeignKey(
        StoredFile, on_delete=models.PROTECT, null=True, blank=True,
        related_name='homework_submissions',
    )
    status = models.CharField(
        '状态', max_length=16, choices=Status.choices, default=Status.SUBMITTED,
    )
    submitted_at = models.DateTimeField('提交时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)
    score = models.DecimalField('得分', max_digits=6, decimal_places=2, null=True, blank=True)
    feedback = models.TextField('教师评语', blank=True)
    graded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name='graded_homework_submissions',
    )
    graded_at = models.DateTimeField('批改时间', null=True, blank=True)

    class Meta:
        verbose_name = '作业提交'
        verbose_name_plural = '作业提交'
        ordering = ('-submitted_at',)
        constraints = [
            models.UniqueConstraint(
                fields=('assignment', 'student'), name='unique_assignment_student_submission',
            ),
        ]
        indexes = [
            models.Index(fields=('student', 'status'), name='hw_student_status'),
        ]

    def __str__(self):
        return f'{self.assignment} / {self.student}'
