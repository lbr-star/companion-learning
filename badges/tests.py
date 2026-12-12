import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from accounts.models import AccountProfile
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass

from .definitions import BASE_BADGE_CODES
from .models import BadgeAward
from .services import award_badge, award_inquisitive_badge, is_valid_learning_question


class BadgeSystemTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('badge_teacher', password='password')
        self.other_teacher = users.objects.create_user('other_badge_teacher', password='password')
        self.student = users.objects.create_user(
            'badge_student', password='password', first_name='奖章学生',
        )
        AccountProfile.objects.create(
            user=self.teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='BT001',
        )
        AccountProfile.objects.create(
            user=self.other_teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='BT002',
        )
        AccountProfile.objects.create(
            user=self.student, role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE, student_number='BS001',
        )
        self.learning_class = LearningClass.objects.create(
            code='BADGE-CLASS', name='奖章班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(
            code='BADGE-COURSE', name='奖章课程', teacher=self.teacher,
        )
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)

    def post_json(self, path, data):
        return self.client.post(path, json.dumps(data), content_type='application/json')

    def test_daily_award_is_idempotent_and_resets_next_day(self):
        today = timezone.localdate()
        first, created = award_badge(
            code='attendance_achiever', student=self.student, course=self.course,
            learning_class=self.learning_class, source_type='attendance', source_id='1',
        )
        repeated, repeated_created = award_badge(
            code='attendance_achiever', student=self.student, course=self.course,
            learning_class=self.learning_class, source_type='attendance', source_id='2',
        )
        tomorrow, tomorrow_created = award_badge(
            code='attendance_achiever', student=self.student, course=self.course,
            learning_class=self.learning_class, source_type='attendance', source_id='3',
            award_date=today + timedelta(days=1),
        )
        self.assertTrue(created)
        self.assertFalse(repeated_created)
        self.assertEqual(first.pk, repeated.pk)
        self.assertTrue(tomorrow_created)
        self.assertNotEqual(first.pk, tomorrow.pk)

    def test_class_overview_filters_awards_by_requested_date(self):
        today = timezone.localdate()
        requested_date = today - timedelta(days=1)
        award_badge(
            code='attendance_achiever', student=self.student, course=self.course,
            learning_class=self.learning_class, source_type='attendance', source_id='past',
            award_date=requested_date,
        )
        award_badge(
            code='preview_pioneer', student=self.student, course=self.course,
            learning_class=self.learning_class, source_type='preview', source_id='today',
            award_date=today,
        )

        self.client.force_login(self.teacher)
        overview = self.client.get(
            f'/api/v1/badges/class-overview/?class_id={self.learning_class.pk}'
            f'&date={requested_date.isoformat()}'
        )

        self.assertEqual(overview.status_code, 200, overview.content)
        data = overview.json()['data']
        self.assertEqual(data['date'], requested_date.isoformat())
        self.assertEqual(data['rows'][0]['today_count'], 1)
        self.assertEqual(data['rows'][0]['today_awards'][0]['code'], 'attendance_achiever')
        self.assertEqual(data['rows'][0]['total_count'], 2)

    def test_relaxed_question_rule_keeps_only_basic_anti_spam(self):
        self.assertTrue(is_valid_learning_question('这个步骤为什么这样处理？'))
        self.assertTrue(is_valid_learning_question('What is AI?'))
        self.assertFalse(is_valid_learning_question('你好！！！'))
        self.assertFalse(is_valid_learning_question('？？？'))
        self.assertFalse(is_valid_learning_question('不会'))

        award, created = award_inquisitive_badge(
            student=self.student, course=self.course,
            question='这个步骤为什么这样处理？', source_type='test_question', source_id='q1',
        )
        self.assertTrue(created)
        self.assertEqual(award.learning_class, self.learning_class)
        repeated, repeated_created = award_inquisitive_badge(
            student=self.student, course=self.course,
            question='另一个符合条件的问题是什么？', source_type='test_question', source_id='q2',
        )
        self.assertFalse(repeated_created)
        self.assertEqual(repeated.pk, award.pk)

    def test_seven_base_badges_unlock_companion_star(self):
        for code in BASE_BADGE_CODES:
            award_badge(
                code=code, student=self.student, course=self.course,
                learning_class=self.learning_class, source_type='test', source_id=code,
            )
        self.assertTrue(BadgeAward.objects.filter(
            student=self.student, course=self.course,
            code='learning_companion_star', status=BadgeAward.Status.ACTIVE,
        ).exists())

    def test_student_overview_and_teacher_manual_audit(self):
        self.client.force_login(self.teacher)
        response = self.post_json('/api/v1/badges/manual-award/', {
            'student_id': self.student.pk,
            'class_id': self.learning_class.pk,
            'course_id': self.course.pk,
            'code': 'inquisitive_learner',
            'reason': '课堂提出有效问题',
        })
        self.assertEqual(response.status_code, 200, response.content)
        award_id = response.json()['data']['award']['id']

        overview = self.client.get(
            f'/api/v1/badges/class-overview/?class_id={self.learning_class.pk}'
        )
        self.assertEqual(overview.status_code, 200, overview.content)
        self.assertEqual(overview.json()['data']['rows'][0]['today_count'], 1)

        revoked = self.post_json(f'/api/v1/badges/awards/{award_id}/revoke/', {
            'reason': '教师复核后发现记录有误',
        })
        self.assertEqual(revoked.status_code, 200, revoked.content)
        self.assertEqual(BadgeAward.objects.get(pk=award_id).status, BadgeAward.Status.REVOKED)

        self.client.force_login(self.student)
        mine = self.client.get('/api/v1/badges/me/')
        self.assertEqual(mine.status_code, 200, mine.content)
        self.assertEqual(mine.json()['data']['total_count'], 0)

    def test_other_teacher_cannot_view_or_award(self):
        self.client.force_login(self.other_teacher)
        overview = self.client.get(
            f'/api/v1/badges/class-overview/?class_id={self.learning_class.pk}'
        )
        self.assertEqual(overview.status_code, 404)
        awarded = self.post_json('/api/v1/badges/manual-award/', {
            'student_id': self.student.pk, 'class_id': self.learning_class.pk,
            'course_id': self.course.pk, 'code': 'inquisitive_learner', 'reason': '越权发放',
        })
        self.assertEqual(awarded.status_code, 404)

