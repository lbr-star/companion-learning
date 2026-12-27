from collections import defaultdict
from decimal import Decimal
from types import SimpleNamespace

from django.db.models import Count, Prefetch
from django.utils import timezone
from rest_framework.views import APIView

from accounts.services import role_for
from classes.models import Enrollment
from core.api import error, success
from core.pagination import paginated_response
from .code_executor import CodeExecutionError, execute_python
from .datasets import (
    MAX_DATASET_FILES,
    MAX_DATASET_TOTAL_BYTES,
    datasets_map_for_questions,
    delete_dataset,
    delete_question_datasets,
    load_question_datasets,
    save_uploaded_dataset,
    serialize_dataset,
)
from .judge_queue import enqueue
from .models import Attempt, Practice, ProgrammingDataset, Question
from .selectors import manageable_practices, visible_practices
from .serializers import (
    AttemptSerializer,
    AttemptSubmitSerializer,
    PracticeSerializer,
    PracticeWriteSerializer,
    ProgrammingPreviewSerializer,
    QuestionSerializer,
    RunCodeSerializer,
    StudentQuestionSerializer,
)
from .services import CodeExecutorBusy, SandboxUnavailable, _grade_programming_question, grade_attempt


def practice_queryset(user):
    queryset = visible_practices(user).annotate(
        question_count=Count('questions', distinct=True),
        attempt_count=Count('attempts', distinct=True),
        participant_count=Count('attempts__student', distinct=True),
    ).order_by('-created_at', '-id')
    if role_for(user) == 'student':
        queryset = queryset.prefetch_related(Prefetch(
            'attempts',
            queryset=Attempt.objects.select_related(
                'student', 'student__account_profile',
            ).filter(student=user).order_by('-attempt_number'),
            to_attr='_student_attempt_prefetch',
        ))
    return queryset


def invalid(request, serializer, message='请检查提交内容'):
    return error(request, 'invalid_request', message, details=serializer.errors)


class PracticeListView(APIView):
    def get(self, request):
        queryset = practice_queryset(request.user)
        for parameter, field in (
            ('course_id', 'course_id'), ('class_id', 'learning_class_id'), ('status', 'status'),
        ):
            value = request.query_params.get(parameter)
            if value:
                queryset = queryset.filter(**{field: value})
        return paginated_response(
            request, queryset, PracticeSerializer,
            serializer_context={'request': request},
        )

    def post(self, request):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权创建练习', status=403)
        serializer = PracticeWriteSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return invalid(request, serializer)
        practice = serializer.save(created_by=request.user)
        practice.question_count = 0
        practice.attempt_count = 0
        practice.participant_count = 0
        return success(
            request, PracticeSerializer(practice, context={'request': request}).data,
            '练习已创建', status=201,
        )


class PracticeDetailView(APIView):
    def get(self, request, practice_id):
        practice = practice_queryset(request.user).filter(pk=practice_id).first()
        if not practice:
            return error(request, 'not_found', '练习不存在', status=404)
        return success(
            request, PracticeSerializer(practice, context={'request': request}).data,
        )

    def patch(self, request, practice_id):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权修改练习', status=403)
        practice = manageable_practices(request.user).filter(pk=practice_id).first()
        if not practice:
            return error(request, 'not_found', '练习不存在或无权管理', status=404)
        serializer = PracticeWriteSerializer(
            practice, data=request.data, partial=True, context={'request': request},
        )
        if not serializer.is_valid():
            return invalid(request, serializer)
        serializer.save()
        practice = practice_queryset(request.user).get(pk=practice.pk)
        return success(
            request, PracticeSerializer(practice, context={'request': request}).data,
            '练习已更新',
        )

    def delete(self, request, practice_id):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权关闭练习', status=403)
        practice = manageable_practices(request.user).filter(pk=practice_id).first()
        if not practice:
            return error(request, 'not_found', '练习不存在或无权管理', status=404)
        practice.status = Practice.Status.CLOSED
        practice.save(update_fields=('status', 'updated_at'))
        return success(request, message='练习已关闭')


class QuestionListView(APIView):
    def get(self, request, practice_id):
        practice = visible_practices(request.user).filter(pk=practice_id).first()
        if not practice:
            return error(request, 'not_found', '练习不存在', status=404)
        questions = list(practice.questions.order_by('order', 'id'))
        datasets_map = datasets_map_for_questions(
            ProgrammingDataset.OwnerType.PRACTICE,
            [q.pk for q in questions if q.question_type == Question.Type.PROGRAMMING],
        )
        serializer = StudentQuestionSerializer if role_for(request.user) == 'student' else QuestionSerializer
        return success(request, serializer(questions, many=True, context={'datasets_map': datasets_map}).data)

    def post(self, request, practice_id):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权添加题目', status=403)
        practice = manageable_practices(request.user).filter(pk=practice_id).first()
        if not practice:
            return error(request, 'not_found', '练习不存在或无权管理', status=404)
        if practice.status == Practice.Status.CLOSED or practice.attempts.exists():
            return error(
                request, 'question_locked', '练习已关闭或已有学生作答，不能继续添加题目',
                status=409,
            )
        serializer = QuestionSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        question = serializer.save(practice=practice)
        return success(request, QuestionSerializer(question).data, '题目已添加', status=201)


class QuestionDetailView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get_object(self, request, practice_id, question_id):
        practice = manageable_practices(request.user).filter(pk=practice_id).first()
        if not practice:
            return None
        return Question.objects.filter(practice=practice, pk=question_id).first()

    def patch(self, request, practice_id, question_id):
        question = self.get_object(request, practice_id, question_id)
        if not question:
            return error(request, 'not_found', '题目不存在或无权管理', status=404)
        if question.practice.status == Practice.Status.CLOSED or question.practice.attempts.exists():
            return error(
                request, 'question_locked', '练习已关闭或已有学生作答，不能修改题目',
                status=409,
            )
        serializer = QuestionSerializer(question, data=request.data, partial=True)
        if not serializer.is_valid():
            return invalid(request, serializer)
        return success(request, QuestionSerializer(serializer.save()).data, '题目已更新')

    def delete(self, request, practice_id, question_id):
        question = self.get_object(request, practice_id, question_id)
        if not question:
            return error(request, 'not_found', '题目不存在或无权管理', status=404)
        if question.practice.status == Practice.Status.CLOSED or question.practice.attempts.exists():
            return error(
                request, 'question_locked', '练习已关闭或已有学生作答，不能删除题目',
                status=409,
            )
        delete_question_datasets(ProgrammingDataset.OwnerType.PRACTICE, question.pk)
        question.delete()
        return success(request, message='题目已删除')


class ProgrammingWarningsView(APIView):
    allowed_roles = {'teacher', 'admin'}

    def get(self, request, kind, task_id):
        if kind == 'challenge':
            from challenge.models import ChallengeQuestion
            from challenge.selectors import manageable_campaigns
            campaign = manageable_campaigns(request.user).filter(pk=task_id, archived_at__isnull=True).first()
            if not campaign:
                return error(request, 'not_found', '闯关不存在或无权管理', status=404)
            questions = ChallengeQuestion.objects.filter(level__campaign_id=campaign.content_id, is_active=True)
        else:
            practice = manageable_practices(request.user).filter(pk=task_id).first()
            if not practice:
                return error(request, 'not_found', '练习不存在或无权管理', status=404)
            questions = Question.objects.filter(practice=practice)
        rows = questions.filter(
            question_type='programming', answer_config__has_any_keys=['preview_failed', 'preview_pending'],
        )
        warnings = [
            {'prompt': prompt[:60], 'failed': config.get('preview_failed', [])}
            for prompt, config in rows.values_list('prompt', 'answer_config')[:6]
        ]
        return success(request, {'warnings': warnings[:5], 'more': len(warnings) > 5})


class ProgrammingPreviewView(APIView):
    allowed_roles = {'teacher', 'admin'}

    def post(self, request):
        serializer = ProgrammingPreviewSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        data = serializer.validated_data
        datasets = []
        owner_type = data.get('owner_type')
        question_id = data.get('question_id')
        if owner_type and question_id:
            if owner_type == ProgrammingDataset.OwnerType.PRACTICE:
                allowed = Question.objects.filter(
                    pk=question_id, practice__in=manageable_practices(request.user),
                ).exists()
            else:
                from challenge.models import ChallengeQuestion
                from challenge.selectors import manageable_campaigns
                allowed = ChallengeQuestion.objects.filter(
                    pk=question_id, level__campaign__in=manageable_campaigns(request.user),
                ).exists()
            if not allowed:
                return error(request, 'not_found', '题目不存在或无权管理', status=404)
            datasets = load_question_datasets(owner_type, question_id)
        # Only the teacher's supplied cases may be disclosed, never a stored question.
        draft = SimpleNamespace(
            points=Decimal('100'), test_cases=data['test_cases'], answer_config=data['answer_config'],
        )
        try:
            _, _, _, details = _grade_programming_question(
                draft, data['source'], preview=True, datasets=datasets,
            )
        except SandboxUnavailable as exc:
            return error(request, 'code_sandbox_unavailable', str(exc), status=503)
        except CodeExecutorBusy as exc:
            return error(request, 'code_executor_busy', str(exc), status=429)
        response = success(request, details)
        response['Cache-Control'] = 'no-store'
        return response


class PracticeRunCodeView(APIView):
    allowed_roles = {'student'}

    def post(self, request, practice_id, question_id):
        practice = visible_practices(request.user).filter(pk=practice_id).first()
        question = Question.objects.filter(
            practice=practice, pk=question_id, question_type=Question.Type.PROGRAMMING,
        ).first() if practice else None
        if not question:
            return error(request, 'not_found', '编程题不存在', status=404)
        if practice.status != Practice.Status.PUBLISHED:
            return error(request, 'practice_closed', '练习当前不可作答', status=409)
        if practice.due_at and practice.due_at <= timezone.now():
            return error(request, 'practice_expired', '练习已超过截止时间', status=409)
        if Attempt.objects.filter(practice=practice, student=request.user, passed=True).exists():
            return error(request, 'attempt_unavailable', '该练习已经通过，无需重复作答', status=409)
        serializer = RunCodeSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        datasets = load_question_datasets(ProgrammingDataset.OwnerType.PRACTICE, question.pk)
        try:
            output = execute_python(**serializer.validated_data, datasets=datasets)
        except SandboxUnavailable as exc:
            return error(request, 'code_sandbox_unavailable', str(exc), status=503)
        except CodeExecutorBusy as exc:
            return error(request, 'code_executor_busy', str(exc), status=429)
        except CodeExecutionError as exc:
            output = {'stdout': '', 'stderr': str(exc)}
        return success(request, output)


class PracticeQuestionDatasetListView(APIView):
    def get(self, request, practice_id, question_id):
        practice = visible_practices(request.user).filter(pk=practice_id).first()
        question = Question.objects.filter(
            practice=practice, pk=question_id, question_type=Question.Type.PROGRAMMING,
        ).first() if practice else None
        if not question:
            return error(request, 'not_found', '编程题不存在', status=404)
        include_content = request.query_params.get('include_content') in {'1', 'true', 'yes'}
        rows = list(ProgrammingDataset.objects.filter(
            owner_type=ProgrammingDataset.OwnerType.PRACTICE, question_id=question.pk,
        ).order_by('filename', 'id'))
        total_bytes = sum(item.size_bytes for item in rows)
        return success(request, {
            'items': [serialize_dataset(item, include_content=include_content) for item in rows],
            'total_bytes': total_bytes,
            'max_total_bytes': MAX_DATASET_TOTAL_BYTES,
            'max_files': MAX_DATASET_FILES,
        })

    def post(self, request, practice_id, question_id):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权上传数据集', status=403)
        practice = manageable_practices(request.user).filter(pk=practice_id).first()
        question = Question.objects.filter(
            practice=practice, pk=question_id, question_type=Question.Type.PROGRAMMING,
        ).first() if practice else None
        if not question:
            return error(request, 'not_found', '编程题不存在或无权管理', status=404)
        if practice.status == Practice.Status.CLOSED or practice.attempts.exists():
            return error(request, 'question_locked', '练习已关闭或已有学生作答，不能修改数据集', status=409)
        uploaded = request.FILES.get('file')
        try:
            dataset = save_uploaded_dataset(
                owner_type=ProgrammingDataset.OwnerType.PRACTICE,
                question=question,
                uploaded_file=uploaded,
                user=request.user,
            )
        except ValueError as exc:
            return error(request, 'invalid_request', str(exc))
        return success(request, serialize_dataset(dataset), '数据集已上传', status=201)


class PracticeQuestionDatasetDetailView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def delete(self, request, practice_id, question_id, dataset_id):
        practice = manageable_practices(request.user).filter(pk=practice_id).first()
        question = Question.objects.filter(
            practice=practice, pk=question_id, question_type=Question.Type.PROGRAMMING,
        ).first() if practice else None
        if not question:
            return error(request, 'not_found', '编程题不存在或无权管理', status=404)
        if practice.status == Practice.Status.CLOSED or practice.attempts.exists():
            return error(request, 'question_locked', '练习已关闭或已有学生作答，不能删除数据集', status=409)
        if not delete_dataset(
            owner_type=ProgrammingDataset.OwnerType.PRACTICE, question=question, dataset_id=dataset_id,
        ):
            return error(request, 'not_found', '数据集文件不存在', status=404)
        return success(request, message='数据集已删除')


class PracticeSubmitView(APIView):
    allowed_roles = {'student'}

    def post(self, request, practice_id):
        practice = visible_practices(request.user).filter(pk=practice_id).first()
        if not practice:
            return error(request, 'not_found', '练习不存在', status=404)
        if practice.status != Practice.Status.PUBLISHED:
            return error(request, 'practice_closed', '练习当前不可作答', status=409)
        if practice.due_at and practice.due_at <= timezone.now():
            return error(request, 'practice_expired', '练习已超过截止时间', status=409)
        serializer = AttemptSubmitSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        if 'judge_token' in request.data:
            return enqueue(request, practice, practice.questions, serializer.validated_data['answers'])
        try:
            attempt = grade_attempt(
                practice=practice, student=request.user,
                answers=serializer.validated_data['answers'],
            )
        except SandboxUnavailable as exc:
            return error(request, 'code_sandbox_unavailable', str(exc), status=503)
        except CodeExecutorBusy as exc:
            return error(request, 'code_executor_busy', str(exc), status=429)
        except ValueError as exc:
            return error(request, 'attempt_unavailable', str(exc), status=409)
        attempt = Attempt.objects.select_related(
            'student', 'student__account_profile',
        ).get(pk=attempt.pk)
        return success(request, AttemptSerializer(attempt).data, '练习已判分')


class PracticeAttemptListView(APIView):
    def get(self, request, practice_id):
        role = role_for(request.user)
        if role == 'student':
            practice = visible_practices(request.user).filter(pk=practice_id).first()
            queryset = Attempt.objects.filter(practice=practice, student=request.user) if practice else Attempt.objects.none()
        else:
            practice = manageable_practices(request.user).filter(pk=practice_id).first()
            queryset = Attempt.objects.filter(practice=practice) if practice else Attempt.objects.none()
        if not practice:
            return error(request, 'not_found', '练习不存在或无权访问', status=404)
        queryset = queryset.select_related('student', 'student__account_profile').order_by(
            'student__account_profile__student_number', '-attempt_number',
        )
        return success(request, AttemptSerializer(queryset, many=True).data)


class PracticeDashboardView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request, practice_id):
        practice = manageable_practices(request.user).filter(pk=practice_id).first()
        if not practice:
            return error(request, 'not_found', '练习不存在或无权访问', status=404)
        enrollments = Enrollment.objects.filter(
            learning_class=practice.learning_class, status=Enrollment.Status.ACTIVE,
        ).select_related('student', 'student__account_profile').order_by(
            'student__account_profile__student_number',
        )
        attempts = Attempt.objects.filter(practice=practice).order_by('student_id', 'attempt_number')
        by_student = defaultdict(list)
        for attempt in attempts:
            by_student[attempt.student_id].append(attempt)
        rows = []
        for enrollment in enrollments:
            student = enrollment.student
            own = by_student[student.id]
            best = max((item.percentage for item in own), default=None)
            rows.append({
                'student_id': student.id,
                'student_number': student.account_profile.student_number,
                'student_name': student.get_full_name() or student.username,
                'attempt_count': len(own),
                'best_percentage': str(best) if best is not None else None,
                'passed': any(item.passed for item in own),
                'status': '已通过' if any(item.passed for item in own) else ('进行中' if own else '未开始'),
            })
        return success(request, {'rows': rows, 'student_count': len(rows)})
