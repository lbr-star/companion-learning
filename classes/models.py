from django.conf import settings
from django.db import models


class LearningClass(models.Model):
    code = models.CharField('班级编号', max_length=32, unique=True)
    name = models.CharField('班级名称', max_length=100)
    academic_year = models.CharField('学年', max_length=20)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name='负责教师',
        on_delete=models.PROTECT,
        related_name='owned_learning_classes',
    )
    is_active = models.BooleanField('启用', default=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '班级'
        verbose_name_plural = '班级'
        ordering = ('-academic_year', 'code')

    def __str__(self):
        return f'{self.name}（{self.code}）'


class Enrollment(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', '在读'
        INACTIVE = 'inactive', '已退出'

    learning_class = models.ForeignKey(
        LearningClass,
        verbose_name='班级',
        on_delete=models.CASCADE,
        related_name='enrollments',
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name='学生',
        on_delete=models.PROTECT,
        related_name='class_enrollments',
    )
    status = models.CharField('状态', max_length=16, choices=Status.choices, default=Status.ACTIVE)
    joined_at = models.DateTimeField('加入时间', auto_now_add=True)

    class Meta:
        verbose_name = '学生归属'
        verbose_name_plural = '学生归属'
        constraints = [
            models.UniqueConstraint(
                fields=('learning_class', 'student'),
                name='unique_student_learning_class',
            ),
        ]

    def __str__(self):
        return f'{self.student} - {self.learning_class}'
