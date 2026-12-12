from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('attendance', '0002_attendancerecord_check_in_channel_and_more'),
        ('courses', '0002_course_catalog_hierarchy'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name='attendancesession',
            name='grace_minutes',
            field=models.PositiveSmallIntegerField(default=15, verbose_name='迟到宽限（分钟）'),
        ),
        migrations.AddField(
            model_name='attendancesession',
            name='care_message',
            field=models.TextField(blank=True, verbose_name='迟到关怀内容'),
        ),
        migrations.AddField(
            model_name='attendancesession',
            name='knowledge_points',
            field=models.ManyToManyField(
                blank=True, related_name='attendance_sessions',
                to='courses.knowledgepoint', verbose_name='本节课知识点',
            ),
        ),
        migrations.CreateModel(
            name='AttendanceBadgeAward',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(default='attendance_star', max_length=40, verbose_name='奖章代码')),
                ('title', models.CharField(default='出勤小达人', max_length=80, verbose_name='奖章名称')),
                ('awarded_at', models.DateTimeField(auto_now_add=True, verbose_name='发放时间')),
                ('attendance_record', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='badge_award', to='attendance.attendancerecord')),
                ('session', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='badge_awards', to='attendance.attendancesession')),
                ('student', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='attendance_badge_awards', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': '考勤奖章',
                'verbose_name_plural': '考勤奖章',
                'ordering': ('-awarded_at', '-id'),
            },
        ),
        migrations.CreateModel(
            name='AttendanceCareDelivery',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('message', models.TextField(blank=True, verbose_name='教师关怀内容')),
                ('knowledge_points_snapshot', models.JSONField(blank=True, default=list, verbose_name='知识点快照')),
                ('delivered_at', models.DateTimeField(auto_now_add=True, verbose_name='推送时间')),
                ('viewed_at', models.DateTimeField(blank=True, null=True, verbose_name='查看时间')),
                ('attendance_record', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='care_delivery', to='attendance.attendancerecord')),
                ('session', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='care_deliveries', to='attendance.attendancesession')),
                ('student', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='attendance_care_deliveries', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': '迟到关怀推送',
                'verbose_name_plural': '迟到关怀推送',
                'ordering': ('-delivered_at', '-id'),
            },
        ),
        migrations.AddConstraint(
            model_name='attendancebadgeaward',
            constraint=models.UniqueConstraint(fields=('session', 'student', 'code'), name='unique_attendance_badge_award'),
        ),
        migrations.AddIndex(
            model_name='attendancebadgeaward',
            index=models.Index(fields=['student', 'awarded_at'], name='att_badge_student_time'),
        ),
        migrations.AddIndex(
            model_name='attendancecaredelivery',
            index=models.Index(fields=['student', 'delivered_at'], name='att_care_student_time'),
        ),
    ]
