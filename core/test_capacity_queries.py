from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from accounts.models import AccountProfile
from attendance.models import AttendanceRecord, AttendanceSession
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass
from homework.models import Assignment, Submission
from practice.models import Attempt, Practice, Question
from evaluation.models import EvaluationCycle, EvaluationCycleDimension


class StudentListQueryBudgetTests(TestCase):
    """List query counts must remain bounded as a page grows to 20 records."""

    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.teacher = users.objects.create_user('query_teacher', password='test-password')
        cls.student = users.objects.create_user('query_student', password='test-password')
        AccountProfile.objects.create(
            user=cls.teacher, role='teacher', status='active', teacher_number='QUERY-T',
        )
        AccountProfile.objects.create(
            user=cls.student, role='student', status='active', student_number='QUERY-S',
        )
        cls.learning_class = LearningClass.objects.create(
            code='QUERY-CLASS', name='查询预算班', academic_year='2026-2027', owner=cls.teacher,
        )
        Enrollment.objects.create(learning_class=cls.learning_class, student=cls.student)
        cls.course = Course.objects.create(code='QUERY-COURSE', name='查询预算课', teacher=cls.teacher)
        CourseClass.objects.create(course=cls.course, learning_class=cls.learning_class)
        extra_courses = Course.objects.bulk_create([
            Course(code=f'QUERY-{index:02d}', name=f'查询课程 {index:02d}', teacher=cls.teacher)
            for index in range(1, 20)
        ])
        CourseClass.objects.bulk_create([
            CourseClass(course=course, learning_class=cls.learning_class)
            for course in extra_courses
        ])

        extra_students = [
            users(username=f'query_student_{index:02d}', first_name=f'查询学生 {index:02d}')
            for index in range(1, 20)
        ]
        for student in extra_students:
            student.set_unusable_password()
        users.objects.bulk_create(extra_students)
        AccountProfile.objects.bulk_create([
            AccountProfile(
                user=student, role='student', status='active',
                student_number=f'QUERY-S-{index:02d}',
            )
            for index, student in enumerate(extra_students, start=1)
        ])
        Enrollment.objects.bulk_create([
            Enrollment(learning_class=cls.learning_class, student=student)
            for student in extra_students
        ])

        assignments = Assignment.objects.bulk_create([
            Assignment(
                course=cls.course, learning_class=cls.learning_class, title=f'作业 {index}',
                description='容量查询', status='published', created_by=cls.teacher,
            )
            for index in range(20)
        ])
        Submission.objects.bulk_create([
            Submission(assignment=item, student=cls.student, content='答案')
            for item in assignments
        ])

        practices = Practice.objects.bulk_create([
            Practice(
                course=cls.course, learning_class=cls.learning_class, title=f'练习 {index}',
                status='published', created_by=cls.teacher,
            )
            for index in range(20)
        ])
        Question.objects.bulk_create([
            Question(
                practice=item, question_type='true_false', prompt='判断', options=['正确', '错误'],
                correct_answer='正确', points=10, order=1,
            )
            for item in practices
        ])
        Attempt.objects.bulk_create([
            Attempt(
                practice=item, student=cls.student, attempt_number=1,
                score=10, total_score=10, percentage=100, passed=True,
            )
            for item in practices
        ])

        now = timezone.now()
        sessions = AttendanceSession.objects.bulk_create([
            AttendanceSession(
                course=cls.course, learning_class=cls.learning_class, title=f'考勤 {index}',
                starts_at=now, ends_at=now + timezone.timedelta(hours=1),
                status='open', created_by=cls.teacher,
            )
            for index in range(20)
        ])
        AttendanceRecord.objects.bulk_create([
            AttendanceRecord(session=item, student=cls.student, status='present', source='self')
            for item in sessions
        ])
        cls.evaluation_cycle = EvaluationCycle.objects.create(
            course=cls.course, learning_class=cls.learning_class,
            title='查询预算评价周期', starts_at=now,
            ends_at=now + timezone.timedelta(days=7), status='open',
            created_by=cls.teacher,
        )
        EvaluationCycleDimension.objects.bulk_create([
            EvaluationCycleDimension(
                cycle=cls.evaluation_cycle, name=name, weight=weight,
                max_score=100, order=index,
            )
            for index, (name, weight) in enumerate((
                ('学习态度', 20), ('知识掌握', 25), ('任务完成', 25),
                ('课堂参与', 15), ('进步情况', 15),
            ))
        ])

    def setUp(self):
        self.client.force_login(self.student)

    def assert_query_budget(self, url, maximum):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.json()['data']['items']), 20)
        self.assertLessEqual(
            len(queries), maximum,
            '\n'.join(query['sql'] for query in queries.captured_queries),
        )

    def test_assignment_list_has_bounded_queries(self):
        self.assert_query_budget('/api/v1/assignments/', 10)

    def test_practice_list_has_bounded_queries(self):
        self.assert_query_budget('/api/v1/practices/', 10)

    def test_attendance_list_has_bounded_queries(self):
        self.assert_query_budget('/api/v1/attendance/sessions/', 12)

    def test_course_list_has_bounded_queries(self):
        self.assert_query_budget('/api/v1/courses/', 10)

    def test_student_list_has_bounded_queries(self):
        self.client.force_login(self.teacher)
        self.assert_query_budget('/api/v1/students/', 10)

    def test_evaluation_dashboard_has_bounded_queries(self):
        self.client.force_login(self.teacher)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                f'/api/v1/evaluations/cycles/{self.evaluation_cycle.id}/dashboard/',
            )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.json()['data']['students']), 20)
        self.assertLessEqual(
            len(queries), 12,
            '\n'.join(query['sql'] for query in queries.captured_queries),
        )
