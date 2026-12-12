from django.conf import settings
from django.db import models

from courses.models import Course, KnowledgePoint
from practice.models import Attempt, Practice


class AIInteraction(models.Model):
    class Kind(models.TextChoices):
        COURSE_QA = 'course_qa', '课程知识问答'

    class Status(models.TextChoices):
        PENDING = 'pending', '处理中'
        SUCCEEDED = 'succeeded', '已完成'
        FAILED = 'failed', '失败'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='ai_interactions',
    )
    course = models.ForeignKey(
        Course, on_delete=models.PROTECT, null=True, blank=True, related_name='ai_interactions',
    )
    knowledge_point = models.ForeignKey(
        KnowledgePoint, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='ai_interactions',
    )
    kind = models.CharField('类型', max_length=32, choices=Kind.choices, default=Kind.COURSE_QA)
    status = models.CharField('状态', max_length=16, choices=Status.choices, default=Status.PENDING)
    provider = models.CharField('服务商', max_length=40, default='siliconflow')
    model_name = models.CharField('模型', max_length=160)
    question = models.TextField('脱敏问题')
    answer = models.TextField('回答', blank=True)
    citations = models.JSONField('引用依据', default=list, blank=True)
    prompt_tokens = models.PositiveIntegerField('输入 Token', null=True, blank=True)
    completion_tokens = models.PositiveIntegerField('输出 Token', null=True, blank=True)
    latency_ms = models.PositiveIntegerField('耗时（毫秒）', null=True, blank=True)
    provider_request_id = models.CharField('服务商请求 ID', max_length=120, blank=True)
    failure_code = models.CharField('失败代码', max_length=64, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    completed_at = models.DateTimeField('完成时间', null=True, blank=True)

    class Meta:
        verbose_name = 'AI 交互记录'
        verbose_name_plural = 'AI 交互记录'
        ordering = ('-created_at', '-id')
        indexes = [
            models.Index(fields=('user', 'created_at'), name='ai_user_created'),
            models.Index(fields=('course', 'status'), name='ai_course_status'),
        ]

    def __str__(self):
        return f'{self.user} / {self.course or "自由对话"} / {self.get_status_display()}'


class WrongQuestionTutoring(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', '生成中'
        SUCCEEDED = 'succeeded', '已完成'
        FAILED = 'failed', '失败'

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='wrong_question_tutoring_records',
    )
    attempt = models.OneToOneField(
        Attempt, on_delete=models.CASCADE, related_name='ai_tutoring',
    )
    practice = models.ForeignKey(
        Practice, on_delete=models.PROTECT, related_name='ai_tutoring_records',
    )
    course = models.ForeignKey(
        Course, on_delete=models.PROTECT, related_name='wrong_question_tutoring_records',
    )
    knowledge_point = models.ForeignKey(
        KnowledgePoint, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='wrong_question_tutoring_records',
    )
    status = models.CharField('状态', max_length=16, choices=Status.choices, default=Status.PENDING)
    provider = models.CharField('服务商', max_length=40)
    model_name = models.CharField('模型', max_length=160)
    wrong_question_count = models.PositiveSmallIntegerField('错题数', default=0)
    cause_analysis = models.TextField('错因分析', blank=True)
    recommended_points = models.JSONField('推荐知识点', default=list, blank=True)
    generated_exercises = models.JSONField('针对性练习', default=list, blank=True)
    review_advice = models.JSONField('复习建议', default=list, blank=True)
    citations = models.JSONField('引用依据', default=list, blank=True)
    prompt_tokens = models.PositiveIntegerField('输入 Token', null=True, blank=True)
    completion_tokens = models.PositiveIntegerField('输出 Token', null=True, blank=True)
    latency_ms = models.PositiveIntegerField('耗时（毫秒）', null=True, blank=True)
    provider_request_id = models.CharField('服务商请求 ID', max_length=120, blank=True)
    failure_code = models.CharField('失败代码', max_length=64, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)
    completed_at = models.DateTimeField('完成时间', null=True, blank=True)

    class Meta:
        verbose_name = 'AI 错题辅导'
        verbose_name_plural = 'AI 错题辅导'
        ordering = ('-created_at', '-id')
        indexes = [
            models.Index(fields=('student', 'created_at'), name='ai_tutor_student_created'),
            models.Index(fields=('course', 'status'), name='ai_tutor_course_status'),
        ]

    def __str__(self):
        return f'{self.student} / {self.practice} / {self.get_status_display()}'


class TutoringFollowUp(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', '处理中'
        SUCCEEDED = 'succeeded', '已完成'
        FAILED = 'failed', '失败'

    tutoring = models.ForeignKey(
        WrongQuestionTutoring, on_delete=models.CASCADE, related_name='follow_ups',
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='tutoring_follow_ups',
    )
    status = models.CharField('状态', max_length=16, choices=Status.choices, default=Status.PENDING)
    provider = models.CharField('服务商', max_length=40)
    model_name = models.CharField('模型', max_length=160)
    question = models.TextField('脱敏追问')
    answer = models.TextField('回答', blank=True)
    citations = models.JSONField('引用依据', default=list, blank=True)
    prompt_tokens = models.PositiveIntegerField('输入 Token', null=True, blank=True)
    completion_tokens = models.PositiveIntegerField('输出 Token', null=True, blank=True)
    latency_ms = models.PositiveIntegerField('耗时（毫秒）', null=True, blank=True)
    provider_request_id = models.CharField('服务商请求 ID', max_length=120, blank=True)
    failure_code = models.CharField('失败代码', max_length=64, blank=True)
    created_at = models.DateTimeField('提问时间', auto_now_add=True)
    completed_at = models.DateTimeField('完成时间', null=True, blank=True)

    class Meta:
        verbose_name = '错题辅导追问'
        verbose_name_plural = '错题辅导追问'
        ordering = ('created_at', 'id')
        indexes = [
            models.Index(fields=('tutoring', 'created_at'), name='ai_follow_tutor_created'),
            models.Index(fields=('student', 'created_at'), name='ai_follow_student_created'),
        ]

    def __str__(self):
        return f'{self.student} / {self.tutoring} / {self.get_status_display()}'
