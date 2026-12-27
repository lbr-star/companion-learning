"""Opt-in smoke tests with a real judge image: manage.py test practice.docker_integration."""
from decimal import Decimal
from time import monotonic, sleep
from uuid import uuid4

from django.conf import settings
from django.test import TestCase, TransactionTestCase

from challenge import tests as challenge_fixtures
from challenge.models import ChallengeAttempt
from practice import tests as practice_fixtures
from practice.models import Attempt, Question
from practice.judge_queue import drain


class ProgrammingDockerTests(TestCase):
    def api(self, method, url, payload=None):
        response = getattr(self.client, method)(url, payload, content_type='application/json')
        self.assertIn(response.status_code, (200, 201), response.content[:500])
        return response.json()['data']

    def test_practice(self):
        fixture = practice_fixtures.PracticeLifecycleApiTests()
        fixture.client = self.client
        fixture.setUp()
        root = f'/api/v1/practices/{fixture.create_practice()}/'
        self.exercise(root, root, fixture.student, Attempt)

    def test_challenge(self):
        fixture = challenge_fixtures.ChallengeLifecycleApiTests()
        fixture.client = self.client
        fixture.setUp()
        root = f'/api/v1/challenges/{fixture.create_campaign(status="draft")}/'
        level = self.api('post', root + 'levels/', {
            'title': '试运行联调', 'order': 1, 'pass_score': '60.00',
            'max_attempts': 3, 'points_reward': 90,
        })
        self.exercise(root, root + f'levels/{level["id"]}/', fixture.student, ChallengeAttempt)

    def exercise(self, root, base, student, attempts):
        preview_url = '/api/v1/programming/preview/'
        rules = {'collapse_whitespace': True, 'ignore_case': True, 'float_tolerance': '0.0001'}
        cases = [
            {'input': '1', 'expected_output': 'VALUE 1'},
            {'input': '27', 'expected_output': 'VALUE 27', 'is_hidden': True},
        ]
        partial = 'print("value   1.0001")'
        correct = 'print("value  " + input() + ".0001")'
        config = {'test_cases': cases, 'answer_config': rules}
        trial = self.api('post', preview_url, {**config, 'source': partial})
        self.assertEqual(trial['passed_tests'], 1, trial)
        self.assertEqual(trial['test_results'][1]['expected_output'], 'VALUE 27')
        question = self.api('post', base + 'questions/', {
            **config, 'answer_config': {**rules, 'preview_failed': [2]},
            'question_type': 'programming', 'prompt': '输出数值', 'points': '100.00', 'order': 1,
        })
        qid = question['id']
        warnings = root + 'preview-warnings/'
        self.assertEqual(self.api('get', warnings)['warnings'][0]['failed'], [2])
        verified = self.api('post', preview_url, {**config, 'source': correct})
        self.assertEqual(verified['passed_tests'], 2, verified)
        question_path = base + f'questions/{qid}/'
        self.api('patch', question_path, {'answer_config': rules})
        self.assertFalse(self.api('get', warnings)['warnings'])
        self.api('patch', root, {'status': 'published'})

        self.client.force_login(student)
        public = self.api('get', base + 'questions/')[0]
        self.assertNotIn('test_cases', public)
        self.assertNotIn('answer_config', public)
        self.assertNotIn(correct, str(public))
        for source, line, message in (
            ('x = 1\nif True print(x)', 2, 'SyntaxError'),
            ('def a():\n    b()\ndef b():\n    c()\ndef c():\n    1 / 0\na()', 6, 'ZeroDivisionError'),
            (f'print("x" * {settings.CODE_EXECUTOR_MAX_OUTPUT_CHARS + 1})', 1, '输出超过'),
        ):
            output = self.api('post', question_path + 'run/', {'source': source})
            self.assertIn(message, output['stderr'])
            self.assertEqual(output['error_line'], line)
        self.assertFalse(attempts.objects.exists())
        for source, expected, score in ((partial, trial, 50), (correct, verified, 100)):
            token = str(uuid4())
            queued = self.client.post(base + 'submit/', {
                'answers': {str(qid): source}, 'judge_token': token,
            }, content_type='application/json')
            self.assertEqual(queued.status_code, 202, queued.content[:500])
            drain()
            result = self.api('get', f'/api/v1/programming/jobs/{token}/')['attempt']
            detail = result['result_details'][0]
            self.assertEqual(detail['passed_tests'], expected['passed_tests'])
            self.assertEqual(Decimal(detail['awarded']), score)
            self.assertEqual(Decimal(result['score']), score)
            self.assertEqual(result['passed'], score == 100)
            self.assertEqual(detail['test_results'][1], {'index': 2, 'hidden': True, 'passed': score == 100})
        self.assertEqual(attempts.objects.count(), 2)


class BackgroundJudgeTests(TransactionTestCase):
    def test_worker_completes_without_polling_or_resubmission(self):
        fixture = practice_fixtures.PracticeLifecycleApiTests()
        fixture.client = self.client
        fixture.setUp()
        pk = fixture.create_practice()
        question = Question.objects.create(
            practice_id=pk, question_type='programming', prompt='输出和', programming_language='python',
            test_cases=[{'input': '1 2', 'expected_output': '3', 'is_hidden': True}],
        )
        fixture.publish_practice(pk)
        self.client.force_login(fixture.student)
        token = str(uuid4())
        response = self.client.post(f'/api/v1/practices/{pk}/submit/', {
            'answers': {str(question.pk): 'print(sum(map(int, input().split())))'},
            'judge_token': token,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 202, response.content)
        deadline = monotonic() + settings.CODE_EXECUTOR_TOTAL_TIMEOUT + 8
        while monotonic() < deadline and not Attempt.objects.filter(practice_id=pk).exists():
            sleep(0.25)
        status = self.client.get(f'/api/v1/programming/jobs/{token}/').json()['data']
        self.assertEqual(status['state'], 'done', status)
        self.assertTrue(status['attempt']['passed'])
        self.assertEqual(Attempt.objects.filter(practice_id=pk).count(), 1)
