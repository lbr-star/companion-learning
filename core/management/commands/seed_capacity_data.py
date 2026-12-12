import hashlib
import re

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import AccountProfile
from attendance.models import AttendanceRecord, AttendanceSession, LeaveRequest
from classes.models import Enrollment, LearningClass
from courses.models import Course, CourseClass, CourseSection, CourseTask, KnowledgePoint
from homework.models import Assignment, Submission
from practice.models import Attempt, Practice, Question
from ai.models import AIInteraction


class Command(BaseCommand):
    help = 'Create the isolated 40-student dataset used by scripts/capacity_test.py.'

    def add_arguments(self, parser):
        parser.add_argument('--password', default='CapacityTest!2026')
        parser.add_argument('--reset-activity', action='store_true')
        parser.add_argument('--prefix', default='cap')
        parser.add_argument('--cleanup', action='store_true')
        parser.add_argument('--students', type=int, default=40)
        parser.add_argument('--items', type=int, default=20)

    @transaction.atomic
    def handle(self, *args, **options):
        password = options['password']
        prefix = options['prefix'].strip().lower()
        if not re.fullmatch(r'[a-z][a-z0-9_]{2,23}', prefix):
            raise ValueError('--prefix must be 3-24 lowercase letters, digits, or underscores')
        tag = hashlib.sha256(prefix.encode('utf-8')).hexdigest()[:8].upper()
        student_count = options['students']
        item_count = options['items']
        if not 1 <= student_count <= 100 or not 1 <= item_count <= 100:
            raise ValueError('--students and --items must be between 1 and 100')
        users = get_user_model()
        teacher_username = f'{prefix}_teacher'
        student_prefix = f'{prefix}_student_'
        class_code = f'C{tag}'
        course_code = f'K{tag}'
        if options['cleanup']:
            test_users = users.objects.filter(username=teacher_username) | users.objects.filter(
                username__startswith=student_prefix,
            )
            user_ids = list(test_users.values_list('id', flat=True))
            AIInteraction.objects.filter(user_id__in=user_ids).delete()
            learning_class = LearningClass.objects.filter(code=class_code).first()
            course = Course.objects.filter(code=course_code).first()
            if course:
                Assignment.objects.filter(course=course).delete()
                Practice.objects.filter(course=course).delete()
                AttendanceSession.objects.filter(course=course).delete()
                CourseClass.objects.filter(course=course).delete()
                course.delete()
            if learning_class:
                Enrollment.objects.filter(learning_class=learning_class).delete()
                learning_class.delete()
            deleted_users, _ = test_users.delete()
            self.stdout.write(self.style.SUCCESS(
                f'Capacity data cleaned: prefix={prefix}, deleted user-related rows={deleted_users}.',
            ))
            return

        teacher, _ = users.objects.get_or_create(username=teacher_username)
        teacher.first_name = '容量测试教师'
        teacher.set_password(password)
        teacher.save(update_fields=('first_name', 'password'))
        AccountProfile.objects.update_or_create(
            user=teacher,
            defaults={
                'role': AccountProfile.Role.TEACHER,
                'status': AccountProfile.Status.ACTIVE,
                'teacher_number': f'CPT{tag}',
            },
        )
        learning_class, _ = LearningClass.objects.update_or_create(
            code=class_code,
            defaults={
                'name': '40 人容量测试班', 'academic_year': '2026-2027',
                'owner': teacher, 'is_active': True,
            },
        )
        course, _ = Course.objects.update_or_create(
            code=course_code,
            defaults={'name': '容量测试课程', 'teacher': teacher, 'is_active': True},
        )
        CourseClass.objects.get_or_create(course=course, learning_class=learning_class)
        section, _ = CourseSection.objects.get_or_create(
            course=course, order=1, defaults={'title': '容量测试章节'},
        )
        course_task, _ = CourseTask.objects.get_or_create(
            section=section, order=1, defaults={'title': '容量测试任务'},
        )
        knowledge_point, _ = KnowledgePoint.objects.update_or_create(
            course=course, code='1.1.1',
            defaults={
                'task': course_task, 'title': '容量测试知识点',
                'content': '用于隔离容量验收的基础知识内容。',
                'order': 1, 'is_published': True,
            },
        )

        students = []
        for index in range(1, student_count + 1):
            username = f'{student_prefix}{index:02d}'
            student, _ = users.objects.get_or_create(username=username)
            student.first_name = f'容量学生{index:02d}'
            student.is_active = True
            student.set_password(password)
            student.save(update_fields=('first_name', 'is_active', 'password'))
            AccountProfile.objects.update_or_create(
                user=student,
                defaults={
                    'role': AccountProfile.Role.STUDENT,
                    'status': AccountProfile.Status.ACTIVE,
                    'student_number': f'CPS{tag}{index:03d}',
                    'must_change_password': False,
                },
            )
            Enrollment.objects.update_or_create(
                learning_class=learning_class, student=student,
                defaults={'status': Enrollment.Status.ACTIVE},
            )
            students.append(student)

        assignments = []
        practices = []
        now = timezone.now()
        for index in range(1, item_count + 1):
            assignment, _ = Assignment.objects.update_or_create(
                course=course, learning_class=learning_class, title=f'容量作业 {index:02d}',
                defaults={
                    'description': '容量测试文本作业', 'status': Assignment.Status.PUBLISHED,
                    'due_at': now + timezone.timedelta(days=30), 'created_by': teacher,
                    'knowledge_point': knowledge_point,
                },
            )
            assignments.append(assignment)
            practice, _ = Practice.objects.update_or_create(
                course=course, learning_class=learning_class, title=f'容量练习 {index:02d}',
                defaults={
                    'status': Practice.Status.PUBLISHED, 'pass_score': 60,
                    'max_attempts': 3, 'due_at': now + timezone.timedelta(days=30),
                    'created_by': teacher, 'knowledge_point': knowledge_point,
                },
            )
            Question.objects.update_or_create(
                practice=practice, order=1,
                defaults={
                    'question_type': Question.Type.TRUE_FALSE,
                    'prompt': '容量测试：1 + 1 等于 2。',
                    'options': ['正确', '错误'], 'correct_answer': '正确', 'points': 10,
                },
            )
            practices.append(practice)

        session, _ = AttendanceSession.objects.update_or_create(
            course=course, learning_class=learning_class, title='容量测试签到',
            defaults={
                'starts_at': now - timezone.timedelta(minutes=5),
                'ends_at': now + timezone.timedelta(days=1),
                'grace_minutes': 120, 'status': AttendanceSession.Status.OPEN,
                'created_by': teacher,
            },
        )

        if options['reset_activity']:
            student_ids = [student.pk for student in students]
            Submission.objects.filter(assignment__in=assignments, student_id__in=student_ids).delete()
            Attempt.objects.filter(practice__in=practices, student_id__in=student_ids).delete()
            AttendanceRecord.objects.filter(session=session, student_id__in=student_ids).delete()
            LeaveRequest.objects.filter(session=session, student_id__in=student_ids).delete()

        self.stdout.write(self.style.SUCCESS(
            f'Capacity data ready: {teacher_username}, '
            f'{student_prefix}01..{student_count:02d}, '
            'password from --password. '
            f'Class={learning_class.pk}, course={course.pk}, attendance={session.pk}.'
        ))
