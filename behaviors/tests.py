import io
from datetime import timedelta

from openpyxl import load_workbook
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from accounts.models import AccountProfile
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass, KnowledgePoint
from evaluation.models import EvaluationCycle, EvaluationCycleDimension
from practice.models import Attempt, Practice, Question
from .models import BehaviorEvent
from .services import rebuild_student_behavior_links


class BehaviorEventApiTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.teacher = users.objects.create_user('behavior_teacher', password='test-password', first_name='行为教师')
        self.other_teacher = users.objects.create_user('behavior_other', password='test-password')
        self.student = users.objects.create_user('behavior_student', password='test-password', first_name='行为学生')
        AccountProfile.objects.create(
            user=self.teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='BT001',
        )
        AccountProfile.objects.create(
            user=self.other_teacher, role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE, teacher_number='BT002',
        )
        AccountProfile.objects.create(
            user=self.student, role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE, student_number='BS001',
        )
        self.learning_class = LearningClass.objects.create(
            code='BCLS1', name='行为班', academic_year='2026-2027', owner=self.teacher,
        )
        Enrollment.objects.create(learning_class=self.learning_class, student=self.student)
        self.course = Course.objects.create(code='B101', name='行为课程', teacher=self.teacher)
        CourseClass.objects.create(course=self.course, learning_class=self.learning_class)
        self.point = KnowledgePoint.objects.create(
            course=self.course, code='1.1.1', title='行为知识点', is_published=True,
        )
        self.practice = Practice.objects.create(
            course=self.course, learning_class=self.learning_class,
            knowledge_point=self.point, title='行为练习', status=Practice.Status.PUBLISHED,
            created_by=self.teacher,
        )

    def test_teacher_and_student_events_are_linked_and_filterable(self):
        question = Question.objects.create(
            practice=self.practice, question_type=Question.Type.SINGLE_CHOICE,
            prompt='行为关联题', options=['A', 'B'], correct_answer='A', points=10,
        )
        attempt = Attempt.objects.create(
            practice=self.practice, student=self.student, attempt_number=1,
            answers={}, result_details=[], score=8, total_score=10,
            percentage=80, passed=True,
        )
        event = BehaviorEvent.objects.get(source_model='Attempt', source_id=str(attempt.pk))
        self.assertEqual(event.actor_role, 'student')
        self.assertEqual(event.student, self.student)
        self.assertEqual(event.course, self.course)
        self.assertEqual(event.knowledge_point, self.point)
        self.assertIsNotNone(event.origin_event)
        self.assertEqual(event.origin_event.task_type, 'practice')
        self.assertEqual(event.origin_event.task_id, str(self.practice.pk))
        self.assertEqual(event.origin_event.source_model, 'Question')
        self.assertEqual(event.origin_event.source_id, str(question.pk))

        self.client.force_login(self.teacher)
        response = self.client.get('/api/v1/behavior-events/?actor_role=student&course_id=' + str(self.course.pk))
        self.assertEqual(response.status_code, 200, response.content)
        items = response.json()['data']['items']
        self.assertTrue(any(item['behavior_type'] == 'practice_submit' for item in items))
        options = self.client.get('/api/v1/behavior-events/options/').json()['data']
        self.assertIn('practice', options['source_apps'])
        self.assertIn('passed', {item['value'] for item in options['result_statuses']})

        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get('/api/v1/behavior-events/').json()['data']['count'], 0)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get('/api/v1/behavior-events/').status_code, 403)

    def test_invalid_filters_return_400_instead_of_server_error(self):
        self.client.force_login(self.teacher)
        response = self.client.get('/api/v1/behavior-events/?course_id=abc')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error']['code'], 'invalid_behavior_filters')
        response = self.client.get(
            '/api/v1/behavior-events/export/?date_from=2026-10-30&date_to=2026-10-01',
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error']['code'], 'invalid_behavior_filters')

    def test_export_uses_selected_fields_and_keeps_required_fields(self):
        Attempt.objects.create(
            practice=self.practice, student=self.student, attempt_number=1,
            answers={}, result_details=[], score=4, total_score=10,
            percentage=40, passed=False,
        )
        self.client.force_login(self.teacher)
        response = self.client.get(
            '/api/v1/behavior-events/export/?actor_role=student&fields=student_number,course_name,score',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        workbook = load_workbook(io.BytesIO(b''.join(response.streaming_content)), read_only=True)
        headers = [cell.value for cell in next(workbook.active.iter_rows())]
        self.assertEqual(headers[:4], ['行为事件ID', '发生时间', '主体类型', '行为类型'])
        self.assertEqual(headers[4:], ['关联学生学号', '课程', '分数'])

    def test_backfill_is_preview_only_without_apply(self):
        before = BehaviorEvent.objects.count()
        output = io.StringIO()
        call_command('backfill_behavior_events', stdout=output)
        self.assertEqual(BehaviorEvent.objects.count(), before)
        self.assertIn('预览模式', output.getvalue())

    def test_rebuild_links_repairs_out_of_order_history(self):
        later = BehaviorEvent.objects.create(
            idempotency_key='test:later', actor=self.student, actor_role='student',
            student=self.student, behavior_type='later', behavior_label='较晚行为',
            source_app='test', source_model='Test', source_id='later',
            occurred_at=timezone.now(),
        )
        earlier = BehaviorEvent.objects.create(
            idempotency_key='test:earlier', actor=self.student, actor_role='student',
            student=self.student, behavior_type='earlier', behavior_label='较早行为',
            source_app='test', source_model='Test', source_id='earlier',
            occurred_at=later.occurred_at - timedelta(days=1),
        )
        changed = rebuild_student_behavior_links()
        earlier.refresh_from_db()
        later.refresh_from_db()
        self.assertGreaterEqual(changed, 1)
        self.assertIsNone(earlier.previous_event_id)
        self.assertEqual(later.previous_event_id, earlier.id)

    def test_cycle_dimension_edits_create_versioned_teacher_events(self):
        cycle = EvaluationCycle.objects.create(
            course=self.course, learning_class=self.learning_class, title='行为评价',
            starts_at=timezone.now(), ends_at=timezone.now() + timedelta(days=7),
            created_by=self.teacher,
        )
        dimension = EvaluationCycleDimension.objects.create(
            cycle=cycle, name='学习态度', weight=100, max_score=100,
        )
        dimension.name = '学习投入'
        dimension.save()
        events = BehaviorEvent.objects.filter(
            source_model='EvaluationCycleDimension', source_id=str(dimension.pk),
        )
        self.assertEqual(events.count(), 2)
        self.assertEqual(set(events.values_list('task_id', flat=True)), {str(cycle.pk)})

    def test_event_snapshots_allow_knowledge_point_deletion(self):
        temporary = KnowledgePoint.objects.create(
            course=self.course, code='temp', title='临时知识点', is_published=False,
        )
        event = BehaviorEvent.objects.filter(knowledge_point=temporary).first()
        self.assertIsNotNone(event)
        temporary.delete()
        event.refresh_from_db()
        self.assertIsNone(event.knowledge_point)
        self.assertEqual(event.knowledge_point_title_snapshot, '临时知识点')

