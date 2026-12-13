from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from classes.models import LearningClass
from courses.models import Course, KnowledgePoint


class ChallengeCampaign(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', '草稿'
        PUBLISHED = 'published', '已发布'
        CLOSED = 'closed', '已关闭'

    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name='challenge_campaigns')
    knowledge_point = models.ForeignKey(
        KnowledgePoint,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='challenge_campaigns',
        verbose_name='关联三级知识点',
    )
    learning_class = models.ForeignKey(
        LearningClass, on_delete=models.PROTECT, related_name='challenge_campaigns',
    )
    publication_group = models.UUIDField(null=True, editable=False)
    content_source = models.ForeignKey(
        'self', on_delete=models.PROTECT, null=True, blank=True, editable=False,
        related_name='shared_publications',
    )
    title = models.CharField('闯关主题', max_length=160)
    story = models.TextField('情境说明', blank=True)
    two_star_score = models.DecimalField(
        '二星分数', max_digits=5, decimal_places=2, default=75,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
    )
    three_star_score = models.DecimalField(
        '三星分数', max_digits=5, decimal_places=2, default=90,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
    )
    status = models.CharField('状态', max_length=16, choices=Status.choices, default=Status.DRAFT)
    archived_at = models.DateTimeField('移除时间', null=True, blank=True, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_challenges',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '闯关主题'
        verbose_name_plural = '闯关主题'
        ordering = ('-created_at', '-id')
        indexes = [
            models.Index(fields=('learning_class', 'status'), name='challenge_class_status'),
        ]
        constraints = [
            models.UniqueConstraint(fields=('publication_group', 'learning_class'), name='challenge_group_class_unique'),
        ]

    def __str__(self):
        return f'{self.course.code} / {self.title}'

    @property
    def content_id(self):
        return self.content_source_id or self.pk

    @property
    def playable_levels(self):
        return ChallengeLevel.objects.filter(campaign_id=self.content_id)

    def task_publications(self):
        if self.publication_group:
            return ChallengeCampaign.objects.filter(course_id=self.course_id, publication_group=self.publication_group)
        return ChallengeCampaign.objects.filter(pk=self.pk)


class ChallengeLevel(models.Model):
    campaign = models.ForeignKey(ChallengeCampaign, on_delete=models.CASCADE, related_name='levels')
    title = models.CharField('关卡名称', max_length=160)
    story = models.TextField('关卡说明', blank=True)
    order = models.PositiveSmallIntegerField('关卡顺序', default=1, validators=[MinValueValidator(1)])
    pass_score = models.DecimalField(
        '通关分数', max_digits=5, decimal_places=2, default=60,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
    )
    max_attempts = models.PositiveSmallIntegerField(
        '最多挑战次数（0为不限）', default=0, validators=[MinValueValidator(0)],
    )
    points_reward = models.PositiveIntegerField('满星积分', default=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '闯关关卡'
        verbose_name_plural = '闯关关卡'
        ordering = ('order', 'id')
        constraints = [
            models.UniqueConstraint(fields=('campaign', 'order'), name='unique_challenge_level_order'),
        ]

    def __str__(self):
        return f'{self.campaign.title} / 第{self.order}关 {self.title}'

    @property
    def active_questions(self):
        return self.questions.filter(is_active=True)


class ChallengeQuestion(models.Model):
    class Type(models.TextChoices):
        SINGLE_CHOICE = 'single_choice', '单选题'
        MULTIPLE_CHOICE = 'multiple_choice', '多选题'
        TRUE_FALSE = 'true_false', '判断题'
        FILL_BLANK = 'fill_blank', '填空题'
        SHORT_ANSWER = 'short_answer', '简答题'
        PROGRAMMING = 'programming', '编程题'

    level = models.ForeignKey(ChallengeLevel, on_delete=models.CASCADE, related_name='questions')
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
    is_active = models.BooleanField('用于后续作答', default=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '闯关题目'
        verbose_name_plural = '闯关题目'
        ordering = ('order', 'id')


class ChallengeAttempt(models.Model):
    level = models.ForeignKey(ChallengeLevel, on_delete=models.CASCADE, related_name='attempts')
    publication = models.ForeignKey(ChallengeCampaign, on_delete=models.PROTECT, related_name='attempts')
    class_at_submission = models.ForeignKey(
        LearningClass, on_delete=models.PROTECT, null=True, blank=True, related_name='challenge_attempts',
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='challenge_attempts',
    )
    attempt_number = models.PositiveSmallIntegerField('挑战次数')
    answers = models.JSONField('作答', default=dict)
    result_details = models.JSONField('判分明细', default=list)
    score = models.DecimalField('得分', max_digits=8, decimal_places=2)
    total_score = models.DecimalField('总分', max_digits=8, decimal_places=2)
    percentage = models.DecimalField('百分比', max_digits=5, decimal_places=2)
    passed = models.BooleanField('已通关', default=False)
    stars = models.PositiveSmallIntegerField('星级', default=0)
    points_earned = models.PositiveIntegerField('获得积分', default=0)
    submitted_at = models.DateTimeField('提交时间', auto_now_add=True)

    class Meta:
        verbose_name = '闯关记录'
        verbose_name_plural = '闯关记录'
        ordering = ('-submitted_at',)
        constraints = [
            models.UniqueConstraint(
                fields=('publication', 'level', 'student', 'attempt_number'),
                name='challenge_publication_attempt_unique',
            ),
        ]
        indexes = [models.Index(fields=('level', 'student'), name='challenge_level_student')]

    def save(self, *args, **kwargs):
        if not self.publication_id:
            self.publication = self.level.campaign
            self.class_at_submission = self.publication.learning_class
        super().save(*args, **kwargs)


class ChallengeBadgeAward(models.Model):
    campaign = models.ForeignKey(ChallengeCampaign, on_delete=models.CASCADE, related_name='badge_awards')
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='challenge_badges',
    )
    code = models.CharField('奖章代码', max_length=32)
    title = models.CharField('奖章名称', max_length=80)
    awarded_at = models.DateTimeField('获得时间', auto_now_add=True)

    class Meta:
        verbose_name = '闯关奖章'
        verbose_name_plural = '闯关奖章'
        constraints = [
            models.UniqueConstraint(fields=('campaign', 'student', 'code'), name='unique_challenge_badge'),
        ]
