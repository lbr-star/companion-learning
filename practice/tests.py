import json
import subprocess
import sys
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from accounts.models import AccountProfile
from classes.models import Enrollment, LearningClass
from courses.models import (
    Course, CourseClass, CourseSection, CourseTask, KnowledgePoint,
)
from .judge_queue import drain
from .models import Attempt, JudgeJob, Practice, Question
from .code_executor import (
    CodeExecutionError, CodeExecutorBusy, SandboxUnavailable,
    _CONTAINER_RUNNER, _execute_python_cases_unlocked, execute_python_cases,
)
from .services import _grade_programming_question, _grade_standard_question, _outputs_match


class StandardQuestionStrictGradingTests(SimpleTestCase):
    def test_single_choice_requires_exact_teacher_answer(self):
        question = SimpleNamespace(
            question_type='single_choice', correct_answer='完整答案',
            answer_config={}, points=Decimal('10.00'),
        )

        self.assertTrue(_grade_standard_question(question, '完整答案')[1])
        self.assertFalse(_grade_standard_question(question, ' 完整答案')[1])
        self.assertFalse(_grade_standard_question(question, '完整答案 ')[1])
        self.assertFalse(_grade_standard_question(question, '完整答案\n')[1])

    def test_true_false_requires_exact_teacher_answer(self):
        question = SimpleNamespace(
            question_type='true_false', correct_answer='正确',
            answer_config={}, points=Decimal('10.00'),
        )

        self.assertTrue(_grade_standard_question(question, '正确')[1])
        self.assertFalse(_grade_standard_question(question, '正确 ')[1])
        self.assertFalse(_grade_standard_question(question, 'TRUE')[1])

    def test_multiple_choice_requires_exact_option_texts(self):
        question = SimpleNamespace(
            question_type='multiple_choice', correct_answer='',
            answer_config={'accepted_answers': ['选项 A', '选项 B']},
            points=Decimal('10.00'),
        )

        self.assertTrue(_grade_standard_question(question, ['选项 B', '选项 A'])[1])
        self.assertFalse(_grade_standard_question(question, ['选项 A', '选项 B '])[1])
        self.assertFalse(_grade_standard_question(question, ['选项 A', '选项 B', '选项 B'])[1])

    def test_code_style_short_answer_preserves_all_formatting(self):
        standard_code = 'def add(a, b):\n    return a + b'
        question = SimpleNamespace(
            question_type='short_answer', correct_answer='',
            answer_config={
                'accepted_answers': [standard_code], 'case_sensitive': True,
                'strict_code': True,
            },
            points=Decimal('10.00'),
        )

        self.assertTrue(_grade_standard_question(question, standard_code)[1])
        self.assertFalse(_grade_standard_question(
            question, 'def add(a, b):\n  return a + b',
        )[1])
        self.assertFalse(_grade_standard_question(question, f'{standard_code}\n')[1])
        self.assertFalse(_grade_standard_question(
            question, 'def add(a, b):\n    return A + B',
        )[1])


class CodeExecutorCommandTests(SimpleTestCase):
    def test_output_limit_allows_final_newline_but_never_passes_a_truncated_prefix(self):
        response = subprocess.run(
            [sys.executable, '-X', 'utf8', '-I', '-S', '-c', _CONTAINER_RUNNER],
            input=json.dumps({
                'source': 'print(input())', 'output_limit': 32,
                'cases': [{'input': 'a' * 32}, {'input': 'a' * 33}, {'input': 'ok'}],
            }),
            capture_output=True, text=True, encoding='utf-8', check=True, timeout=5,
        )
        full, overflow, normal = json.loads(response.stdout)['results']
        self.assertEqual(full['stderr'], '')
        self.assertEqual(full['stdout'], 'a' * 32)
        self.assertIn('输出超过', overflow['stderr'])
        self.assertEqual(overflow['error_line'], 1)
        self.assertEqual(normal['stdout'], 'ok\n')
        self.assertEqual(normal['stderr'], '')

    @override_settings(CODE_EXECUTOR_MAX_OUTPUT_CHARS=4)
    @patch('practice.code_executor.shutil.which', return_value='/usr/bin/docker')
    @patch('practice.code_executor.subprocess.run')
    def test_invalid_or_oversize_container_result_cannot_be_graded_as_empty(self, run, _which):
        run.return_value.returncode = 0
        for payload in (None, {'results': [{}]}, {'results': [{'stdout': '12345', 'stderr': ''}]}):
            run.return_value.stdout = json.dumps(payload)
            with self.assertRaises(CodeExecutionError):
                _execute_python_cases_unlocked(source='pass', cases=[{'input': ''}])

    def test_runner_reports_submission_lines_for_fixed_diagnostic_fixtures(self):
        # Unit-test the container entry point with fixed fixtures only. No user input or DB.
        for source, line, kind in (
            ('x = 1\nif True print(x)', 2, 'SyntaxError'),
            ('def a():\n    b()\ndef b():\n    c()\ndef c():\n    1 / 0\na()', 6, 'ZeroDivisionError'),
        ):
            with self.subTest(kind=kind):
                response = subprocess.run(
                    [sys.executable, '-X', 'utf8', '-I', '-S', '-c', _CONTAINER_RUNNER],
                    input=json.dumps({'source': source, 'cases': [{'input': ''}, {'input': 'a'}]}),
                    capture_output=True, text=True, encoding='utf-8', check=True, timeout=5,
                )
                results = json.loads(response.stdout)['results']
                self.assertEqual(len(results), 2)
                for result in results:
                    self.assertIn(kind, result['stderr'])
                    self.assertIn('submission.py', result['stderr'])
                    self.assertEqual(result['error_line'], line)

    def test_output_rules_are_independent_and_preserve_line_and_token_boundaries(self):
        rules = {'ignore_case': True, 'collapse_whitespace': True, 'float_tolerance': '0.0001'}
        self.assertTrue(_outputs_match(' OK\t 1.0001\n-2e0', 'ok 1\n-2', rules))
        self.assertFalse(_outputs_match('OK 1.00011', 'ok 1', rules))
        self.assertFalse(_outputs_match('ok 1\n2', 'ok 1 2', rules))
        self.assertFalse(_outputs_match('a1.0', 'a1', rules))
        self.assertFalse(_outputs_match('1.0  2', '1 2', {'float_tolerance': '0.1'}))
        self.assertFalse(_outputs_match('A', 'a', {}))
        self.assertFalse(_outputs_match('1.0', '1', {}))
        self.assertFalse(_outputs_match('1e999999999', '1', rules))

    @patch('practice.services.execute_python_cases')
    def test_programming_grades_result_instead_of_source_code(self, execute_python_cases):
        question = SimpleNamespace(
            test_cases=[{'input': '6 7\n', 'expected_output': '42\n'}],
            points=Decimal('10.00'),
        )
        execute_python_cases.return_value = [
            {'stdout': '42   \r\n\r\n', 'stderr': ''},
        ]

        source, correct, awarded, details = _grade_programming_question(
            question,
            'a, b = map(int, input().split())\nprint(a * b)',
        )

        self.assertTrue(correct)
        self.assertEqual(awarded, Decimal('10.00'))
        self.assertEqual(details['passed_tests'], 1)
        self.assertIn('print(a * b)', source)

    @patch('practice.services.execute_python_cases')
    def test_unchanged_starter_code_submission_is_rejected_without_running_sandbox(self, execute_python_cases):
        starter = 'def solve():\n    # TODO\n    pass\nprint(solve())\n'
        question = SimpleNamespace(
            test_cases=[],
            starter_code=starter,
            points=Decimal('100.00'),
        )

        # Exact untouched starter_code -> 0 points, sandbox not even called
        _, correct, awarded, details = _grade_programming_question(question, starter)
        self.assertFalse(correct)
        self.assertEqual(awarded, Decimal('0'))
        self.assertEqual(details['passed_tests'], 0)
        self.assertIn('初始代码模板', details['test_results'][0]['error'])
        execute_python_cases.assert_not_called()

        # Adding only comments and blank lines -> still rejected
        tweaked = starter + '\n# just a comment\n   \n'
        _, correct2, awarded2, _ = _grade_programming_question(question, tweaked)
        self.assertFalse(correct2)
        self.assertEqual(awarded2, Decimal('0'))
        execute_python_cases.assert_not_called()

        # Real code edit -> runs sandbox normally
        execute_python_cases.return_value = [{'stdout': '42\n', 'stderr': ''}]
        edited = starter.replace('pass', 'return 42')
        _, correct3, awarded3, _ = _grade_programming_question(question, edited)
        self.assertTrue(correct3)
        self.assertEqual(awarded3, Decimal('100.00'))
        execute_python_cases.assert_called_once()

    @override_settings(
        CODE_EXECUTOR_ENABLED=True,
        CODE_EXECUTOR_CPUS='0',
        CODE_EXECUTOR_MEMORY='384m',
        CODE_EXECUTOR_MEMORY_SWAP='384m',
        CODE_EXECUTOR_TMPFS_SIZE='32m',
    )
    @patch('practice.code_executor.shutil.which', return_value='/usr/bin/docker')
    @patch('practice.code_executor.subprocess.run')
    def test_host_level_cpu_quota_can_replace_container_cpu_flag(self, run, _which):
        run.return_value.returncode = 0
        run.return_value.stdout = json.dumps({'results': [{'stdout': '42\n', 'stderr': ''}]})
        run.return_value.stderr = ''

        result = _execute_python_cases_unlocked(source='print(42)', cases=[{'input': ''}])

        command = run.call_args.args[0]
        self.assertNotIn('--cpus', command)
        self.assertIn('--memory', command)
        self.assertEqual(command[command.index('--memory') + 1], '384m')
        self.assertIn('--memory-swap', command)
        self.assertEqual(command[command.index('--memory-swap') + 1], '384m')
        self.assertIn('--pids-limit', command)
        self.assertIn('/tmp:rw,noexec,nosuid,size=32m', command)
        self.assertIn('OPENBLAS_NUM_THREADS=1', command)
        self.assertIn('-I', command)
        self.assertNotIn('-S', command)
        self.assertEqual(result[0]['stdout'], '42\n')

    @override_settings(CODE_EXECUTOR_ENABLED=True, CODE_EXECUTOR_MEMORY='512m')
    @patch('practice.code_executor.shutil.which', return_value='/usr/bin/docker')
    @patch('practice.code_executor.subprocess.run')
    def test_oom_exit_code_137_returns_clear_memory_limit_message(self, run, _which):
        run.return_value.returncode = 137
        run.return_value.stdout = ''
        run.return_value.stderr = 'WARNING: docker cli warning'
        with self.assertRaisesMessage(CodeExecutionError, '程序内存超出限制（512m）'):
            _execute_python_cases_unlocked(source='x = [0] * 10**9', cases=[{'input': ''}])

    @patch('practice.code_executor.single_process_group_slot', side_effect=PermissionError)
    def test_resource_lock_failure_is_reported_as_sandbox_unavailable(self, _slot):
        with self.assertRaisesMessage(
            SandboxUnavailable, '判题服务暂时不可用，请联系管理员',
        ):
            execute_python_cases(source='print(42)', cases=[{'input': ''}])


class PracticeLifecycleApiTests(TestCase):
    @patch('practice.services.execute_python_cases')
    def test_preview_permissions_grading_and_saved_warning(self, run):
        path = '/api/v1/programming/preview/'
        rules = {'ignore_case': True, 'collapse_whitespace': True, 'float_tolerance': '0.0001'}
        data = {'source': 'print(input())', 'answer_config': rules, 'test_cases': [
            {'input': 'a', 'expected_output': 'VALUE 1'},
            {'input': 'b', 'expected_output': 'VALUE 2', 'is_hidden': True},
        ]}
        self.client.force_login(self.student)
        self.assertEqual(self.post_json(path, data).status_code, 403)
        self.client.force_login(self.teacher)
        with self.settings(CODE_EXECUTOR_MAX_OUTPUT_CHARS=5):
            too_long = self.post_json(path, data)
            self.assertEqual(too_long.status_code, 400)
            self.assertIn('第 1 个用例期望输出超过 5 个字符', str(too_long.json()))
        for invalid in ['0', '-1', 'NaN', 'Infinity', '0.0000000000001']:
            response = self.post_json(path, {**data, 'answer_config': {'float_tolerance': invalid}})
            self.assertEqual(response.status_code, 400)
        run.assert_not_called()
        run.return_value = [{'stdout': 'value  1.0001', 'stderr': ''},
                            {'stdout': '', 'stderr': 'ValueError: bad', 'error_line': 1}]
        response = self.post_json(path, data)
        self.assertEqual(response.status_code, 200, response.content)
        preview = response.json()['data']
        self.assertEqual(preview['passed_tests'], 1)
        self.assertEqual(preview['test_results'][1]['error_line'], 1)
        self.assertEqual(preview['test_results'][1]['expected_output'], 'VALUE 2')
        self.assertNotIn('source', preview)
        self.assertFalse(Attempt.objects.exists())
        practice_id = self.create_practice()
        base = f'/api/v1/practices/{practice_id}/'
        payload = {'question_type': 'programming', 'prompt': '输出', 'points': '10.00', 'order': 1,
                   'test_cases': data['test_cases'], 'answer_config': {**rules, 'preview_failed': [2]}}
        saved = self.post_json(base + 'questions/', payload)
        self.assertEqual(saved.status_code, 201, saved.content)
        question_id = saved.json()['data']['id']
        warnings = base + 'preview-warnings/'
        self.assertEqual(self.client.get(warnings).json()['data']['warnings'][0]['failed'], [2])
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(warnings).status_code, 404)
        self.client.force_login(self.teacher)
        changed = self.patch_json(base + f'questions/{question_id}/', {'test_cases': data['test_cases'][::-1]})
        self.assertEqual(changed.status_code, 200, changed.content)
        self.assertTrue(changed.json()['data']['answer_config']['preview_pending'])
        self.assertEqual(self.client.get(warnings).json()['data']['warnings'][0]['failed'], [])
        self.patch_json(base + f'questions/{question_id}/', {'test_cases': data['test_cases']})
        self.patch_json(base + f'questions/{question_id}/', {'answer_config': rules})
        self.assertFalse(self.client.get(warnings).json()['data']['warnings'])
        self.publish_practice(practice_id)
        self.client.force_login(self.student)
        submitted = self.post_json(base + 'submit/', {'answers': {str(question_id): data['source']}})
        detail = submitted.json()['data']['result_details'][0]
        self.assertEqual(detail['passed_tests'], preview['passed_tests'])
        self.assertEqual(detail['test_results'][1], {'hidden': True, 'index': 2, 'passed': False})
        self.assertEqual(Decimal(detail['awarded']), Decimal('5'))

    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('practice_teacher', password='test-password')
        self.other_teacher = users.objects.create_user('other_practice_teacher', password='test-password')
        self.student = users.objects.create_user(
            'practice_student', password='test-password', first_name='练习学生',
        )
        self.outsider = users.objects.create_user('practice_outsider', password='test-password')
        for index, teacher in enumerate((self.teacher, self.other_teacher), start=1):
            AccountProfile.objects.create(
                user=teacher, role=AccountProfile.Role.TEACHER,
                status=AccountProfile.Status.ACTIVE, teacher_number=f'PT{index:03}',
            )
        for index, student in enumerate((self.student, self.outsider), start=1):
            AccountProfile.objects.create(
                user=student, role=AccountProfile.Role.STUDENT,
                status=AccountProfile.Status.ACTIVE, student_number=f'PS{index:03}',
            )
        self.learning_class = LearningClass.objects.create(
            code='PCLS1', name='练习班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(code='P101', name='练习课程', teacher=self.teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        self.section = CourseSection.objects.create(course=self.course, title='项目一', order=1)
        self.course_task = CourseTask.objects.create(
            section=self.section, title='任务一', order=1,
        )
        self.point = KnowledgePoint.objects.create(
            course=self.course, task=self.course_task, code='1.1.1',
            title='练习知识点', is_published=True,
        )

    def post_json(self, path, data):
        return self.client.post(path, json.dumps(data), content_type='application/json')

    def patch_json(self, path, data):
        return self.client.patch(path, json.dumps(data), content_type='application/json')

    def create_practice(self, status='draft', max_attempts=2):
        self.client.force_login(self.teacher)
        response = self.post_json('/api/v1/practices/', {
            'course': self.course.id,
            'learning_class': self.learning_class.id,
            'knowledge_point': self.point.id,
            'title': '第一次闯关',
            'instructions': '完成两道题',
            'pass_score': '60.00',
            'max_attempts': max_attempts,
            'due_at': (timezone.now() + timedelta(days=1)).isoformat(),
            'status': status,
        })
        self.assertEqual(response.status_code, 201)
        return response.json()['data']['id']

    def publish_practice(self, practice_id):
        response = self.patch_json(
            f'/api/v1/practices/{practice_id}/', {'status': 'published'},
        )
        self.assertEqual(response.status_code, 200, response.content)

    def queued_practice(self):
        pk = self.create_practice()
        q = Question.objects.create(practice_id=pk, question_type='programming', prompt='输出 3',
                                    programming_language='python', test_cases=[{'expected_output': '3'}])
        self.publish_practice(pk)
        self.client.force_login(self.student)
        return q, {'answers': {str(q.pk): 'print(3)'}, 'judge_token': str(uuid4())}

    @patch('practice.services.execute_python_cases')
    def test_queue_admission_recovery_and_deadline(self, run):
        q, data = self.queued_practice()
        base = f'/api/v1/practices/{q.practice_id}/'
        path = base + 'submit/'
        status = '/api/v1/programming/jobs/' + data['judge_token'] + '/'
        with patch('practice.code_executor.Path.read_text', return_value='MemAvailable: 190000 kB'):
            self.assertEqual(self.post_json(path, data).status_code, 429)
            self.assertFalse(JudgeJob.objects.exists())
        self.assertEqual(self.post_json(path, data).status_code, 202)
        self.assertEqual(self.post_json(path, data).json()['data']['position'], 1)
        self.assertEqual(self.post_json(path, dict(data, judge_token=str(uuid4()))).status_code, 409)
        self.assertEqual(self.post_json(base + f'questions/{q.pk}/run/', {'source': 'print(4)'}).status_code, 429)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(status).status_code, 404)
        Enrollment.objects.create(learning_class=self.learning_class, student=self.outsider)
        with self.settings(JUDGE_QUEUE_CAPACITY=1):
            self.assertEqual(self.post_json(path, dict(data, judge_token=str(uuid4()))).status_code, 429)
        self.assertFalse(Attempt.objects.exists())
        self.client.force_login(self.student)
        JudgeJob.objects.update(state='running', created_at=timezone.now() - timedelta(minutes=2))
        Practice.objects.filter(pk=q.practice_id).update(due_at=timezone.now() - timedelta(minutes=1))
        run.return_value = [{'stdout': '3', 'stderr': ''}]
        drain()
        drain()
        self.assertTrue(self.client.get(status).json()['data']['attempt']['passed'])
        self.assertEqual(JudgeJob.objects.get().answers, {})
        self.assertEqual(Attempt.objects.count(), 1)
        run.assert_called_once()

    @patch('practice.services.execute_python_cases', side_effect=SandboxUnavailable('服务不可用'))
    def test_fifo_failure_and_removed_enrollment_do_not_consume_attempts(self, run):
        q, data = self.queued_practice()
        path = f'/api/v1/practices/{q.practice_id}/submit/'
        self.assertEqual(self.post_json(path, data).status_code, 202)
        self.client.force_login(self.outsider)
        enrollment = Enrollment.objects.create(learning_class=self.learning_class, student=self.outsider)
        other = dict(data, judge_token=str(uuid4()))
        self.assertEqual(self.post_json(path, other).json()['data']['position'], 2)
        enrollment.delete()
        drain()
        self.assertEqual(JudgeJob.objects.filter(state='failed', answers={}).count(), 2)
        self.assertFalse(Attempt.objects.exists())
        run.assert_called_once()

    def add_questions(self, practice_id):
        choice = self.post_json(f'/api/v1/practices/{practice_id}/questions/', {
            'question_type': 'single_choice',
            'prompt': 'Python 中的列表类型是？',
            'options': ['list', 'dict', 'set'],
            'correct_answer': 'list',
            'explanation': 'list 表示列表。',
            'points': '50.00',
            'order': 1,
        })
        truth = self.post_json(f'/api/v1/practices/{practice_id}/questions/', {
            'question_type': 'true_false',
            'prompt': '元组可以直接修改。',
            'options': [],
            'correct_answer': '错误',
            'explanation': '元组不可变。',
            'points': '50.00',
            'order': 2,
        })
        self.assertEqual(choice.status_code, 201)
        self.assertEqual(truth.status_code, 201)
        return choice.json()['data']['id'], truth.json()['data']['id']

    def test_publish_answer_auto_grade_and_pass(self):
        practice_id = self.create_practice()
        choice_id, truth_id = self.add_questions(practice_id)
        self.publish_practice(practice_id)

        self.client.force_login(self.student)
        listed = self.client.get('/api/v1/practices/')
        self.assertEqual(listed.status_code, 200)
        self.assertTrue(listed.json()['data']['items'][0]['can_attempt'])
        questions = self.client.get(f'/api/v1/practices/{practice_id}/questions/')
        self.assertEqual(questions.status_code, 200)
        self.assertNotIn('correct_answer', questions.json()['data'][0])

        failed = self.post_json(f'/api/v1/practices/{practice_id}/submit/', {
            'answers': {str(choice_id): 'dict', str(truth_id): '错误'},
        })
        self.assertEqual(failed.status_code, 200)
        self.assertEqual(failed.json()['data']['percentage'], '50.00')
        self.assertFalse(failed.json()['data']['passed'])

        passed = self.post_json(f'/api/v1/practices/{practice_id}/submit/', {
            'answers': {str(choice_id): 'list', str(truth_id): '错误'},
        })
        self.assertEqual(passed.status_code, 200)
        self.assertEqual(passed.json()['data']['percentage'], '100.00')
        self.assertTrue(passed.json()['data']['passed'])
        self.assertEqual(Attempt.objects.filter(practice_id=practice_id).count(), 2)

        blocked = self.post_json(f'/api/v1/practices/{practice_id}/submit/', {
            'answers': {str(choice_id): 'list', str(truth_id): '错误'},
        })
        self.assertEqual(blocked.status_code, 409)

        history = self.client.get(f'/api/v1/practices/{practice_id}/attempts/')
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.json()['data']), 2)

    def test_draft_and_cross_teacher_access_are_denied(self):
        practice_id = self.create_practice(status='draft')
        self.add_questions(practice_id)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get('/api/v1/practices/').json()['data']['count'], 0)
        self.assertEqual(self.client.get(f'/api/v1/practices/{practice_id}/').status_code, 404)

        self.client.force_login(self.other_teacher)
        denied = self.patch_json(
            f'/api/v1/practices/{practice_id}/', {'title': '越权修改'},
        )
        self.assertEqual(denied.status_code, 404)

        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(f'/api/v1/practices/{practice_id}/questions/').status_code, 404)

    def test_invalid_question_and_unlimited_attempts(self):
        practice_id = self.create_practice(max_attempts=1)
        invalid = self.post_json(f'/api/v1/practices/{practice_id}/questions/', {
            'question_type': 'single_choice', 'prompt': '无效题',
            'options': ['重复', '重复'], 'correct_answer': '重复',
            'points': '10.00', 'order': 1,
        })
        self.assertEqual(invalid.status_code, 400)
        choice_id, truth_id = self.add_questions(practice_id)
        self.publish_practice(practice_id)
        self.client.force_login(self.student)
        for expected_number in range(1, 7):
            attempt = self.post_json(f'/api/v1/practices/{practice_id}/submit/', {
                'answers': {str(choice_id): 'dict', str(truth_id): '正确'},
            })
            self.assertEqual(attempt.status_code, 200, attempt.content)
            self.assertEqual(attempt.json()['data']['attempt_number'], expected_number)
            self.assertFalse(attempt.json()['data']['passed'])
        listed = self.client.get('/api/v1/practices/').json()['data']['items'][0]
        self.assertEqual(listed['max_attempts'], 0)
        self.assertEqual(listed['my_attempt_count'], 6)
        self.assertTrue(listed['can_attempt'])

    @patch('practice.services.execute_python_cases')
    def test_complex_question_types_and_programming_partial_credit(self, execute_python_cases):
        practice_id = self.create_practice()
        question_payloads = [
            {
                'question_type': 'multiple_choice', 'prompt': '哪些是序列？',
                'options': ['list', 'tuple', 'dict'],
                'answer_config': {'accepted_answers': ['list', 'tuple']},
                'correct_answer': '', 'points': '25.00', 'order': 1,
            },
            {
                'question_type': 'fill_blank', 'prompt': 'Python 作者？',
                'options': [], 'answer_config': {
                    'accepted_answers': ['Guido van Rossum'], 'case_sensitive': False,
                },
                'correct_answer': '', 'points': '25.00', 'order': 2,
            },
            {
                'question_type': 'short_answer', 'prompt': 'PEP 8 是什么？',
                'options': [], 'answer_config': {
                    'accepted_answers': ['Python 编码风格指南'], 'case_sensitive': False,
                },
                'correct_answer': '', 'points': '25.00', 'order': 3,
            },
            {
                'question_type': 'programming', 'prompt': '读入两个整数并输出和',
                'options': [], 'answer_config': {}, 'correct_answer': '',
                'programming_language': 'python', 'points': '25.00', 'order': 4,
                'test_cases': [
                    {'input': '1 2\n', 'expected_output': '3', 'is_hidden': False},
                    {'input': '2 3\n', 'expected_output': '5', 'is_hidden': True},
                ],
            },
        ]
        ids = []
        for payload in question_payloads:
            response = self.post_json(f'/api/v1/practices/{practice_id}/questions/', payload)
            self.assertEqual(response.status_code, 201, response.content)
            ids.append(response.json()['data']['id'])
        self.publish_practice(practice_id)

        self.client.force_login(self.student)
        questions = self.client.get(f'/api/v1/practices/{practice_id}/questions/')
        self.assertEqual(questions.status_code, 200)
        self.assertNotIn('answer_config', questions.json()['data'][0])
        self.assertNotIn('test_cases', questions.json()['data'][3])

        execute_python_cases.return_value = [
            {'stdout': '3\n', 'stderr': ''},
            {'stdout': '4\n', 'stderr': ''},
        ]
        response = self.post_json(f'/api/v1/practices/{practice_id}/submit/', {
            'answers': {
                str(ids[0]): ['tuple', 'list'],
                str(ids[1]): '  GUIDO   VAN ROSSUM ',
                str(ids[2]): 'Python 编码风格指南',
                str(ids[3]): 'a, b = map(int, input().split())\nprint(a + b)',
            },
        })
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['data']['percentage'], '87.50')
        programming = response.json()['data']['result_details'][3]
        self.assertEqual(programming['passed_tests'], 1)
        self.assertNotIn('expected_output', programming['test_results'][1])
        self.assertEqual(execute_python_cases.call_count, 1)

    @patch('practice.services.execute_python_cases')
    def test_programming_submission_fails_closed_without_sandbox(self, execute_python_cases):
        practice_id = self.create_practice()
        response = self.post_json(f'/api/v1/practices/{practice_id}/questions/', {
            'question_type': 'programming', 'prompt': '输出 hello',
            'options': [], 'correct_answer': '', 'answer_config': {},
            'programming_language': 'python', 'points': '10.00', 'order': 1,
            'test_cases': [{'input': '', 'expected_output': 'hello', 'is_hidden': True}],
        })
        question_id = response.json()['data']['id']
        self.publish_practice(practice_id)
        execute_python_cases.side_effect = SandboxUnavailable('Docker 未启动')
        self.client.force_login(self.student)
        result = self.post_json(f'/api/v1/practices/{practice_id}/submit/', {
            'answers': {str(question_id): 'print("hello")'},
        })
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.json()['error']['code'], 'code_sandbox_unavailable')
        self.assertFalse(Attempt.objects.filter(practice_id=practice_id).exists())

    def test_publish_requires_catalog_point_and_questions_then_locks_questions(self):
        self.client.force_login(self.teacher)
        missing_point = self.post_json('/api/v1/practices/', {
            'course': self.course.id,
            'learning_class': self.learning_class.id,
            'knowledge_point': None,
            'title': '待完善练习',
            'instructions': '',
            'pass_score': '60.00',
            'max_attempts': 2,
            'status': 'draft',
        })
        self.assertEqual(missing_point.status_code, 201)
        practice_id = missing_point.json()['data']['id']
        no_point_publish = self.patch_json(
            f'/api/v1/practices/{practice_id}/', {'status': 'published'},
        )
        self.assertEqual(no_point_publish.status_code, 400)
        linked = self.patch_json(
            f'/api/v1/practices/{practice_id}/', {'knowledge_point': self.point.id},
        )
        self.assertEqual(linked.status_code, 200)
        no_question_publish = self.patch_json(
            f'/api/v1/practices/{practice_id}/', {'status': 'published'},
        )
        self.assertEqual(no_question_publish.status_code, 400)

        question_id, _ = self.add_questions(practice_id)
        self.publish_practice(practice_id)
        cannot_unpublish = self.patch_json(
            f'/api/v1/courses/{self.course.id}/knowledge-points/{self.point.id}/',
            {'is_published': False},
        )
        self.assertEqual(cannot_unpublish.status_code, 409)
        self.assertEqual(cannot_unpublish.json()['error']['code'], 'knowledge_point_in_use')
        self.client.force_login(self.student)
        submitted = self.post_json(f'/api/v1/practices/{practice_id}/submit/', {
            'answers': {str(question_id): 'list'},
        })
        self.assertEqual(submitted.status_code, 200)

        self.client.force_login(self.teacher)
        locked = self.patch_json(
            f'/api/v1/practices/{practice_id}/questions/{question_id}/',
            {'prompt': '不允许修改'},
        )
        self.assertEqual(locked.status_code, 409)
        self.assertEqual(locked.json()['error']['code'], 'question_locked')

    @patch('practice.code_executor.execute_python_cases')
    def test_programming_starter_code_and_trial_run_api(self, run_cases):
        practice_id = self.create_practice()
        choice_id, _ = self.add_questions(practice_id)
        starter = 'import jieba\n\ntext = input().strip()\nprint(" ".join(jieba.lcut(text)))\n'
        created = self.post_json(f'/api/v1/practices/{practice_id}/questions/', {
            'question_type': 'programming',
            'prompt': '使用 jieba 对输入句子分词并用空格拼接输出',
            'options': [], 'correct_answer': '', 'answer_config': {},
            'programming_language': 'python',
            'starter_code': starter,
            'points': '50.00', 'order': 3,
            'test_cases': [{'input': '自然语言处理\n', 'expected_output': '自然语言 处理', 'is_hidden': False}],
        })
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.json()['data']['starter_code'], starter)
        question_id = created.json()['data']['id']
        self.publish_practice(practice_id)

        run_url = f'/api/v1/practices/{practice_id}/questions/{question_id}/run/'
        trial = {'source': starter, 'stdin': '自然语言处理\n'}

        # Teacher cannot call student run endpoint
        self.assertEqual(self.post_json(run_url, trial).status_code, 403)

        # Outsider student cannot access other class's practice
        self.client.force_login(self.outsider)
        self.assertEqual(self.post_json(run_url, trial).status_code, 404)

        # Enrolled student receives starter_code and can trial-run without recording an Attempt
        self.client.force_login(self.student)
        questions = self.client.get(f'/api/v1/practices/{practice_id}/questions/')
        self.assertEqual(questions.status_code, 200)
        prog_item = next(item for item in questions.json()['data'] if item['id'] == question_id)
        self.assertEqual(prog_item['starter_code'], starter)

        # Non-programming question returns 404
        self.assertEqual(
            self.post_json(f'/api/v1/practices/{practice_id}/questions/{choice_id}/run/', trial).status_code,
            404,
        )
        # Empty source returns 400
        self.assertEqual(self.post_json(run_url, {'source': '   \n'}).status_code, 400)
        run_cases.assert_not_called()

        # Successful trial run
        run_cases.return_value = [{'stdout': '自然语言 处理\n', 'stderr': ''}]
        ok = self.post_json(run_url, trial)
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertEqual(ok.json()['data'], {'stdout': '自然语言 处理\n', 'stderr': ''})
        run_cases.assert_called_once_with(source=starter, cases=[{'input': '自然语言处理\n'}])
        self.assertFalse(Attempt.objects.filter(practice_id=practice_id).exists())

        # Timeout/runtime error returns 200 with stderr
        run_cases.side_effect = CodeExecutionError('运行超时')
        timed_out = self.post_json(run_url, trial)
        self.assertEqual(timed_out.status_code, 200)
        self.assertEqual(timed_out.json()['data'], {'stdout': '', 'stderr': '运行超时'})

        # Busy returns 429, unavailable returns 503
        run_cases.side_effect = CodeExecutorBusy('判题服务繁忙，请稍后重试')
        busy = self.post_json(run_url, trial)
        self.assertEqual(busy.status_code, 429)
        self.assertEqual(busy.json()['error']['code'], 'code_executor_busy')

        run_cases.side_effect = SandboxUnavailable('Docker 未启动')
        down = self.post_json(run_url, trial)
        self.assertEqual(down.status_code, 503)
        self.assertEqual(down.json()['error']['code'], 'code_sandbox_unavailable')

    @patch('practice.services.execute_python_cases')
    def test_programming_optional_test_cases_require_non_empty_output_and_no_error(self, execute_python_cases):
        practice_id = self.create_practice()
        # 1. Question with 0 test cases and no starter code is allowed
        created_empty = self.post_json(f'/api/v1/practices/{practice_id}/questions/', {
            'question_type': 'programming',
            'prompt': '使用 jieba 对任意中文文本分词并打印结果',
            'options': [], 'correct_answer': '', 'answer_config': {},
            'programming_language': 'python', 'starter_code': '',
            'points': '50.00', 'order': 1, 'test_cases': [],
        })
        self.assertEqual(created_empty.status_code, 201, created_empty.content)
        q_empty_id = created_empty.json()['data']['id']

        # 2. Question with input-only test case (blank expected_output) is allowed
        created_input_only = self.post_json(f'/api/v1/practices/{practice_id}/questions/', {
            'question_type': 'programming',
            'prompt': '读取输入并输出分词结果',
            'options': [], 'correct_answer': '', 'answer_config': {},
            'programming_language': 'python', 'starter_code': '',
            'points': '50.00', 'order': 2,
            'test_cases': [{'input': '自然语言处理\n', 'expected_output': '', 'is_hidden': False}],
        })
        self.assertEqual(created_input_only.status_code, 201, created_input_only.content)
        q_input_id = created_input_only.json()['data']['id']

        # Teacher preview also works with 0 test cases
        execute_python_cases.return_value = [{'stdout': '自然语言 处理\n', 'stderr': ''}]
        preview_ok = self.post_json('/api/v1/programming/preview/', {
            'source': 'print("自然语言 处理")', 'test_cases': [], 'answer_config': {},
        })
        self.assertEqual(preview_ok.status_code, 200, preview_ok.content)
        self.assertEqual(preview_ok.json()['data']['passed_tests'], 1)
        self.assertEqual(preview_ok.json()['data']['total_tests'], 1)

        execute_python_cases.return_value = [{'stdout': '   \n', 'stderr': ''}]
        preview_blank = self.post_json('/api/v1/programming/preview/', {
            'source': 'pass', 'test_cases': [], 'answer_config': {},
        })
        self.assertEqual(preview_blank.status_code, 200, preview_blank.content)
        self.assertEqual(preview_blank.json()['data']['passed_tests'], 0)

        self.publish_practice(practice_id)
        self.client.force_login(self.student)

        # Student submits pass (empty output) and crashing code -> both fail (0%)
        execute_python_cases.side_effect = [
            [{'stdout': '', 'stderr': ''}],
            [{'stdout': 'ok\n', 'stderr': 'ZeroDivisionError', 'error_line': 1}],
        ]
        failed = self.post_json(f'/api/v1/practices/{practice_id}/submit/', {
            'answers': {str(q_empty_id): 'pass', str(q_input_id): '1 / 0'},
        })
        self.assertEqual(failed.status_code, 200, failed.content)
        self.assertEqual(failed.json()['data']['percentage'], '0.00')
        self.assertFalse(failed.json()['data']['passed'])
        self.assertEqual(failed.json()['data']['result_details'][0]['passed_tests'], 0)
        self.assertEqual(failed.json()['data']['result_details'][0]['total_tests'], 1)

        # Student submits valid programs with non-empty output and no stderr -> both pass (100%)
        execute_python_cases.side_effect = [
            [{'stdout': '自然语言 处理\n', 'stderr': ''}],
            [{'stdout': '自然语言 处理\n', 'stderr': ''}],
        ]
        passed = self.post_json(f'/api/v1/practices/{practice_id}/submit/', {
            'answers': {str(q_empty_id): 'print("自然语言 处理")', str(q_input_id): 'print(input())'},
        })
        self.assertEqual(passed.status_code, 200, passed.content)
        self.assertEqual(passed.json()['data']['percentage'], '100.00')
        self.assertTrue(passed.json()['data']['passed'])

    @patch('practice.code_executor.shutil.which', return_value='/usr/bin/docker')
    @patch('practice.code_executor.subprocess.run')
    def test_programming_dataset_upload_gbk_limit_rbac_and_readonly_docker_mount(self, run, _which):
        self.client.force_login(self.teacher)
        practice_id = self.create_practice()
        q_resp = self.post_json(f'/api/v1/practices/{practice_id}/questions/', {
            'question_type': 'programming', 'prompt': '读取 /data/news.csv', 'points': '10.00',
            'order': 1, 'test_cases': [],
        })
        self.assertEqual(q_resp.status_code, 201, q_resp.content)
        qid = q_resp.json()['data']['id']
        url = f'/api/v1/practices/{practice_id}/questions/{qid}/datasets/'

        # Reject invalid extension & binary file & oversize (> 512 KB)
        bad_ext = SimpleUploadedFile('evil.py', b'print(1)', content_type='text/plain')
        self.assertEqual(self.client.post(url, {'file': bad_ext}).status_code, 400)
        bad_bin = SimpleUploadedFile('bin.txt', b'abc\x00def', content_type='text/plain')
        self.assertEqual(self.client.post(url, {'file': bad_bin}).status_code, 400)
        too_big = SimpleUploadedFile('big.csv', b'a' * (512 * 1024 + 10), content_type='text/csv')
        self.assertEqual(self.client.post(url, {'file': too_big}).status_code, 400)

        # Upload GBK-encoded CSV -> auto-converted to UTF-8
        gbk_bytes = '标题,分类\r\n自然语言处理,NLP\r\n'.encode('gbk')
        ok_upload = self.client.post(url, {
            'file': SimpleUploadedFile('news.csv', gbk_bytes, content_type='text/csv'),
        })
        self.assertEqual(ok_upload.status_code, 201, ok_upload.content)
        ds_id = ok_upload.json()['data']['id']
        self.assertEqual(ok_upload.json()['data']['path'], '/data/news.csv')
        self.assertIn('自然语言处理', ok_upload.json()['data']['preview'])

        # Question list exposes dataset metadata without extra queries
        q_list = self.client.get(f'/api/v1/practices/{practice_id}/questions/').json()['data']
        self.assertEqual(len(q_list[0]['datasets']), 1)
        self.assertEqual(q_list[0]['datasets'][0]['filename'], 'news.csv')

        # Cross-teacher cannot upload or preview with another teacher's dataset
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.post(url, {
            'file': SimpleUploadedFile('x.txt', b'hi', content_type='text/plain'),
        }).status_code, 404)
        self.assertEqual(self.post_json('/api/v1/programming/preview/', {
            'source': 'print(1)', 'test_cases': [], 'answer_config': {},
            'owner_type': 'practice', 'question_id': qid,
        }).status_code, 404)

        # Teacher preview mounts -v <dir>:/data:ro into docker run
        self.client.force_login(self.teacher)
        run.return_value.returncode = 0
        run.return_value.stdout = json.dumps({'results': [{'stdout': 'NLP\n', 'stderr': ''}]})
        run.return_value.stderr = ''
        preview = self.post_json('/api/v1/programming/preview/', {
            'source': 'print(open("/data/news.csv").read())',
            'test_cases': [], 'answer_config': {},
            'owner_type': 'practice', 'question_id': qid,
        })
        self.assertEqual(preview.status_code, 200, preview.content)
        cmd = run.call_args.args[0]
        self.assertIn('-v', cmd)
        self.assertTrue(cmd[cmd.index('-v') + 1].endswith(':/data:ro'))

        # Publish and verify student can read content for Pyodide but cannot upload/delete
        self.publish_practice(practice_id)
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(url, {
            'file': SimpleUploadedFile('s.txt', b'hi', content_type='text/plain'),
        }).status_code, 403)
        self.assertEqual(self.client.delete(f'{url}{ds_id}/').status_code, 403)
        student_ds = self.client.get(f'{url}?include_content=1')
        self.assertEqual(student_ds.status_code, 200, student_ds.content)
        self.assertIn('自然语言处理,NLP', student_ds.json()['data']['items'][0]['content'])

        # Teacher deletes dataset cleanly before any attempt
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.delete(f'{url}{ds_id}/').status_code, 200)
        self.assertEqual(self.client.get(url).json()['data']['items'], [])
