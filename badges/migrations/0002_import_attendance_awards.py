from django.db import migrations
from django.utils import timezone


def import_attendance_awards(apps, schema_editor):
    LegacyAward = apps.get_model('attendance', 'AttendanceBadgeAward')
    BadgeAward = apps.get_model('badges', 'BadgeAward')
    for legacy in LegacyAward.objects.select_related('session').iterator():
        session = legacy.session
        award_date = timezone.localtime(legacy.awarded_at).date()
        dedupe_key = (
            f'daily:{legacy.student_id}:attendance_achiever:'
            f'{session.course_id}:{award_date.isoformat()}'
        )
        award, created = BadgeAward.objects.get_or_create(
            dedupe_key=dedupe_key,
            defaults={
                'student_id': legacy.student_id,
                'code': 'attendance_achiever',
                'title': '出勤小达人',
                'category': 'daily',
                'points': 5,
                'award_date': award_date,
                'learning_class_id': session.learning_class_id,
                'course_id': session.course_id,
                'source_type': 'attendance',
                'source_id': str(legacy.attendance_record_id),
                'source_label': '按时完成课堂签到',
                'evidence': {'legacy_award_id': legacy.pk, 'session_id': session.pk},
            },
        )
        if created:
            BadgeAward.objects.filter(pk=award.pk).update(awarded_at=legacy.awarded_at)


class Migration(migrations.Migration):
    dependencies = [
        ('attendance', '0003_caring_attendance'),
        ('badges', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(import_attendance_awards, migrations.RunPython.noop),
    ]

