from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from classes.models import LearningClass
from courses.models import Course


class EvaluationDimension(models.Model):
    name = models.CharField('维度名称', max_length=80)
    description = models.CharField('评价说明', max_length=240, blank=True)
    weight = models.DecimalField(
        '权重（%）', max_digits=5, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01')), MaxValueValidator(Decimal('100.00'))],
    )
    max_score = models.DecimalField(
        '满分', max_digits=6, decimal_places=2, default=Decimal('5.00'),
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='evaluation_dimensions',
    )
    is_active = models.BooleanField('启用', default=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '评价维度'
        verbose_name_plural = '评价维度'
        ordering = ('id',)
        constraints = [
            models.UniqueConstraint(fields=('created_by', 'name'), name='unique_evaluation_dimension_owner_name'),
        ]

    def __str__(self):
        return self.name


class StudentEvaluation(models.Model):
    dimension = models.ForeignKey(
        EvaluationDimension, on_delete=models.PROTECT, related_name='evaluations',
    )
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name='student_evaluations')
    learning_class = models.ForeignKey(
        LearningClass, on_delete=models.PROTECT, related_name='student_evaluations',
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='received_evaluations',
    )
    evaluator = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='given_evaluations',
    )
    period = models.CharField('评价周期', max_length=64)
    score = models.DecimalField(
        '得分', max_digits=6, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    comment = models.TextField('评语', blank=True)
    dimension_name = models.CharField('维度名称快照', max_length=80)
    weight_snapshot = models.DecimalField('权重快照', max_digits=5, decimal_places=2)
    max_score_snapshot = models.DecimalField('满分快照', max_digits=6, decimal_places=2)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '学生评价记录'
        verbose_name_plural = '学生评价记录'
        ordering = ('-updated_at', '-id')
        constraints = [
            models.UniqueConstraint(
                fields=('dimension', 'course', 'learning_class', 'student', 'period'),
                name='unique_student_evaluation_period',
            ),
        ]
        indexes = [
            models.Index(fields=('student', 'period'), name='eval_student_period'),
            models.Index(fields=('course', 'learning_class', 'period'), name='eval_course_class_period'),
        ]

    def __str__(self):
        return f'{self.student} / {self.dimension_name} / {self.period}'


class EvaluationCycle(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', '草稿'
        OPEN = 'open', '开放评价'
        REVIEW = 'review', '教师审核'
        PUBLISHED = 'published', '已发布'
        ARCHIVED = 'archived', '已归档'

    class PracticeScorePolicy(models.TextChoices):
        BEST = 'best', '取最佳成绩'
        LATEST = 'latest', '取最近成绩'

    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name='evaluation_cycles')
    learning_class = models.ForeignKey(
        LearningClass, on_delete=models.PROTECT, related_name='evaluation_cycles',
    )
    title = models.CharField('评价标题', max_length=120)
    starts_at = models.DateTimeField('开始时间')
    ends_at = models.DateTimeField('截止时间')
    status = models.CharField(
        '状态', max_length=16, choices=Status.choices, default=Status.DRAFT,
    )
    required_peer_count = models.PositiveSmallIntegerField(
        '每人最少互评人数', default=3,
        validators=[MinValueValidator(1), MaxValueValidator(20)],
    )
    teacher_weight = models.DecimalField(
        '教师评价权重', max_digits=5, decimal_places=2, default=Decimal('40.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
    )
    peer_weight = models.DecimalField(
        '学生互评权重', max_digits=5, decimal_places=2, default=Decimal('30.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
    )
    ai_weight = models.DecimalField(
        '小叮当评价权重', max_digits=5, decimal_places=2, default=Decimal('30.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
    )
    practice_score_policy = models.CharField(
        '练习计分策略', max_length=16, choices=PracticeScorePolicy.choices,
        default=PracticeScorePolicy.BEST,
    )
    practice_daily_cap = models.PositiveSmallIntegerField(
        '练习每日计入次数上限（0为不限）', default=0,
        validators=[MinValueValidator(0), MaxValueValidator(50)],
    )
    attendance_late_weight = models.DecimalField(
        '迟到计入出勤的权重', max_digits=3, decimal_places=2, default=Decimal('1.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('1.00'))],
    )
    partial_credit_enabled = models.BooleanField(
        '来源缺失时按已有来源归一化', default=False,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_evaluation_cycles',
    )
    published_at = models.DateTimeField('发布时间', null=True, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '评价周期'
        verbose_name_plural = '评价周期'
        ordering = ('-starts_at', '-id')
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ends_at__gt=models.F('starts_at')),
                name='evaluation_cycle_end_after_start',
            ),
        ]
        indexes = [
            models.Index(
                fields=('course', 'learning_class', 'status'), name='eval_cycle_scope_status',
            ),
        ]

    def __str__(self):
        return f'{self.learning_class} / {self.title}'


class EvaluationCycleDimension(models.Model):
    cycle = models.ForeignKey(EvaluationCycle, on_delete=models.CASCADE, related_name='dimensions')
    source_dimension = models.ForeignKey(
        EvaluationDimension, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='cycle_snapshots',
    )
    name = models.CharField('维度名称', max_length=80)
    description = models.CharField('评价说明', max_length=240, blank=True)
    weight = models.DecimalField(
        '维度权重（%）', max_digits=5, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01')), MaxValueValidator(Decimal('100.00'))],
    )
    max_score = models.DecimalField(
        '满分', max_digits=6, decimal_places=2, default=Decimal('100.00'),
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    metric_binding = models.JSONField(
        '指标绑定配置', default=dict, blank=True,
        help_text='小叮当评价时使用的学习指标映射，格式：{"metric_key": weight, ...}',
    )
    order = models.PositiveSmallIntegerField('排序', default=0)
    is_active = models.BooleanField('启用', default=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True, null=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True, null=True)

    class Meta:
        verbose_name = '周期评价维度'
        verbose_name_plural = '周期评价维度'
        ordering = ('order', 'id')
        constraints = [
            models.UniqueConstraint(fields=('cycle', 'name'), name='unique_cycle_dimension_name'),
        ]

    def __str__(self):
        return f'{self.cycle.title} / {self.name}'


class EvaluationSubmission(models.Model):
    class Source(models.TextChoices):
        TEACHER = 'teacher', '教师评价'
        PEER = 'peer', '学生互评'
        AI = 'ai', '小叮当评价'

    class Status(models.TextChoices):
        DRAFT = 'draft', '草稿'
        SUBMITTED = 'submitted', '已提交'
        APPROVED = 'approved', '已批准'
        REJECTED = 'rejected', '已驳回'

    cycle = models.ForeignKey(EvaluationCycle, on_delete=models.CASCADE, related_name='submissions')
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='received_cycle_evaluations',
    )
    evaluator = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='cycle_evaluation_submissions',
    )
    source = models.CharField('评价来源', max_length=16, choices=Source.choices)
    status = models.CharField(
        '状态', max_length=16, choices=Status.choices, default=Status.DRAFT,
    )
    overall_comment = models.TextField('综合评语', blank=True)
    evidence = models.JSONField('评价依据', default=dict, blank=True)
    data_sufficient = models.BooleanField('数据充足', default=True)
    is_valid = models.BooleanField('计入结果', default=True)
    invalid_reason = models.CharField('无效原因', max_length=300, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name='reviewed_cycle_evaluations',
    )
    reviewed_at = models.DateTimeField('审核时间', null=True, blank=True)
    submitted_at = models.DateTimeField('提交时间', null=True, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '周期评价提交'
        verbose_name_plural = '周期评价提交'
        ordering = ('-updated_at', '-id')
        constraints = [
            models.UniqueConstraint(
                fields=('cycle', 'student', 'source', 'evaluator'),
                name='unique_cycle_student_source_evaluator',
            ),
        ]
        indexes = [
            models.Index(fields=('cycle', 'source', 'status'), name='eval_sub_source_status'),
            models.Index(fields=('cycle', 'student', 'source'), name='eval_sub_student_source'),
            models.Index(fields=('evaluator', 'cycle', 'source'), name='eval_sub_evaluator_cycle'),
        ]

    def __str__(self):
        return f'{self.cycle.title} / {self.student} / {self.get_source_display()}'


class EvaluationScore(models.Model):
    submission = models.ForeignKey(
        EvaluationSubmission, on_delete=models.CASCADE, related_name='scores',
    )
    dimension = models.ForeignKey(
        EvaluationCycleDimension, on_delete=models.PROTECT, related_name='scores',
    )
    score = models.DecimalField(
        '得分', max_digits=6, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    comment = models.CharField('维度评语', max_length=1000, blank=True)

    class Meta:
        verbose_name = '评价维度得分'
        verbose_name_plural = '评价维度得分'
        ordering = ('dimension__order', 'dimension_id')
        constraints = [
            models.UniqueConstraint(
                fields=('submission', 'dimension'), name='unique_submission_dimension_score',
            ),
        ]


class EvaluationResult(models.Model):
    cycle = models.ForeignKey(EvaluationCycle, on_delete=models.CASCADE, related_name='results')
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='evaluation_results',
    )
    teacher_score = models.DecimalField(
        '教师评价分', max_digits=6, decimal_places=2, null=True, blank=True,
    )
    peer_score = models.DecimalField(
        '学生互评分', max_digits=6, decimal_places=2, null=True, blank=True,
    )
    ai_score = models.DecimalField(
        '小叮当评价分', max_digits=6, decimal_places=2, null=True, blank=True,
    )
    composite_score = models.DecimalField(
        '综合分', max_digits=6, decimal_places=2, null=True, blank=True,
    )
    dimension_results = models.JSONField('维度结果快照', default=list, blank=True)
    comments = models.JSONField('评语快照', default=dict, blank=True)
    evidence = models.JSONField('依据快照', default=dict, blank=True)
    is_complete = models.BooleanField('评价来源完整', default=False)
    is_provisional = models.BooleanField('按已有来源归一化的暂定分', default=False)
    is_forced_publish = models.BooleanField('特殊发布', default=False)
    publish_reason = models.TextField('特殊发布原因', blank=True)
    is_published = models.BooleanField('已向学生发布', default=False)
    version = models.PositiveIntegerField('发布版本', default=0)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name='published_evaluation_results',
    )
    published_at = models.DateTimeField('发布时间', null=True, blank=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '学生综合评价结果'
        verbose_name_plural = '学生综合评价结果'
        ordering = ('student__account_profile__student_number', 'student_id')
        constraints = [
            models.UniqueConstraint(fields=('cycle', 'student'), name='unique_cycle_student_result'),
        ]
        indexes = [
            models.Index(fields=('cycle', 'is_published'), name='eval_result_cycle_publish'),
        ]


class EvaluationReviewRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', '待处理'
        APPROVED = 'approved', '已处理并修正'
        REJECTED = 'rejected', '不予调整'

    result = models.ForeignKey(
        EvaluationResult, on_delete=models.CASCADE, related_name='review_requests',
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='evaluation_review_requests',
    )
    result_version = models.PositiveIntegerField('评价版本', default=1)
    reason = models.TextField('复核理由')
    status = models.CharField(
        '处理状态', max_length=16, choices=Status.choices, default=Status.PENDING,
    )
    response = models.TextField('处理说明', blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name='handled_evaluation_reviews',
    )
    reviewed_at = models.DateTimeField('处理时间', null=True, blank=True)
    created_at = models.DateTimeField('申请时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '评价复核申请'
        verbose_name_plural = '评价复核申请'
        ordering = ('-created_at',)
        constraints = [
            models.UniqueConstraint(
                fields=('result', 'student', 'result_version'),
                name='unique_result_student_version_review',
            ),
        ]


class EvaluationResultVersion(models.Model):
    result = models.ForeignKey(
        EvaluationResult, on_delete=models.CASCADE, related_name='versions',
    )
    version = models.PositiveIntegerField('版本号')
    snapshot = models.JSONField('发布快照', default=dict)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='evaluation_result_versions',
    )
    created_at = models.DateTimeField('发布时间', auto_now_add=True)

    class Meta:
        verbose_name = '评价结果历史版本'
        verbose_name_plural = '评价结果历史版本'
        ordering = ('-version',)
        constraints = [
            models.UniqueConstraint(
                fields=('result', 'version'), name='unique_evaluation_result_version',
            ),
        ]


class EvaluationExportLog(models.Model):
    cycle = models.ForeignKey(
        EvaluationCycle, on_delete=models.PROTECT, related_name='export_logs',
    )
    exported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='evaluation_export_logs',
    )
    row_count = models.PositiveIntegerField('导出学生数', default=0)
    created_at = models.DateTimeField('导出时间', auto_now_add=True)

    class Meta:
        verbose_name = '评价导出记录'
        verbose_name_plural = '评价导出记录'
        ordering = ('-created_at',)
        indexes = [
            models.Index(fields=('cycle', 'created_at'), name='eval_export_cycle_time'),
        ]
