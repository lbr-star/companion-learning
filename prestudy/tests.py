import json
from datetime import timedelta
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook

from accounts.models import AccountProfile
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass, CourseSection, CourseTask, KnowledgePoint
from badges.models import BadgeAward
from .models import PreviewRecord, PreviewTask


class PreviewLifecycleApiTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('preview_teacher', password='test-password')
        self.other_teacher = users.objects.create_user('other_preview_teacher', password='test-password')
        self.student = users.objects.create_user(
            'preview_student', password='test-password', first_name='学生甲',
        )
        self.other_student = users.objects.create_user(
            'other_preview_student', password='test-password', first_name='学生乙',
        )
        for number, teacher in enumerate((self.teacher, self.other_teacher), start=1):
            AccountProfile.objects.create(
                user=teacher, role=AccountProfile.Role.TEACHER,
                status=AccountProfile.Status.ACTIVE, teacher_number=f'PT{number:03}',
            )
        for number, student in enumerate((self.student, self.other_student), start=1):
            AccountProfile.objects.create(
                user=student, role=AccountProfile.Role.STUDENT,
                status=AccountProfile.Status.ACTIVE, student_number=f'PS{number:03}',
            )
        self.learning_class = LearningClass.objects.create(
            code='PRECLS1', name='预习测试班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        Enrollment.objects.create(learning_class=self.learning_class, student=self.other_student)
        self.course = Course.objects.create(
            code='PRE101', name='预习测试课程', teacher=self.teacher,
        )
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        self.section = CourseSection.objects.create(
            course=self.course, title='项目一', order=1,
        )
        self.course_task = CourseTask.objects.create(
            section=self.section, title='任务一', order=1,
        )
        self.point = KnowledgePoint.objects.create(
            course=self.course, task=self.course_task, code='1.1.1', title='预习知识点',
            order=1, is_published=True,
        )

    def post_json(self, path, data):
        return self.client.post(path, json.dumps(data), content_type='application/json')

    def create_task(self, status='published', due_at=None):
        self.client.force_login(self.teacher)
        response = self.post_json('/api/v1/prestudy/tasks/', {
            'course': self.course.id,
            'learning_class': self.learning_class.id,
            'knowledge_point': self.point.id,
            'title': '课前阅读',
            'instructions': '阅读知识点并记录疑问',
            'resource_url': 'https://example.com/material',
            'estimated_minutes': 20,
            'due_at': (due_at or timezone.now() + timedelta(days=1)).isoformat(),
            'status': status,
        })
        self.assertEqual(response.status_code, 201)
        return response.json()['data']['id']

    def test_teacher_can_publish_and_edit_past_due_tasks(self):
        past = timezone.now() - timedelta(days=1)
        task_id = self.create_task(due_at=past)
        self.assertEqual(PreviewTask.objects.get(pk=task_id).due_at, past)
        earlier = past - timedelta(days=1)
        edited = self.client.patch(
            f'/api/v1/prestudy/tasks/{task_id}/',
            {'status': 'published', 'due_at': earlier.isoformat(), 'title': '补录预习'},
            content_type='application/json',
        )
        self.assertEqual(edited.status_code, 200, edited.content)
        self.assertEqual(PreviewTask.objects.get(pk=task_id).due_at, earlier)

    def test_publishing_expired_draft_preserves_student_deadline(self):
        past = timezone.now() - timedelta(days=1)
        task_id = self.create_task(status='draft', due_at=past)
        path = f'/api/v1/prestudy/tasks/{task_id}/'
        published = self.client.patch(path, {'status': 'published'}, content_type='application/json')
        self.assertEqual(published.status_code, 200, published.content)
        self.assertEqual(PreviewTask.objects.get(pk=task_id).due_at, past)

        self.client.force_login(self.student)
        task = self.client.get('/api/v1/prestudy/tasks/').json()['data']['items'][0]
        self.assertFalse(task['can_update'])
        response = self.post_json(path + 'progress/', {'progress': 10})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['error']['code'], 'preview_expired')

    def test_student_progress_reaches_teacher_roster(self):
        task_id = self.create_task()
        self.client.force_login(self.student)
        listed = self.client.get('/api/v1/prestudy/tasks/')
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()['data']['count'], 1)
        saved = self.post_json(f'/api/v1/prestudy/tasks/{task_id}/progress/', {
            'progress': 65,
            'learning_note': '已理解基本概念',
            'question': '应用场景还不清楚',
            'difficulty': 4,
            'session_seconds': 600,
        })
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()['data']['duration_seconds'], 600)
        question_badge = BadgeAward.objects.get(
            student=self.student, code='inquisitive_learner',
        )
        self.assertEqual(question_badge.source_type, 'prestudy_question')
        self.assertEqual(question_badge.course, self.course)

        completed = self.post_json(f'/api/v1/prestudy/tasks/{task_id}/progress/', {
            'progress': 100,
            'learning_note': '完成预习',
            'question': '',
            'difficulty': 3,
            'session_seconds': 300,
        })
        self.assertEqual(completed.json()['data']['status'], 'completed')

        self.client.force_login(self.teacher)
        roster = self.client.get(f'/api/v1/prestudy/tasks/{task_id}/records/')
        self.assertEqual(roster.status_code, 200)
        data = roster.json()['data']
        self.assertEqual(data['student_count'], 2)
        self.assertEqual(data['completed_count'], 1)
        self.assertEqual(data['not_started_count'], 1)
        self.assertEqual(data['average_progress'], 50.0)
        self.assertEqual(data['average_duration_seconds'], 900)
        self.assertEqual(data['average_difficulty'], 3.0)
        self.assertEqual(data['items'][0]['record']['duration_seconds'], 900)

    def test_export_contains_started_and_not_started_students(self):
        task_id = self.create_task()
        PreviewRecord.objects.create(
            task_id=task_id, student=self.student, progress=40,
            learning_note='=unsafe formula', question='疑问', duration_seconds=120,
        )
        self.client.force_login(self.teacher)
        response = self.client.get(f'/api/v1/prestudy/tasks/{task_id}/export/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('spreadsheetml', response['Content-Type'])
        workbook = load_workbook(BytesIO(response.content), read_only=True, data_only=False)
        rows = list(workbook['预习数据'].iter_rows(min_row=12, values_only=True))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][6], "'=unsafe formula")
        self.assertEqual(rows[1][2], '未开始')

    def test_draft_deadline_and_cross_teacher_are_enforced(self):
        task_id = self.create_task(status='draft')
        self.client.force_login(self.student)
        self.assertEqual(self.client.get('/api/v1/prestudy/tasks/').json()['data']['count'], 0)
        self.assertEqual(
            self.post_json(f'/api/v1/prestudy/tasks/{task_id}/progress/', {'progress': 10}).status_code,
            404,
        )
        self.client.force_login(self.other_teacher)
        self.assertEqual(
            self.client.get(f'/api/v1/prestudy/tasks/{task_id}/records/').status_code, 404,
        )
        self.assertEqual(
            self.client.get(f'/api/v1/prestudy/tasks/{task_id}/export/').status_code, 404,
        )

    def test_published_task_requires_published_point_and_returns_catalog_path(self):
        self.client.force_login(self.teacher)
        payload = {
            'course': self.course.id,
            'learning_class': self.learning_class.id,
            'title': '课前阅读',
            'instructions': '完成预习',
            'estimated_minutes': 20,
            'status': 'published',
        }
        missing = self.post_json('/api/v1/prestudy/tasks/', payload)
        self.assertEqual(missing.status_code, 400)
        self.assertIn('knowledge_point', missing.json()['error']['details'])

        hidden_point = KnowledgePoint.objects.create(
            course=self.course, task=self.course_task, code='1.1.2', title='未发布知识点',
            order=2, is_published=False,
        )
        unpublished = self.post_json('/api/v1/prestudy/tasks/', {
            **payload, 'knowledge_point': hidden_point.id,
        })
        self.assertEqual(unpublished.status_code, 400)

        task_id = self.create_task(status='draft')
        listed = self.client.get('/api/v1/prestudy/tasks/').json()['data']['items'][0]
        self.assertEqual(listed['id'], task_id)
        self.assertEqual(
            listed['catalog_path']['display_name'],
            '1 项目一 / 1.1 任务一 / 1.1.1 预习知识点',
        )

    def test_linked_catalog_point_cannot_be_deleted(self):
        self.create_task(status='draft')
        response = self.client.delete(
            f'/api/v1/courses/{self.course.id}/knowledge-points/{self.point.id}/',
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['error']['code'], 'catalog_item_in_use')
        self.assertTrue(KnowledgePoint.objects.filter(pk=self.point.id).exists())

    def test_point_used_by_published_task_cannot_be_unpublished(self):
        self.create_task(status='published')
        response = self.client.patch(
            f'/api/v1/courses/{self.course.id}/knowledge-points/{self.point.id}/',
            json.dumps({'is_published': False}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['error']['code'], 'knowledge_point_in_use')
        self.point.refresh_from_db()
        self.assertTrue(self.point.is_published)

    def test_published_task_catalog_scope_is_locked(self):
        task_id = self.create_task(status='published')
        other_point = KnowledgePoint.objects.create(
            course=self.course, task=self.course_task, code='1.1.2',
            title='另一个知识点', order=2, is_published=True,
        )
        changed = self.client.patch(
            f'/api/v1/prestudy/tasks/{task_id}/',
            json.dumps({'knowledge_point': other_point.id}),
            content_type='application/json',
        )
        self.assertEqual(changed.status_code, 400)
        reopened_as_draft = self.client.patch(
            f'/api/v1/prestudy/tasks/{task_id}/',
            json.dumps({'status': 'draft'}),
            content_type='application/json',
        )
        self.assertEqual(reopened_as_draft.status_code, 400)

