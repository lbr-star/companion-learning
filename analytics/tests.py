import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from accounts.models import AccountProfile
from attendance.models import AttendanceRecord, AttendanceSession
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass
from challenge.models import ChallengeAttempt, ChallengeCampaign, ChallengeLevel
from evaluation.models import (
    EvaluationCycle, EvaluationDimension, EvaluationResult, EvaluationSubmission,
    StudentEvaluation,
)
from homework.models import Assignment, Submission
from practice.models import Attempt, Practice
from prestudy.models import PreviewRecord, PreviewTask


class AnalyticsOverviewApiTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.admin = users.objects.create_superuser('analytics_admin', password='test-password')
        self.teacher = users.objects.create_user('analytics_teacher', password='test-password')
        self.other_teacher = users.objects.create_user('other_teacher', password='test-password')
        self.student = users.objects.create_user('analytics_student', first_name='小明', password='test-password')
        self.outsider = users.objects.create_user('analytics_outsider', password='test-password')
        AccountProfile.objects.create(
            user=self.teacher, role='teacher', status='active', teacher_number='ANT001',
        )
        AccountProfile.objects.create(
            user=self.other_teacher, role='teacher', status='active', teacher_number='ANT002',
        )
        AccountProfile.objects.create(
            user=self.student, role='student', status='active', student_number='ANS001',
        )
        AccountProfile.objects.create(
            user=self.outsider, role='student', status='active', student_number='ANS002',
        )
        self.learning_class = LearningClass.objects.create(
            code='ANCLS1', name='分析一班', academic_year='2026-2027', owner=self.teacher,
        )
        self.other_class = LearningClass.objects.create(
            code='ANCLS2', name='其他班', academic_year='2026-2027', owner=self.other_teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        Enrollment.objects.create(learning_class=self.other_class, student=self.outsider)
        self.course = Course.objects.create(code='AN101', name='数据分析', teacher=self.teacher)
        self.other_course = Course.objects.create(code='AN102', name='其他课程', teacher=self.other_teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        CourseClass.objects.create(course=self.other_course, learning_class=self.other_class)
        self.assignment = Assignment.objects.create(
            course=self.course, learning_class=self.learning_class, title='第一周作业',
            description='完成练习', max_score=100, status='published', created_by=self.teacher,
        )
        Submission.objects.create(
            assignment=self.assignment, student=self.student, content='答案', status='graded',
            score=Decimal('80'), graded_by=self.teacher, graded_at=timezone.now(),
        )
        self.practice = Practice.objects.create(
            course=self.course, learning_class=self.learning_class, title='第一周练习',
            pass_score=60, status='published', created_by=self.teacher,
        )
        Attempt.objects.create(
            practice=self.practice, student=self.student, attempt_number=1,
            score=4, total_score=10, percentage=40, passed=False,
        )
        Attempt.objects.create(
            practice=self.practice, student=self.student, attempt_number=2,
            score=8, total_score=10, percentage=80, passed=True,
        )
        now = timezone.now()
        self.session = AttendanceSession.objects.create(
            course=self.course, learning_class=self.learning_class, title='课堂考勤',
            starts_at=now, ends_at=now + timezone.timedelta(hours=1), status='closed',
            created_by=self.teacher,
        )
        AttendanceRecord.objects.create(
            session=self.session, student=self.student, status='present', source='teacher',
            marked_by=self.teacher,
        )
        dimension = EvaluationDimension.objects.create(
            name='课堂表现', weight=100, max_score=5, created_by=self.teacher,
        )
        StudentEvaluation.objects.create(
            dimension=dimension, course=self.course, learning_class=self.learning_class,
            student=self.student, evaluator=self.teacher, period='第一周', score=4,
            dimension_name='课堂表现', weight_snapshot=100, max_score_snapshot=5,
        )

    def test_student_sees_deterministic_personal_metrics(self):
        self.client.force_login(self.student)
        response = self.client.get('/api/v1/analytics/overview/')
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()['data']
        self.assertEqual(data['summary']['student_count'], 1)
        self.assertEqual(data['summary']['homework_completion_rate'], 100.0)
        self.assertEqual(data['summary']['practice_pass_rate'], 100.0)
        self.assertEqual(data['summary']['attendance_rate'], 100.0)
        self.assertEqual(data['summary']['evaluation_average'], 80.0)
        self.assertEqual(data['modules']['practice']['attempt_count'], 2)

    def test_teacher_sees_only_owned_scope(self):
        self.client.force_login(self.teacher)
        response = self.client.get('/api/v1/analytics/overview/')
        data = response.json()['data']
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data['summary']['student_count'], 1)
        self.assertEqual(data['summary']['course_count'], 1)
        self.assertEqual(data['course_breakdown'][0]['course_code'], 'AN101')

    def test_unsigned_student_is_included_in_attendance_denominator(self):
        Enrollment.objects.create(
            learning_class=self.learning_class,
            student=self.outsider,
            status=Enrollment.Status.ACTIVE,
        )
        self.client.force_login(self.teacher)

        response = self.client.get(
            '/api/v1/analytics/overview/', {'class_id': self.learning_class.id},
        )

        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()['data']
        self.assertEqual(data['summary']['attendance_rate'], 50.0)
        self.assertEqual(data['modules']['attendance']['record_count'], 2)
        self.assertEqual(data['modules']['attendance']['present_count'], 1)
        self.assertEqual(data['modules']['attendance']['absent_count'], 1)
        self.assertEqual(data['course_breakdown'][0]['attendance_rate'], 50.0)
        unsigned = next(
            item for item in data['attention_students']
            if item['student_id'] == self.outsider.id
        )
        self.assertEqual(unsigned['attendance_record_count'], 1)
        self.assertEqual(unsigned['attendance_rate'], 0.0)

    def test_teacher_cannot_filter_to_another_teachers_class(self):
        self.client.force_login(self.teacher)
        response = self.client.get(
            '/api/v1/analytics/overview/', {'class_id': self.other_class.id},
        )
        self.assertEqual(response.status_code, 403)

    def test_student_cannot_view_another_student(self):
        self.client.force_login(self.student)
        response = self.client.get(
            '/api/v1/analytics/overview/', {'student_id': self.outsider.id},
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_can_filter_across_classes(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            '/api/v1/analytics/overview/', {'class_id': self.learning_class.id},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['summary']['student_count'], 1)

    def test_student_without_learning_data_is_not_marked_at_risk(self):
        users = get_user_model()
        empty_student = users.objects.create_user('empty_student', password='test-password')
        AccountProfile.objects.create(
            user=empty_student, role='student', status='active', student_number='ANS003',
        )
        empty_class = LearningClass.objects.create(
            code='ANCLS3', name='空数据班级', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=empty_class, student=empty_student)

        self.client.force_login(self.teacher)
        response = self.client.get(
            '/api/v1/analytics/overview/', {'class_id': empty_class.id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['attention_students'], [])

        self.client.force_login(empty_student)
        response = self.client.get('/api/v1/analytics/overview/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()['data']['recommendations'],
            ['暂无足够学习数据，完成课程任务后将生成个性化建议。'],
        )

    def test_personal_profile_contains_published_evaluation_preview_challenge_and_peer_trends(self):
        now = timezone.now()
        cycles = []
        for index, score in enumerate((70, 82), start=1):
            cycle = EvaluationCycle.objects.create(
                course=self.course, learning_class=self.learning_class,
                title=f'第{index}阶段评价', starts_at=now - timezone.timedelta(days=20 - index * 7),
                ends_at=now - timezone.timedelta(days=18 - index * 7),
                status=EvaluationCycle.Status.PUBLISHED, created_by=self.teacher,
                published_at=now - timezone.timedelta(days=17 - index * 7),
            )
            EvaluationResult.objects.create(
                cycle=cycle, student=self.student, teacher_score=score + 2,
                peer_score=score - 2, ai_score=score, composite_score=score,
                is_published=True, version=1, published_by=self.teacher,
                published_at=cycle.published_at,
            )
            EvaluationSubmission.objects.create(
                cycle=cycle, student=self.student, evaluator=self.outsider,
                source=EvaluationSubmission.Source.PEER,
                status=EvaluationSubmission.Status.SUBMITTED, submitted_at=cycle.ends_at,
            )
            cycles.append(cycle)

        preview = PreviewTask.objects.create(
            course=self.course, learning_class=self.learning_class, title='课前预习',
            instructions='阅读材料', status=PreviewTask.Status.PUBLISHED,
            created_by=self.teacher,
        )
        PreviewRecord.objects.create(
            task=preview, student=self.student, status=PreviewRecord.Status.COMPLETED,
            progress=100, duration_seconds=900, difficulty=3, completed_at=now,
        )
        campaign = ChallengeCampaign.objects.create(
            course=self.course, learning_class=self.learning_class, title='基础闯关',
            status=ChallengeCampaign.Status.PUBLISHED, created_by=self.teacher,
        )
        level = ChallengeLevel.objects.create(campaign=campaign, title='第一关', order=1)
        ChallengeAttempt.objects.create(
            level=level, student=self.student, attempt_number=1,
            answers={}, result_details=[], score=90, total_score=100,
            percentage=90, passed=True, stars=3, points_earned=100,
        )

        self.client.force_login(self.student)
        response = self.client.get('/api/v1/analytics/overview/')
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()['data']
        profile = data['personal_profile']
        self.assertEqual(data['summary']['evaluation_average'], 76.0)
        self.assertEqual(profile['summary']['latest_composite_score'], 82.0)
        self.assertEqual(profile['summary']['composite_change'], 12.0)
        self.assertEqual(profile['summary']['preview_completion_rate'], 100.0)
        self.assertEqual(profile['summary']['challenge_completed_levels'], 1)
        self.assertEqual(profile['summary']['challenge_stars'], 3)
        self.assertEqual(profile['summary']['peer_received_count'], 2)
        self.assertEqual(len(profile['trends']['evaluation']), 2)
        self.assertEqual(len(profile['trends']['prestudy']), 1)
        self.assertEqual(len(profile['trends']['challenge']), 1)
        self.assertEqual(len(profile['trends']['peer']), 2)

        ChallengeAttempt.objects.create(
            level=level, student=self.student, attempt_number=2,
            answers={}, result_details=[], score=90, total_score=100,
            percentage=90, passed=True, stars=3, points_earned=100,
        )
        profile = self.client.get('/api/v1/analytics/overview/').json()['data']['personal_profile']
        self.assertEqual(profile['summary']['challenge_stars'], 3)
        self.assertEqual(len(profile['trends']['challenge']), 2)
        self.assertEqual(profile['trends']['challenge'][-1]['cumulative_stars'], 3)
        self.assertEqual(profile['trends']['challenge'][-1]['cumulative_points'], 100)

    def test_teacher_must_select_one_student_before_personal_profile_is_returned(self):
        second_student = get_user_model().objects.create_user('analytics_second')
        AccountProfile.objects.create(
            user=second_student, role='student', status='active', student_number='ANS004',
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=second_student)
        self.client.force_login(self.teacher)
        all_students = self.client.get('/api/v1/analytics/overview/')
        self.assertIsNone(all_students.json()['data']['personal_profile'])
        selected = self.client.get('/api/v1/analytics/overview/', {'student_id': self.student.id})
        self.assertEqual(selected.json()['data']['personal_profile']['student']['id'], self.student.id)

    @override_settings(ANALYTICS_CACHE_SECONDS=0)
    def test_class_roster_includes_every_student_with_pagination_and_bounded_queries(self):
        self.client.force_login(self.teacher)
        path = '/api/v1/analytics/students/'
        filters = {'class_id': self.learning_class.pk}
        with CaptureQueriesContext(connection) as initial_queries:
            first = self.client.get(path, filters)
        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(first.json()['data']['count'], 1)
        users = get_user_model().objects.bulk_create([
            get_user_model()(username=f'roster_{number}', first_name=f'学生{number}', password='!')
            for number in range(40)
        ])
        AccountProfile.objects.bulk_create([
            AccountProfile(user=user, role='student', status='active', student_number=f'ROSTER{number:03}')
            for number, user in enumerate(users)
        ])
        Enrollment.objects.bulk_create([
            Enrollment(student=user, learning_class=self.learning_class) for user in users
        ])
        with CaptureQueriesContext(connection) as class_queries:
            response = self.client.get(path, filters)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertLessEqual(len(class_queries), len(initial_queries) + 1)
        self.assertLess(len(class_queries), 35)
        data = response.json()['data']
        self.assertEqual((data['count'], data['pages'], len(data['items'])), (41, 3, 20))
        all_ids = {row['student_id'] for row in data['items']}
        for page in (2, 3):
            all_ids.update(row['student_id'] for row in self.client.get(path, {**filters, 'page': page}).json()['data']['items'])
        self.assertEqual(all_ids, {self.student.pk, *(user.pk for user in users)})
        self.assertNotIn(self.outsider.pk, all_ids)

        unstarted = self.client.get(path, {**filters, 'search': 'ROSTER039'}).json()['data']['items'][0]
        self.assertEqual(unstarted['homework_completion_rate'], 0)
        self.assertEqual(unstarted['attendance_rate'], 0)
        for metric in ('preview_completion_rate', 'practice_average_score', 'challenge_average_score', 'evaluation_average'):
            self.assertIsNone(unstarted[metric])
        attention = self.client.get(path, {**filters, 'attention_only': 'true'}).json()['data']
        self.assertEqual(attention['count'], 40)
        highest = self.client.get(path, {**filters, 'ordering': '-practice_average_score'}).json()['data']['items'][0]
        lowest = self.client.get(path, {**filters, 'ordering': 'practice_average_score'}).json()['data']['items'][0]
        self.assertEqual(highest['student_id'], self.student.pk)
        self.assertEqual(lowest['student_id'], self.student.pk)

    def test_class_roster_uses_best_challenge_scores_and_active_class_scope(self):
        for number in range(2):
            task = PreviewTask.objects.create(
                course=self.course, learning_class=self.learning_class, title=f'预习{number}',
                instructions='阅读材料', status='published', created_by=self.teacher,
            )
            if number == 0:
                PreviewRecord.objects.create(task=task, student=self.student, status='completed', progress=100)
        campaign = ChallengeCampaign.objects.create(
            course=self.course, learning_class=self.learning_class, title='最佳成绩测试',
            status='published', created_by=self.teacher,
        )
        level1 = ChallengeLevel.objects.create(campaign=campaign, title='第一关', order=1)
        level2 = ChallengeLevel.objects.create(campaign=campaign, title='第二关', order=2)
        for level, number, score, passed, class_id in (
            (level1, 1, 90, True, self.learning_class.pk),
            (level1, 2, 40, False, self.learning_class.pk),
            (level2, 1, 50, False, self.learning_class.pk),
            (level2, 2, 100, True, None),
        ):
            ChallengeAttempt.objects.create(
                publication=campaign, class_at_submission_id=class_id, level=level,
                student=self.student, attempt_number=number, score=score, total_score=100,
                percentage=score, passed=passed,
            )
        shared = ChallengeCampaign.objects.create(
            course=self.course, learning_class=self.other_class, title='另一班同题', content_source=campaign,
            status='published', created_by=self.teacher,
        )
        ChallengeAttempt.objects.create(
            publication=shared, class_at_submission=self.other_class, level=level1, student=self.student,
            attempt_number=1, score=100, total_score=100, percentage=100, passed=True,
        )
        self.client.force_login(self.teacher)
        response = self.client.get('/api/v1/analytics/students/', {'class_id': self.learning_class.pk})
        self.assertEqual(response.status_code, 200, response.content)
        row, = response.json()['data']['items']
        self.assertEqual((row['preview_completed_count'], row['preview_task_count'], row['preview_completion_rate']), (1, 2, 50))
        self.assertEqual((row['challenge_completed_levels'], row['challenge_level_count'], row['challenge_average_score']), (1, 2, 70))
        self.assertEqual(row['practice_average_score'], 80)
        self.assertEqual(row['evaluation_average'], 80)
        self.assertEqual(row['concerns'], ['预习完成率低于60%'])
        self.assertEqual(self.client.get('/api/v1/analytics/students/', {
            'class_id': self.learning_class.pk, 'course_id': self.other_course.pk,
        }).status_code, 403)

    def test_class_roster_denies_students_and_other_class_and_validates_filters(self):
        path = '/api/v1/analytics/students/'
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(path).status_code, 403)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(path, {'class_id': self.other_class.pk}).status_code, 403)
        self.assertEqual(self.client.get(path, {'ordering': 'password'}).status_code, 400)
        self.assertEqual(self.client.get(path, {'page_size': 101}).status_code, 400)
        self.assertEqual(self.client.get(path, {'search': '不存在的学生'}).json()['data']['count'], 0)
        self.client.force_login(self.admin)
        rows = self.client.get(path, {'class_id': self.other_class.pk}).json()['data']['items']
        self.assertEqual([row['student_id'] for row in rows], [self.outsider.pk])
        self.assertIsNone(rows[0]['homework_completion_rate'])
        self.assertEqual(rows[0]['concerns'], [])

    def test_teacher_with_one_student_still_gets_class_overview_until_student_selected(self):
        self.client.force_login(self.teacher)
        self.assertIsNone(self.client.get('/api/v1/analytics/overview/').json()['data']['personal_profile'])
        selected = self.client.get('/api/v1/analytics/overview/', {'student_id': self.student.pk})
        self.assertEqual(selected.json()['data']['personal_profile']['student']['id'], self.student.pk)
