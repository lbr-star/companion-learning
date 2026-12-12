from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from classes.models import LearningClass


class Course(models.Model):
    code = models.CharField('课程编号', max_length=32, unique=True)
    name = models.CharField('课程名称', max_length=120)
    description = models.TextField('课程简介', blank=True)
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name='授课教师',
        on_delete=models.PROTECT,
        related_name='taught_courses',
    )
    learning_classes = models.ManyToManyField(
        LearningClass,
        verbose_name='授课班级',
        through='CourseClass',
        related_name='courses',
    )
    is_active = models.BooleanField('启用', default=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '课程'
        verbose_name_plural = '课程'
        ordering = ('code',)

    def __str__(self):
        return f'{self.name}（{self.code}）'


class CourseClass(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='class_links')
    learning_class = models.ForeignKey(
        LearningClass,
        on_delete=models.CASCADE,
        related_name='course_links',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = '课程班级绑定'
        verbose_name_plural = '课程班级绑定'
        constraints = [
            models.UniqueConstraint(
                fields=('course', 'learning_class'),
                name='unique_course_learning_class',
            ),
        ]

    def __str__(self):
        return f'{self.course} - {self.learning_class}'


class CourseSection(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='catalog_sections')
    title = models.CharField('一级目录名称', max_length=160)
    order = models.PositiveIntegerField('排序', default=1)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '课程一级目录'
        verbose_name_plural = '课程一级目录'
        ordering = ('course', 'order', 'id')

    def __str__(self):
        return f'{self.course.code} / {self.order}. {self.title}'


class CourseTask(models.Model):
    section = models.ForeignKey(CourseSection, on_delete=models.CASCADE, related_name='tasks')
    title = models.CharField('二级目录名称', max_length=160)
    order = models.PositiveIntegerField('排序', default=1)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '课程二级目录'
        verbose_name_plural = '课程二级目录'
        ordering = ('section', 'order', 'id')

    def __str__(self):
        return f'{self.section.course.code} / {self.section.order}.{self.order} {self.title}'


class KnowledgePoint(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='knowledge_points')
    task = models.ForeignKey(
        CourseTask,
        on_delete=models.CASCADE,
        related_name='knowledge_points',
        null=True,
        blank=True,
    )
    code = models.CharField('知识点编号', max_length=48)
    title = models.CharField('标题', max_length=160)
    content = models.TextField('正文', blank=True)
    order = models.PositiveIntegerField('排序', default=1)
    periods = models.PositiveSmallIntegerField(
        '课时数',
        default=2,
        validators=[MinValueValidator(1), MaxValueValidator(20)],
    )
    is_published = models.BooleanField('已发布', default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '知识点'
        verbose_name_plural = '知识点'
        ordering = ('course', 'order', 'id')
        constraints = [
            models.UniqueConstraint(fields=('course', 'code'), name='unique_course_knowledge_code'),
        ]

    def __str__(self):
        return f'{self.course.code} / {self.title}'
