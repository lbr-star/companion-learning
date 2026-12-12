import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from accounts.models import AccountProfile
from badges.models import BadgeAward
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass, KnowledgePoint
from practice.models import Attempt, Practice
from .models import AIInteraction, TutoringFollowUp, WrongQuestionTutoring
from .providers import CompletionResult, OpenAICompatibleClient, ProviderError, ZhipuClient


@override_settings(
    ZHIPU_API_KEY='test-key',
    ZHIPU_MODEL='glm-4.7-flash',
    ZHIPU_FALLBACK_MODEL='glm-4-flash',
    ZHIPU_THINKING_MODE='disabled',
    ZHIPU_PRIMARY_TIMEOUT=12,
)
class ZhipuProviderTests(SimpleTestCase):
    def test_glm_47_flash_disables_thinking_for_lower_latency(self):
        client = ZhipuClient()

        payload = client._request_payload([{'role': 'user', 'content': '你好'}], client.model)

        self.assertEqual(payload['thinking'], {'type': 'disabled'})

    @patch.object(OpenAICompatibleClient, '_complete_with_model')
    def test_free_fallback_is_used_when_glm_47_flash_is_busy(self, complete):
        complete.side_effect = [
            ProviderError('provider_rate_limited', '智谱 AI 调用频率已达上限'),
            CompletionResult('回答', 'req-fallback', 10, 5, 'glm-4-flash'),
        ]
        client = ZhipuClient()

        result = client.complete([{'role': 'user', 'content': '你好'}])

        self.assertEqual(result.model_name, 'glm-4-flash')
        self.assertEqual(complete.call_args_list[0].args[1:], ('glm-4.7-flash', 12))
        self.assertEqual(complete.call_args_list[1].args[1], 'glm-4-flash')


@override_settings(AI_PROVIDER='siliconflow', SILICONFLOW_API_KEY='test-key', SILICONFLOW_MODEL='test/model')
class CourseQuestionApiTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('ai_teacher', password='test-password')
        self.student = users.objects.create_user('ai_student', password='test-password')
        self.outsider = users.objects.create_user('ai_outsider', password='test-password')
        AccountProfile.objects.create(
            user=self.teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='AIT001',
        )
        for index, student in enumerate((self.student, self.outsider), start=1):
            AccountProfile.objects.create(
                user=student, role=AccountProfile.Role.STUDENT,
                status=AccountProfile.Status.ACTIVE, student_number=f'AIS{index:03}',
            )
        self.learning_class = LearningClass.objects.create(
            code='AICLS', name='AI 班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(code='AI101', name='人工智能基础', teacher=self.teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        self.point = KnowledgePoint.objects.create(
            course=self.course, code='KP1', title='监督学习', content='监督学习使用带标签数据训练模型。',
            is_published=True,
        )

    def post_json(self, data):
        return self.client.post('/api/v1/ai/questions/', json.dumps(data), content_type='application/json')

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_student_asks_from_visible_course_and_history_is_saved(self, complete):
        complete.return_value = CompletionResult('监督学习依赖带标签数据。', 'req-1', 20, 10)
        self.client.force_login(self.student)
        response = self.post_json({
            'course_id': self.course.id, 'knowledge_point_id': self.point.id,
            'question': '监督学习是什么？我的邮箱是 learner@example.com',
        })
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['data']['citations'][0]['title'], '监督学习')
        interaction = AIInteraction.objects.get()
        self.assertNotIn('learner@example.com', interaction.question)
        self.assertEqual(interaction.status, AIInteraction.Status.SUCCEEDED)
        question_badge = BadgeAward.objects.get(
            student=self.student, code='inquisitive_learner',
        )
        self.assertEqual(question_badge.source_type, 'ai_course_question')
        self.assertEqual(question_badge.knowledge_point, self.point)
        self.assertEqual(self.client.get('/api/v1/ai/questions/').json()['data']['count'], 1)

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_assistant_prompt_allows_simple_conversation(self, complete):
        complete.return_value = CompletionResult('你好！今天想学点什么？', 'req-chat', 12, 8)
        self.client.force_login(self.student)

        response = self.post_json({'course_id': self.course.id, 'question': '你好'})

        self.assertEqual(response.status_code, 201, response.content)
        messages = complete.call_args.args[0]
        self.assertIn('日常闲聊', messages[0]['content'])
        self.assertIn('不要因为问题不在课程资料中就拒绝简单交流', messages[0]['content'])
        self.assertEqual(response.json()['data']['answer'], '你好！今天想学点什么？')
        self.assertFalse(BadgeAward.objects.exists())

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_user_can_chat_without_selecting_a_course(self, complete):
        complete.return_value = CompletionResult('你好！我可以陪你聊学习。', 'req-free-chat', 10, 8)
        self.client.force_login(self.outsider)

        response = self.post_json({'course_id': None, 'question': '你好'})

        self.assertEqual(response.status_code, 201, response.content)
        self.assertIsNone(response.json()['data']['course_id'])
        self.assertIsNone(response.json()['data']['course_name'])
        self.assertEqual(response.json()['data']['citations'], [])
        self.assertIn('这是自由对话', complete.call_args.args[0][1]['content'])

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_provider_failure_is_audited_without_leaking_details(self, complete):
        complete.side_effect = ProviderError('provider_unavailable', '模型服务暂时不可用')
        self.client.force_login(self.student)
        response = self.post_json({'course_id': self.course.id, 'question': '请解释课程内容'})
        self.assertEqual(response.status_code, 503)
        interaction = AIInteraction.objects.get()
        self.assertEqual(interaction.status, AIInteraction.Status.FAILED)
        self.assertEqual(interaction.failure_code, 'provider_unavailable')

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_unexpected_provider_disconnect_is_audited_and_degraded(self, complete):
        complete.side_effect = ConnectionResetError('remote disconnected')
        self.client.force_login(self.student)

        response = self.post_json({'course_id': self.course.id, 'question': '请解释课程内容'})

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['error']['code'], 'ai_provider_unavailable')
        interaction = AIInteraction.objects.get()
        self.assertEqual(interaction.status, AIInteraction.Status.FAILED)
        self.assertEqual(interaction.failure_code, 'provider_unavailable')

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_outsider_cannot_use_course_context(self, complete):
        self.client.force_login(self.outsider)
        response = self.post_json({'course_id': self.course.id, 'question': '课程内容是什么？'})
        self.assertEqual(response.status_code, 400)
        complete.assert_not_called()
        self.assertFalse(AIInteraction.objects.exists())

    @override_settings(SILICONFLOW_API_KEY='')
    def test_unconfigured_provider_returns_clear_error(self):
        self.client.force_login(self.student)
        status = self.client.get('/api/v1/ai/status/')
        self.assertFalse(status.json()['data']['configured'])
        response = self.post_json({'course_id': self.course.id, 'question': '课程内容是什么？'})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['error']['code'], 'ai_not_configured')


@override_settings(AI_PROVIDER='siliconflow', SILICONFLOW_API_KEY='test-key', SILICONFLOW_MODEL='test/model')
class WrongQuestionTutoringApiTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('tutor_teacher', password='test-password')
        self.student = users.objects.create_user('tutor_student', password='test-password')
        self.outsider = users.objects.create_user('tutor_outsider', password='test-password')
        AccountProfile.objects.create(
            user=self.teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='TUT001',
        )
        for index, student in enumerate((self.student, self.outsider), start=1):
            AccountProfile.objects.create(
                user=student, role=AccountProfile.Role.STUDENT,
                status=AccountProfile.Status.ACTIVE, student_number=f'TUS{index:03}',
            )
        learning_class = LearningClass.objects.create(
            code='TUTCLS', name='错题辅导班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=learning_class, student=self.student)
        course = Course.objects.create(code='TUT101', name='数学思维', teacher=self.teacher)
        self.course = course
        CourseClass.objects.create(course=course, learning_class=learning_class)
        self.point = KnowledgePoint.objects.create(
            course=course, code='KP-FRACTION', title='分数加法',
            content='分母不同的分数相加，需要先通分。', is_published=True,
        )
        practice = Practice.objects.create(
            course=course, learning_class=learning_class, knowledge_point=self.point,
            title='分数加法练习', status=Practice.Status.PUBLISHED,
            created_by=self.teacher,
        )
        self.practice = practice
        self.attempt = Attempt.objects.create(
            practice=practice, student=self.student, attempt_number=1,
            answers={'1': '1/2'},
            result_details=[{
                'question_id': 1,
                'prompt': '计算 1/2 + 1/3。联系邮箱 learner@example.com',
                'answer': '1/2', 'correct_answer': '5/6', 'correct': False,
                'points': '10.00', 'awarded': '0.00',
                'explanation': '先通分为 3/6 + 2/6。',
            }],
            score=Decimal('0'), total_score=Decimal('10'), percentage=Decimal('0'),
            passed=False,
        )

    def post_tutoring(self, attempt_id=None):
        return self.client.post(
            '/api/v1/ai/wrong-question-tutoring/',
            json.dumps({'attempt_id': attempt_id or self.attempt.id}),
            content_type='application/json',
        )

    def completed_tutoring(self):
        return WrongQuestionTutoring.objects.create(
            student=self.student, attempt=self.attempt, practice=self.practice,
            course=self.course, knowledge_point=self.point,
            status=WrongQuestionTutoring.Status.SUCCEEDED,
            provider='siliconflow', model_name='test/model', wrong_question_count=1,
            cause_analysis='没有先通分。',
            recommended_points=[{
                'knowledge_point_id': self.point.id, 'code': self.point.code,
                'title': self.point.title, 'reason': '需要巩固通分。',
            }],
            generated_exercises=[], review_advice=['先复习通分。'],
            citations=[{
                'knowledge_point_id': self.point.id, 'code': self.point.code,
                'title': self.point.title,
            }],
        )

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_student_generates_and_reuses_structured_tutoring(self, complete):
        complete.return_value = CompletionResult(json.dumps({
            'cause_analysis': '没有先通分，直接处理了分子。请联系 coach@example.com',
            'recommended_knowledge_points': [
                {'knowledge_point_id': self.point.id, 'reason': '需要巩固异分母通分。'},
            ],
            'generated_exercises': [{
                'question_type': 'single_choice', 'prompt': '1/4 + 1/2 等于多少？',
                'options': ['1/6', '2/6', '3/4'], 'answer': '3/4',
                'explanation': '把 1/2 通分为 2/4。',
            }, {
                'question_type': 'true_false', 'prompt': '1/3 + 1/3 等于 2/3。',
                'options': ['正确', '错误'], 'answer': '正确',
                'explanation': '同分母相加，分子相加。',
            }],
            'review_advice': ['先练习最小公倍数，再完成异分母加法。'],
        }, ensure_ascii=False), 'req-tutor', 120, 80)
        self.client.force_login(self.student)

        response = self.post_tutoring()

        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()['data']
        self.assertEqual(data['status'], 'succeeded')
        self.assertEqual(data['recommended_points'][0]['title'], '分数加法')
        self.assertEqual(data['generated_exercises'][0]['answer'], '3/4')
        self.assertNotIn('learner@example.com', complete.call_args.args[0][1]['content'])
        self.assertIn('[邮箱已脱敏]', complete.call_args.args[0][1]['content'])

        second = self.post_tutoring()
        self.assertEqual(second.status_code, 201)
        self.assertEqual(second.json()['data']['id'], data['id'])
        complete.assert_called_once()
        history = self.client.get(
            '/api/v1/ai/wrong-question-tutoring/', {'attempt_id': self.attempt.id},
        )
        self.assertEqual(history.status_code, 200)
        self.assertIn('[邮箱已脱敏]', history.json()['data']['cause_analysis'])
        self.assertNotIn('coach@example.com', history.json()['data']['cause_analysis'])

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_invalid_model_payload_is_audited(self, complete):
        complete.return_value = CompletionResult('无法解析的内容')
        self.client.force_login(self.student)

        response = self.post_tutoring()

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()['error']['code'], 'ai_invalid_provider_response')
        record = WrongQuestionTutoring.objects.get(attempt=self.attempt)
        self.assertEqual(record.status, WrongQuestionTutoring.Status.FAILED)
        self.assertEqual(record.failure_code, 'invalid_provider_response')

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_inconsistent_fraction_exercises_are_regenerated(self, complete):
        invalid = {
            'cause_analysis': '通分步骤不熟练。',
            'recommended_knowledge_points': [],
            'generated_exercises': [{
                'question_type': 'single_choice', 'prompt': '2/3 + 1/4 等于多少？',
                'options': ['7/12', '11/12'], 'answer': '7/12',
                'explanation': '通分后得到 11/12。',
            }, {
                'question_type': 'single_choice', 'prompt': '3/5 + 2/7 等于多少？',
                'options': ['23/35', '31/35'], 'answer': '23/35',
                'explanation': '通分后得到 31/35。',
            }],
            'review_advice': ['先练习通分。'],
        }
        valid = {
            'cause_analysis': '通分步骤不熟练。',
            'recommended_knowledge_points': [],
            'generated_exercises': [{
                'question_type': 'single_choice', 'prompt': '2/3 + 1/4 等于多少？',
                'options': ['7/12', '11/12'], 'answer': '11/12',
                'explanation': '通分后得到 8/12 + 3/12 = 11/12。',
            }, {
                'question_type': 'single_choice', 'prompt': '3/5 + 2/7 等于多少？',
                'options': ['23/35', '31/35'], 'answer': '31/35',
                'explanation': '通分后得到 21/35 + 10/35 = 31/35。',
            }],
            'review_advice': ['先练习通分。'],
        }
        complete.side_effect = [
            CompletionResult(json.dumps(invalid, ensure_ascii=False), 'req-invalid'),
            CompletionResult(json.dumps(valid, ensure_ascii=False), 'req-valid'),
        ]
        self.client.force_login(self.student)

        response = self.post_tutoring()

        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['data']['generated_exercises'][0]['answer'], '11/12')
        self.assertEqual(complete.call_count, 2)
        retry_prompt = complete.call_args_list[1].args[0][-1]['content']
        self.assertIn('一致性校验', retry_prompt)

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_other_student_cannot_generate_or_read_tutoring(self, complete):
        self.client.force_login(self.outsider)
        response = self.post_tutoring()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(WrongQuestionTutoring.objects.exists())
        complete.assert_not_called()
        history = self.client.get(
            '/api/v1/ai/wrong-question-tutoring/', {'attempt_id': self.attempt.id},
        )
        self.assertEqual(history.status_code, 404)

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_teacher_cannot_generate_student_tutoring(self, complete):
        self.client.force_login(self.teacher)
        response = self.post_tutoring()
        self.assertEqual(response.status_code, 403)
        complete.assert_not_called()

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_student_can_continue_tutoring_with_bounded_context_and_audit(self, complete):
        tutoring = self.completed_tutoring()
        complete.side_effect = [
            CompletionResult('先把两个分数写成相同分母。联系 tutor@example.com', 'follow-1', 60, 30),
            CompletionResult('因为 6 同时是 2 和 3 的倍数。', 'follow-2', 70, 25),
        ]
        self.client.force_login(self.student)
        first = self.client.post(
            f'/api/v1/ai/wrong-question-tutoring/{tutoring.id}/follow-ups/',
            json.dumps({'question': '为什么要通分？我的邮箱 learner@example.com'}),
            content_type='application/json',
        )
        self.assertEqual(first.status_code, 201, first.content)
        first_data = first.json()['data']
        self.assertIn('[邮箱已脱敏]', first_data['question'])
        self.assertIn('[邮箱已脱敏]', first_data['answer'])
        self.assertEqual(first_data['citations'][0]['title'], '分数加法')

        second = self.client.post(
            f'/api/v1/ai/wrong-question-tutoring/{tutoring.id}/follow-ups/',
            json.dumps({'question': '为什么公分母可以选 6？'}),
            content_type='application/json',
        )
        self.assertEqual(second.status_code, 201, second.content)
        second_messages = complete.call_args_list[1].args[0]
        self.assertTrue(any(
            item['role'] == 'assistant' and '相同分母' in item['content']
            for item in second_messages
        ))
        history = self.client.get(
            f'/api/v1/ai/wrong-question-tutoring/{tutoring.id}/follow-ups/',
        )
        self.assertEqual(history.status_code, 200, history.content)
        self.assertEqual(history.json()['data']['count'], 2)
        self.assertEqual(TutoringFollowUp.objects.filter(status='succeeded').count(), 2)

    @patch('ai.providers.OpenAICompatibleClient.complete')
    def test_tutoring_follow_up_failure_and_cross_user_access_are_protected(self, complete):
        tutoring = self.completed_tutoring()
        complete.side_effect = ProviderError('provider_unavailable', '模型服务暂时不可用')
        self.client.force_login(self.student)
        failed = self.client.post(
            f'/api/v1/ai/wrong-question-tutoring/{tutoring.id}/follow-ups/',
            json.dumps({'question': '请再解释一次'}), content_type='application/json',
        )
        self.assertEqual(failed.status_code, 503, failed.content)
        audit = TutoringFollowUp.objects.get()
        self.assertEqual(audit.status, TutoringFollowUp.Status.FAILED)
        self.assertEqual(audit.failure_code, 'provider_unavailable')

        self.client.force_login(self.outsider)
        denied = self.client.post(
            f'/api/v1/ai/wrong-question-tutoring/{tutoring.id}/follow-ups/',
            json.dumps({'question': '查看他人的辅导'}), content_type='application/json',
        )
        self.assertEqual(denied.status_code, 404)
        self.client.force_login(self.teacher)
        forbidden = self.client.get(
            f'/api/v1/ai/wrong-question-tutoring/{tutoring.id}/follow-ups/',
        )
        self.assertEqual(forbidden.status_code, 403)
