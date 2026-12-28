import json
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from openpyxl import load_workbook

from accounts.models import AccountProfile
from ai.providers import CompletionResult, ProviderError
from attendance.models import AttendanceRecord, AttendanceSession
from challenge.models import ChallengeAttempt, ChallengeCampaign, ChallengeLevel
from classes.models import Enrollment, LearningClass
from core.export_utils import safe_row
from courses.models import Course, CourseClass
from practice.models import Attempt, Practice
from prestudy.models import PreviewRecord, PreviewTask
from .models import (
    EvaluationCycle, EvaluationCycleDimension, EvaluationDimension, EvaluationResult,
    EvaluationResultVersion, EvaluationReviewRequest, EvaluationSubmission, StudentEvaluation,
)
from .services import (
    create_cycle,
    data_sufficiency,
    generate_ai_drafts,
    learning_metrics,
    publish_results,
    recalculate_result,
    resolve_dimension_binding,
    save_submission,
    score_ai_dimensions,
)


class EvaluationLifecycleApiTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('evaluation_teacher', password='test-password')
        self.other_teacher = users.objects.create_user('other_evaluation_teacher', password='test-password')
        self.student = users.objects.create_user('evaluation_student', password='test-password', first_name='评价学生')
        for index, teacher in enumerate((self.teacher, self.other_teacher), start=1):
            AccountProfile.objects.create(
                user=teacher, role=AccountProfile.Role.TEACHER,
                status=AccountProfile.Status.ACTIVE, teacher_number=f'ET{index:03}',
            )
        AccountProfile.objects.create(
            user=self.student, role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE, student_number='ES001',
        )
        self.learning_class = LearningClass.objects.create(
            code='ECLS1', name='评价班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(code='E101', name='评价课程', teacher=self.teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)

    def post_json(self, path, data):
        return self.client.post(path, json.dumps(data), content_type='application/json')

    def create_dimension(self):
        self.client.force_login(self.teacher)
        response = self.post_json('/api/v1/evaluations/dimensions/', {
            'name': '课堂参与', 'description': '参与讨论与合作', 'weight': '30.00',
            'max_score': '5.00', 'is_active': True,
        })
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()['data']['id']

    def evaluation_payload(self, dimension_id, score='4.50'):
        return {
            'dimension_id': dimension_id, 'course_id': self.course.id,
            'learning_class_id': self.learning_class.id, 'student_id': self.student.id,
            'period': '2026-2027 上学期', 'score': score, 'comment': '课堂参与积极',
        }

    def test_teacher_evaluates_and_student_sees_weighted_result(self):
        dimension_id = self.create_dimension()
        saved = self.post_json('/api/v1/evaluations/records/', self.evaluation_payload(dimension_id))
        self.assertEqual(saved.status_code, 201, saved.content)
        self.assertEqual(saved.json()['data']['weighted_score'], '27.00')

        repeated = self.post_json(
            '/api/v1/evaluations/records/', self.evaluation_payload(dimension_id, '5.00'),
        )
        self.assertEqual(repeated.status_code, 201)
        self.assertEqual(StudentEvaluation.objects.count(), 1)

        self.client.force_login(self.student)
        result = self.client.get('/api/v1/evaluations/records/')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['data']['count'], 1)
        self.assertEqual(result.json()['data']['items'][0]['student_number'], 'ES001')

    def test_snapshot_survives_dimension_changes(self):
        dimension_id = self.create_dimension()
        self.post_json('/api/v1/evaluations/records/', self.evaluation_payload(dimension_id))
        EvaluationDimension.objects.filter(pk=dimension_id).update(name='课堂表现', weight='50.00')
        record = StudentEvaluation.objects.get()
        self.assertEqual(record.dimension_name, '课堂参与')
        self.assertEqual(str(record.weight_snapshot), '30.00')

    def test_invalid_score_and_cross_teacher_access_are_denied(self):
        dimension_id = self.create_dimension()
        invalid = self.post_json(
            '/api/v1/evaluations/records/', self.evaluation_payload(dimension_id, '6.00'),
        )
        self.assertEqual(invalid.status_code, 400)

        self.client.force_login(self.other_teacher)
        denied = self.post_json('/api/v1/evaluations/records/', self.evaluation_payload(dimension_id))
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(self.client.get('/api/v1/evaluations/records/').json()['data']['count'], 0)

    def test_student_cannot_manage_dimensions_or_submit_evaluation(self):
        dimension_id = self.create_dimension()
        self.client.force_login(self.student)
        self.assertEqual(self.client.get('/api/v1/evaluations/dimensions/').status_code, 403)
        denied = self.post_json('/api/v1/evaluations/records/', self.evaluation_payload(dimension_id))
        self.assertEqual(denied.status_code, 403)

    def test_active_dimension_weight_cannot_exceed_one_hundred(self):
        self.client.force_login(self.teacher)
        first = self.post_json('/api/v1/evaluations/dimensions/', {
            'name': '学习态度', 'weight': '80.00', 'max_score': '5.00', 'is_active': True,
        })
        self.assertEqual(first.status_code, 201)
        overflow = self.post_json('/api/v1/evaluations/dimensions/', {
            'name': '合作能力', 'weight': '30.00', 'max_score': '5.00', 'is_active': True,
        })
        self.assertEqual(overflow.status_code, 400)
        self.assertIn('weight', overflow.json()['error']['details'])


class EvaluationCycleApiTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('cycle_teacher', password='test-password')
        self.student = users.objects.create_user(
            'cycle_student', password='test-password', first_name='张同学',
        )
        self.peer = users.objects.create_user(
            'cycle_peer', password='test-password', first_name='李同学',
        )
        AccountProfile.objects.create(
            user=self.teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='CT001',
        )
        AccountProfile.objects.create(
            user=self.student, role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE, student_number='CS001',
        )
        AccountProfile.objects.create(
            user=self.peer, role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE, student_number='CS002',
        )
        self.learning_class = LearningClass.objects.create(
            code='CCLS1', name='周期评价班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        Enrollment.objects.create(learning_class=self.learning_class, student=self.peer)
        self.course = Course.objects.create(code='C101', name='周期评价课程', teacher=self.teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        self.cycle = self.create_cycle()

    def json_request(self, method, path, data):
        return getattr(self.client, method)(path, json.dumps(data), content_type='application/json')

    def create_cycle(self):
        self.client.force_login(self.teacher)
        now = timezone.now()
        response = self.json_request('post', '/api/v1/evaluations/cycles/', {
            'course_id': self.course.id,
            'learning_class_id': self.learning_class.id,
            'title': '十月学习评价',
            'starts_at': (now - timedelta(days=1)).isoformat(),
            'ends_at': (now + timedelta(days=1)).isoformat(),
            'required_peer_count': 1,
            'teacher_weight': '40.00', 'peer_weight': '30.00', 'ai_weight': '30.00',
        })
        self.assertEqual(response.status_code, 201, response.content)
        return EvaluationCycle.objects.get(pk=response.json()['data']['id'])

    def scores(self, value):
        return [
            {'dimension_id': dimension.id, 'score': str(value), 'comment': '维度评价'}
            for dimension in self.cycle.dimensions.all()
        ]

    def open_cycle(self):
        self.client.force_login(self.teacher)
        response = self.json_request(
            'patch', f'/api/v1/evaluations/cycles/{self.cycle.id}/', {'status': 'open'},
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.cycle.refresh_from_db()

    def test_cycle_has_confirmed_default_dimensions_and_weight_rules(self):
        self.assertEqual(self.cycle.dimensions.count(), 5)
        self.assertEqual(
            sum(item.weight for item in self.cycle.dimensions.all()), 100,
        )
        invalid = self.json_request(
            'patch', f'/api/v1/evaluations/cycles/{self.cycle.id}/',
            {'teacher_weight': '50', 'peer_weight': '30', 'ai_weight': '30'},
        )
        self.assertEqual(invalid.status_code, 400)

    def test_teacher_batch_evaluation_previews_skips_and_explicitly_overwrites(self):
        path = f'/api/v1/evaluations/cycles/{self.cycle.id}/teacher-batch/'
        base_payload = {
            'student_ids': [self.student.id, self.peer.id],
            'scores': self.scores('88'),
            'overall_comment': '本批次学生课堂表现稳定',
        }
        preview = self.json_request('post', path, {**base_payload, 'preview': True})
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertEqual(preview.json()['data']['will_create'], 2)
        self.assertEqual(preview.json()['data']['will_overwrite'], 0)
        self.assertEqual(EvaluationSubmission.objects.count(), 0)

        saved = self.json_request('post', path, base_payload)
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(saved.json()['data']['created'], 2)
        self.assertEqual(EvaluationSubmission.objects.filter(source='teacher').count(), 2)
        submission = EvaluationSubmission.objects.get(
            cycle=self.cycle, student=self.student, source='teacher',
        )
        self.assertTrue(submission.evidence['batch_teacher_evaluation'])
        self.assertEqual(set(submission.scores.values_list('score', flat=True)), {88})

        skipped = self.json_request('post', path, {
            **base_payload, 'scores': self.scores('70'),
        })
        self.assertEqual(skipped.status_code, 200, skipped.content)
        self.assertEqual(skipped.json()['data']['skipped'], 2)
        submission.refresh_from_db()
        self.assertEqual(set(submission.scores.values_list('score', flat=True)), {88})

        overwritten = self.json_request('post', path, {
            **base_payload,
            'student_ids': [self.student.id],
            'scores': self.scores('70'),
            'overwrite': True,
        })
        self.assertEqual(overwritten.status_code, 200, overwritten.content)
        self.assertEqual(overwritten.json()['data']['overwritten'], 1)
        submission.refresh_from_db()
        self.assertEqual(set(submission.scores.values_list('score', flat=True)), {70})

    def test_teacher_batch_evaluation_rejects_unknown_student_without_partial_write(self):
        response = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/teacher-batch/', {
                'student_ids': [self.student.id, 999999],
                'scores': self.scores('80'),
                'overall_comment': '不应产生部分写入',
            },
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(EvaluationSubmission.objects.exists())

    def test_peer_uses_student_number_and_cannot_evaluate_self(self):
        self.open_cycle()
        self.client.force_login(self.student)
        found = self.client.get(
            f'/api/v1/evaluations/cycles/{self.cycle.id}/peer-target/?student_number=CS002',
        )
        self.assertEqual(found.status_code, 200, found.content)
        self.assertEqual(found.json()['data']['student_name'], '李同学')
        self_eval = self.client.get(
            f'/api/v1/evaluations/cycles/{self.cycle.id}/peer-target/?student_number=CS001',
        )
        self.assertEqual(self_eval.status_code, 400)

        payload = {
            'source': 'peer', 'student_number': 'CS002',
            'scores': self.scores('80'), 'overall_comment': '合作认真',
        }
        saved = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/submissions/', payload,
        )
        self.assertEqual(saved.status_code, 201, saved.content)
        self.assertIsNone(saved.json()['data']['evaluator_name'])
        repeated = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/submissions/',
            {**payload, 'overall_comment': '修改后的评价'},
        )
        self.assertEqual(repeated.status_code, 201)
        self.assertEqual(EvaluationSubmission.objects.filter(source='peer').count(), 1)

    def test_incomplete_result_requires_special_publish_and_review_is_per_version(self):
        self.open_cycle()
        self.client.force_login(self.student)
        peer_response = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/submissions/', {
                'source': 'peer', 'student_number': 'CS002',
                'scores': self.scores('70'), 'overall_comment': '匿名互评内容',
            },
        )
        self.assertEqual(peer_response.status_code, 201, peer_response.content)

        self.client.force_login(self.teacher)
        teacher_response = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/submissions/', {
                'source': 'teacher', 'student_id': self.peer.id,
                'scores': self.scores('90'), 'overall_comment': '教师综合评价',
            },
        )
        self.assertEqual(teacher_response.status_code, 201, teacher_response.content)
        dashboard = self.client.get(f'/api/v1/evaluations/cycles/{self.cycle.id}/dashboard/')
        self.assertEqual(dashboard.status_code, 200, dashboard.content)
        peer_row = next(
            row for row in dashboard.json()['data']['students'] if row['student_id'] == self.peer.id
        )
        self.assertEqual(peer_row['teacher_score'], '90.00')
        self.assertEqual(peer_row['peer_score'], '70.00')

        export = self.client.get(f'/api/v1/evaluations/cycles/{self.cycle.id}/export/')
        self.assertEqual(export.status_code, 200)
        self.assertTrue(export.content.startswith(b'PK'))

        published = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/publish/',
            {'student_ids': [self.peer.id]},
        )
        self.assertEqual(published.status_code, 200, published.content)
        self.assertEqual(published.json()['data']['published'], 0)
        self.assertEqual(published.json()['data']['skipped'], 1)
        self.assertEqual(
            published.json()['data']['skipped_students'][0]['blockers'][0]['code'],
            'ai_incomplete',
        )
        missing_reason = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/publish/',
            {'student_ids': [self.peer.id], 'force': True},
        )
        self.assertEqual(missing_reason.status_code, 400, missing_reason.content)
        published = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/publish/',
            {
                'student_ids': [self.peer.id], 'force': True,
                'force_reason': '本周期小叮当数据不足，经教研组确认先发布教师与互评内容',
            },
        )
        self.assertEqual(published.status_code, 200, published.content)
        self.assertEqual(published.json()['data']['published'], 1)

        self.client.force_login(self.peer)
        result_response = self.client.get(
            f'/api/v1/evaluations/results/?cycle_id={self.cycle.id}',
        )
        self.assertEqual(result_response.status_code, 200, result_response.content)
        result = result_response.json()['data']['items'][0]
        self.assertIsNone(result['composite_score'])
        self.assertFalse(result['is_complete'])
        self.assertTrue(result['is_forced_publish'])
        self.assertIn('小叮当数据不足', result['publish_reason'])
        self.assertEqual(result['comments']['peer'], ['匿名互评内容'])
        review = self.json_request(
            'post', f'/api/v1/evaluations/results/{result["id"]}/review-requests/',
            {'reason': '希望老师复核课堂参与维度'},
        )
        self.assertEqual(review.status_code, 201, review.content)
        self.assertEqual(EvaluationReviewRequest.objects.count(), 1)
        review_id = review.json()['data']['id']

        self.client.force_login(self.teacher)
        handled = self.json_request(
            'patch', f'/api/v1/evaluations/review-requests/{review_id}/',
            {'status': 'approved', 'response': '已核对课堂记录并完成处理'},
        )
        self.assertEqual(handled.status_code, 200, handled.content)
        withdrawn = self.json_request(
            'post', f'/api/v1/evaluations/results/{result["id"]}/withdraw/', {},
        )
        self.assertEqual(withdrawn.status_code, 200, withdrawn.content)
        self.assertEqual(EvaluationResultVersion.objects.count(), 1)

        self.client.force_login(self.peer)
        hidden = self.client.get(f'/api/v1/evaluations/results/?cycle_id={self.cycle.id}')
        self.assertEqual(hidden.json()['data']['count'], 0)

        self.client.force_login(self.teacher)
        republished = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/publish/',
            {
                'student_ids': [self.peer.id], 'force': True,
                'force_reason': '复核处理完成后重新发布',
            },
        )
        self.assertEqual(republished.json()['data']['published'], 1)
        self.client.force_login(self.peer)
        second_review = self.json_request(
            'post', f'/api/v1/evaluations/results/{result["id"]}/review-requests/',
            {'reason': '申请复核第二版评价'},
        )
        self.assertEqual(second_review.status_code, 201, second_review.content)
        self.assertEqual(EvaluationReviewRequest.objects.count(), 2)
        self.assertEqual(
            set(EvaluationReviewRequest.objects.values_list('result_version', flat=True)),
            {1, 2},
        )

    def test_complete_result_uses_configured_weights_without_renormalizing(self):
        self.open_cycle()
        self.client.force_login(self.student)
        peer_response = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/submissions/', {
                'source': 'peer', 'student_number': 'CS002',
                'scores': self.scores('70'), 'overall_comment': '匿名互评内容',
            },
        )
        self.assertEqual(peer_response.status_code, 201, peer_response.content)
        self.client.force_login(self.teacher)
        teacher_response = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/submissions/', {
                'source': 'teacher', 'student_id': self.peer.id,
                'scores': self.scores('90'), 'overall_comment': '教师评价',
            },
        )
        self.assertEqual(teacher_response.status_code, 201, teacher_response.content)
        save_submission(
            cycle=self.cycle, student=self.peer, evaluator=self.teacher,
            source=EvaluationSubmission.Source.AI, scores=self.scores('80'),
            overall_comment='小叮当评价', status=EvaluationSubmission.Status.APPROVED,
            data_sufficient=True,
        )
        result = EvaluationResult.objects.get(cycle=self.cycle, student=self.peer)
        self.assertTrue(result.is_complete)
        self.assertEqual(str(result.composite_score), '81.00')
        published = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/publish/',
            {'student_ids': [self.peer.id]},
        )
        self.assertEqual(published.json()['data']['published'], 1)
        result.refresh_from_db()
        self.assertFalse(result.is_forced_publish)
        self.assertEqual(result.publish_reason, '')

    def test_ai_draft_uses_learning_data_and_requires_teacher_approval(self):
        task = PreviewTask.objects.create(
            course=self.course, learning_class=self.learning_class,
            title='课前预习', instructions='阅读资料', status=PreviewTask.Status.PUBLISHED,
            created_by=self.teacher,
        )
        PreviewRecord.objects.create(
            task=task, student=self.student, status=PreviewRecord.Status.COMPLETED, progress=100,
        )
        now = timezone.now()
        session = AttendanceSession.objects.create(
            course=self.course, learning_class=self.learning_class, title='课堂签到',
            starts_at=now, ends_at=now + timedelta(hours=1),
            status=AttendanceSession.Status.CLOSED, created_by=self.teacher,
        )
        AttendanceRecord.objects.create(
            session=session, student=self.student, status=AttendanceRecord.Status.PRESENT,
            source=AttendanceRecord.Source.SELF, checked_at=now,
        )
        self.client.force_login(self.teacher)
        generated = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/ai/generate/',
            {'student_ids': [self.student.id]},
        )
        self.assertEqual(generated.status_code, 200, generated.content)
        self.assertEqual(generated.json()['data']['data_insufficient'], 0)
        draft = EvaluationSubmission.objects.get(source='ai', student=self.student)
        self.assertEqual(draft.status, EvaluationSubmission.Status.DRAFT)
        self.assertEqual(draft.evidence['rule'], 'deterministic-learning-data-v2')
        incomplete_approval = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/ai/{self.student.id}/review/',
            {'action': 'approve'},
        )
        self.assertEqual(incomplete_approval.status_code, 400, incomplete_approval.content)
        self.assertEqual(incomplete_approval.json()['error']['code'], 'incomplete_ai_dimensions')
        edited = self.json_request(
            'patch', f'/api/v1/evaluations/cycles/{self.cycle.id}/ai/{self.student.id}/review/',
            {'scores': self.scores('88'), 'overall_comment': '教师调整后的小叮当建议'},
        )
        self.assertEqual(edited.status_code, 400, edited.content)
        self.assertEqual(edited.json()['error']['code'], 'adjust_reason_required')
        edited = self.json_request(
            'patch', f'/api/v1/evaluations/cycles/{self.cycle.id}/ai/{self.student.id}/review/',
            {
                'scores': self.scores('88'),
                'overall_comment': '教师调整后的小叮当建议',
                'adjust_reason': '结合课堂表现上调学习态度得分',
            },
        )
        self.assertEqual(edited.status_code, 200, edited.content)
        draft.refresh_from_db()
        self.assertIn('teacher_modified_at', draft.evidence)
        self.assertEqual(draft.evidence['teacher_last_adjust_reason'], '结合课堂表现上调学习态度得分')
        self.assertEqual(draft.evidence['teacher_adjustments'][-1]['reason'], '结合课堂表现上调学习态度得分')
        self.assertEqual(draft.overall_comment, '教师调整后的小叮当建议')
        approved = self.json_request(
            'post', f'/api/v1/evaluations/cycles/{self.cycle.id}/ai/{self.student.id}/review/',
            {'action': 'approve'},
        )
        self.assertEqual(approved.status_code, 200, approved.content)
        draft.refresh_from_db()
        self.assertEqual(draft.status, EvaluationSubmission.Status.APPROVED)


class _FakeNarrativeClient:
    provider = 'fake'
    model = 'fake-narrative-model'

    def __init__(self, result=None, error=None):
        self._result = result
        self._error = error

    def complete(self, messages):
        if self._error:
            raise self._error
        return self._result


class AIScoringRuleTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('rule_teacher', password='test-password')
        self.student = users.objects.create_user(
            'rule_student', password='test-password', first_name='规则学生',
        )
        AccountProfile.objects.create(
            user=self.teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='RT001',
        )
        AccountProfile.objects.create(
            user=self.student, role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE, student_number='RS001',
        )
        self.learning_class = LearningClass.objects.create(
            code='RCLS1', name='规则班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(code='R101', name='规则课程', teacher=self.teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        now = timezone.now()
        self.cycle = create_cycle(
            user=self.teacher,
            validated_data={
                'course': self.course, 'learning_class': self.learning_class,
                'title': '规则周期',
                'starts_at': now - timedelta(days=1), 'ends_at': now + timedelta(days=1),
            },
        )

    def _make_practice_with_attempts(self, percentages):
        practice = Practice.objects.create(
            course=self.course, learning_class=self.learning_class, title='练习一',
            created_by=self.teacher,
        )
        for number, percentage in enumerate(percentages, start=1):
            Attempt.objects.create(
                practice=practice, student=self.student, attempt_number=number,
                score=Decimal(str(percentage)), total_score=Decimal('100'),
                percentage=Decimal(str(percentage)),
            )
        return practice

    def test_challenge_metric_uses_best_per_level_and_class_scope(self):
        campaign = ChallengeCampaign.objects.create(
            course=self.course, learning_class=self.learning_class, title='闯关',
            created_by=self.teacher, status='published',
        )
        levels = [ChallengeLevel.objects.create(campaign=campaign, title=str(i), order=i) for i in (1, 2)]
        for level, number, score in [(levels[0], 1, 90), (levels[0], 2, 20), (levels[1], 1, 50)]:
            ChallengeAttempt.objects.create(
                publication=campaign, class_at_submission=self.learning_class, level=level,
                student=self.student, attempt_number=number, score=score, total_score=100, percentage=score,
            )
        metrics = learning_metrics(self.cycle, [self.student.pk])[self.student.pk]
        self.assertEqual(metrics['challenge_score'], Decimal('70.00'))
        dimension = EvaluationCycleDimension.objects.create(
            cycle=self.cycle, name='闯关成绩', weight=Decimal('20'),
            max_score=Decimal('100'), metric_binding={'challenge_score': '1.00'},
        )
        self.assertEqual(score_ai_dimensions([dimension], metrics)[0]['score'], Decimal('70.00'))
        self.assertNotIn('challenge_score', learning_metrics(self.cycle, [-1])[-1])

    def test_practice_policy_and_daily_cap_control_score(self):
        self._make_practice_with_attempts([40, 90, 60])

        self.cycle.practice_score_policy = 'best'
        self.cycle.practice_daily_cap = 0
        best = learning_metrics(self.cycle, [self.student.id])[self.student.id]
        self.assertEqual(str(best['practice_score']), '90.00')

        self.cycle.practice_score_policy = 'latest'
        latest = learning_metrics(self.cycle, [self.student.id])[self.student.id]
        self.assertEqual(str(latest['practice_score']), '60.00')

        self.cycle.practice_daily_cap = 2
        capped = learning_metrics(self.cycle, [self.student.id])[self.student.id]
        self.assertEqual(str(capped['practice_score']), '90.00')

    def test_attendance_late_weight_is_configurable(self):
        now = timezone.now()
        session = AttendanceSession.objects.create(
            course=self.course, learning_class=self.learning_class, title='课堂',
            starts_at=now, ends_at=now + timedelta(hours=1),
            status=AttendanceSession.Status.CLOSED, created_by=self.teacher,
        )
        AttendanceRecord.objects.create(
            session=session, student=self.student, status=AttendanceRecord.Status.LATE,
            source=AttendanceRecord.Source.SELF, checked_at=now,
        )
        self.cycle.attendance_late_weight = Decimal('1.00')
        full = learning_metrics(self.cycle, [self.student.id])[self.student.id]
        self.assertEqual(str(full['attendance_rate']), '100.00')

        self.cycle.attendance_late_weight = Decimal('0.50')
        half = learning_metrics(self.cycle, [self.student.id])[self.student.id]
        self.assertEqual(str(half['attendance_rate']), '50.00')

    def test_custom_dimension_scores_from_metric_binding_not_name(self):
        dimension = EvaluationCycleDimension.objects.create(
            cycle=self.cycle, name='编程实践力', weight=Decimal('100.00'),
            max_score=Decimal('100.00'), order=0,
            metric_binding={'practice_score': '1.00'},
        )
        self.assertEqual(resolve_dimension_binding(dimension), {'practice_score': Decimal('1.00')})
        scores = score_ai_dimensions([dimension], {'practice_score': Decimal('80.00')})
        self.assertEqual(len(scores), 1)
        self.assertEqual(str(scores[0]['score']), '80.00')
        self.assertIn('表现稳定', scores[0]['comment'])

    def test_unbound_custom_dimension_is_left_for_teacher(self):
        dimension = EvaluationCycleDimension.objects.create(
            cycle=self.cycle, name='协作沟通', weight=Decimal('100.00'),
            max_score=Decimal('100.00'), order=0, metric_binding={},
        )
        self.assertEqual(resolve_dimension_binding(dimension), {})
        self.assertEqual(score_ai_dimensions([dimension], {'practice_score': Decimal('80')}), [])

    def test_default_dimensions_keep_original_metric_mapping(self):
        dimensions = list(self.cycle.dimensions.all())
        binding = resolve_dimension_binding(
            next(dim for dim in dimensions if dim.name == '知识掌握'),
        )
        self.assertEqual(
            binding, {'homework_score': Decimal('1'), 'practice_score': Decimal('1')},
        )

    def test_data_sufficiency_reports_explicit_module_gaps(self):
        task = PreviewTask.objects.create(
            course=self.course, learning_class=self.learning_class, title='预习',
            instructions='阅读', status=PreviewTask.Status.PUBLISHED, created_by=self.teacher,
        )
        PreviewRecord.objects.create(
            task=task, student=self.student, status=PreviewRecord.Status.COMPLETED, progress=100,
        )
        Practice.objects.create(
            course=self.course, learning_class=self.learning_class, title='未作答练习',
            created_by=self.teacher,
        )
        metrics = learning_metrics(self.cycle, [self.student.id])[self.student.id]
        report = data_sufficiency(self.cycle, metrics)
        self.assertFalse(report['sufficient'])
        self.assertEqual(report['covered_modules'], ['预习'])
        self.assertEqual(report['missing_modules'], ['练习'])

        generated = generate_ai_drafts(
            cycle=self.cycle, evaluator=self.teacher, students=[self.student],
        )
        draft = generated[0]
        self.assertFalse(draft.data_sufficient)
        self.assertIn('数据不足', draft.overall_comment)
        self.assertIn('练习', draft.overall_comment)
        self.assertEqual(draft.evidence['modules_missing'], ['练习'])


class AINarrativeApiTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('narr_teacher', password='test-password')
        self.student = users.objects.create_user(
            'narr_student', password='test-password', first_name='评语学生',
        )
        AccountProfile.objects.create(
            user=self.teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='NT001',
        )
        AccountProfile.objects.create(
            user=self.student, role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE, student_number='NS001',
        )
        self.learning_class = LearningClass.objects.create(
            code='NCLS1', name='评语班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(code='N101', name='评语课程', teacher=self.teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        now = timezone.now()
        self.cycle = create_cycle(
            user=self.teacher,
            validated_data={
                'course': self.course, 'learning_class': self.learning_class,
                'title': '评语周期',
                'starts_at': now - timedelta(days=1), 'ends_at': now + timedelta(days=1),
            },
        )
        task = PreviewTask.objects.create(
            course=self.course, learning_class=self.learning_class, title='预习',
            instructions='阅读', status=PreviewTask.Status.PUBLISHED, created_by=self.teacher,
        )
        PreviewRecord.objects.create(
            task=task, student=self.student, status=PreviewRecord.Status.COMPLETED, progress=100,
        )
        session = AttendanceSession.objects.create(
            course=self.course, learning_class=self.learning_class, title='课堂',
            starts_at=now, ends_at=now + timedelta(hours=1),
            status=AttendanceSession.Status.CLOSED, created_by=self.teacher,
        )
        AttendanceRecord.objects.create(
            session=session, student=self.student, status=AttendanceRecord.Status.PRESENT,
            source=AttendanceRecord.Source.SELF, checked_at=now,
        )
        generate_ai_drafts(cycle=self.cycle, evaluator=self.teacher, students=[self.student])
        self.draft = EvaluationSubmission.objects.get(source='ai', student=self.student)

    def post_json(self, path, data):
        return self.client.post(path, json.dumps(data), content_type='application/json')

    @patch('ai.services.get_ai_client')
    def test_narrative_updates_comment_without_changing_scores(self, get_client):
        get_client.return_value = _FakeNarrativeClient(
            result=CompletionResult('你本周期预习与出勤都很扎实，继续保持。', 'req-narr', 30, 20, 'glm-4.7-flash'),
        )
        before = {(item.dimension_id, str(item.score)) for item in self.draft.scores.all()}
        self.client.force_login(self.teacher)
        response = self.post_json(
            f'/api/v1/evaluations/cycles/{self.cycle.id}/ai/{self.student.id}/narrative/', {},
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(
            response.json()['data']['overall_comment'], '你本周期预习与出勤都很扎实，继续保持。',
        )
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.overall_comment, '你本周期预习与出勤都很扎实，继续保持。')
        self.assertEqual(self.draft.evidence['narrative']['model'], 'glm-4.7-flash')
        self.assertEqual(self.draft.status, EvaluationSubmission.Status.DRAFT)
        after = {(item.dimension_id, str(item.score)) for item in self.draft.scores.all()}
        self.assertEqual(before, after)

    @patch('ai.services.get_ai_client')
    def test_narrative_failure_keeps_deterministic_comment(self, get_client):
        get_client.return_value = _FakeNarrativeClient(
            error=ProviderError('provider_rate_limited', '调用频率已达上限'),
        )
        original = self.draft.overall_comment
        self.client.force_login(self.teacher)
        response = self.post_json(
            f'/api/v1/evaluations/cycles/{self.cycle.id}/ai/{self.student.id}/narrative/', {},
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()['error']['code'], 'provider_rate_limited')
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.overall_comment, original)
        self.assertNotIn('narrative', self.draft.evidence)

    def test_narrative_requires_sufficient_data(self):
        self.draft.data_sufficient = False
        self.draft.save(update_fields=('data_sufficient',))
        self.client.force_login(self.teacher)
        response = self.post_json(
            f'/api/v1/evaluations/cycles/{self.cycle.id}/ai/{self.student.id}/narrative/', {},
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()['error']['code'], 'data_insufficient')


class PartialCreditAndSnapshotTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('pc_teacher', password='test-password')
        self.student = users.objects.create_user(
            'pc_student', password='test-password', first_name='归一学生',
        )
        AccountProfile.objects.create(
            user=self.teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='PT001',
        )
        AccountProfile.objects.create(
            user=self.student, role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE, student_number='PS001',
        )
        self.learning_class = LearningClass.objects.create(
            code='PCLS1', name='归一班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(code='P101', name='归一课程', teacher=self.teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        now = timezone.now()
        self.cycle = create_cycle(
            user=self.teacher,
            validated_data={
                'course': self.course, 'learning_class': self.learning_class,
                'title': '归一周期',
                'starts_at': now - timedelta(days=1), 'ends_at': now + timedelta(days=1),
                'teacher_weight': Decimal('40'), 'peer_weight': Decimal('30'),
                'ai_weight': Decimal('30'),
            },
        )

    def _submit(self, source, value, status, evaluator=None, data_sufficient=True):
        scores = [
            {'dimension_id': dimension.id, 'score': Decimal(str(value)), 'comment': ''}
            for dimension in self.cycle.dimensions.filter(is_active=True)
        ]
        return save_submission(
            cycle=self.cycle, student=self.student, evaluator=evaluator or self.teacher,
            source=source, scores=scores, status=status, data_sufficient=data_sufficient,
        )

    def test_partial_credit_off_keeps_composite_none(self):
        self._submit('teacher', 80, EvaluationSubmission.Status.SUBMITTED)
        self._submit('ai', 60, EvaluationSubmission.Status.APPROVED)
        result = recalculate_result(self.cycle, self.student.id)
        self.assertFalse(result.is_complete)
        self.assertIsNone(result.composite_score)
        self.assertFalse(result.is_provisional)

    def test_partial_credit_on_renormalizes_available_sources(self):
        self.cycle.partial_credit_enabled = True
        self.cycle.save(update_fields=('partial_credit_enabled',))
        self._submit('teacher', 80, EvaluationSubmission.Status.SUBMITTED)
        self._submit('ai', 60, EvaluationSubmission.Status.APPROVED)
        result = recalculate_result(self.cycle, self.student.id)
        self.assertFalse(result.is_complete)
        self.assertTrue(result.is_provisional)
        self.assertEqual(str(result.composite_score), '71.43')

    def test_publish_snapshot_freezes_rule_and_provisional_flag(self):
        self.cycle.partial_credit_enabled = True
        self.cycle.save(update_fields=('partial_credit_enabled',))
        self._submit('teacher', 80, EvaluationSubmission.Status.SUBMITTED)
        self._submit('ai', 60, EvaluationSubmission.Status.APPROVED)
        publish_results(
            cycle=self.cycle, user=self.teacher, student_ids=[self.student.id],
            force=True, force_reason='互评缺失，特殊发布',
        )
        version = EvaluationResultVersion.objects.get(result__student_id=self.student.id)
        snapshot = version.snapshot
        self.assertTrue(snapshot['is_provisional'])
        self.assertEqual(snapshot['rule_snapshot']['rule_version'], 'deterministic-learning-data-v2')
        self.assertTrue(snapshot['rule_snapshot']['partial_credit_enabled'])
        self.assertEqual(snapshot['rule_snapshot']['source_weights']['teacher'], '40')
        self.assertEqual(len(snapshot['rule_snapshot']['dimensions']), 5)


class ExportSanitizationTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('exp_teacher', password='test-password')
        self.student = users.objects.create_user(
            'exp_student', password='test-password', first_name='导出学生',
        )
        self.peer = users.objects.create_user(
            'exp_peer', password='test-password', first_name='导出互评',
        )
        AccountProfile.objects.create(
            user=self.teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='XT001',
        )
        for number, student in (('XS001', self.student), ('XS002', self.peer)):
            AccountProfile.objects.create(
                user=student, role=AccountProfile.Role.STUDENT,
                status=AccountProfile.Status.ACTIVE, student_number=number,
            )
        self.learning_class = LearningClass.objects.create(
            code='XCLS1', name='导出班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        Enrollment.objects.create(learning_class=self.learning_class, student=self.peer)
        self.course = Course.objects.create(code='X101', name='导出课程', teacher=self.teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        now = timezone.now()
        self.cycle = create_cycle(
            user=self.teacher,
            validated_data={
                'course': self.course, 'learning_class': self.learning_class,
                'title': '导出周期',
                'starts_at': now - timedelta(days=1), 'ends_at': now + timedelta(days=1),
            },
        )

    def test_safe_row_prefixes_formula_leading_text(self):
        self.assertEqual(
            safe_row(['=1+1', '+cmd', '-2', '@x', '正常', 88, None]),
            ["'=1+1", "'+cmd", "'-2", "'@x", '正常', 88, None],
        )

    def test_peer_comment_formula_is_neutralized_in_export(self):
        scores = [
            {
                'dimension_id': dimension.id, 'score': Decimal('80'),
                'comment': '=HYPERLINK("http://evil")',
            }
            for dimension in self.cycle.dimensions.filter(is_active=True)
        ]
        save_submission(
            cycle=self.cycle, student=self.student, evaluator=self.peer,
            source='peer', scores=scores, status=EvaluationSubmission.Status.SUBMITTED,
        )
        self.client.force_login(self.teacher)
        response = self.client.get(f'/api/v1/evaluations/cycles/{self.cycle.id}/export/')
        self.assertEqual(response.status_code, 200, response.content)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        sheet = workbook['学生互评明细']
        comments = [row[6].value for row in sheet.iter_rows(min_row=2)]
        self.assertTrue(comments)
        for comment in comments:
            self.assertTrue(str(comment).startswith("'=HYPERLINK"))

