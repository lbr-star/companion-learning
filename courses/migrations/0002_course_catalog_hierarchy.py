import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


def migrate_existing_points(apps, schema_editor):
    Course = apps.get_model('courses', 'Course')
    CourseSection = apps.get_model('courses', 'CourseSection')
    CourseTask = apps.get_model('courses', 'CourseTask')
    KnowledgePoint = apps.get_model('courses', 'KnowledgePoint')

    for course in Course.objects.iterator():
        points = list(
            KnowledgePoint.objects.filter(course=course).order_by('order', 'id')
        )
        if not points:
            continue
        section = CourseSection.objects.create(
            course=course,
            title='原有课程内容',
            order=1,
        )
        task = CourseTask.objects.create(
            section=section,
            title='原有知识点',
            order=1,
        )
        for point in points:
            point.code = f'__catalog_tmp_{point.id}'
            point.save(update_fields=['code'])
        for index, point in enumerate(points, start=1):
            point.task = task
            point.order = index
            point.code = f'1.1.{index}'
            point.save(update_fields=['task', 'order', 'code'])


class Migration(migrations.Migration):
    dependencies = [
        ('courses', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='CourseSection',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=160, verbose_name='一级目录名称')),
                ('order', models.PositiveIntegerField(default=1, verbose_name='排序')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='更新时间')),
                ('course', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='catalog_sections', to='courses.course')),
            ],
            options={
                'verbose_name': '课程一级目录',
                'verbose_name_plural': '课程一级目录',
                'ordering': ('course', 'order', 'id'),
            },
        ),
        migrations.CreateModel(
            name='CourseTask',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=160, verbose_name='二级目录名称')),
                ('order', models.PositiveIntegerField(default=1, verbose_name='排序')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='更新时间')),
                ('section', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='tasks', to='courses.coursesection')),
            ],
            options={
                'verbose_name': '课程二级目录',
                'verbose_name_plural': '课程二级目录',
                'ordering': ('section', 'order', 'id'),
            },
        ),
        migrations.AddField(
            model_name='knowledgepoint',
            name='periods',
            field=models.PositiveSmallIntegerField(default=2, validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(20)], verbose_name='课时数'),
        ),
        migrations.AddField(
            model_name='knowledgepoint',
            name='task',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='knowledge_points', to='courses.coursetask'),
        ),
        migrations.AlterField(
            model_name='knowledgepoint',
            name='order',
            field=models.PositiveIntegerField(default=1, verbose_name='排序'),
        ),
        migrations.RunPython(migrate_existing_points, migrations.RunPython.noop),
    ]
