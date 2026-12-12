from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from classes.models import LearningClass
from courses.models import Course

from .resource_locks import ResourceBusy, single_process_group_slot


class ResourceLockTests(SimpleTestCase):
    def test_second_holder_fails_fast(self):
        with TemporaryDirectory(dir=settings.BASE_DIR) as lock_dir:
            with override_settings(RESOURCE_LOCK_DIR=lock_dir):
                with single_process_group_slot('limited-resource', timeout=0.01):
                    with self.assertRaises(ResourceBusy):
                        with single_process_group_slot('limited-resource', timeout=0.01):
                            pass

    def test_file_open_failure_releases_thread_slot(self):
        with TemporaryDirectory(dir=settings.BASE_DIR) as lock_dir:
            with override_settings(RESOURCE_LOCK_DIR=lock_dir):
                with patch('core.resource_locks.Path.open', side_effect=PermissionError):
                    with self.assertRaises(PermissionError):
                        with single_process_group_slot('unwritable-resource', timeout=0.01):
                            pass

                with single_process_group_slot('unwritable-resource', timeout=0.01):
                    pass


class HealthEndpointTests(TestCase):
    def test_liveness_and_database_readiness(self):
        health = self.client.get('/api/v1/health/')
        ready = self.client.get('/api/v1/ready/')
        self.assertEqual(health.status_code, 200)
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json()['data']['database'], 'ok')


class AdminFrameSecurityTests(TestCase):
    def test_admin_pages_allow_only_same_origin_frames(self):
        admin = get_user_model().objects.create_superuser(
            username='frame-admin',
            email='frame-admin@example.com',
            password='test-password',
        )
        self.client.force_login(admin)

        response = self.client.get('/admin/auth/user/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['X-Frame-Options'], 'SAMEORIGIN')


class CapacityDataLifecycleTests(TestCase):
    def test_unique_capacity_dataset_is_fully_cleaned(self):
        users = get_user_model()
        existing = users.objects.create_user('existing-user', password='test-password')
        baseline = {
            'users': users.objects.count(),
            'classes': LearningClass.objects.count(),
            'courses': Course.objects.count(),
        }

        call_command(
            'seed_capacity_data', prefix='testcapacity', students=2, items=2,
            password='TemporaryCapacity2026', reset_activity=True,
        )
        self.assertEqual(users.objects.filter(username__startswith='testcapacity_').count(), 3)
        self.assertEqual(LearningClass.objects.count(), baseline['classes'] + 1)
        self.assertEqual(Course.objects.count(), baseline['courses'] + 1)

        call_command('seed_capacity_data', prefix='testcapacity', cleanup=True)
        self.assertEqual(users.objects.filter(username__startswith='testcapacity_').count(), 0)
        self.assertEqual(users.objects.count(), baseline['users'])
        self.assertEqual(LearningClass.objects.count(), baseline['classes'])
        self.assertEqual(Course.objects.count(), baseline['courses'])
        self.assertTrue(users.objects.filter(pk=existing.pk).exists())
