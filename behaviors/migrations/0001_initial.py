import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('classes', '0001_initial'),
        ('courses', '0002_course_catalog_hierarchy'),
    ]
    operations = [
        migrations.CreateModel(
            name='BehaviorEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('event_id', models.UUIDField(default=uuid.uuid4, editable=False, unique=True, verbose_name='行为事件ID')),
                ('idempotency_key', models.CharField(max_length=220, unique=True, verbose_name='幂等键')),
                ('actor_role', models.CharField(choices=[('student', '学生'), ('teacher', '教师'), ('admin', '管理员'), ('system', '系统')], max_length=16, verbose_name='主体类型')),
                ('actor_name_snapshot', models.CharField(blank=True, max_length=160, verbose_name='行为人姓名快照')),
                ('actor_number_snapshot', models.CharField(blank=True, max_length=64, verbose_name='行为人编号快照')),
                ('student_name_snapshot', models.CharField(blank=True, max_length=160, verbose_name='学生姓名快照')),
                ('student_number_snapshot', models.CharField(blank=True, max_length=64, verbose_name='学生学号快照')),
                ('course_code_snapshot', models.CharField(blank=True, max_length=32, verbose_name='课程编号快照')),
                ('course_name_snapshot', models.CharField(blank=True, max_length=120, verbose_name='课程名称快照')),
                ('class_code_snapshot', models.CharField(blank=True, max_length=32, verbose_name='班级编号快照')),
                ('class_name_snapshot', models.CharField(blank=True, max_length=100, verbose_name='班级名称快照')),
                ('knowledge_point_code_snapshot', models.CharField(blank=True, max_length=48, verbose_name='知识点编号快照')),
                ('knowledge_point_title_snapshot', models.CharField(blank=True, max_length=160, verbose_name='知识点名称快照')),
                ('task_type', models.CharField(blank=True, max_length=40, verbose_name='任务类型')),
                ('task_id', models.CharField(blank=True, max_length=64, verbose_name='来源任务ID')),
                ('task_title', models.CharField(blank=True, max_length=200, verbose_name='任务名称快照')),
                ('behavior_type', models.CharField(max_length=64, verbose_name='行为类型')),
                ('behavior_label', models.CharField(max_length=120, verbose_name='行为名称')),
                ('result_status', models.CharField(blank=True, max_length=32, verbose_name='行为结果状态')),
                ('result_summary', models.CharField(blank=True, max_length=500, verbose_name='行为结果摘要')),
                ('score', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='分数')),
                ('progress', models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='完成度')),
                ('badge_title', models.CharField(blank=True, max_length=120, verbose_name='奖章')),
                ('source_app', models.CharField(max_length=40, verbose_name='来源模块')),
                ('source_model', models.CharField(max_length=80, verbose_name='来源模型')),
                ('source_id', models.CharField(max_length=64, verbose_name='来源记录ID')),
                ('metadata', models.JSONField(blank=True, default=dict, verbose_name='扩展数据')),
                ('occurred_at', models.DateTimeField(verbose_name='行为发生时间')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='事件入库时间')),
                ('actor', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='performed_behavior_events', to=settings.AUTH_USER_MODEL, verbose_name='行为主体')),
                ('course', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='behavior_events', to='courses.course', verbose_name='课程')),
                ('knowledge_point', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='behavior_events', to='courses.knowledgepoint', verbose_name='三级知识点')),
                ('learning_class', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='behavior_events', to='classes.learningclass', verbose_name='班级')),
                ('origin_event', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='derived_events', to='behaviors.behaviorevent', verbose_name='来源教师行为')),
                ('previous_event', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='next_events', to='behaviors.behaviorevent', verbose_name='上一条学生行为')),
                ('student', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='learning_behavior_events', to=settings.AUTH_USER_MODEL, verbose_name='关联学生')),
            ],
            options={'verbose_name': '行为事件', 'verbose_name_plural': '行为事件', 'ordering': ('-occurred_at', '-id')},
        ),
        migrations.AddIndex(model_name='behaviorevent', index=models.Index(fields=['actor_role', 'occurred_at'], name='beh_role_time')),
        migrations.AddIndex(model_name='behaviorevent', index=models.Index(fields=['student', 'occurred_at'], name='beh_student_time')),
        migrations.AddIndex(model_name='behaviorevent', index=models.Index(fields=['course', 'occurred_at'], name='beh_course_time')),
        migrations.AddIndex(model_name='behaviorevent', index=models.Index(fields=['learning_class', 'occurred_at'], name='beh_class_time')),
        migrations.AddIndex(model_name='behaviorevent', index=models.Index(fields=['behavior_type', 'occurred_at'], name='beh_type_time')),
        migrations.AddIndex(model_name='behaviorevent', index=models.Index(fields=['source_app', 'source_model', 'source_id'], name='beh_source')),
    ]
