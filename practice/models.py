from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from classes.models import LearningClass
from courses.models import Course, KnowledgePoint


class JudgeJob(models.Model):
    """Short-lived receipt. Grades remain in the normal attempt tables."""
    token = models.UUIDField(unique=True)
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    target_id = models.PositiveBigIntegerField()
    level_id = models.PositiveBigIntegerField(null=True)  # null for practice
    answers = models.JSONField(default=dict)
    revision = models.JSONField()
    state = models.CharField(max_length=10, default='queued')
    attempt_id = models.PositiveBigIntegerField(null=True)
    error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [models.Index(fields=['state', 'id'], name='judge_fifo')]

    def check_revision(self, questions):
        if self.revision != [[q.pk, q.updated_at.isoformat()] for q in questions]:
            raise ValueError('排队期间题目已更新，请重新打开后作答')

    def complete(self, attempt):
        # Commit the receipt and the attempt atomically, including after a worker restart.
        if not JudgeJob.objects.filter(pk=self.pk, state='running').update(
            state='done', answers={}, attempt_id=attempt.pk,
        ):
            raise ValueError('提交状态已变更，请查看作答记录')


class Practice(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', '草稿'
        PUBLISHED = 'published', '已发布'
        CLOSED = 'closed', '已关闭'

    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name='practices')
    learning_class = models.ForeignKey(
        LearningClass, on_delete=models.PROTECT, related_name='practices',
    )
    knowledge_point = models.ForeignKey(
        KnowledgePoint, on_delete=models.PROTECT, null=True, blank=True,
        related_name='practices',
    )
    title = models.CharField('练习标题', max_length=160)
    instructions = models.TextField('练习说明', blank=True)
    pass_score = models.DecimalField(
        '及格百分比', max_digits=5, decimal_places=2, default=60,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
    )
    max_attempts = models.PositiveSmallIntegerField(
        '最多尝试次数（0为不限）', default=0, validators=[MinValueValidator(0)],
    )
    due_at = models.DateTimeField('截止时间', null=True, blank=True)
    status = models.CharField(
        '状态', max_length=16, choices=Status.choices, default=Status.DRAFT,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_practices',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '练习'
        verbose_name_plural = '练习'
        ordering = ('-created_at', '-id')
        indexes = [
            models.Index(fields=('learning_class', 'status', 'due_at'), name='practice_class_due'),
        ]

    def __str__(self):
        return f'{self.course.code} / {self.title}'


class Question(models.Model):
    class Type(models.TextChoices):
        SINGLE_CHOICE = 'single_choice', '单选题'
        MULTIPLE_CHOICE = 'multiple_choice', '多选题'
        TRUE_FALSE = 'true_false', '判断题'
        FILL_BLANK = 'fill_blank', '填空题'
        SHORT_ANSWER = 'short_answer', '简答题'
        PROGRAMMING = 'programming', '编程题'

    practice = models.ForeignKey(Practice, on_delete=models.CASCADE, related_name='questions')
    question_type = models.CharField('题型', max_length=20, choices=Type.choices)
    prompt = models.TextField('题目')
    options = models.JSONField('选项', default=list, blank=True)
    correct_answer = models.TextField('正确答案', blank=True)
    answer_config = models.JSONField('判分配置', default=dict, blank=True)
    test_cases = models.JSONField('编程测试用例', default=list, blank=True)
    programming_language = models.CharField('编程语言', max_length=20, blank=True)
    starter_code = models.TextField('初始代码模板', blank=True, default='')
    explanation = models.TextField('答案解析', blank=True)
    points = models.DecimalField(
        '分值', max_digits=6, decimal_places=2, default=10,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    order = models.PositiveIntegerField('排序', default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '练习题'
        verbose_name_plural = '练习题'
        ordering = ('order', 'id')

    def __str__(self):
        return f'{self.practice.title} / {self.prompt[:30]}'


class Attempt(models.Model):
    practice = models.ForeignKey(Practice, on_delete=models.CASCADE, related_name='attempts')
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='practice_attempts',
    )
    attempt_number = models.PositiveSmallIntegerField('尝试次数')
    answers = models.JSONField('作答', default=dict)
    result_details = models.JSONField('判分明细', default=list)
    score = models.DecimalField('得分', max_digits=8, decimal_places=2)
    total_score = models.DecimalField('总分', max_digits=8, decimal_places=2)
    percentage = models.DecimalField('百分比', max_digits=5, decimal_places=2)
    passed = models.BooleanField('已通过', default=False)
    submitted_at = models.DateTimeField('提交时间', auto_now_add=True)

    class Meta:
        verbose_name = '练习作答'
        verbose_name_plural = '练习作答'
        ordering = ('-submitted_at',)
        constraints = [
            models.UniqueConstraint(
                fields=('practice', 'student', 'attempt_number'),
                name='unique_practice_student_attempt',
            ),
        ]
        indexes = [
            models.Index(fields=('practice', 'student'), name='practice_student_attempt'),
        ]

    def __str__(self):
        return f'{self.practice} / {self.student} / #{self.attempt_number}'


class ProgrammingDataset(models.Model):
    class OwnerType(models.TextChoices):
        PRACTICE = 'practice', '练习题'
        CHALLENGE = 'challenge', '闯关题'

    owner_type = models.CharField('所属模块', max_length=16, choices=OwnerType.choices)
    question_id = models.PositiveBigIntegerField('题目编号')
    filename = models.CharField('文件名', max_length=120)
    content = models.TextField('文件内容（UTF-8）')
    size_bytes = models.PositiveIntegerField('字节数')
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='uploaded_programming_datasets',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '编程教学数据集'
        verbose_name_plural = '编程教学数据集'
        ordering = ('filename', 'id')
        constraints = [
            models.UniqueConstraint(
                fields=('owner_type', 'question_id', 'filename'),
                name='unique_dataset_owner_question_filename',
            ),
        ]
        indexes = [
            models.Index(fields=('owner_type', 'question_id'), name='dataset_owner_question'),
        ]

    def __str__(self):
        return f'{self.owner_type}:{self.question_id} / {self.filename}'
