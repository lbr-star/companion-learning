import json
import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import Client, override_settings
from django.utils import timezone

from accounts.mini_services import issue_mini_token
from accounts.models import AccountProfile, WechatIdentity
from attendance.models import AttendanceSession
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass
from homework.models import Assignment


class Command(BaseCommand):
    help = 'Run a rollback-only mini-program API smoke test against the configured database.'

    def request_json(self, client, method, path, payload=None, **headers):
        request = getattr(client, method.lower())
        kwargs = headers
        if payload is not None:
            kwargs.update(data=json.dumps(payload), content_type='application/json')
        response = request(path, **kwargs)
        if response.status_code < 200 or response.status_code >= 300:
            raise CommandError(
                f'{method} {path} failed: HTTP {response.status_code} {response.content[:500]!r}'
            )
        body = response.json()
        if not body.get('success'):
            raise CommandError(f'{method} {path} returned unsuccessful response')
        return body.get('data', {})

    def handle(self, *args, **options):
        suffix = secrets.token_hex(5)
        now = timezone.now()
        users = get_user_model()
        checks = []

        with override_settings(ALLOWED_HOSTS=['testserver']):
            with transaction.atomic():
                teacher = users.objects.create_user(
                    username=f'smoke_teacher_{suffix}', password='Smoke-test-password-2026',
                )
                student = users.objects.create_user(
                    username=f'smoke_student_{suffix}', password='Smoke-test-password-2026',
                    first_name='小程序冒烟学生',
                )
                AccountProfile.objects.create(
                    user=teacher, role=AccountProfile.Role.TEACHER,
                    status=AccountProfile.Status.ACTIVE, teacher_number=f'ST{suffix}',
                )
                AccountProfile.objects.create(
                    user=student, role=AccountProfile.Role.STUDENT,
                    status=AccountProfile.Status.ACTIVE, student_number=f'SS{suffix}',
                )
                learning_class = LearningClass.objects.create(
                    code=f'SC{suffix}', name='小程序冒烟班', academic_year='2026-2027', owner=teacher,
                )
                Enrollment.objects.create(learning_class=learning_class, student=student)
                course = Course.objects.create(
                    code=f'SMK{suffix}', name='小程序冒烟课程', teacher=teacher,
                )
                CourseClass.objects.create(course=course, learning_class=learning_class)
                identity = WechatIdentity.objects.create(
                    user=student, appid='smoke-appid', openid=f'smoke-openid-{suffix}',
                )
                attendance = AttendanceSession.objects.create(
                    course=course, learning_class=learning_class, title='动态二维码签到冒烟测试',
                    starts_at=now, ends_at=now + timedelta(minutes=30),
                    status=AttendanceSession.Status.DRAFT, created_by=teacher,
                )
                assignment = Assignment.objects.create(
                    course=course, learning_class=learning_class, title='作业提交冒烟测试',
                    description='验证小程序文本作业提交', due_at=now + timedelta(days=1),
                    status=Assignment.Status.PUBLISHED, created_by=teacher,
                )

                teacher_client = Client()
                teacher_client.force_login(teacher)
                started = self.request_json(
                    teacher_client, 'POST', f'/api/v1/attendance/sessions/{attendance.pk}/start/', {},
                )
                checks.append(started.get('status') == 'open')
                qr = self.request_json(
                    teacher_client, 'GET', f'/api/v1/attendance/sessions/{attendance.pk}/qr/',
                )

                raw_token, _mini_session = issue_mini_token(student)
                bearer = {'HTTP_AUTHORIZATION': f'Bearer {raw_token}'}
                mini_client = Client()
                me = self.request_json(mini_client, 'GET', '/api/v1/mini/me/', **bearer)
                checks.append(me.get('id') == student.pk and me.get('role') == 'student')
                record = self.request_json(
                    mini_client, 'POST', '/api/v1/mini/attendance/check-in/',
                    {'qr_token': qr['qr_token']}, **bearer,
                )
                checks.append(record.get('check_in_channel') == 'mini_qr')
                self.request_json(
                    teacher_client, 'DELETE', f'/api/v1/attendance/sessions/{attendance.pk}/',
                )
                leave_session = AttendanceSession.objects.create(
                    course=course, learning_class=learning_class, title='请假冒烟测试',
                    starts_at=now - timedelta(minutes=1), ends_at=now + timedelta(minutes=30),
                    status=AttendanceSession.Status.OPEN, created_by=teacher,
                )
                attendance_page = self.request_json(
                    mini_client, 'GET', '/api/v1/attendance/sessions/?page_size=100', **bearer,
                )
                checks.append(any(item['id'] == attendance.pk for item in attendance_page['items']))
                leave = self.request_json(
                    mini_client, 'POST', '/api/v1/attendance/leaves/',
                    {'session_id': leave_session.pk, 'reason': '冒烟测试请假'}, **bearer,
                )
                checks.append(leave.get('status') == 'pending')
                assignment_page = self.request_json(
                    mini_client, 'GET', '/api/v1/assignments/?page_size=100', **bearer,
                )
                checks.append(any(item['id'] == assignment.pk for item in assignment_page['items']))
                submission = self.request_json(
                    mini_client, 'POST', f'/api/v1/assignments/{assignment.pk}/submit/',
                    {'content': '小程序冒烟测试答案'}, **bearer,
                )
                checks.append(submission.get('status') == 'submitted')
                binding = self.request_json(
                    teacher_client, 'GET', f'/api/v1/students/{student.pk}/wechat-binding/',
                )
                checks.append(binding.get('bound') is True and identity.pk is not None)
                students_page = self.request_json(
                    teacher_client, 'GET', '/api/v1/students/?page_size=100',
                )
                student_row = next(item for item in students_page['items'] if item['id'] == student.pk)
                checks.append(student_row.get('wechat_bound') is True)
                self.request_json(
                    teacher_client, 'DELETE', f'/api/v1/students/{student.pk}/wechat-binding/',
                )
                revoked = mini_client.get('/api/v1/mini/me/', **bearer)
                checks.append(revoked.status_code == 401)

                if not all(checks):
                    raise CommandError(f'Mini-program smoke assertions failed: {checks}')
                transaction.set_rollback(True)

        self.stdout.write(self.style.SUCCESS(
            f'Mini-program smoke test passed ({len(checks)} checks); all temporary data rolled back.'
        ))
