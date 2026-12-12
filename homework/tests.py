import json
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import AccountProfile
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass, KnowledgePoint
from .models import Assignment, Submission


class HomeworkLifecycleApiTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media_directory = tempfile.TemporaryDirectory(dir=settings.BASE_DIR)
        cls._media_override = override_settings(MEDIA_ROOT=cls._media_directory.name)
        cls._media_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._media_override.disable()
        cls._media_directory.cleanup()
        super().tearDownClass()

    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('homework_teacher', password='test-password')
        self.other_teacher = users.objects.create_user('other_homework_teacher', password='test-password')
        self.student = users.objects.create_user(
            'homework_student', password='test-password', first_name='学生甲',
        )
        self.outsider = users.objects.create_user(
            'outside_student', password='test-password', first_name='学生乙',
        )
        for number, teacher in enumerate((self.teacher, self.other_teacher), start=1):
            AccountProfile.objects.create(
                user=teacher, role=AccountProfile.Role.TEACHER,
                status=AccountProfile.Status.ACTIVE, teacher_number=f'HT{number:03}',
            )
        for number, student in enumerate((self.student, self.outsider), start=1):
            AccountProfile.objects.create(
                user=student, role=AccountProfile.Role.STUDENT,
                status=AccountProfile.Status.ACTIVE, student_number=f'HS{number:03}',
            )
        self.learning_class = LearningClass.objects.create(
            code='HWCLS1', name='作业测试班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(
            code='HW101', name='作业测试课程', teacher=self.teacher,
        )
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        self.point = KnowledgePoint.objects.create(
            course=self.course, code='HW101-P1', title='第一知识点', is_published=True,
        )

    def post_json(self, path, data):
        return self.client.post(path, json.dumps(data), content_type='application/json')

    def patch_json(self, path, data):
        return self.client.patch(path, json.dumps(data), content_type='application/json')

    def create_assignment(self, status='published'):
        self.client.force_login(self.teacher)
        response = self.post_json('/api/v1/assignments/', {
            'course': self.course.id,
            'learning_class': self.learning_class.id,
            'knowledge_point': self.point.id,
            'title': '第一次作业',
            'description': '完成数据分析练习',
            'due_at': (timezone.now() + timedelta(days=1)).isoformat(),
            'max_score': '100.00',
            'status': status,
        })
        self.assertEqual(response.status_code, 201)
        return response.json()['data']['id']

    def test_publish_submit_grade_and_result_round_trip(self):
        assignment_id = self.create_assignment()

        self.client.force_login(self.student)
        listed = self.client.get('/api/v1/assignments/')
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()['data']['count'], 1)
        self.assertTrue(listed.json()['data']['items'][0]['can_submit'])

        submitted = self.client.post(
            f'/api/v1/assignments/{assignment_id}/submit/',
            {
                'content': '这是我的答案',
                'attachment': SimpleUploadedFile('answer.txt', b'answer body', content_type='text/plain'),
            },
        )
        self.assertEqual(submitted.status_code, 200)
        self.assertEqual(Submission.objects.filter(assignment_id=assignment_id).count(), 1)
        attachment_url = submitted.json()['data']['attachment']['download_url']
        download = self.client.get(attachment_url)
        self.assertEqual(download.status_code, 200)
        download.close()

        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(attachment_url).status_code, 404)

        Enrollment.objects.create(learning_class=self.learning_class, student=self.outsider)
        self.client.force_login(self.teacher)
        roster = self.client.get(f'/api/v1/assignments/{assignment_id}/submissions/')
        self.assertEqual(roster.status_code, 200)
        self.assertEqual(roster.json()['data']['student_count'], 2)
        self.assertEqual(roster.json()['data']['submitted_count'], 1)
        self.assertEqual(roster.json()['data']['graded_count'], 0)
        graded = self.patch_json(
            f'/api/v1/assignments/{assignment_id}/submissions/{self.student.id}/grade/',
            {'score': '92.50', 'feedback': '思路正确'},
        )
        self.assertEqual(graded.status_code, 200)

        self.client.force_login(self.student)
        result = self.client.get(f'/api/v1/assignments/{assignment_id}/')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['data']['my_submission']['score'], '92.50')
        self.assertFalse(result.json()['data']['can_submit'])
        blocked = self.post_json(
            f'/api/v1/assignments/{assignment_id}/submit/', {'content': '再次修改'},
        )
        self.assertEqual(blocked.status_code, 409)

    def test_draft_deadline_and_cross_scope_are_enforced(self):
        draft_id = self.create_assignment(status='draft')
        self.client.force_login(self.student)
        self.assertEqual(self.client.get('/api/v1/assignments/').json()['data']['count'], 0)
        self.assertEqual(
            self.post_json(f'/api/v1/assignments/{draft_id}/submit/', {'content': '不可提交'}).status_code,
            404,
        )

        self.client.force_login(self.other_teacher)
        denied = self.patch_json(
            f'/api/v1/assignments/{draft_id}/', {'title': '越权修改'},
        )
        self.assertEqual(denied.status_code, 404)

        assignment = Assignment.objects.get(pk=draft_id)
        assignment.status = Assignment.Status.PUBLISHED
        assignment.due_at = timezone.now() - timedelta(minutes=1)
        assignment.save(update_fields=('status', 'due_at', 'updated_at'))
        self.client.force_login(self.student)
        expired = self.post_json(
            f'/api/v1/assignments/{draft_id}/submit/', {'content': '迟交'},
        )
        self.assertEqual(expired.status_code, 409)
        self.assertEqual(expired.json()['error']['code'], 'assignment_expired')

        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(f'/api/v1/assignments/{draft_id}/').status_code, 404)

    def test_attachment_content_is_validated(self):
        assignment_id = self.create_assignment()
        self.client.force_login(self.student)
        response = self.client.post(
            f'/api/v1/assignments/{assignment_id}/submit/',
            {
                'content': '',
                'attachment': SimpleUploadedFile(
                    'fake.pdf', b'not a real pdf', content_type='application/pdf',
                ),
            },
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['error']['code'], 'invalid_submission')
        self.assertFalse(Submission.objects.filter(assignment_id=assignment_id).exists())

    def test_batch_grade_is_atomic_and_scope_checked(self):
        assignment_id = self.create_assignment()
        assignment = Assignment.objects.get(pk=assignment_id)
        Enrollment.objects.create(learning_class=self.learning_class, student=self.outsider)
        first = Submission.objects.create(
            assignment=assignment, student=self.student, content='答案一',
        )
        second = Submission.objects.create(
            assignment=assignment, student=self.outsider, content='答案二',
        )

        response = self.patch_json(
            f'/api/v1/assignments/{assignment_id}/submissions/batch-grade/',
            {'grades': [
                {'student_id': self.student.id, 'score': '90.00', 'feedback': '优秀'},
                {'student_id': self.outsider.id, 'score': '80.00', 'feedback': '良好'},
            ]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['count'], 2)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(str(first.score), '90.00')
        self.assertEqual(str(second.score), '80.00')

        rollback = self.patch_json(
            f'/api/v1/assignments/{assignment_id}/submissions/batch-grade/',
            {'grades': [
                {'student_id': self.student.id, 'score': '70.00', 'feedback': '修改'},
                {'student_id': 999999, 'score': '60.00', 'feedback': ''},
            ]},
        )
        self.assertEqual(rollback.status_code, 409)
        first.refresh_from_db()
        self.assertEqual(str(first.score), '90.00')

        self.client.force_login(self.other_teacher)
        denied = self.patch_json(
            f'/api/v1/assignments/{assignment_id}/submissions/batch-grade/',
            {'grades': [{'student_id': self.student.id, 'score': '100.00'}]},
        )
        self.assertEqual(denied.status_code, 404)
