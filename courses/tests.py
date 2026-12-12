from django.contrib.auth import get_user_model
from django.test import TestCase

from accounts.models import AccountProfile
from classes.models import Enrollment, LearningClass
from .models import Course, CourseClass, CourseSection, CourseTask, KnowledgePoint
from .services import sync_catalog


class CourseVisibilityApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.teacher = user_model.objects.create_user('teacher_one', password='test-password')
        self.other_teacher = user_model.objects.create_user('teacher_two', password='test-password')
        self.student = user_model.objects.create_user('student_one', password='test-password')
        self.admin = user_model.objects.create_superuser('admin_one', 'admin@example.test', 'test-password')
        AccountProfile.objects.create(
            user=self.teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='T001',
        )
        AccountProfile.objects.create(
            user=self.other_teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='T002',
        )
        AccountProfile.objects.create(
            user=self.student, role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE, student_number='S001',
        )

        self.learning_class = LearningClass.objects.create(
            code='C001', name='数据分析一班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(
            code='DATA101', name='数据分析基础', teacher=self.teacher,
        )
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        self.section = CourseSection.objects.create(
            course=self.course, title='项目一', order=1,
        )
        self.task = CourseTask.objects.create(
            section=self.section, title='任务一', order=1,
        )
        KnowledgePoint.objects.create(
            course=self.course, task=self.task, code='1.1.1', title='数据预处理',
            order=1, periods=2, is_published=True,
        )
        Course.objects.create(code='OTHER101', name='其他课程', teacher=self.other_teacher)

    def get_items_as(self, user, path):
        self.client.force_login(user)
        response = self.client.get(path)
        self.client.logout()
        self.assertEqual(response.status_code, 200)
        return response.json()['data']

    def test_course_visibility_follows_role_and_enrollment(self):
        teacher_data = self.get_items_as(self.teacher, '/api/v1/courses/')
        self.assertEqual([item['code'] for item in teacher_data['items']], ['DATA101'])

        student_data = self.get_items_as(self.student, '/api/v1/courses/')
        self.assertEqual([item['code'] for item in student_data['items']], ['DATA101'])
        self.assertEqual(student_data['items'][0]['knowledge_point_count'], 1)

        admin_data = self.get_items_as(self.admin, '/api/v1/courses/')
        self.assertEqual(admin_data['count'], 2)

    def test_class_visibility_and_anonymous_denial(self):
        class_data = self.get_items_as(self.student, '/api/v1/classes/')
        self.assertEqual(class_data['items'][0]['code'], 'C001')
        self.assertEqual(class_data['items'][0]['student_count'], 1)

        denied = self.client.get('/api/v1/courses/')
        self.assertEqual(denied.status_code, 401)
        self.assertEqual(denied.json()['error']['code'], 'not_authenticated')

    def test_teacher_course_and_knowledge_point_crud_respects_ownership(self):
        self.client.force_login(self.teacher)
        created = self.client.post('/api/v1/courses/', {
            'code': 'DATA102', 'name': '数据可视化', 'description': '课程简介',
            'class_ids': [self.learning_class.id],
        }, content_type='application/json')
        self.assertEqual(created.status_code, 201)
        course_id = created.json()['data']['id']

        section = self.client.post(f'/api/v1/courses/{course_id}/catalog/sections/', {
            'title': '项目一 图表基础',
        }, content_type='application/json')
        self.assertEqual(section.status_code, 201, section.content)
        section_id = section.json()['data']['id']
        task = self.client.post(
            f'/api/v1/courses/{course_id}/catalog/sections/{section_id}/tasks/',
            {'title': '任务一 图表选择'}, content_type='application/json',
        )
        self.assertEqual(task.status_code, 201, task.content)
        task_id = task.json()['data']['id']

        point = self.client.post(f'/api/v1/courses/{course_id}/knowledge-points/', {
            'task_id': task_id, 'title': '图表选择', 'content': '正文',
            'periods': 2, 'is_published': False,
        }, content_type='application/json')
        self.assertEqual(point.status_code, 201, point.content)
        point_id = point.json()['data']['id']
        self.assertEqual(point.json()['data']['code'], '1.1.1')

        second_point = self.client.post(f'/api/v1/courses/{course_id}/knowledge-points/', {
            'task_id': task_id, 'title': '图表制作', 'content': '正文',
            'periods': 2, 'is_published': False,
        }, content_type='application/json')
        self.assertEqual(second_point.status_code, 201, second_point.content)
        second_point_id = second_point.json()['data']['id']
        reordered = self.client.post(f'/api/v1/courses/{course_id}/catalog/reorder/', {
            'level': 'point', 'parent_id': task_id,
            'item_ids': [second_point_id, point_id],
        }, content_type='application/json')
        self.assertEqual(reordered.status_code, 200, reordered.content)
        reordered_point = KnowledgePoint.objects.get(pk=point_id)
        self.assertEqual(reordered_point.code, '1.1.2')
        self.assertEqual(KnowledgePoint.objects.get(pk=second_point_id).code, '1.1.1')

        catalog = self.client.get(f'/api/v1/courses/{course_id}/catalog/')
        self.assertEqual(catalog.status_code, 200)
        self.assertEqual(catalog.json()['data'][0]['tasks'][0]['knowledge_points'][0]['periods'], 2)

        self.client.force_login(self.student)
        hidden = self.client.get(f'/api/v1/courses/{course_id}/knowledge-points/')
        self.assertEqual(hidden.status_code, 200)
        self.assertEqual(hidden.json()['data']['count'], 0)
        denied = self.client.patch(
            f'/api/v1/courses/{course_id}/',
            {'name': '学生修改'}, content_type='application/json',
        )
        self.assertEqual(denied.status_code, 403)

        self.client.force_login(self.teacher)
        published = self.client.patch(
            f'/api/v1/courses/{course_id}/knowledge-points/{point_id}/',
            {'is_published': True}, content_type='application/json',
        )
        self.assertEqual(published.status_code, 200)

        self.client.force_login(self.other_teacher)
        denied_other = self.client.patch(
            f'/api/v1/courses/{course_id}/',
            {'name': '越权修改'}, content_type='application/json',
        )
        self.assertEqual(denied_other.status_code, 404)

    def test_three_level_reorder_regenerates_codes_without_changing_point_ids(self):
        second_section = CourseSection.objects.create(
            course=self.course, title='项目二', order=2,
        )
        second_task = CourseTask.objects.create(
            section=second_section, title='任务二', order=1,
        )
        second_point = KnowledgePoint.objects.create(
            course=self.course, task=second_task, code='temporary-code',
            title='图表制作', order=1, periods=2,
        )
        first_point = self.task.knowledge_points.get()
        first_point_id = first_point.id
        sync_catalog(self.course)

        self.client.force_login(self.teacher)
        response = self.client.post(f'/api/v1/courses/{self.course.id}/catalog/reorder/', {
            'level': 'section', 'parent_id': None,
            'item_ids': [second_section.id, self.section.id],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)

        first_point.refresh_from_db()
        second_point.refresh_from_db()
        self.assertEqual(first_point.id, first_point_id)
        self.assertEqual(first_point.code, '2.1.1')
        self.assertEqual(second_point.code, '1.1.1')
