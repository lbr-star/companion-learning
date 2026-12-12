import concurrent.futures
import json
import secrets
import statistics
import time
import urllib.error
import urllib.request

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections
from django.utils import timezone

from accounts.mini_services import issue_mini_token
from accounts.models import AccountProfile
from attendance.models import AttendanceRecord, AttendanceSession
from attendance.services import create_qr_token, start_attendance_session
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass


def percentile(values, percent):
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * percent)))
    return ordered[index]


class Command(BaseCommand):
    help = 'Run a temporary 40-student dynamic-QR burst through the deployed HTTP stack.'

    def add_arguments(self, parser):
        parser.add_argument('--base-url', default='http://127.0.0.1')
        parser.add_argument('--students', type=int, default=40)
        parser.add_argument('--p95-limit-ms', type=float, default=1500)

    def handle(self, *args, **options):
        count = options['students']
        if count < 1 or count > 100:
            raise CommandError('--students must be between 1 and 100')
        suffix = secrets.token_hex(5)
        prefix = f'qr_capacity_{suffix}'
        users = get_user_model()
        teacher = None
        student_ids = []
        session = None
        course = None
        learning_class = None
        results = []

        try:
            teacher = users.objects.create_user(username=f'{prefix}_teacher')
            teacher.set_unusable_password()
            teacher.save(update_fields=('password',))
            AccountProfile.objects.create(
                user=teacher, role=AccountProfile.Role.TEACHER,
                status=AccountProfile.Status.ACTIVE, teacher_number=f'QRT{suffix}',
            )
            learning_class = LearningClass.objects.create(
                code=f'QRC{suffix}', name='二维码容量验收临时班',
                academic_year='2026-2027', owner=teacher,
            )
            course = Course.objects.create(
                code=f'QR{suffix}', name='二维码容量验收临时课程', teacher=teacher,
            )
            CourseClass.objects.create(course=course, learning_class=learning_class)

            students = []
            for index in range(1, count + 1):
                student = users.objects.create(username=f'{prefix}_student_{index:03d}')
                student.set_unusable_password()
                student.save(update_fields=('password',))
                students.append(student)
            student_ids = [student.pk for student in students]
            AccountProfile.objects.bulk_create([
                AccountProfile(
                    user=student, role=AccountProfile.Role.STUDENT,
                    status=AccountProfile.Status.ACTIVE,
                    student_number=f'QRS{suffix}{index:03d}',
                )
                for index, student in enumerate(students, start=1)
            ])
            Enrollment.objects.bulk_create([
                Enrollment(learning_class=learning_class, student=student) for student in students
            ])
            session = AttendanceSession.objects.create(
                course=course, learning_class=learning_class,
                title='40人动态二维码容量验收', starts_at=timezone.now(),
                ends_at=timezone.now() + timezone.timedelta(minutes=10), created_by=teacher,
            )
            session = start_attendance_session(session=session)
            qr_token, _expires_at = create_qr_token(session)
            bearer_tokens = [issue_mini_token(student)[0] for student in students]
            close_old_connections()

            endpoint = options['base_url'].rstrip('/') + '/api/v1/mini/attendance/check-in/'

            def check_in(token):
                body = json.dumps({'qr_token': qr_token}).encode('utf-8')
                request = urllib.request.Request(
                    endpoint, data=body, method='POST',
                    headers={
                        'Content-Type': 'application/json',
                        'Accept': 'application/json',
                        'Authorization': f'Bearer {token}',
                    },
                )
                started = time.perf_counter()
                try:
                    with urllib.request.urlopen(request, timeout=15) as response:
                        payload = json.loads(response.read().decode('utf-8'))
                        return response.status, payload, (time.perf_counter() - started) * 1000
                except urllib.error.HTTPError as exc:
                    raw = exc.read().decode('utf-8', errors='replace')
                    try:
                        payload = json.loads(raw)
                    except json.JSONDecodeError:
                        payload = {'error': {'code': 'non_json_error'}}
                    return exc.code, payload, (time.perf_counter() - started) * 1000
                except (urllib.error.URLError, TimeoutError, OSError) as exc:
                    return 0, {'error': {'code': 'network_error', 'message': str(exc)}}, (
                        time.perf_counter() - started
                    ) * 1000

            with concurrent.futures.ThreadPoolExecutor(max_workers=count) as pool:
                results = list(pool.map(check_in, bearer_tokens))

            latencies = [item[2] for item in results]
            failures = [
                {'status': status, 'code': payload.get('error', {}).get('code', 'unknown')}
                for status, payload, _latency in results if status != 200
            ]
            recorded = AttendanceRecord.objects.filter(
                session=session, check_in_channel=AttendanceRecord.Channel.MINI_QR,
            ).count()
            report = {
                'students': count,
                'successful_requests': count - len(failures),
                'records': recorded,
                'p50_ms': round(statistics.median(latencies), 1),
                'p95_ms': round(percentile(latencies, 0.95), 1),
                'max_ms': round(max(latencies), 1),
                'error_rate_percent': round(len(failures) * 100 / count, 2),
                'failures': failures[:10],
            }
            self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
            if failures or recorded != count or report['p95_ms'] > options['p95_limit_ms']:
                raise CommandError('Dynamic-QR capacity acceptance failed')
            self.stdout.write(self.style.SUCCESS('Dynamic-QR capacity acceptance passed.'))
        finally:
            close_old_connections()
            if session:
                AttendanceSession.objects.filter(pk=session.pk).delete()
            if course:
                Course.objects.filter(pk=course.pk).delete()
            if learning_class:
                LearningClass.objects.filter(pk=learning_class.pk).delete()
            users.objects.filter(username__startswith=prefix).delete()
            self.stdout.write('Temporary capacity-test data cleaned up.')
