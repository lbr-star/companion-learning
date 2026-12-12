import json

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from accounts.models import AccountProfile
from ai.models import AIInteraction
from .models import Enrollment, LearningClass


class ClassAndStudentManagementApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.teacher = user_model.objects.create_user('manager_one', password='test-password')
        self.other_teacher = user_model.objects.create_user('manager_two', password='test-password')
        self.admin = user_model.objects.create_superuser('admin_manager', 'admin@test.local', 'test-password')
        for index, teacher in enumerate((self.teacher, self.other_teacher), start=1):
            AccountProfile.objects.create(
                user=teacher, role=AccountProfile.Role.TEACHER,
                status=AccountProfile.Status.ACTIVE, teacher_number=f'T{index:03}',
            )
        self.own_class = LearningClass.objects.create(
            code='CLS001', name='一班', academic_year='2026-2027', owner=self.teacher,
        )
        self.other_class = LearningClass.objects.create(
            code='CLS002', name='二班', academic_year='2026-2027', owner=self.other_teacher,
        )

    def post_json(self, path, data):
        return self.client.post(path, json.dumps(data), content_type='application/json')

    def patch_json(self, path, data):
        return self.client.patch(path, json.dumps(data), content_type='application/json')

    def test_teacher_manages_only_owned_classes(self):
        self.client.force_login(self.teacher)
        created = self.post_json('/api/v1/classes/', {
            'code': 'CLS003', 'name': '三班', 'academic_year': '2026-2027',
            'owner_id': self.other_teacher.id,
        })
        self.assertEqual(created.status_code, 201)
        self.assertEqual(LearningClass.objects.get(code='CLS003').owner, self.teacher)

        forbidden = self.patch_json(f'/api/v1/classes/{self.other_class.id}/', {'name': '越权修改'})
        self.assertEqual(forbidden.status_code, 404)
        self.other_class.refresh_from_db()
        self.assertEqual(self.other_class.name, '二班')

    def test_student_create_reset_disable_and_cross_teacher_denial(self):
        self.client.force_login(self.teacher)
        created = self.post_json('/api/v1/students/', {
            'username': 'student001', 'display_name': '学生甲', 'student_number': 'S001',
            'password': '123456',
            'learning_class_id': self.own_class.id,
        })
        self.assertEqual(created.status_code, 201)
        student_id = created.json()['data']['id']
        profile = AccountProfile.objects.get(user_id=student_id)
        self.assertFalse(profile.must_change_password)
        self.assertEqual(profile.user.email, '')
        self.assertTrue(Enrollment.objects.filter(
            learning_class=self.own_class, student_id=student_id,
        ).exists())

        reset = self.post_json(f'/api/v1/students/{student_id}/reset-password/', {
            'new_password': '1',
        })
        self.assertEqual(reset.status_code, 200)
        profile.user.refresh_from_db()
        self.assertTrue(profile.user.check_password('1'))
        profile.refresh_from_db()
        self.assertFalse(profile.must_change_password)

        self.client.force_login(self.other_teacher)
        denied = self.patch_json(f'/api/v1/students/{student_id}/', {'status': 'disabled'})
        self.assertEqual(denied.status_code, 404)

        self.client.force_login(self.teacher)
        disabled = self.patch_json(f'/api/v1/students/{student_id}/', {'status': 'disabled'})
        self.assertEqual(disabled.status_code, 200)
        profile.refresh_from_db()
        profile.user.refresh_from_db()
        self.assertEqual(profile.status, AccountProfile.Status.DISABLED)
        self.assertFalse(profile.user.is_active)

    def test_import_preview_and_confirm_are_validated(self):
        self.client.force_login(self.teacher)
        valid_csv = (
            '用户名,姓名,学号,初始密码\n'
            'student002,学生乙,S002,123456\n'
        ).encode('utf-8-sig')
        preview = self.client.post('/api/v1/students/import/preview/', {
            'learning_class_id': self.own_class.id,
            'file': SimpleUploadedFile('students.csv', valid_csv, content_type='text/csv'),
        })
        self.assertEqual(preview.status_code, 200)
        payload = preview.json()['data']
        self.assertTrue(payload['can_confirm'])
        self.assertFalse(AccountProfile.objects.filter(student_number='S002').exists())

        confirmed = self.post_json('/api/v1/students/import/confirm/', {
            'learning_class_id': self.own_class.id,
            'rows': payload['rows'],
        })
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(confirmed.json()['data']['created'], 1)
        imported_profile = AccountProfile.objects.get(student_number='S002')
        self.assertFalse(imported_profile.must_change_password)
        self.assertTrue(imported_profile.user.check_password('123456'))

        invalid = self.post_json('/api/v1/students/import/confirm/', {
            'learning_class_id': self.own_class.id,
            'rows': [
                {'username': 'student003', 'display_name': '学生丙', 'student_number': 'S003',
                 'password': '123456'},
                {'username': '', 'display_name': '学生丁', 'student_number': 'S004',
                 'password': '123456'},
            ],
        })
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(AccountProfile.objects.filter(student_number='S003').exists())

    def test_student_password_is_required_but_has_no_strength_rule(self):
        self.client.force_login(self.teacher)
        missing = self.post_json('/api/v1/students/', {
            'username': 'student004', 'display_name': '学生丁', 'student_number': 'S004',
            'password': '', 'learning_class_id': self.own_class.id,
        })
        self.assertEqual(missing.status_code, 400)

        created = self.post_json('/api/v1/students/', {
            'username': 'student004', 'display_name': '学生丁', 'student_number': 'S004',
            'password': '1', 'learning_class_id': self.own_class.id,
        })
        self.assertEqual(created.status_code, 201)

    def test_admin_can_delete_student_with_protected_learning_history(self):
        student = get_user_model().objects.create_user('delete_student', password='test-password')
        AccountProfile.objects.create(
            user=student,
            role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE,
            student_number='DELETE001',
        )
        Enrollment.objects.create(learning_class=self.own_class, student=student)
        interaction = AIInteraction.objects.create(
            user=student,
            provider='test',
            model_name='test-model',
            question='待删除测试问题',
        )

        self.client.force_login(self.teacher)
        denied = self.client.delete(f'/api/v1/students/{student.id}/')
        self.assertEqual(denied.status_code, 403)

        self.client.force_login(self.admin)
        deleted = self.client.delete(f'/api/v1/students/{student.id}/')
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(pk=student.id).exists())
        self.assertFalse(AIInteraction.objects.filter(pk=interaction.id).exists())
