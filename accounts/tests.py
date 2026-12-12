from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.test import override_settings
from unittest.mock import patch

from .models import AccountProfile
from .models import MiniProgramSession, WechatIdentity


class AuthenticationApiTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.admin = get_user_model().objects.create_superuser(
            username='admin_test', email='admin@example.test', password='safe-test-password'
        )

    def csrf(self):
        response = self.client.get('/api/v1/auth/csrf/')
        self.assertEqual(response.status_code, 200)
        return self.client.cookies['csrftoken'].value

    def test_health_and_anonymous_me(self):
        health = self.client.get('/api/v1/health/')
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()['data']['status'], 'ok')
        me = self.client.get('/api/v1/auth/me/')
        self.assertEqual(me.status_code, 401)
        self.assertEqual(me.json()['error']['code'], 'not_authenticated')

    def test_login_requires_csrf_and_returns_session_user(self):
        blocked = self.client.post('/api/v1/auth/login/', {
            'username': 'admin_test', 'password': 'safe-test-password',
        })
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(blocked.json()['error']['code'], 'csrf_failed')

        token = self.csrf()
        login = self.client.post('/api/v1/auth/login/', {
            'username': 'admin_test', 'password': 'safe-test-password',
        }, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.json()['data']['role'], 'admin')
        self.assertEqual(self.client.get('/api/v1/auth/me/').json()['data']['username'], 'admin_test')

        token = self.client.cookies['csrftoken'].value
        logout = self.client.post('/api/v1/auth/logout/', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(self.client.get('/api/v1/auth/me/').status_code, 401)

    def test_pending_teacher_cannot_login(self):
        teacher = get_user_model().objects.create_user(
            username='teacher_test', password='safe-test-password'
        )
        AccountProfile.objects.create(user=teacher, role=AccountProfile.Role.TEACHER)
        token = self.csrf()
        blocked = self.client.post('/api/v1/auth/login/', {
            'username': 'teacher_test', 'password': 'safe-test-password',
        }, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(blocked.json()['error']['code'], 'account_unavailable')

        teacher.account_profile.status = AccountProfile.Status.ACTIVE
        teacher.account_profile.save(update_fields=['status'])
        allowed = self.client.post('/api/v1/auth/login/', {
            'username': 'teacher_test', 'password': 'safe-test-password',
        }, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.json()['data']['role'], 'teacher')

        teacher.account_profile.status = AccountProfile.Status.DISABLED
        teacher.account_profile.save(update_fields=['status'])
        denied = self.client.get('/api/v1/auth/me/')
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()['error']['code'], 'permission_denied')

    def test_teacher_registration_requires_admin_approval_before_login(self):
        token = self.csrf()
        response = self.client.post('/api/v1/auth/teacher-register/', {
            'username': 'teacher_apply',
            'display_name': '申请教师',
            'teacher_number': 'T-1001',
            'password': 'Complex-pass-2026',
        }, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 201)
        profile = AccountProfile.objects.get(user__username='teacher_apply')
        self.assertEqual(profile.role, AccountProfile.Role.TEACHER)
        self.assertEqual(profile.status, AccountProfile.Status.PENDING)
        self.assertEqual(profile.user.email, '')
        self.assertIn('等待管理员审核', response.json()['data']['message'])

        blocked = self.client.post('/api/v1/auth/login/', {
            'username': 'teacher_apply', 'password': 'Complex-pass-2026',
        }, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(blocked.json()['error']['code'], 'account_unavailable')

        duplicate = self.client.post('/api/v1/auth/teacher-register/', {
            'username': 'teacher_apply',
            'display_name': '另一位教师',
            'teacher_number': 'T-1002',
            'password': 'Complex-pass-2026',
        }, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn('username', duplicate.json()['error']['details'])

    def test_password_change_keeps_session_and_invalidates_old_password(self):
        token = self.csrf()
        self.client.post('/api/v1/auth/login/', {
            'username': 'admin_test', 'password': 'safe-test-password',
        }, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        token = self.client.cookies['csrftoken'].value

        changed = self.client.post('/api/v1/auth/password/', {
            'current_password': 'safe-test-password',
            'new_password': 'New-safe-password-2026',
        }, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(self.client.get('/api/v1/auth/me/').status_code, 200)

        self.admin.refresh_from_db()
        self.assertFalse(self.admin.check_password('safe-test-password'))
        self.assertTrue(self.admin.check_password('New-safe-password-2026'))

    def test_student_can_change_to_password_without_strength_restrictions(self):
        student = get_user_model().objects.create_user(
            username='student_simple_password', password='student-original-password',
        )
        AccountProfile.objects.create(
            user=student,
            role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE,
            student_number='SIMPLE-001',
        )
        token = self.csrf()
        login = self.client.post('/api/v1/auth/login/', {
            'username': 'student_simple_password',
            'password': 'student-original-password',
        }, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(login.status_code, 200)

        token = self.client.cookies['csrftoken'].value
        changed = self.client.post('/api/v1/auth/password/', {
            'current_password': 'student-original-password',
            'new_password': '1',
        }, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(changed.status_code, 200)
        student.refresh_from_db()
        self.assertTrue(student.check_password('1'))

    def test_only_admin_can_list_active_teachers(self):
        teacher = get_user_model().objects.create_user(
            username='active_teacher', password='safe-test-password', first_name='任课教师',
        )
        AccountProfile.objects.create(
            user=teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='T-2001',
        )
        self.client.force_login(self.admin)
        response = self.client.get('/api/v1/teachers/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data'][0]['teacher_number'], 'T-2001')

        self.client.force_login(teacher)
        denied = self.client.get('/api/v1/teachers/')
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()['error']['code'], 'permission_denied')

    def test_admin_can_list_and_approve_pending_teacher_application(self):
        teacher = get_user_model().objects.create_user(
            username='pending_review_teacher', password='Complex-pass-2026', first_name='待审教师',
        )
        profile = AccountProfile.objects.create(
            user=teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.PENDING, teacher_number='T-REVIEW-01',
        )

        self.client.force_login(self.admin)
        listed = self.client.get('/api/v1/admin/teacher-applications/')
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()['data']['count'], 1)
        self.assertEqual(listed.json()['data']['items'][0]['username'], 'pending_review_teacher')
        self.assertNotIn('password', listed.json()['data']['items'][0])

        token = self.csrf()
        approved = self.client.post(
            f'/api/v1/admin/teacher-applications/{profile.id}/approve/',
            content_type='application/json', HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(approved.status_code, 200, approved.content)
        profile.refresh_from_db()
        self.assertEqual(profile.status, AccountProfile.Status.ACTIVE)
        self.assertEqual(profile.approved_by, self.admin)
        self.assertIsNotNone(profile.approved_at)

        repeated = self.client.post(
            f'/api/v1/admin/teacher-applications/{profile.id}/approve/',
            content_type='application/json', HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(repeated.status_code, 409)
        self.assertEqual(repeated.json()['error']['code'], 'already_reviewed')

    def test_non_admin_cannot_review_teacher_applications(self):
        teacher = get_user_model().objects.create_user(
            username='ordinary_teacher', password='Complex-pass-2026', first_name='普通教师',
        )
        AccountProfile.objects.create(
            user=teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='T-NO-REVIEW',
        )
        self.client.force_login(teacher)
        denied = self.client.get('/api/v1/admin/teacher-applications/')
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()['error']['code'], 'permission_denied')

    def test_admin_can_reset_teacher_password_without_exposing_it(self):
        teacher = get_user_model().objects.create_user(
            username='teacher_password_reset', password='Original-pass-2026', first_name='重置教师',
        )
        profile = AccountProfile.objects.create(
            user=teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='T-RESET-01',
        )
        self.client.force_login(self.admin)
        token = self.csrf()

        response = self.client.post(
            f'/api/v1/admin/teacher-applications/{profile.id}/reset-password/',
            {'new_password': 'Temporary-pass-2026'},
            content_type='application/json', HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn('Temporary-pass-2026', response.content.decode())
        teacher.refresh_from_db()
        profile.refresh_from_db()
        self.assertFalse(teacher.check_password('Original-pass-2026'))
        self.assertTrue(teacher.check_password('Temporary-pass-2026'))
        self.assertFalse(profile.must_change_password)
        self.assertEqual(profile.password_version, 2)

    def test_login_throttle_does_not_block_distinct_students_behind_one_nat(self):
        token = self.csrf()
        statuses = []
        for index in range(12):
            response = self.client.post(
                '/api/v1/auth/login/',
                {'username': f'nat_student_{index}', 'password': 'wrong-password'},
                content_type='application/json',
                REMOTE_ADDR='203.0.113.10',
                HTTP_X_CSRFTOKEN=token,
            )
            statuses.append(response.status_code)
        self.assertEqual(statuses, [401] * 12)

    def test_login_throttle_still_limits_repeated_attempts_for_one_account(self):
        token = self.csrf()
        statuses = []
        for _index in range(11):
            response = self.client.post(
                '/api/v1/auth/login/',
                {'username': 'same_target', 'password': 'wrong-password'},
                content_type='application/json',
                REMOTE_ADDR='203.0.113.11',
                HTTP_X_CSRFTOKEN=token,
            )
            statuses.append(response.status_code)
        self.assertEqual(statuses[:10], [401] * 10)
        self.assertEqual(statuses[10], 429)


@override_settings(WECHAT_MINIAPP_ENABLED=True, WECHAT_APP_ID='wx-test-app')
class MiniProgramAuthenticationTests(TestCase):
    def setUp(self):
        self.student = get_user_model().objects.create_user(
            username='mini_student', password='Mini-safe-password-2026', first_name='小程序学生',
        )
        self.profile = AccountProfile.objects.create(
            user=self.student, role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE, student_number='MINI001',
        )

    def post_json(self, path, data):
        return self.client.post(path, data, content_type='application/json')

    @patch('accounts.mini_views.exchange_wechat_code')
    def test_first_login_binds_then_auto_logs_in_and_logout_revokes(self, exchange):
        exchange.return_value = {'appid': 'wx-test-app', 'openid': 'openid-001', 'unionid': ''}
        first = self.post_json('/api/v1/mini/auth/login/', {'code': 'first-code'})
        self.assertEqual(first.status_code, 200)
        self.assertFalse(first.json()['data']['bound'])

        bound = self.post_json('/api/v1/mini/auth/bind/', {
            'bind_ticket': first.json()['data']['bind_ticket'],
            'username': 'mini_student',
            'password': 'Mini-safe-password-2026',
        })
        self.assertEqual(bound.status_code, 200, bound.content)
        token = bound.json()['data']['token']
        self.assertTrue(WechatIdentity.objects.filter(user=self.student).exists())
        me = self.client.get('/api/v1/mini/me/', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()['data']['role'], 'student')

        logout = self.post_json_with_token('/api/v1/mini/auth/logout/', {}, token)
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(self.client.get(
            '/api/v1/mini/me/', HTTP_AUTHORIZATION=f'Bearer {token}',
        ).status_code, 401)

        again = self.post_json('/api/v1/mini/auth/login/', {'code': 'next-code'})
        self.assertTrue(again.json()['data']['bound'])

    def post_json_with_token(self, path, data, token):
        return self.client.post(
            path, data, content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {token}',
        )

    @patch('accounts.mini_views.exchange_wechat_code')
    def test_one_wechat_cannot_bind_two_students(self, exchange):
        exchange.return_value = {'appid': 'wx-test-app', 'openid': 'openid-shared', 'unionid': ''}
        WechatIdentity.objects.create(
            user=self.student, appid='wx-test-app', openid='openid-shared',
        )
        response = self.post_json('/api/v1/mini/auth/login/', {'code': 'code'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['data']['bound'])

    def test_password_version_invalidates_existing_token(self):
        from .mini_services import issue_mini_token

        token, _session = issue_mini_token(self.student)
        self.profile.password_version += 1
        self.profile.save(update_fields=('password_version', 'updated_at'))
        response = self.client.get('/api/v1/mini/me/', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(MiniProgramSession.objects.filter(user=self.student).count(), 1)
