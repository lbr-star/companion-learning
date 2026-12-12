import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from accounts.models import AccountProfile
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass, KnowledgePoint
from .models import (
    AttendanceBadgeAward, AttendanceCareDelivery, AttendanceRecord,
    AttendanceSession, LeaveRequest,
)
from accounts.mini_services import issue_mini_token


class AttendanceLifecycleApiTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('attendance_teacher', password='test-password')
        self.other_teacher = users.objects.create_user('other_attendance_teacher', password='test-password')
        self.student = users.objects.create_user('attendance_student', password='test-password', first_name='考勤学生')
        self.other_student = users.objects.create_user('other_attendance_student', password='test-password')
        for index, teacher in enumerate((self.teacher, self.other_teacher), start=1):
            AccountProfile.objects.create(
                user=teacher, role=AccountProfile.Role.TEACHER,
                status=AccountProfile.Status.ACTIVE, teacher_number=f'AT{index:03}',
            )
        for index, student in enumerate((self.student, self.other_student), start=1):
            AccountProfile.objects.create(
                user=student, role=AccountProfile.Role.STUDENT,
                status=AccountProfile.Status.ACTIVE, student_number=f'AS{index:03}',
            )
        self.learning_class = LearningClass.objects.create(
            code='ACLS1', name='考勤班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(code='A101', name='考勤课程', teacher=self.teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        self.point = KnowledgePoint.objects.create(
            course=self.course, code='1.1.1', title='课堂核心知识',
            content='理解课堂核心概念并完成示例。', is_published=True,
        )

    def post_json(self, path, data=None):
        return self.client.post(path, json.dumps(data or {}), content_type='application/json')

    def patch_json(self, path, data):
        return self.client.patch(path, json.dumps(data), content_type='application/json')

    def create_session(self, status='open', starts_at=None, ends_at=None, grace_minutes=10,
                       knowledge_point_ids=None, care_message=''):
        now = timezone.now()
        self.client.force_login(self.teacher)
        response = self.post_json('/api/v1/attendance/sessions/', {
            'course': self.course.id,
            'learning_class': self.learning_class.id,
            'title': '第一节课考勤',
            'starts_at': (starts_at or now - timedelta(minutes=2)).isoformat(),
            'ends_at': (ends_at or now + timedelta(minutes=30)).isoformat(),
            'grace_minutes': grace_minutes,
            'knowledge_point_ids': knowledge_point_ids or [],
            'care_message': care_message,
            'status': status,
        })
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()['data']['id']

    def test_teacher_creates_student_checks_in_and_close_settles_absence(self):
        session_id = self.create_session()
        Enrollment.objects.create(learning_class=self.learning_class, student=self.other_student)

        self.client.force_login(self.student)
        check_in = self.post_json(f'/api/v1/attendance/sessions/{session_id}/check-in/')
        self.assertEqual(check_in.status_code, 200)
        self.assertEqual(check_in.json()['data']['status'], AttendanceRecord.Status.PRESENT)
        self.assertEqual(check_in.json()['data']['badge_award']['title'], '出勤小达人')
        self.assertIsNone(check_in.json()['data']['care_delivery'])
        repeated = self.post_json(f'/api/v1/attendance/sessions/{session_id}/check-in/')
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(AttendanceRecord.objects.filter(session_id=session_id).count(), 1)
        self.assertEqual(AttendanceBadgeAward.objects.filter(session_id=session_id).count(), 1)

        self.client.force_login(self.teacher)
        closed = self.client.delete(f'/api/v1/attendance/sessions/{session_id}/')
        self.assertEqual(closed.status_code, 200)
        self.assertEqual(
            AttendanceRecord.objects.get(session_id=session_id, student=self.other_student).status,
            AttendanceRecord.Status.ABSENT,
        )
        roster = self.client.get(f'/api/v1/attendance/sessions/{session_id}/roster/')
        self.assertEqual(roster.status_code, 200)
        self.assertEqual(roster.json()['data']['student_count'], 2)
        self.assertEqual(roster.json()['data']['absent_count'], 1)

    def test_late_check_in_receives_teacher_care_and_knowledge_snapshot(self):
        now = timezone.now()
        session_id = self.create_session(
            starts_at=now - timedelta(minutes=16), ends_at=now + timedelta(minutes=30),
            grace_minutes=15, knowledge_point_ids=[self.point.id],
            care_message='别着急，请先掌握本节课核心知识。',
        )
        self.client.force_login(self.student)
        response = self.post_json(f'/api/v1/attendance/sessions/{session_id}/check-in/')
        self.assertEqual(response.status_code, 200, response.content)
        record = response.json()['data']
        self.assertEqual(record['status'], AttendanceRecord.Status.LATE)
        self.assertIsNone(record['badge_award'])
        self.assertEqual(record['care_delivery']['message'], '别着急，请先掌握本节课核心知识。')
        self.assertEqual(
            record['care_delivery']['knowledge_points_snapshot'][0]['title'],
            '课堂核心知识',
        )
        self.assertEqual(AttendanceCareDelivery.objects.filter(session_id=session_id).count(), 1)

        self.point.title = '修改后的知识点'
        self.point.save(update_fields=('title', 'updated_at'))
        session = self.client.get('/api/v1/attendance/sessions/?page_size=100').json()['data']['items'][0]
        self.assertEqual(
            session['my_record']['care_delivery']['knowledge_points_snapshot'][0]['title'],
            '课堂核心知识',
        )

    def test_teacher_cannot_select_knowledge_point_from_another_course(self):
        other_course = Course.objects.create(code='A102', name='其他课程', teacher=self.teacher)
        CourseClass.objects.create(course=other_course, learning_class=self.learning_class)
        other_point = KnowledgePoint.objects.create(
            course=other_course, code='1.1.1', title='其他知识点', is_published=True,
        )
        now = timezone.now()
        self.client.force_login(self.teacher)
        response = self.post_json('/api/v1/attendance/sessions/', {
            'course': self.course.id,
            'learning_class': self.learning_class.id,
            'title': '错误知识点配置',
            'starts_at': now.isoformat(),
            'ends_at': (now + timedelta(minutes=45)).isoformat(),
            'grace_minutes': 15,
            'knowledge_point_ids': [other_point.id],
            'care_message': '测试',
            'status': 'draft',
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn('knowledge_point_ids', response.json()['error']['details'])

    def test_leave_request_approval_creates_leave_record(self):
        session_id = self.create_session()
        self.client.force_login(self.student)
        leave = self.post_json('/api/v1/attendance/leaves/', {
            'session_id': session_id,
            'reason': '参加校级比赛',
        })
        self.assertEqual(leave.status_code, 201)
        leave_id = leave.json()['data']['id']

        self.client.force_login(self.teacher)
        approved = self.patch_json(f'/api/v1/attendance/leaves/{leave_id}/review/', {
            'status': 'approved', 'review_note': '已核实',
        })
        self.assertEqual(approved.status_code, 200)
        record = AttendanceRecord.objects.get(session_id=session_id, student=self.student)
        self.assertEqual(record.status, AttendanceRecord.Status.LEAVE)
        self.assertEqual(record.source, AttendanceRecord.Source.LEAVE)

        self.client.force_login(self.student)
        blocked = self.post_json(f'/api/v1/attendance/sessions/{session_id}/check-in/')
        self.assertEqual(blocked.status_code, 409)

    def test_teacher_can_correct_record_and_outsiders_are_denied(self):
        session_id = self.create_session()
        self.client.force_login(self.teacher)
        corrected = self.patch_json(
            f'/api/v1/attendance/sessions/{session_id}/records/{self.student.id}/',
            {'status': 'late', 'note': '教师核验后补记'},
        )
        self.assertEqual(corrected.status_code, 200)
        self.assertEqual(corrected.json()['data']['source'], AttendanceRecord.Source.TEACHER)

        self.client.force_login(self.other_teacher)
        denied = self.patch_json(
            f'/api/v1/attendance/sessions/{session_id}/records/{self.student.id}/',
            {'status': 'present'},
        )
        self.assertEqual(denied.status_code, 404)

        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get('/api/v1/attendance/sessions/').json()['data']['count'], 0)
        self.assertEqual(
            self.post_json(f'/api/v1/attendance/sessions/{session_id}/check-in/').status_code,
            404,
        )

    def test_invalid_time_range_and_closed_leave_review(self):
        now = timezone.now()
        self.client.force_login(self.teacher)
        invalid = self.post_json('/api/v1/attendance/sessions/', {
            'course': self.course.id,
            'learning_class': self.learning_class.id,
            'title': '错误时间',
            'starts_at': (now + timedelta(hours=1)).isoformat(),
            'ends_at': now.isoformat(),
            'grace_minutes': 10,
            'status': 'draft',
        })
        self.assertEqual(invalid.status_code, 400)

        session_id = self.create_session()
        self.client.force_login(self.student)
        leave = self.post_json('/api/v1/attendance/leaves/', {
            'session_id': session_id, 'reason': '身体不适',
        })
        leave_id = leave.json()['data']['id']
        self.client.force_login(self.teacher)
        self.client.delete(f'/api/v1/attendance/sessions/{session_id}/')
        review = self.patch_json(
            f'/api/v1/attendance/leaves/{leave_id}/review/', {'status': 'approved'},
        )
        self.assertEqual(review.status_code, 409)
        self.assertEqual(LeaveRequest.objects.get(pk=leave_id).status, LeaveRequest.Status.PENDING)

    def test_teacher_starts_class_and_student_scans_dynamic_qr(self):
        session_id = self.create_session(status='draft')
        self.client.force_login(self.teacher)
        started = self.post_json(f'/api/v1/attendance/sessions/{session_id}/start/')
        self.assertEqual(started.status_code, 200, started.content)
        self.assertEqual(started.json()['data']['status'], 'open')
        qr = self.client.get(f'/api/v1/attendance/sessions/{session_id}/qr/')
        self.assertEqual(qr.status_code, 200)

        token, _mini_session = issue_mini_token(self.student)
        self.client.logout()
        checked = self.client.post(
            '/api/v1/mini/attendance/check-in/',
            json.dumps({'qr_token': qr.json()['data']['qr_token']}),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertEqual(checked.status_code, 200, checked.content)
        self.assertEqual(checked.json()['data']['check_in_channel'], 'mini_qr')
        repeated = self.client.post(
            '/api/v1/mini/attendance/check-in/',
            json.dumps({'qr_token': qr.json()['data']['qr_token']}),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(AttendanceRecord.objects.filter(session_id=session_id).count(), 1)

    def test_closed_class_invalidates_issued_qr(self):
        session_id = self.create_session(status='draft')
        self.client.force_login(self.teacher)
        self.post_json(f'/api/v1/attendance/sessions/{session_id}/start/')
        qr_token = self.client.get(
            f'/api/v1/attendance/sessions/{session_id}/qr/',
        ).json()['data']['qr_token']
        self.client.delete(f'/api/v1/attendance/sessions/{session_id}/')

        token, _mini_session = issue_mini_token(self.student)
        self.client.logout()
        response = self.client.post(
            '/api/v1/mini/attendance/check-in/',
            json.dumps({'qr_token': qr_token}),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertEqual(response.status_code, 409)

