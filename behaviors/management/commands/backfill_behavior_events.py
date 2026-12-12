from django.core.management.base import BaseCommand
from django.db import transaction

from ai.models import AIInteraction, TutoringFollowUp, WrongQuestionTutoring
from attendance.models import (
    AttendanceBadgeAward, AttendanceCareDelivery, AttendanceRecord, AttendanceSession,
)
from challenge.models import (
    ChallengeAttempt, ChallengeBadgeAward, ChallengeCampaign, ChallengeLevel, ChallengeQuestion,
)
from courses.models import Course, CourseSection, CourseTask, KnowledgePoint
from evaluation.models import (
    EvaluationCycle, EvaluationCycleDimension, EvaluationDimension, EvaluationResult,
    EvaluationSubmission,
)
from homework.models import Assignment, Submission
from practice.models import Attempt, Practice, Question
from prestudy.models import PreviewRecord, PreviewTask
from behaviors.models import BehaviorEvent
from behaviors.signals import (
    capture_ai_interaction, capture_attendance_badge, capture_attendance_care,
    capture_attendance_record, capture_badge,
    capture_challenge_attempt, capture_evaluation_result, capture_evaluation_submission,
    capture_follow_up, capture_homework_submission, capture_practice_attempt,
    capture_preview_record, capture_teacher_task, capture_tutoring,
)
from behaviors.services import rebuild_student_behavior_links


class Command(BaseCommand):
    help = '安全回填已有业务记录到统一行为事件表；默认只预览，使用 --apply 才写入。'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='确认写入行为事件表')

    def handle(self, *args, **options):
        before = BehaviorEvent.objects.count()
        estimates = {
            '考勤': (
                AttendanceRecord.objects.count() + AttendanceBadgeAward.objects.count()
                + AttendanceCareDelivery.objects.count()
            ),
            '预习': PreviewRecord.objects.count(),
            '练习': Attempt.objects.count(), '闯关': ChallengeAttempt.objects.count(),
            '奖章': ChallengeBadgeAward.objects.count(), '作业': Submission.objects.count(),
            'AI': AIInteraction.objects.count() + WrongQuestionTutoring.objects.count() + TutoringFollowUp.objects.count(),
            '评价': EvaluationSubmission.objects.count() + EvaluationResult.objects.filter(is_published=True).count(),
        }
        self.stdout.write('现有行为事件：' + str(before))
        self.stdout.write('待扫描业务记录：' + '，'.join(f'{name}{count}条' for name, count in estimates.items()))
        if not options['apply']:
            self.stdout.write(self.style.WARNING('当前为预览模式，未写入任何数据。确认备份后使用 --apply。'))
            return

        with transaction.atomic():
            for item in Course.objects.select_related('teacher').iterator():
                capture_teacher_task(item, task_type='course', behavior_label='配置课程', course=item, task_title=item.name, actor=item.teacher)
            for item in KnowledgePoint.objects.select_related('course__teacher').iterator():
                capture_teacher_task(item, task_type='knowledge_point', behavior_label='配置知识点', course=item.course, knowledge_point=item, task_title=item.title, actor=item.course.teacher)
            for item in CourseSection.objects.select_related('course__teacher').iterator():
                capture_teacher_task(item, task_type='catalog_section', behavior_label='配置课程章节', course=item.course, task_title=item.title, actor=item.course.teacher)
            for item in CourseTask.objects.select_related('section__course__teacher').iterator():
                capture_teacher_task(item, task_type='catalog_task', behavior_label='配置课程任务', course=item.section.course, task_title=item.title, actor=item.section.course.teacher)
            task_models = (
                (PreviewTask, 'prestudy', '配置预习任务'), (Practice, 'practice', '配置正式练习'),
                (ChallengeCampaign, 'challenge', '配置闯关活动'), (Assignment, 'homework', '配置拓展作业'),
                (AttendanceSession, 'attendance', '配置课堂考勤'), (EvaluationCycle, 'evaluation', '配置评价周期'),
            )
            for model, task_type, label in task_models:
                for item in model.objects.select_related('course', 'learning_class', 'created_by').iterator():
                    capture_teacher_task(item, task_type=task_type, behavior_label=label, course=item.course, learning_class=item.learning_class, knowledge_point=getattr(item, 'knowledge_point', None), task_title=item.title, actor=item.created_by)
            for item in Question.objects.select_related('practice__course', 'practice__learning_class', 'practice__knowledge_point', 'practice__created_by').iterator():
                task = item.practice
                capture_teacher_task(item, task_type='practice', behavior_label='配置练习题', course=task.course, learning_class=task.learning_class, knowledge_point=task.knowledge_point, task_title=f'{task.title} / {item.prompt[:120]}', actor=task.created_by, task_id=task.pk)
            for item in ChallengeLevel.objects.select_related('campaign__course', 'campaign__learning_class', 'campaign__knowledge_point', 'campaign__created_by').iterator():
                task = item.campaign
                capture_teacher_task(item, task_type='challenge', behavior_label='配置闯关关卡', course=task.course, learning_class=task.learning_class, knowledge_point=task.knowledge_point, task_title=f'{task.title} / {item.title}', actor=task.created_by, task_id=task.pk)
            for item in ChallengeQuestion.objects.select_related('level__campaign__course', 'level__campaign__learning_class', 'level__campaign__knowledge_point', 'level__campaign__created_by').iterator():
                task = item.level.campaign
                capture_teacher_task(item, task_type='challenge', behavior_label='配置闯关题', course=task.course, learning_class=task.learning_class, knowledge_point=task.knowledge_point, task_title=f'{task.title} / {item.level.title} / {item.prompt[:100]}', actor=task.created_by, task_id=task.pk)
            for item in EvaluationDimension.objects.select_related('created_by').iterator():
                capture_teacher_task(item, task_type='evaluation_dimension', behavior_label='配置评价维度', course=None, task_title=item.name, actor=item.created_by)
            for item in EvaluationCycleDimension.objects.select_related('cycle__course', 'cycle__learning_class', 'cycle__created_by').iterator():
                task = item.cycle
                capture_teacher_task(item, task_type='evaluation', behavior_label='配置周期评价维度', course=task.course, learning_class=task.learning_class, task_title=f'{task.title} / {item.name}', actor=task.created_by, task_id=task.pk, occurred_at=item.updated_at or item.created_at or task.updated_at)
            for item in AttendanceRecord.objects.select_related('session__course', 'session__learning_class', 'student', 'marked_by').iterator(): capture_attendance_record(item)
            for item in AttendanceBadgeAward.objects.select_related('session__course', 'session__learning_class', 'student').iterator(): capture_attendance_badge(item)
            for item in AttendanceCareDelivery.objects.select_related('session__course', 'session__learning_class', 'student').iterator(): capture_attendance_care(item)
            for item in PreviewRecord.objects.select_related('task__course', 'task__learning_class', 'task__knowledge_point', 'student').iterator(): capture_preview_record(item)
            for item in Attempt.objects.select_related('practice__course', 'practice__learning_class', 'practice__knowledge_point', 'student').iterator(): capture_practice_attempt(item)
            for item in ChallengeAttempt.objects.select_related('level__campaign__course', 'level__campaign__learning_class', 'level__campaign__knowledge_point', 'student').iterator(): capture_challenge_attempt(item)
            for item in ChallengeBadgeAward.objects.select_related('campaign__course', 'campaign__learning_class', 'campaign__knowledge_point', 'student').iterator(): capture_badge(item)
            for item in Submission.objects.select_related('assignment__course', 'assignment__learning_class', 'assignment__knowledge_point', 'student', 'graded_by').iterator(): capture_homework_submission(item)
            for item in AIInteraction.objects.select_related('user', 'course', 'knowledge_point').iterator(): capture_ai_interaction(item)
            for item in WrongQuestionTutoring.objects.select_related('student', 'practice__learning_class', 'course', 'knowledge_point').iterator(): capture_tutoring(item)
            for item in TutoringFollowUp.objects.select_related('student', 'tutoring__practice__learning_class', 'tutoring__course', 'tutoring__knowledge_point').iterator(): capture_follow_up(item)
            for item in EvaluationSubmission.objects.select_related('cycle__course', 'cycle__learning_class', 'student', 'evaluator').iterator(): capture_evaluation_submission(item)
            for item in EvaluationResult.objects.filter(is_published=True).select_related('cycle__course', 'cycle__learning_class', 'student', 'published_by').iterator(): capture_evaluation_result(item)
            repaired_links = rebuild_student_behavior_links()
        after = BehaviorEvent.objects.count()
        self.stdout.write(self.style.SUCCESS(
            f'回填完成：新增 {after - before} 条，重建 {repaired_links} 条行为关联，'
            f'当前共 {after} 条。原业务数据未修改。'
        ))

