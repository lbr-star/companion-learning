import json
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import load_workbook

from accounts.models import AccountProfile
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass, CourseSection, CourseTask, KnowledgePoint
from practice.code_executor import CodeExecutionError
from practice.judge_queue import drain
from .models import ChallengeAttempt, ChallengeBadgeAward, ChallengeCampaign, ChallengeLevel, ChallengeQuestion


class ChallengeLifecycleApiTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('challenge_teacher', password='test-password')
        self.other_teacher = users.objects.create_user('challenge_other', password='test-password')
        self.student = users.objects.create_user('challenge_student', password='test-password', first_name='闯关学生')
        self.outsider = users.objects.create_user('challenge_outsider', password='test-password')
        for number, teacher in enumerate((self.teacher, self.other_teacher), start=1):
            AccountProfile.objects.create(
                user=teacher, role=AccountProfile.Role.TEACHER,
                status=AccountProfile.Status.ACTIVE, teacher_number=f'CT{number}',
            )
        for number, student in enumerate((self.student, self.outsider), start=1):
            AccountProfile.objects.create(
                user=student, role=AccountProfile.Role.STUDENT,
                status=AccountProfile.Status.ACTIVE, student_number=f'CS{number}',
            )
        self.learning_class = LearningClass.objects.create(
            code='CH01', name='闯关班', academic_year='2026', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(code='CH101', name='闯关课程', teacher=self.teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        self.section = CourseSection.objects.create(course=self.course, title='项目一', order=1)
        self.task = CourseTask.objects.create(section=self.section, title='任务一', order=1)
        self.point = KnowledgePoint.objects.create(
            course=self.course, task=self.task, code='1.1.1', title='列表基础',
            order=1, is_published=True,
        )

    def post(self, path, data):
        return self.client.post(path, json.dumps(data), content_type='application/json')

    def create_campaign(self, status='published'):
        self.client.force_login(self.teacher)
        response = self.post('/api/v1/challenges/', {
            'course': self.course.id, 'learning_class': self.learning_class.id,
            'knowledge_point': self.point.id,
            'title': 'Python 勇者之路', 'story': '逐关掌握 Python',
            'two_star_score': '75.00', 'three_star_score': '90.00', 'status': status,
        })
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()['data']['id']

    def add_level(self, campaign_id, order):
        response = self.post(f'/api/v1/challenges/{campaign_id}/levels/', {
            'title': f'第{order}关', 'story': '完成挑战', 'order': order,
            'pass_score': '60.00', 'max_attempts': 3, 'points_reward': 90,
        })
        self.assertEqual(response.status_code, 201, response.content)
        level_id = response.json()['data']['id']
        question = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level_id}/questions/', {
            'question_type': 'single_choice', 'prompt': 'Python 列表类型？',
            'options': ['list', 'dict'], 'correct_answer': 'list',
            'answer_config': {}, 'test_cases': [], 'programming_language': '',
            'explanation': 'list', 'points': '100.00', 'order': 1,
        })
        self.assertEqual(question.status_code, 201, question.content)
        return level_id, question.json()['data']['id']

    def test_sequential_unlock_stars_points_and_badges(self):
        campaign_id = self.create_campaign()
        level1, question1 = self.add_level(campaign_id, 1)
        level2, question2 = self.add_level(campaign_id, 2)
        self.client.force_login(self.student)

        levels = self.client.get(f'/api/v1/challenges/{campaign_id}/levels/').json()['data']
        self.assertTrue(levels[0]['unlocked'])
        self.assertFalse(levels[1]['unlocked'])
        locked = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level2}/submit/', {
            'answers': {str(question2): 'list'},
        })
        self.assertEqual(locked.status_code, 409)

        first = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level1}/submit/', {
            'answers': {str(question1): 'list'},
        })
        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(first.json()['data']['stars'], 3)
        self.assertEqual(first.json()['data']['points_earned'], 90)
        self.assertTrue(ChallengeBadgeAward.objects.filter(code='first_clear').exists())

        levels = self.client.get(f'/api/v1/challenges/{campaign_id}/levels/').json()['data']
        self.assertTrue(levels[1]['unlocked'])
        second = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level2}/submit/', {
            'answers': {str(question2): 'list'},
        })
        self.assertEqual(second.status_code, 200)
        self.assertTrue(ChallengeBadgeAward.objects.filter(code='all_clear').exists())
        self.assertEqual(ChallengeAttempt.objects.count(), 2)

    def test_publish_to_another_class_keeps_original_progress_and_is_retry_safe(self):
        campaign_id = self.create_campaign()
        level_id, question_id = self.add_level(campaign_id, 1)
        second_class = LearningClass.objects.create(
            code='CH02', name='另一闯关班', academic_year='2026', owner=self.teacher,
        )
        CourseClass.objects.create(course=self.course, learning_class=second_class)
        Enrollment.objects.create(learning_class=second_class, student=self.outsider)
        path = f'/api/v1/challenges/{campaign_id}/'
        self.client.force_login(self.student)
        self.assertEqual(self.post(f'{path}levels/{level_id}/submit/', {
            'answers': {str(question_id): 'list'},
        }).status_code, 200)

        self.client.force_login(self.teacher)
        move = self.client.patch(path, json.dumps({'learning_class': second_class.pk}), content_type='application/json')
        self.assertEqual(move.status_code, 400)
        data = {'class_ids': [second_class.pk]}
        publish = self.post(f'{path}publish-to/', data)
        self.assertEqual(publish.status_code, 200, publish.content)
        self.assertEqual(publish.json()['data']['published_class_ids'], [second_class.pk])
        retry = self.post(f'{path}publish-to/', data)
        self.assertEqual(retry.json()['data']['existing_class_ids'], [second_class.pk])
        original = ChallengeCampaign.objects.get(pk=campaign_id)
        replica = ChallengeCampaign.objects.get(learning_class=second_class)
        self.assertEqual(original.learning_class_id, self.learning_class.pk)
        self.assertEqual(original.publication_group, replica.publication_group)
        self.assertFalse(replica.levels.exists())
        self.assertEqual(replica.playable_levels.get().pk, level_id)
        self.assertFalse(replica.attempts.exists())
        grouped = self.client.get('/api/v1/challenges/?grouped=1').json()['data']['items']
        self.assertEqual(len(grouped), 1)
        self.assertEqual([row['id'] for row in grouped[0]['publications']], [original.pk, replica.pk])
        self.assertTrue(ChallengeAttempt.objects.filter(level_id=level_id, student=self.student).exists())

        for student, visible_id in [(self.student, original.pk), (self.outsider, replica.pk)]:
            self.client.force_login(student)
            items = self.client.get('/api/v1/challenges/').json()['data']['items']
            self.assertEqual([item['id'] for item in items], [visible_id])
        self.assertEqual(self.client.get(f'{path}levels/').status_code, 404)

        replica_path = f'/api/v1/challenges/{replica.pk}/'
        questions = self.client.get(f'{replica_path}levels/{level_id}/questions/').json()['data']
        self.assertEqual(questions[0]['id'], question_id)
        self.assertNotIn('correct_answer', questions[0])
        for answer in ('dict', 'list'):
            response = self.post(f'{replica_path}levels/{level_id}/submit/', {'answers': {str(question_id): answer}})
            self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.client.get(f'{path}history/').status_code, 403)
        my_campaign = self.client.get('/api/v1/challenges/').json()['data']['items'][0]
        self.assertEqual((my_campaign['my_completed_levels'], my_campaign['my_stars']), (1, 3))
        Enrollment.objects.create(learning_class=second_class, student=self.student)
        self.client.force_login(self.student)
        separate = self.post(f'{replica_path}levels/{level_id}/submit/', {'answers': {str(question_id): 'dict'}})
        self.assertEqual(separate.status_code, 200, separate.content)
        self.assertEqual(separate.json()['data']['attempt_number'], 1)
        self.assertEqual(ChallengeAttempt.objects.filter(student=self.student, level_id=level_id).count(), 2)
        Enrollment.objects.filter(learning_class=second_class, student=self.outsider).update(status='inactive')
        replica.status = 'closed'
        replica.save(update_fields=['status'])

        self.client.force_login(self.teacher)
        history = self.client.get(f'{path}history/?class_id={second_class.pk}&student=CS2&level=1')
        self.assertEqual(history.status_code, 200, history.content)
        records = history.json()['data']['items']
        self.assertEqual([(row['attempt_number'], row['passed']) for row in records], [(2, True)])
        self.assertNotIn('answers', records[0])
        details = self.client.get(f"{path}history/{records[0]['id']}/").json()['data']
        self.assertEqual(details['answers'], {str(question_id): 'list'})
        self.assertTrue(details['result_details'][0]['correct'])
        older = replica.attempts.get(student=self.outsider, attempt_number=1)
        self.assertEqual(self.client.get(f'{path}history/{older.pk}/').status_code, 404)
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(f"{path}history/{records[0]['id']}/").status_code, 404)

    def test_teacher_exports_only_the_best_attempt_and_the_selected_level(self):
        campaign_id = self.create_campaign()
        level_id, question_id = self.add_level(campaign_id, 1)
        other_level, other_question = self.add_level(campaign_id, 2)
        Enrollment.objects.create(learning_class=self.learning_class, student=self.outsider)

        def record(number, score, total, percentage, answer, *, level=level_id, question=question_id, class_id=None):
            return ChallengeAttempt.objects.create(
                publication_id=campaign_id, level_id=level, class_at_submission_id=class_id,
                student=self.student, attempt_number=number, score=score, total_score=total, percentage=percentage,
                passed=percentage >= 60, answers={str(question): answer}, result_details=[{
                    'question_id': question, 'prompt': '原始题目', 'question_type': 'short_answer',
                    'answer': answer, 'awarded': str(score), 'points': str(total), 'correct': False,
                }],
            )

        class_id = self.learning_class.pk
        record(1, 90, 100, 90, '同分但更早', class_id=class_id)
        winner = record(2, 9, 10, 90, ' =MAX(1,2)', class_id=class_id)
        record(3, 100, 125, 80, '最近但得分率更低', class_id=class_id)
        unknown = record(4, 5, 10, 50, '无法核对班级')
        record(1, 10, 10, 100, '第二关作答', level=other_level, question=other_question, class_id=class_id)
        path = f'/api/v1/challenges/{campaign_id}/history/'
        query = f'class_id={class_id}&level=1'

        response = self.client.get(f'{path}?{query}')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([row['id'] for row in response.json()['data']['items']], [winner.pk])
        self.assertEqual(self.client.get(f'{path}?class_id=0').json()['data']['items'][0]['id'], unknown.pk)
        exported = self.client.get(f'{path}export/?{query}&page=99')
        self.assertTrue(exported.streaming)
        with BytesIO(b''.join(exported.streaming_content)) as data:
            workbook = load_workbook(data, read_only=True)
            try:
                self.assertEqual(workbook.sheetnames, ['最佳成绩', '最佳作答明细'])
                summary = list(workbook['最佳成绩'].values)[1:]
                self.assertEqual(len(summary), 2)
                self.assertEqual(summary[0][3:10], (1, '第1关', 2, 9, 10, 90, '已通关'))
                self.assertEqual(summary[1][5:10], (None, None, None, None, '未作答'))
                detail, = list(workbook['最佳作答明细'].iter_rows(min_row=2))
                self.assertEqual(detail[9].value, ' =MAX(1,2)')
                self.assertEqual(detail[9].data_type, 's')
                self.assertEqual((detail[11].value, detail[12].value), (9, 10))
            finally:
                workbook.close()

        combined = self.client.get(f'/api/v1/learning-activities/export/?course_id={self.course.pk}&class_id={class_id}')
        with BytesIO(b''.join(combined.streaming_content)) as data:
            workbook = load_workbook(data, read_only=True)
            try:
                rows = list(workbook['闯关记录'].values)[1:]
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[0][4:8], (2, 9, 10, 90))
            finally:
                workbook.close()

        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(f'{path}export/').status_code, 404)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(f'{path}export/').status_code, 403)

    def test_teacher_can_remove_question_without_changing_previous_attempts(self):
        campaign_id = self.create_campaign()
        level_id, remaining_id = self.add_level(campaign_id, 1)
        question = ChallengeQuestion.objects.create(
            level_id=level_id, question_type='programming', prompt='即将移除的题目',
            programming_language='python', test_cases=[{'input': '', 'expected_output': '8'}],
        )
        other_class = LearningClass.objects.create(
            code='CH02', name='共用关卡班', academic_year='2026', owner=self.teacher,
        )
        CourseClass.objects.create(course=self.course, learning_class=other_class)
        Enrollment.objects.create(learning_class=other_class, student=self.student)
        root = f'/api/v1/challenges/{campaign_id}/'
        published = self.post(f'{root}publish-to/', {'class_ids': [other_class.pk]})
        self.assertEqual(published.status_code, 200, published.content)
        replica = ChallengeCampaign.objects.get(learning_class=other_class)
        level = f'/api/v1/challenges/{replica.pk}/levels/{level_id}/'

        self.client.force_login(self.student)
        previous = self.post(f'{level}submit/', {'answers': {str(remaining_id): 'list'}}).json()['data']
        self.assertEqual(len(previous['result_details']), 2)
        self.assertEqual(self.client.delete(f'{level}questions/{question.pk}/').status_code, 404)

        self.client.force_login(self.teacher)
        self.assertEqual(self.client.delete(root).status_code, 200)
        removed = self.client.delete(f'{level}questions/{question.pk}/')
        self.assertEqual(removed.status_code, 200, removed.content)
        self.assertEqual(self.client.delete(f'{level}questions/{question.pk}/').status_code, 200)
        question.refresh_from_db()
        self.assertFalse(question.is_active)
        last = self.client.delete(f'{level}questions/{remaining_id}/')
        self.assertEqual(last.json()['error']['code'], 'last_question')
        history = self.client.get(f"{root}history/{previous['id']}/").json()['data']
        self.assertEqual(history['result_details'], previous['result_details'])
        self.assertEqual(history['percentage'], previous['percentage'])

        self.client.force_login(self.student)
        available = self.client.get(f'{level}questions/').json()['data']
        self.assertEqual([item['id'] for item in available], [remaining_id])
        self.assertEqual(self.post(f'{level}questions/{question.pk}/run/', {'source': 'print(8)'}).status_code, 404)
        subsequent = self.post(f'{level}submit/', {'answers': {str(remaining_id): 'list'}}).json()['data']
        self.assertEqual(subsequent['percentage'], '100.00')
        self.assertEqual([item['question_id'] for item in subsequent['result_details']], [remaining_id])

        self.client.force_login(self.teacher)
        self.assertEqual(self.client.delete(f'/api/v1/challenges/{replica.pk}/').status_code, 200)
        self.assertEqual(self.client.delete(f'{root}levels/{level_id}/questions/{remaining_id}/').status_code, 200)
        status = {'status': 'published'}
        rejected = self.client.patch(root, json.dumps(status), content_type='application/json')
        self.assertEqual(rejected.status_code, 400)
        added = self.post(f'{root}levels/{level_id}/questions/', {
            'question_type': 'true_false', 'prompt': '补充题目', 'correct_answer': '正确',
        })
        self.assertEqual(added.status_code, 201, added.content)
        reopened = self.client.patch(root, json.dumps(status), content_type='application/json')
        self.assertEqual(reopened.status_code, 200, reopened.content)

    def test_only_authorized_managers_can_remove_campaigns(self):
        for manager in (self.teacher, get_user_model().objects.create_superuser('challenge_admin')):
            campaign_id = self.create_campaign()
            level_id, question_id = self.add_level(campaign_id, 1)
            url = f'/api/v1/challenges/{campaign_id}/remove/'
            for unauthorized, status in ((self.student, 403), (self.other_teacher, 404)):
                self.client.force_login(unauthorized)
                self.assertEqual(self.client.delete(url).status_code, status)
            self.client.force_login(manager)
            response = self.client.delete(url)
            self.assertEqual(response.status_code, 200, response.content)
            self.assertIsNotNone(ChallengeCampaign.objects.get(pk=campaign_id).archived_at)
            self.assertTrue(ChallengeLevel.objects.filter(pk=level_id).exists())
            self.assertTrue(ChallengeQuestion.objects.filter(pk=question_id).exists())

    def test_removing_a_shared_campaign_keeps_history_and_hides_it_for_all_classes(self):
        campaign_id = self.create_campaign()
        level_id, question_id = self.add_level(campaign_id, 1)
        url = f'/api/v1/challenges/{campaign_id}/'
        second_class = LearningClass.objects.create(
            code='CH02', name='另一闯关班', academic_year='2026', owner=self.teacher,
        )
        CourseClass.objects.create(course=self.course, learning_class=second_class)
        Enrollment.objects.create(learning_class=second_class, student=self.outsider)
        self.assertEqual(self.post(f'{url}publish-to/', {'class_ids': [second_class.pk]}).status_code, 200)
        replica = ChallengeCampaign.objects.get(learning_class=second_class)
        self.client.force_login(self.student)
        response = self.post(f'{url}levels/{level_id}/submit/', {'answers': {str(question_id): 'list'}})
        self.assertEqual(response.status_code, 200, response.content)
        attempt_id = response.json()['data']['id']

        self.client.force_login(self.teacher)
        self.assertEqual(self.client.delete(f'/api/v1/challenges/{replica.pk}/remove/').status_code, 200)
        self.assertEqual(self.client.delete(f'{url}remove/').status_code, 200)
        self.assertEqual(self.client.get('/api/v1/challenges/?grouped=1').json()['data']['count'], 0)
        archived = self.client.get('/api/v1/challenges/?grouped=1&archived=1').json()['data']['items']
        self.assertEqual(len(archived), 1)
        self.assertEqual([publication['id'] for publication in archived[0]['publications']], [campaign_id, replica.pk])
        self.assertEqual(self.client.get(f'{url}history/{attempt_id}/').status_code, 200)
        exported = self.client.get(f'{url}history/export/')
        self.assertEqual(exported.status_code, 200)
        exported.close()
        self.assertEqual(self.post(f'{url}publish-to/', {'class_ids': [second_class.pk]}).status_code, 404)
        self.assertTrue(ChallengeAttempt.objects.filter(level_id=level_id).exists())
        self.assertTrue(ChallengeBadgeAward.objects.filter(campaign_id=campaign_id).exists())
        for student, campaign_pk in ((self.student, campaign_id), (self.outsider, replica.pk)):
            self.client.force_login(student)
            self.assertEqual(self.client.get('/api/v1/challenges/?archived=1').json()['data']['count'], 0)
            self.assertEqual(self.post(f'/api/v1/challenges/{campaign_pk}/levels/{level_id}/submit/', {
                'answers': {str(question_id): 'list'},
            }).status_code, 404)

        self.client.force_login(self.other_teacher)
        self.assertEqual(self.post(f'{url}restore/', {}).status_code, 404)
        self.client.force_login(self.teacher)
        self.assertEqual(self.post(f'{url}restore/', {}).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/challenges/?grouped=1&archived=1').json()['data']['count'], 0)
        self.assertEqual(ChallengeCampaign.objects.filter(archived_at=None, status=ChallengeCampaign.Status.CLOSED).count(), 2)

    def test_draft_and_cross_class_access_are_denied(self):
        campaign_id = self.create_campaign(status='draft')
        self.client.force_login(self.student)
        self.assertEqual(self.client.get('/api/v1/challenges/').json()['data']['count'], 0)
        self.client.force_login(self.other_teacher)
        denied = self.client.patch(
            f'/api/v1/challenges/{campaign_id}/', json.dumps({'title': '越权'}),
            content_type='application/json',
        )
        self.assertEqual(denied.status_code, 404)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(f'/api/v1/challenges/{campaign_id}/levels/').status_code, 404)

    @patch('practice.code_executor.execute_python_cases')
    def test_programming_trial_uses_custom_input_without_recording_an_attempt(self, run_cases):
        campaign_id = self.create_campaign()
        level_id, other_question_id = self.add_level(campaign_id, 1)
        question = ChallengeQuestion.objects.create(
            level_id=level_id, question_type='programming', prompt='输出输入值的两倍',
            programming_language='python',
            test_cases=[{'input': '3\n', 'expected_output': '6', 'is_hidden': True}],
        )
        path = f'/api/v1/challenges/{campaign_id}/levels/{level_id}/questions/'
        url = f'{path}{question.pk}/run/'
        source = 'number = int(input())\nprint(number + number)\n'
        trial = {'source': source, 'stdin': ' 7\n'}

        self.client.force_login(self.outsider)
        self.assertEqual(self.post(url, trial).status_code, 404)
        self.client.force_login(self.student)
        self.assertEqual(self.post(f'{path}{other_question_id}/run/', trial).status_code, 404)
        self.assertEqual(self.post(url, {'source': '  \n'}).status_code, 400)
        run_cases.assert_not_called()
        run_cases.return_value = [{'stdout': '14\n', 'stderr': ''}]
        response = self.post(url, trial)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['data'], {'stdout': '14\n', 'stderr': ''})
        run_cases.assert_called_once_with(source=source, cases=[{'input': ' 7\n'}])
        run_cases.side_effect = CodeExecutionError('运行超时')
        timed_out = self.post(url, trial)
        self.assertEqual(timed_out.status_code, 200, timed_out.content)
        self.assertEqual(timed_out.json()['data'], {'stdout': '', 'stderr': '运行超时'})
        self.assertFalse(ChallengeAttempt.objects.exists())

        self.client.force_login(self.teacher)
        locked_level_id, _ = self.add_level(campaign_id, 2)
        question.level_id = locked_level_id
        question.save(update_fields=['level'])
        self.client.force_login(self.student)
        locked = self.post(url.replace(f'/levels/{level_id}/', f'/levels/{locked_level_id}/'), trial)
        self.assertEqual(locked.status_code, 409)
        self.assertEqual(run_cases.call_count, 2)

    @patch('practice.services.execute_python_cases')
    def test_programming_submission_compares_output_and_keeps_hidden_cases_private(self, run_cases):
        campaign_id = self.create_campaign()
        level_id, question_id = self.add_level(campaign_id, 1)
        cases = [
            {'input': '3\n', 'expected_output': '6', 'is_hidden': False},
            {'input': '9\n', 'expected_output': '18', 'is_hidden': True},
        ]
        ChallengeQuestion.objects.filter(pk=question_id).update(
            question_type='programming', programming_language='python', test_cases=cases,
        )
        self.client.force_login(self.student)
        url = f'/api/v1/challenges/{campaign_id}/levels/{level_id}/submit/'
        run_cases.return_value = [{'stdout': '6\n', 'stderr': ''}, {'stdout': '6\n', 'stderr': ''}]
        wrong = self.post(url, {'answers': {str(question_id): 'print(6)'}})
        self.assertEqual(wrong.status_code, 200, wrong.content)
        self.assertFalse(wrong.json()['data']['passed'])

        run_cases.return_value = [{'stdout': '6\n', 'stderr': ''}, {'stdout': '18\n', 'stderr': ''}]
        source = 'n = int(input())\nprint(n + n)'
        correct = self.post(url, {'answers': {str(question_id): source}})
        self.assertEqual(correct.status_code, 200, correct.content)
        self.assertTrue(correct.json()['data']['passed'])
        run_cases.assert_called_with(source=source, cases=[{'input': '3\n'}, {'input': '9\n'}])
        visible, hidden = correct.json()['data']['result_details'][0]['test_results']
        self.assertEqual(visible['actual_output'], '6')
        self.assertEqual(hidden, {'index': 2, 'hidden': True, 'passed': True})

    @patch('practice.services.execute_python_cases')
    def test_queue_hides_cases_and_rejects_changed_questions(self, run):
        campaign = self.create_campaign()
        level, question = self.add_level(campaign, 1)
        ChallengeQuestion.objects.filter(pk=question).update(
            question_type='programming', programming_language='python',
            test_cases=[{'input': 'secret', 'expected_output': '6', 'is_hidden': True}],
        )
        self.client.force_login(self.student)
        path = f'/api/v1/challenges/{campaign}/levels/{level}/submit/'
        data = {'answers': {str(question): 'print(6)'}, 'judge_token': str(uuid4())}
        self.assertEqual(self.post(path, data).status_code, 202)
        run.return_value = [{'stdout': '6', 'stderr': ''}]
        drain()
        receipt = self.post(path, data).json()['data']
        self.assertTrue(receipt['attempt']['passed'])
        self.assertNotIn('secret', str(receipt))
        self.assertEqual(ChallengeAttempt.objects.count(), 1)
        data['judge_token'] = str(uuid4())
        self.assertEqual(self.post(path, data).status_code, 202)
        ChallengeQuestion.objects.filter(pk=question).update(is_active=False)
        drain()
        status = self.client.get('/api/v1/programming/jobs/' + data['judge_token'] + '/')
        self.assertEqual(status.json()['data']['state'], 'failed')
        self.assertEqual(ChallengeAttempt.objects.count(), 1)
        run.assert_called_once()

    def test_teacher_dashboard_and_streamed_export_include_unstarted_students(self):
        campaign_id = self.create_campaign()
        self.add_level(campaign_id, 1)
        self.client.force_login(self.teacher)
        dashboard = self.client.get(f'/api/v1/challenges/{campaign_id}/progress/')
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.json()['data']['rows'][0]['status'], '未开始')
        exported = self.client.get(
            f'/api/v1/learning-activities/export/?course_id={self.course.id}&class_id={self.learning_class.id}'
        )
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(exported['Content-Type'], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        self.assertTrue(exported.streaming)

    def test_invalid_star_threshold_is_rejected(self):
        self.client.force_login(self.teacher)
        response = self.post('/api/v1/challenges/', {
            'course': self.course.id, 'learning_class': self.learning_class.id,
            'title': '无效阈值', 'two_star_score': '95.00', 'three_star_score': '90.00',
            'status': 'draft',
        })
        self.assertEqual(response.status_code, 400)

    def test_teacher_can_edit_answer_before_attempt_then_question_is_locked(self):
        campaign_id = self.create_campaign()
        level_id, question_id = self.add_level(campaign_id, 1)

        updated = self.client.patch(
            f'/api/v1/challenges/{campaign_id}/levels/{level_id}/questions/{question_id}/',
            json.dumps({'correct_answer': 'dict'}), content_type='application/json',
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(updated.json()['data']['correct_answer'], 'dict')

        self.client.force_login(self.student)
        submitted = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level_id}/submit/', {
            'answers': {str(question_id): 'dict'},
        })
        self.assertEqual(submitted.status_code, 200, submitted.content)
        self.assertEqual(submitted.json()['data']['percentage'], '100.00')

        self.client.force_login(self.teacher)
        locked = self.client.patch(
            f'/api/v1/challenges/{campaign_id}/levels/{level_id}/questions/{question_id}/',
            json.dumps({'correct_answer': 'list'}), content_type='application/json',
        )
        self.assertEqual(locked.status_code, 409)
        self.assertEqual(locked.json()['error']['code'], 'question_locked')

    def test_wrong_answer_result_contains_reference_answer_and_explanation(self):
        campaign_id = self.create_campaign()
        level_id, question_id = self.add_level(campaign_id, 1)
        self.client.force_login(self.student)

        submitted = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level_id}/submit/', {
            'answers': {str(question_id): 'dict'},
        })

        self.assertEqual(submitted.status_code, 200, submitted.content)
        detail = submitted.json()['data']['result_details'][0]
        self.assertFalse(detail['correct'])
        self.assertEqual(detail['answer'], 'dict')
        self.assertEqual(detail['correct_answer'], 'list')
        self.assertEqual(detail['explanation'], 'list')
        self.assertEqual(detail['awarded'], '0')

    def test_failed_level_can_be_retried_without_limit(self):
        campaign_id = self.create_campaign()
        level_id, question_id = self.add_level(campaign_id, 1)
        self.client.force_login(self.student)

        for expected_number in range(1, 7):
            submitted = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level_id}/submit/', {
                'answers': {str(question_id): 'dict'},
            })
            self.assertEqual(submitted.status_code, 200, submitted.content)
            self.assertEqual(submitted.json()['data']['attempt_number'], expected_number)
            self.assertFalse(submitted.json()['data']['passed'])

        level = self.client.get(
            f'/api/v1/challenges/{campaign_id}/levels/',
        ).json()['data'][0]
        self.assertEqual(level['max_attempts'], 0)
        self.assertEqual(level['attempt_count'], 6)
        self.assertTrue(level['unlocked'])

    def test_passed_level_retries_keep_best_rewards_and_history(self):
        from badges.models import BadgeAward
        campaign_id = self.create_campaign()
        level_id, question_id = self.add_level(campaign_id, 1)
        extra = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level_id}/questions/', {
            'question_type': 'single_choice', 'prompt': '另一个列表题',
            'options': ['list', 'dict'], 'correct_answer': 'list', 'points': '50.00', 'order': 2,
        })
        self.assertEqual(extra.status_code, 201, extra.content)
        extra_id = extra.json()['data']['id']
        # Legacy limits must not block either failed or successful retries.
        ChallengeLevel.objects.filter(pk=level_id).update(max_attempts=1)
        self.client.force_login(self.student)
        url = f'/api/v1/challenges/{campaign_id}/levels/{level_id}/submit/'
        first = self.post(url, {'answers': {str(question_id): 'list', str(extra_id): 'dict'}})
        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(first.json()['data']['stars'], 1)
        for number in range(2, 9):
            answer = 'dict' if number == 8 else 'list'
            response = self.post(url, {'answers': {str(question_id): answer, str(extra_id): answer}})
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()['data']['attempt_number'], number)
        self.assertEqual(ChallengeAttempt.objects.filter(level_id=level_id).count(), 8)
        self.assertEqual(ChallengeBadgeAward.objects.filter(campaign_id=campaign_id).count(), 3)
        self.assertEqual(BadgeAward.objects.filter(student=self.student, code='preprocessing_engineer').count(), 1)
        campaign = self.client.get('/api/v1/challenges/').json()['data']['items'][0]
        self.assertEqual((campaign['my_stars'], campaign['my_points'], campaign['my_completed_levels']), (3, 90, 1))
        level = self.client.get(f'/api/v1/challenges/{campaign_id}/levels/').json()['data'][0]
        self.assertTrue(level['passed'])
        self.assertTrue(level['unlocked'])
        self.assertEqual(level['best_stars'], 3)
        self.client.force_login(self.teacher)
        row = self.client.get(f'/api/v1/challenges/{campaign_id}/progress/').json()['data']['rows'][0]
        self.assertEqual((row['stars'], row['points'], row['attempts']), (3, 90, 8))

    def test_published_campaign_requires_a_published_point_from_same_course(self):
        self.client.force_login(self.teacher)
        missing = self.post('/api/v1/challenges/', {
            'course': self.course.id, 'learning_class': self.learning_class.id,
            'title': '缺少知识点', 'two_star_score': '75.00',
            'three_star_score': '90.00', 'status': 'published',
        })
        self.assertEqual(missing.status_code, 400)
        self.assertIn('knowledge_point', missing.json()['error']['details'])

        other_course = Course.objects.create(
            code='CH102', name='另一门课程', teacher=self.teacher,
        )
        other_point = KnowledgePoint.objects.create(
            course=other_course, code='legacy', title='其他知识点', is_published=True,
        )
        cross_course = self.post('/api/v1/challenges/', {
            'course': self.course.id, 'learning_class': self.learning_class.id,
            'knowledge_point': other_point.id, 'title': '错误关联',
            'two_star_score': '75.00', 'three_star_score': '90.00', 'status': 'draft',
        })
        self.assertEqual(cross_course.status_code, 400)
        self.assertIn('knowledge_point', cross_course.json()['error']['details'])

        hidden_point = KnowledgePoint.objects.create(
            course=self.course, task=self.task, code='1.1.2', title='未发布知识点',
            order=2, is_published=False,
        )
        unpublished = self.post('/api/v1/challenges/', {
            'course': self.course.id, 'learning_class': self.learning_class.id,
            'knowledge_point': hidden_point.id, 'title': '未发布关联',
            'two_star_score': '75.00', 'three_star_score': '90.00', 'status': 'published',
        })
        self.assertEqual(unpublished.status_code, 400)

    def test_campaign_response_includes_full_catalog_path(self):
        campaign_id = self.create_campaign(status='draft')
        response = self.client.get('/api/v1/challenges/')
        self.assertEqual(response.status_code, 200)
        campaign = response.json()['data']['items'][0]
        self.assertEqual(campaign['id'], campaign_id)
        self.assertEqual(campaign['knowledge_point_id'], self.point.id)
        self.assertEqual(
            campaign['catalog_path']['display_name'],
            '1 项目一 / 1.1 任务一 / 1.1.1 列表基础',
        )

    def test_dashboard_and_export_cover_a_40_student_class(self):
        users = get_user_model()
        extra_users = [users(username=f'capacity_student_{index:02d}') for index in range(2, 41)]
        users.objects.bulk_create(extra_users)
        profiles = [
            AccountProfile(
                user=student, role=AccountProfile.Role.STUDENT,
                status=AccountProfile.Status.ACTIVE, student_number=f'CAP{index:02d}',
            )
            for index, student in enumerate(extra_users, start=2)
        ]
        AccountProfile.objects.bulk_create(profiles)
        Enrollment.objects.bulk_create([
            Enrollment(learning_class=self.learning_class, student=student) for student in extra_users
        ])
        campaign_id = self.create_campaign()
        self.add_level(campaign_id, 1)
        self.client.force_login(self.teacher)
        dashboard = self.client.get(f'/api/v1/challenges/{campaign_id}/progress/')
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(len(dashboard.json()['data']['rows']), 40)
        exported = self.client.get(
            f'/api/v1/learning-activities/export/?course_id={self.course.id}&class_id={self.learning_class.id}'
        )
        self.assertEqual(exported.status_code, 200)
        self.assertTrue(exported.streaming)

    def test_programming_rules_and_preview_warning_follow_active_questions(self):
        campaign_id = self.create_campaign(status='draft')
        level_id, _ = self.add_level(campaign_id, 1)
        base = f'/api/v1/challenges/{campaign_id}/'
        config = {'ignore_case': True, 'float_tolerance': '0.00000001', 'preview_failed': [1]}
        created = self.post(base + f'levels/{level_id}/questions/', {
            'question_type': 'programming', 'prompt': '输出数字', 'points': '10.00', 'order': 2,
            'test_cases': [{'expected_output': '0'}], 'answer_config': config,
        })
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.json()['data']['answer_config'], config)
        path = base + 'preview-warnings/'
        self.assertEqual(self.client.get(path).json()['data']['warnings'][0]['failed'], [1])
        ChallengeQuestion.objects.filter(pk=created.json()['data']['id']).update(is_active=False)
        self.assertFalse(self.client.get(path).json()['data']['warnings'])

    def test_programming_starter_code_is_saved_and_exposed_to_students(self):
        campaign_id = self.create_campaign(status='draft')
        level_id, _ = self.add_level(campaign_id, 1)
        starter = 'def tokenize(text):\n    # 在此处补全代码\n    return text.split()\n'
        self.client.force_login(self.teacher)
        created = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level_id}/questions/', {
            'question_type': 'programming',
            'prompt': '实现简单分词函数并输出结果',
            'options': [], 'correct_answer': '', 'answer_config': {},
            'programming_language': 'python',
            'starter_code': starter,
            'points': '20.00', 'order': 2,
            'test_cases': [{'input': 'hello nlp\n', 'expected_output': 'hello nlp', 'is_hidden': False}],
        })
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.json()['data']['starter_code'], starter)
        question_id = created.json()['data']['id']

        published = self.client.patch(
            f'/api/v1/challenges/{campaign_id}/',
            json.dumps({'status': 'published'}),
            content_type='application/json',
        )
        self.assertEqual(published.status_code, 200, published.content)

        self.client.force_login(self.student)
        questions = self.client.get(f'/api/v1/challenges/{campaign_id}/levels/{level_id}/questions/')
        self.assertEqual(questions.status_code, 200)
        prog = next(item for item in questions.json()['data'] if item['id'] == question_id)
        self.assertEqual(prog['starter_code'], starter)

    @patch('practice.services.execute_python_cases')
    def test_challenge_programming_allows_empty_test_cases_with_non_empty_output_check(self, run_cases):
        campaign_id = self.create_campaign(status='draft')
        level_id, _ = self.add_level(campaign_id, 1)
        self.client.force_login(self.teacher)
        created = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level_id}/questions/', {
            'question_type': 'programming',
            'prompt': '自由编写一段分词代码并打印输出',
            'options': [], 'correct_answer': '', 'answer_config': {},
            'programming_language': 'python', 'starter_code': '',
            'points': '100.00', 'order': 2, 'test_cases': [],
        })
        self.assertEqual(created.status_code, 201, created.content)
        q_id = created.json()['data']['id']
        self.assertEqual(created.json()['data']['test_cases'], [])

        published = self.client.patch(
            f'/api/v1/challenges/{campaign_id}/',
            json.dumps({'status': 'published'}),
            content_type='application/json',
        )
        self.assertEqual(published.status_code, 200, published.content)

        self.client.force_login(self.student)
        run_cases.return_value = [{'stdout': '', 'stderr': ''}]
        blank_out = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level_id}/submit/', {
            'answers': {str(q_id): 'pass'},
        })
        self.assertEqual(blank_out.status_code, 200, blank_out.content)
        prog_detail = next(d for d in blank_out.json()['data']['result_details'] if d['question_id'] == q_id)
        self.assertFalse(prog_detail['correct'])

        run_cases.return_value = [{'stdout': '分词 成功\n', 'stderr': ''}]
        valid_out = self.post(f'/api/v1/challenges/{campaign_id}/levels/{level_id}/submit/', {
            'answers': {str(q_id): 'print("分词 成功")'},
        })
        self.assertEqual(valid_out.status_code, 200, valid_out.content)
        prog_detail = next(d for d in valid_out.json()['data']['result_details'] if d['question_id'] == q_id)
        self.assertTrue(prog_detail['correct'])

    def test_import_templates_and_roundtrip_xlsx_and_markdown_create_draft(self):
        # Student is denied access to template, preview, and confirm
        self.client.force_login(self.student)
        self.assertEqual(self.client.get('/api/v1/challenges/import/template/?template=xlsx').status_code, 403)
        self.assertEqual(self.post('/api/v1/challenges/import/preview/', {}).status_code, 403)
        self.assertEqual(self.post('/api/v1/challenges/import/confirm/', {}).status_code, 403)

        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get('/api/v1/challenges/import/template/?template=bad').status_code, 400)

        for fmt, filename, content_type in (
            ('xlsx', 'nlp-template.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
            ('md', 'nlp-template.md', 'text/markdown'),
        ):
            with self.subTest(fmt=fmt):
                tpl = self.client.get(f'/api/v1/challenges/import/template/?template={fmt}')
                self.assertEqual(tpl.status_code, 200)
                upload = SimpleUploadedFile(filename, tpl.content, content_type=content_type)
                preview_resp = self.client.post('/api/v1/challenges/import/preview/', {
                    'file': upload,
                    'course_id': self.course.id,
                    'learning_class_id': self.learning_class.id,
                })
                self.assertEqual(preview_resp.status_code, 200, preview_resp.content)
                data = preview_resp.json()['data']
                self.assertTrue(data['can_confirm'], data['errors'])
                self.assertEqual(data['summary']['campaign_count'], 2)
                self.assertEqual(data['summary']['level_count'], 2)
                self.assertEqual(data['summary']['question_count'], 5)
                self.assertEqual(data['summary']['programming_count'], 1)
                # Starter code warning must fire so teachers double-check it is not the answer
                self.assertTrue(any('学生初始代码框架' in w['message'] for w in data['warnings']))
                # Second campaign contains the programming question with 2 test cases (1 visible, 1 hidden)
                prog_q = data['draft']['campaigns'][1]['levels'][0]['questions'][0]
                self.assertEqual(len(prog_q['test_cases']), 2)
                self.assertFalse(prog_q['test_cases'][0]['is_hidden'])
                self.assertTrue(prog_q['test_cases'][1]['is_hidden'])
                self.assertTrue(prog_q['answer_config'].get('collapse_whitespace'))

                confirm_resp = self.post('/api/v1/challenges/import/confirm/', {'draft': data['draft']})
                self.assertEqual(confirm_resp.status_code, 201, confirm_resp.content)
                created_list = confirm_resp.json()['data']['campaigns']
                self.assertEqual(len(created_list), 2)
                for created_camp in created_list:
                    self.assertEqual(created_camp['status'], 'draft')
                    self.assertEqual(created_camp['level_count'], 1)
                camp_ids = [item['id'] for item in created_list]
                self.assertEqual(
                    ChallengeCampaign.objects.filter(pk__in=camp_ids, status=ChallengeCampaign.Status.DRAFT).count(),
                    2,
                )
                self.assertEqual(ChallengeQuestion.objects.filter(level__campaign_id__in=camp_ids).count(), 5)

    def test_import_preview_error_detection_revalidation_and_cross_teacher_denial(self):
        self.client.force_login(self.teacher)
        # Unsupported file extension & corrupt xlsx rejected cleanly
        bad_ext = SimpleUploadedFile('bad.txt', b'hello', content_type='text/plain')
        self.assertEqual(self.client.post('/api/v1/challenges/import/preview/', {'file': bad_ext}).status_code, 400)
        bad_xlsx = SimpleUploadedFile('broken.xlsx', b'not-a-zip', content_type='application/octet-stream')
        self.assertEqual(self.client.post('/api/v1/challenges/import/preview/', {'file': bad_xlsx}).status_code, 400)

        # Markdown with a bad choice answer (not in options) blocks confirm until edited online
        md_text = (
            '# 闯关：测试纠错\n'
            '## 关卡 1：第一关\n'
            '### 题目 1 [单选题] (10分)\n'
            '选出正确的选项\n'
            '- 选项：\n'
            '  - 选项一\n'
            '  - 选项二\n'
            '- 答案：不存在的选项\n'
        ).encode('utf-8')
        preview_resp = self.client.post('/api/v1/challenges/import/preview/', {
            'file': SimpleUploadedFile('err.md', md_text, content_type='text/markdown'),
            'course_id': self.course.id,
            'learning_class_id': self.learning_class.id,
        })
        self.assertEqual(preview_resp.status_code, 200, preview_resp.content)
        data = preview_resp.json()['data']
        self.assertFalse(data['can_confirm'])
        self.assertTrue(data['errors'])
        self.assertEqual(self.post('/api/v1/challenges/import/confirm/', {'draft': data['draft']}).status_code, 400)

        # Fix inline and revalidate via JSON preview
        data['draft']['campaigns'][0]['levels'][0]['questions'][0]['correct_answer'] = '选项一'
        recheck = self.post('/api/v1/challenges/import/preview/', {'draft': data['draft']})
        self.assertEqual(recheck.status_code, 200, recheck.content)
        self.assertTrue(recheck.json()['data']['can_confirm'])

        # Cross-teacher cannot import into another teacher's course
        self.client.force_login(self.other_teacher)
        denied = self.post('/api/v1/challenges/import/confirm/', {'draft': recheck.json()['data']['draft']})
        self.assertEqual(denied.status_code, 400)

        # Original teacher confirms successfully
        self.client.force_login(self.teacher)
        ok = self.post('/api/v1/challenges/import/confirm/', {'draft': recheck.json()['data']['draft']})
        self.assertEqual(ok.status_code, 201, ok.content)
        self.assertEqual(ok.json()['data']['campaign']['status'], 'draft')

    def test_import_32_levels_across_multiple_campaigns_and_single_campaign(self):
        self.client.force_login(self.teacher)

        # Scenario A: 1 document containing 8 campaigns x 4 levels = 32 levels
        multi_lines = []
        for c in range(1, 9):
            multi_lines.append(f'# 闯关：第 {c} 章主题')
            for lvl in range(1, 5):
                multi_lines.extend([
                    f'## 关卡 {lvl}：第 {c}-{lvl} 关',
                    '### 题目 1 [判断题] (10分)',
                    f'第 {c} 章第 {lvl} 关测试题',
                    '- 答案：正确',
                ])
        multi_file = SimpleUploadedFile(
            'course-32-multi.md', '\n'.join(multi_lines).encode('utf-8'), content_type='text/markdown',
        )
        multi_preview = self.client.post('/api/v1/challenges/import/preview/', {
            'file': multi_file, 'course_id': self.course.id, 'learning_class_id': self.learning_class.id,
        })
        self.assertEqual(multi_preview.status_code, 200, multi_preview.content)
        mdata = multi_preview.json()['data']
        self.assertTrue(mdata['can_confirm'], mdata['errors'])
        self.assertEqual(mdata['summary']['campaign_count'], 8)
        self.assertEqual(mdata['summary']['level_count'], 32)
        self.assertEqual(mdata['summary']['question_count'], 32)
        multi_confirm = self.post('/api/v1/challenges/import/confirm/', {'draft': mdata['draft']})
        self.assertEqual(multi_confirm.status_code, 201, multi_confirm.content)
        self.assertEqual(len(multi_confirm.json()['data']['campaigns']), 8)

        # Scenario B: 1 document containing 1 campaign x 32 levels
        single_lines = ['# 闯关：NLP 32关总汇']
        for lvl in range(1, 33):
            single_lines.extend([
                f'## 关卡 {lvl}：第 {lvl} 关',
                '### 题目 1 [判断题] (10分)',
                f'第 {lvl} 关测试题',
                '- 答案：正确',
            ])
        single_file = SimpleUploadedFile(
            'course-32-single.md', '\n'.join(single_lines).encode('utf-8'), content_type='text/markdown',
        )
        single_preview = self.client.post('/api/v1/challenges/import/preview/', {
            'file': single_file, 'course_id': self.course.id, 'learning_class_id': self.learning_class.id,
        })
        self.assertEqual(single_preview.status_code, 200, single_preview.content)
        sdata = single_preview.json()['data']
        self.assertTrue(sdata['can_confirm'], sdata['errors'])
        self.assertEqual(sdata['summary']['campaign_count'], 1)
        self.assertEqual(sdata['summary']['level_count'], 32)
        single_confirm = self.post('/api/v1/challenges/import/confirm/', {'draft': sdata['draft']})
        self.assertEqual(single_confirm.status_code, 201, single_confirm.content)
        self.assertEqual(single_confirm.json()['data']['campaign']['level_count'], 32)

        # Scenario C: >60 levels in a single campaign is rejected cleanly
        over_lines = ['# 闯关：超限测试']
        for lvl in range(1, 62):
            over_lines.extend([
                f'## 关卡 {lvl}：第 {lvl} 关',
                '### 题目 1 [判断题] (10分)',
                f'题 {lvl}',
                '- 答案：正确',
            ])
        over_file = SimpleUploadedFile(
            'over-60.md', '\n'.join(over_lines).encode('utf-8'), content_type='text/markdown',
        )
        over_preview = self.client.post('/api/v1/challenges/import/preview/', {
            'file': over_file, 'course_id': self.course.id, 'learning_class_id': self.learning_class.id,
        })
        self.assertEqual(over_preview.status_code, 200, over_preview.content)
        self.assertFalse(over_preview.json()['data']['can_confirm'])
        self.assertTrue(any('60 个关卡' in err['message'] for err in over_preview.json()['data']['errors']))
