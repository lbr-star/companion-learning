from collections import defaultdict
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from rest_framework.views import APIView

from accounts.models import AccountProfile
from accounts.services import role_for
from classes.models import Enrollment
from core.api import error, success
from core.export_utils import safe_row
from core.pagination import paginated_response
from .models import (
    EvaluationCycle,
    EvaluationCycleDimension,
    EvaluationDimension,
    EvaluationExportLog,
    EvaluationResult,
    EvaluationResultVersion,
    EvaluationReviewRequest,
    EvaluationSubmission,
)
from .selectors import (
    manageable_cycles,
    manageable_dimensions,
    visible_cycles,
    visible_evaluations,
    visible_results,
)
from .serializers import (
    CycleSubmissionWriteSerializer,
    EvaluationCycleSerializer,
    EvaluationCycleWriteSerializer,
    EvaluationDimensionSerializer,
    EvaluationResultSerializer,
    EvaluationReviewRequestSerializer,
    EvaluationSubmissionSerializer,
    StudentEvaluationSerializer,
    StudentEvaluationWriteSerializer,
    TeacherBatchEvaluationSerializer,
)
from .services import (
    DEFAULT_DIMENSION_BINDINGS,
    dimension_score_label,
    enrolled_student_ids,
    evaluation_completion,
    generate_ai_drafts,
    normalize_metric_binding,
    publish_results,
    q2,
    recalculate_result,
    save_submission,
)


class EvaluationDimensionListView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request):
        queryset = manageable_dimensions(request.user).order_by('id')
        if request.query_params.get('include_inactive') != '1':
            queryset = queryset.filter(is_active=True)
        return success(request, EvaluationDimensionSerializer(queryset, many=True).data)

    def post(self, request):
        serializer = EvaluationDimensionSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return error(request, 'invalid_dimension', '请检查评价维度', details=serializer.errors)
        dimension = serializer.save()
        return success(
            request, EvaluationDimensionSerializer(dimension).data, '评价维度已创建', status=201,
        )


class EvaluationDimensionDetailView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def patch(self, request, dimension_id):
        dimension = manageable_dimensions(request.user).filter(pk=dimension_id).first()
        if not dimension:
            return error(request, 'not_found', '评价维度不存在或无权管理', status=404)
        serializer = EvaluationDimensionSerializer(
            dimension, data=request.data, partial=True, context={'request': request},
        )
        if not serializer.is_valid():
            return error(request, 'invalid_dimension', '请检查评价维度', details=serializer.errors)
        dimension = serializer.save()
        return success(request, EvaluationDimensionSerializer(dimension).data, '评价维度已更新')


class StudentEvaluationListView(APIView):
    def get(self, request):
        queryset = visible_evaluations(request.user)
        filters = {
            'course_id': 'course_id',
            'learning_class_id': 'learning_class_id',
            'student_id': 'student_id',
            'period': 'period',
        }
        for parameter, field in filters.items():
            value = request.query_params.get(parameter)
            if not value:
                continue
            if parameter != 'period':
                try:
                    value = int(value)
                except ValueError:
                    return error(request, 'invalid_filter', '筛选参数格式不正确')
            queryset = queryset.filter(**{field: value})
        return paginated_response(
            request, queryset, StudentEvaluationSerializer, default_size=50,
        )

    def post(self, request):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '只有管理员或教师可以提交评价', status=403)
        serializer = StudentEvaluationWriteSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return error(request, 'invalid_evaluation', '请检查评价内容', details=serializer.errors)
        evaluation = serializer.save()
        return success(
            request, StudentEvaluationSerializer(evaluation).data, '学生评价已保存', status=201,
        )


class EvaluationCycleListView(APIView):
    def get(self, request):
        queryset = visible_cycles(request.user)
        for parameter, field in (
            ('course_id', 'course_id'), ('learning_class_id', 'learning_class_id'), ('status', 'status'),
        ):
            value = request.query_params.get(parameter)
            if value:
                queryset = queryset.filter(**{field: value})
        return paginated_response(
            request, queryset, EvaluationCycleSerializer, default_size=20,
            serializer_context={'request': request},
        )

    def post(self, request):
        if role_for(request.user) not in {'teacher', 'admin'}:
            return error(request, 'permission_denied', '只有教师可以创建评价周期', status=403)
        serializer = EvaluationCycleWriteSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return error(request, 'invalid_cycle', '请检查评价周期设置', details=serializer.errors)
        cycle = serializer.save()
        return success(
            request, EvaluationCycleSerializer(cycle, context={'request': request}).data,
            '评价周期已创建', status=201,
        )


class EvaluationCycleDetailView(APIView):
    def get(self, request, cycle_id):
        cycle = visible_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权访问', status=404)
        return success(request, EvaluationCycleSerializer(cycle, context={'request': request}).data)

    def patch(self, request, cycle_id):
        cycle = manageable_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权管理', status=404)
        if cycle.status == EvaluationCycle.Status.ARCHIVED:
            return error(request, 'cycle_locked', '已归档的周期不能修改')
        if cycle.status == EvaluationCycle.Status.PUBLISHED:
            if set(request.data.keys()) == {'status'} and request.data.get('status') == EvaluationCycle.Status.ARCHIVED:
                cycle.status = EvaluationCycle.Status.ARCHIVED
                cycle.save(update_fields=('status', 'updated_at'))
                return success(
                    request, EvaluationCycleSerializer(cycle, context={'request': request}).data,
                    '评价周期已归档',
                )
            return error(request, 'cycle_locked', '已发布的周期不能直接修改，仅支持归档')
        allowed = {
            'title', 'starts_at', 'ends_at', 'required_peer_count', 'status',
            'teacher_weight', 'peer_weight', 'ai_weight', 'dimensions',
            'practice_score_policy', 'practice_daily_cap', 'attendance_late_weight',
            'partial_credit_enabled',
        }
        status_transitions = {
            EvaluationCycle.Status.DRAFT: {EvaluationCycle.Status.DRAFT, EvaluationCycle.Status.OPEN},
            EvaluationCycle.Status.OPEN: {EvaluationCycle.Status.OPEN, EvaluationCycle.Status.REVIEW},
            EvaluationCycle.Status.REVIEW: {EvaluationCycle.Status.OPEN, EvaluationCycle.Status.REVIEW},
        }
        for field, value in request.data.items():
            if field not in allowed:
                continue
            if field in {'teacher_weight', 'peer_weight', 'ai_weight', 'dimensions'}:
                if cycle.status != EvaluationCycle.Status.DRAFT:
                    return error(request, 'cycle_locked', '评价开放后不能修改权重和维度')
                if field == 'dimensions':
                    continue
                try:
                    value = Decimal(str(value))
                except (InvalidOperation, TypeError, ValueError):
                    return error(request, 'invalid_cycle', '评价来源权重格式不正确')
                if not Decimal('0') <= value <= Decimal('100'):
                    return error(request, 'invalid_cycle', '评价来源权重必须在 0 到 100 之间')
            if field in {'practice_score_policy', 'practice_daily_cap', 'attendance_late_weight',
                         'partial_credit_enabled'}:
                if cycle.status != EvaluationCycle.Status.DRAFT:
                    return error(request, 'cycle_locked', '评价开放后不能修改小叮当算分配置')
                if field == 'practice_score_policy':
                    if value not in EvaluationCycle.PracticeScorePolicy.values:
                        return error(request, 'invalid_cycle', '练习计分策略不正确')
                elif field == 'practice_daily_cap':
                    try:
                        value = int(value)
                    except (TypeError, ValueError):
                        return error(request, 'invalid_cycle', '练习每日计入次数必须是整数')
                    if not 0 <= value <= 50:
                        return error(request, 'invalid_cycle', '练习每日计入次数必须在 0 到 50 之间')
                elif field == 'partial_credit_enabled':
                    if isinstance(value, str):
                        value = value.strip().lower() in {'1', 'true', 'yes', 'on'}
                    else:
                        value = bool(value)
                else:
                    try:
                        value = Decimal(str(value))
                    except (InvalidOperation, TypeError, ValueError):
                        return error(request, 'invalid_cycle', '迟到权重格式不正确')
                    if not Decimal('0') <= value <= Decimal('1'):
                        return error(request, 'invalid_cycle', '迟到权重必须在 0 到 1 之间')
            if field == 'status' and value not in status_transitions.get(cycle.status, set()):
                return error(request, 'invalid_status', '不允许执行该状态变更')
            if field == 'required_peer_count':
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    return error(request, 'invalid_cycle', '互评人数必须是整数')
                if not 1 <= value <= 20:
                    return error(request, 'invalid_cycle', '互评人数必须在 1 到 20 之间')
            if field in {'starts_at', 'ends_at'}:
                from django.utils.dateparse import parse_datetime
                value = parse_datetime(str(value))
                if not value:
                    return error(request, 'invalid_cycle', '时间格式不正确')
            setattr(cycle, field, value)
        if cycle.ends_at <= cycle.starts_at:
            return error(request, 'invalid_cycle', '截止时间必须晚于开始时间')
        if cycle.teacher_weight + cycle.peer_weight + cycle.ai_weight != Decimal('100'):
            return error(request, 'invalid_cycle', '三个评价来源的权重合计必须为 100%')
        dimensions = request.data.get('dimensions')
        if dimensions is not None:
            if not isinstance(dimensions, list) or not dimensions:
                return error(request, 'invalid_cycle', '至少需要一个评价维度')
            normalized = []
            names = set()
            total = Decimal('0')
            try:
                for order, item in enumerate(dimensions):
                    name = str(item.get('name', '')).strip()
                    weight = Decimal(str(item.get('weight')))
                    max_score = Decimal(str(item.get('max_score', '100')))
                    if not name or name in names or weight <= 0 or max_score <= 0:
                        raise ValueError
                    names.add(name)
                    total += weight
                    normalized.append(EvaluationCycleDimension(
                        cycle=cycle, name=name,
                        description=str(item.get('description', '')).strip()[:240],
                        weight=weight, max_score=max_score, order=order,
                        metric_binding=normalize_metric_binding(
                            item.get('metric_binding')
                            or DEFAULT_DIMENSION_BINDINGS.get(name, {}),
                        ),
                        is_active=bool(item.get('is_active', True)),
                    ))
            except (AttributeError, InvalidOperation, TypeError, ValueError):
                return error(request, 'invalid_cycle', '评价维度内容格式不正确')
            if total != Decimal('100'):
                return error(request, 'invalid_cycle', '启用维度权重合计必须为 100%')
            with transaction.atomic():
                cycle.save()
                cycle.dimensions.all().delete()
                EvaluationCycleDimension.objects.bulk_create(normalized)
        else:
            cycle.save()
        return success(
            request, EvaluationCycleSerializer(cycle, context={'request': request}).data,
            '评价周期已更新',
        )


class PeerTargetView(APIView):
    allowed_roles = {'student'}

    def get(self, request, cycle_id):
        cycle = visible_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权访问', status=404)
        number = request.query_params.get('student_number', '').strip()
        profile = AccountProfile.objects.select_related('user').filter(
            student_number=number,
            role=AccountProfile.Role.STUDENT,
            status=AccountProfile.Status.ACTIVE,
            user__class_enrollments__learning_class=cycle.learning_class,
            user__class_enrollments__status=Enrollment.Status.ACTIVE,
        ).first()
        if not profile:
            return error(request, 'student_not_found', '未找到本班级中的该学号学生', status=404)
        if profile.user_id == request.user.id:
            return error(request, 'cannot_evaluate_self', '不能评价自己')
        existing = EvaluationSubmission.objects.filter(
            cycle=cycle, source=EvaluationSubmission.Source.PEER,
            evaluator=request.user, student=profile.user,
        ).exists()
        return success(request, {
            'student_id': profile.user_id,
            'student_number': profile.student_number,
            'student_name': profile.user.get_full_name() or profile.user.get_username(),
            'already_evaluated': existing,
        })


class CycleSubmissionListView(APIView):
    def get(self, request, cycle_id):
        cycle = visible_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权访问', status=404)
        queryset = EvaluationSubmission.objects.filter(cycle=cycle).select_related(
            'student__account_profile', 'evaluator__account_profile',
        ).prefetch_related('scores__dimension')
        if role_for(request.user) == 'student':
            queryset = queryset.filter(
                evaluator=request.user, source=EvaluationSubmission.Source.PEER,
            )
        else:
            for parameter, field in (('student_id', 'student_id'), ('source', 'source'), ('status', 'status')):
                value = request.query_params.get(parameter)
                if value:
                    queryset = queryset.filter(**{field: value})
        return paginated_response(
            request, queryset, EvaluationSubmissionSerializer, default_size=50,
            serializer_context={'request': request},
        )

    def post(self, request, cycle_id):
        cycle = visible_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权访问', status=404)
        if role_for(request.user) in {'teacher', 'admin'} and not manageable_cycles(
            request.user,
        ).filter(pk=cycle_id).exists():
            return error(request, 'permission_denied', '无权管理该评价周期', status=403)
        serializer = CycleSubmissionWriteSerializer(
            data=request.data, context={'request': request, 'cycle': cycle},
        )
        if not serializer.is_valid():
            return error(request, 'invalid_evaluation', '请检查评价内容', details=serializer.errors)
        submission = serializer.save()
        return success(
            request,
            EvaluationSubmissionSerializer(submission, context={'request': request}).data,
            '评价已保存', status=201,
        )


class TeacherBatchEvaluationView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, cycle_id):
        cycle = manageable_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权管理', status=404)
        serializer = TeacherBatchEvaluationSerializer(
            data=request.data, context={'request': request, 'cycle': cycle},
        )
        if not serializer.is_valid():
            return error(
                request, 'invalid_batch_evaluation', '请检查批量评价内容',
                details=serializer.errors,
            )
        data = serializer.validated_data
        students = data['students']
        student_ids = [item.id for item in students]
        existing_ids = set(EvaluationSubmission.objects.filter(
            cycle=cycle, student_id__in=student_ids,
            source=EvaluationSubmission.Source.TEACHER,
        ).values_list('student_id', flat=True))
        published_ids = set(EvaluationResult.objects.filter(
            cycle=cycle, student_id__in=student_ids, is_published=True,
        ).values_list('student_id', flat=True))
        eligible = []
        skipped = []
        for student in students:
            if student.id in published_ids:
                skipped.append({
                    'student_id': student.id,
                    'student_name': student.get_full_name() or student.get_username(),
                    'reason': '评价结果已发布',
                })
            elif student.id in existing_ids and not data['overwrite']:
                skipped.append({
                    'student_id': student.id,
                    'student_name': student.get_full_name() or student.get_username(),
                    'reason': '已有教师评价且未允许覆盖',
                })
            else:
                eligible.append(student)
        plan = {
            'requested': len(students),
            'eligible': len(eligible),
            'will_create': sum(item.id not in existing_ids for item in eligible),
            'will_overwrite': sum(item.id in existing_ids for item in eligible),
            'will_skip': len(skipped),
            'skipped_students': skipped,
        }
        if data['preview']:
            return success(request, plan, '批量评价预览已生成')

        with transaction.atomic():
            for student in eligible:
                save_submission(
                    cycle=cycle, student=student, evaluator=request.user,
                    source=EvaluationSubmission.Source.TEACHER,
                    scores=data['scores'], overall_comment=data['overall_comment'],
                    evidence={
                        'batch_teacher_evaluation': True,
                        'overwrote_existing': student.id in existing_ids,
                    },
                )
        return success(request, {
            **plan,
            'created': plan['will_create'],
            'overwritten': plan['will_overwrite'],
            'skipped': plan['will_skip'],
        }, '批量教师评价已保存')


class EvaluationDashboardView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request, cycle_id):
        cycle = manageable_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权管理', status=404)
        enrollments = list(Enrollment.objects.filter(
            learning_class=cycle.learning_class, status=Enrollment.Status.ACTIVE,
            student__account_profile__status=AccountProfile.Status.ACTIVE,
        ).select_related('student__account_profile').order_by('student__account_profile__student_number'))
        submissions = list(EvaluationSubmission.objects.filter(cycle=cycle).select_related(
            'student', 'evaluator',
        ).prefetch_related('scores'))
        results = {
            item.student_id: item for item in EvaluationResult.objects.filter(
                cycle=cycle,
            ).prefetch_related('review_requests')
        }
        by_student = defaultdict(list)
        peer_by_evaluator = defaultdict(int)
        for item in submissions:
            by_student[item.student_id].append(item)
            if (
                item.source == EvaluationSubmission.Source.PEER
                and item.status == EvaluationSubmission.Status.SUBMITTED
                and item.is_valid
            ):
                peer_by_evaluator[item.evaluator_id] += 1
        active_dimension_ids = set(cycle.dimensions.filter(
            is_active=True,
        ).values_list('id', flat=True))
        rows = []
        for enrollment in enrollments:
            student = enrollment.student
            student_submissions = by_student[student.id]
            result = results.get(student.id)
            completion = evaluation_completion(cycle, student_submissions, active_dimension_ids)
            teacher_done = completion['teacher_complete']
            peer_received = completion['peer_received']
            ai_items = [item for item in student_submissions if item.source == EvaluationSubmission.Source.AI]
            ai_status = ai_items[0].status if ai_items else 'missing'
            review = next((
                item for item in result.review_requests.all()
                if item.result_version == result.version
            ), None) if result else None
            warnings = [item['message'] for item in completion['blockers']]
            if peer_by_evaluator[student.id] < cycle.required_peer_count:
                warnings.append('本人互评任务未完成')
            source_values = [
                value for value in (
                    result.teacher_score if result else None,
                    result.peer_score if result else None,
                    result.ai_score if result else None,
                ) if value is not None
            ]
            if len(source_values) >= 2 and max(source_values) - min(source_values) >= 25:
                warnings.append('来源分差较大')
            rows.append({
                'student_id': student.id,
                'student_name': student.get_full_name() or student.get_username(),
                'student_number': student.account_profile.student_number,
                'result_id': result.id if result else None,
                'peer_given': peer_by_evaluator[student.id],
                'peer_required': cycle.required_peer_count,
                'peer_received': peer_received,
                'teacher_done': teacher_done,
                'ai_status': ai_status,
                'ai_data_sufficient': ai_items[0].data_sufficient if ai_items else None,
                'ai_missing_modules': (
                    ai_items[0].evidence.get('modules_missing', []) if ai_items else []
                ),
                'teacher_score': str(result.teacher_score) if result and result.teacher_score is not None else None,
                'peer_score': str(result.peer_score) if result and result.peer_score is not None else None,
                'ai_score': str(result.ai_score) if result and result.ai_score is not None else None,
                'composite_score': str(result.composite_score) if result and result.composite_score is not None else None,
                'is_complete': completion['is_complete'],
                'completion_blockers': completion['blockers'],
                'can_publish': completion['is_complete'],
                'can_force_publish': teacher_done and not completion['is_complete'],
                'is_published': bool(result and result.is_published),
                'version': result.version if result else 0,
                'is_forced_publish': bool(result and result.is_forced_publish),
                'publish_reason': result.publish_reason if result else '',
                'review_request': ({
                    'id': review.id,
                    'reason': review.reason,
                    'status': review.status,
                    'response': review.response,
                } if review else None),
                'warnings': warnings,
            })
        total = len(rows)
        return success(request, {
            'summary': {
                'student_count': total,
                'peer_completed': sum(1 for row in rows if row['peer_given'] >= row['peer_required']),
                'teacher_completed': sum(1 for row in rows if row['teacher_done']),
                'ai_generated': sum(1 for row in rows if row['ai_status'] != 'missing'),
                'ai_pending_review': sum(1 for row in rows if row['ai_status'] == 'draft'),
                'published': sum(1 for row in rows if row['is_published']),
                'pending_reviews': sum(
                    1 for row in rows
                    if row['review_request'] and row['review_request']['status'] == 'pending'
                ),
            },
            'students': rows,
        })


class AIDraftGenerateView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, cycle_id):
        cycle = manageable_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权管理', status=404)
        requested = request.data.get('student_ids') or []
        if not isinstance(requested, list):
            return error(request, 'invalid_students', 'student_ids 必须是数组')
        try:
            requested = [int(value) for value in requested]
        except (TypeError, ValueError):
            return error(request, 'invalid_students', '学生编号格式不正确')
        allowed_ids = enrolled_student_ids(cycle)
        student_ids = requested or allowed_ids[:10]
        if len(student_ids) > 10:
            return error(request, 'batch_too_large', '每次最多生成 10 名学生的评价草稿')
        if any(student_id not in allowed_ids for student_id in student_ids):
            return error(request, 'invalid_students', '包含不属于该班级的学生')
        students = [item.student for item in Enrollment.objects.filter(
            learning_class=cycle.learning_class, student_id__in=student_ids,
            status=Enrollment.Status.ACTIVE,
        ).select_related('student')]
        generated = generate_ai_drafts(cycle=cycle, evaluator=request.user, students=students)
        return success(request, {
            'generated': len(generated),
            'data_insufficient': sum(1 for item in generated if not item.data_sufficient),
        }, '小叮当评价草稿已生成')


class AIDraftReviewView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, cycle_id, student_id):
        cycle = manageable_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权管理', status=404)
        submission = EvaluationSubmission.objects.filter(
            cycle=cycle, student_id=student_id, source=EvaluationSubmission.Source.AI,
        ).first()
        if not submission:
            return error(request, 'not_found', '尚未生成该学生的小叮当评价', status=404)
        action = request.data.get('action')
        if action == 'approve':
            expected = set(cycle.dimensions.filter(is_active=True).values_list('id', flat=True))
            supplied = set(submission.scores.values_list('dimension_id', flat=True))
            if not submission.data_sufficient:
                return error(request, 'data_insufficient', '学习数据不足，不能批准该评价')
            if supplied != expected:
                return error(
                    request, 'incomplete_ai_dimensions',
                    '小叮当评价维度不完整，请由教师补全全部维度后再批准',
                )
            submission.status = EvaluationSubmission.Status.APPROVED
        elif action == 'reject':
            submission.status = EvaluationSubmission.Status.REJECTED
        else:
            return error(request, 'invalid_action', '操作必须为 approve 或 reject')
        submission.reviewed_by = request.user
        submission.reviewed_at = timezone.now()
        submission.save(update_fields=('status', 'reviewed_by', 'reviewed_at', 'updated_at'))
        recalculate_result(cycle, student_id)
        return success(request, {}, '小叮当评价审核状态已更新')

    def patch(self, request, cycle_id, student_id):
        cycle = manageable_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权管理', status=404)
        if cycle.status in {EvaluationCycle.Status.PUBLISHED, EvaluationCycle.Status.ARCHIVED}:
            return error(request, 'cycle_locked', '已发布或归档的周期不能修改评价')
        submission = EvaluationSubmission.objects.select_related('student').filter(
            cycle=cycle, student_id=student_id, source=EvaluationSubmission.Source.AI,
        ).first()
        if not submission:
            return error(request, 'not_found', '尚未生成该学生的小叮当评价', status=404)
        raw_scores = request.data.get('scores')
        if not isinstance(raw_scores, list):
            return error(request, 'invalid_evaluation', 'scores 必须是数组')
        dimension_map = {item.id: item for item in cycle.dimensions.filter(is_active=True)}
        normalized = []
        try:
            for item in raw_scores:
                dimension_id = int(item.get('dimension_id'))
                score = Decimal(str(item.get('score')))
                if dimension_id not in dimension_map or not Decimal('0') <= score <= dimension_map[dimension_id].max_score:
                    raise ValueError
                normalized.append({
                    'dimension_id': dimension_id,
                    'score': score,
                    'comment': str(item.get('comment', '')).strip()[:1000],
                })
        except (AttributeError, InvalidOperation, TypeError, ValueError):
            return error(request, 'invalid_evaluation', '小叮当评价维度或得分格式不正确')
        supplied = [item['dimension_id'] for item in normalized]
        if len(supplied) != len(set(supplied)) or set(supplied) != set(dimension_map):
            return error(request, 'invalid_evaluation', '必须完整填写本周期全部评价维度')
        adjust_reason = str(request.data.get('adjust_reason', '')).strip()[:500]
        if not adjust_reason:
            return error(request, 'adjust_reason_required', '修改小叮当评价必须填写修正原因')
        evidence = dict(submission.evidence)
        adjustments = list(evidence.get('teacher_adjustments', []))
        adjustments.append({
            'reason': adjust_reason,
            'adjusted_at': timezone.now().isoformat(),
            'adjusted_by': request.user.id,
        })
        evidence['teacher_adjustments'] = adjustments[-20:]
        evidence.update({
            'teacher_modified_at': timezone.now().isoformat(),
            'teacher_modified_by': request.user.id,
            'teacher_last_adjust_reason': adjust_reason,
        })
        updated = save_submission(
            cycle=cycle,
            student=submission.student,
            evaluator=request.user,
            source=EvaluationSubmission.Source.AI,
            scores=normalized,
            overall_comment=str(request.data.get('overall_comment', '')).strip()[:3000],
            status=EvaluationSubmission.Status.DRAFT,
            evidence=evidence,
            data_sufficient=submission.data_sufficient,
        )
        return success(
            request,
            EvaluationSubmissionSerializer(updated, context={'request': request}).data,
            '小叮当评价草稿已修改，请审核后再发布',
        )


class AIDraftNarrativeView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, cycle_id, student_id):
        from ai.providers import ProviderError
        from ai.services import build_evaluation_narrative

        cycle = manageable_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权管理', status=404)
        if cycle.status in {EvaluationCycle.Status.PUBLISHED, EvaluationCycle.Status.ARCHIVED}:
            return error(request, 'cycle_locked', '已发布或归档的周期不能修改评价')
        submission = EvaluationSubmission.objects.filter(
            cycle=cycle, student_id=student_id, source=EvaluationSubmission.Source.AI,
        ).first()
        if not submission:
            return error(request, 'not_found', '尚未生成该学生的小叮当评价', status=404)
        if not submission.data_sufficient:
            return error(request, 'data_insufficient', '学习数据不足，无法生成个性化评语')
        dimension_scores = []
        for score in submission.scores.select_related('dimension'):
            dimension = score.dimension
            if not dimension.max_score:
                continue
            normalized = q2(score.score / dimension.max_score * Decimal('100.00'))
            dimension_scores.append({
                'name': dimension.name,
                'normalized': str(normalized),
                'label': dimension_score_label(normalized),
            })
        if not dimension_scores:
            return error(request, 'no_scores', '该评价暂无维度得分，无法生成评语')
        metrics = submission.evidence.get('metrics', {})
        try:
            narrative, result = build_evaluation_narrative(
                cycle_title=cycle.title, dimension_scores=dimension_scores, metrics=metrics,
            )
        except ProviderError as exc:
            return error(request, exc.code or 'ai_unavailable', str(exc))
        evidence = dict(submission.evidence)
        evidence['narrative'] = {
            'text': narrative,
            'model': result.model_name,
            'generated_at': timezone.now().isoformat(),
            'provider_request_id': result.request_id,
        }
        submission.overall_comment = narrative
        submission.evidence = evidence
        submission.save(update_fields=('overall_comment', 'evidence', 'updated_at'))
        return success(request, {
            'overall_comment': narrative,
            'model': result.model_name,
        }, '小叮当个性化评语已生成')


class PeerSubmissionValidityView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, cycle_id, submission_id):
        cycle = manageable_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权管理', status=404)
        submission = EvaluationSubmission.objects.filter(
            pk=submission_id, cycle=cycle, source=EvaluationSubmission.Source.PEER,
        ).first()
        if not submission:
            return error(request, 'not_found', '学生互评记录不存在', status=404)
        submission.is_valid = bool(request.data.get('is_valid', False))
        submission.invalid_reason = str(request.data.get('reason', '')).strip()[:300]
        if not submission.is_valid and not submission.invalid_reason:
            return error(request, 'reason_required', '标记无效时必须填写原因')
        submission.save(update_fields=('is_valid', 'invalid_reason', 'updated_at'))
        recalculate_result(cycle, submission.student_id)
        return success(request, {}, '互评有效状态已更新')


class EvaluationPublishView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, cycle_id):
        cycle = manageable_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权管理', status=404)
        all_ids = enrolled_student_ids(cycle)
        requested = request.data.get('student_ids')
        excluded = request.data.get('exclude_student_ids') or []
        try:
            student_ids = [int(value) for value in (requested if requested is not None else all_ids)]
            excluded_ids = {int(value) for value in excluded}
        except (TypeError, ValueError):
            return error(request, 'invalid_students', '学生编号格式不正确')
        student_ids = [value for value in student_ids if value in all_ids and value not in excluded_ids]
        force = request.data.get('force') is True
        force_reason = str(request.data.get('force_reason', '')).strip()
        if force and not force_reason:
            return error(request, 'force_reason_required', '特殊发布必须填写原因')
        published, skipped = publish_results(
            cycle=cycle, user=request.user, student_ids=student_ids,
            force=force, force_reason=force_reason[:3000],
        )
        return success(request, {
            'requested': len(student_ids), 'published': len(published),
            'skipped': len(skipped), 'skipped_students': skipped,
        }, '评价结果已发布')


class EvaluationResultListView(APIView):
    def get(self, request):
        queryset = visible_results(request.user).prefetch_related('review_requests')
        cycle_id = request.query_params.get('cycle_id')
        if cycle_id:
            queryset = queryset.filter(cycle_id=cycle_id)
        return paginated_response(
            request, queryset, EvaluationResultSerializer, default_size=50,
            serializer_context={'request': request},
        )


class EvaluationResultVersionListView(APIView):
    def get(self, request, result_id):
        result = visible_results(request.user).filter(pk=result_id).first()
        if not result:
            return error(request, 'not_found', '评价结果不存在或无权查看', status=404)
        versions = EvaluationResultVersion.objects.filter(result=result).select_related(
            'published_by',
        ).order_by('-version')
        data = [
            {
                'id': item.id,
                'version': item.version,
                'published_by_name': item.published_by.get_full_name() or item.published_by.get_username(),
                'created_at': item.created_at.isoformat(),
                'snapshot': item.snapshot,
            }
            for item in versions
        ]
        return success(request, data)


class EvaluationReviewRequestView(APIView):
    allowed_roles = {'student'}

    def post(self, request, result_id):
        result = visible_results(request.user).filter(pk=result_id, student=request.user).first()
        if not result:
            return error(request, 'not_found', '评价结果不存在或尚未发布', status=404)
        reason = str(request.data.get('reason', '')).strip()
        if not reason:
            return error(request, 'reason_required', '请填写复核理由')
        review, created = EvaluationReviewRequest.objects.get_or_create(
            result=result, student=request.user, result_version=result.version,
            defaults={'reason': reason[:3000]},
        )
        if not created:
            return error(request, 'review_exists', '该版本评价已经提交过复核申请')
        return success(
            request, EvaluationReviewRequestSerializer(review).data, '复核申请已提交', status=201,
        )


class EvaluationResultWithdrawView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, result_id):
        result = visible_results(request.user).select_related('cycle').filter(pk=result_id).first()
        if not result or not manageable_cycles(request.user).filter(pk=result.cycle_id).exists():
            return error(request, 'not_found', '评价结果不存在或无权撤回', status=404)
        if not result.is_published:
            return error(request, 'not_published', '该评价结果尚未发布')
        result.is_published = False
        result.published_by = None
        result.published_at = None
        result.save(update_fields=('is_published', 'published_by', 'published_at', 'updated_at'))
        cycle = result.cycle
        cycle.status = EvaluationCycle.Status.REVIEW
        cycle.published_at = None
        cycle.save(update_fields=('status', 'published_at', 'updated_at'))
        return success(request, {}, '评价结果已撤回，可修改后重新发布')


class EvaluationReviewHandleView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def patch(self, request, review_id):
        review = EvaluationReviewRequest.objects.select_related('result__cycle').filter(
            pk=review_id,
        ).first()
        if not review or not manageable_cycles(request.user).filter(pk=review.result.cycle_id).exists():
            return error(request, 'not_found', '复核申请不存在或无权处理', status=404)
        status = request.data.get('status')
        if status not in {EvaluationReviewRequest.Status.APPROVED, EvaluationReviewRequest.Status.REJECTED}:
            return error(request, 'invalid_status', '处理状态不正确')
        response = str(request.data.get('response', '')).strip()
        if not response:
            return error(request, 'response_required', '请填写处理说明')
        review.status = status
        review.response = response[:3000]
        review.reviewed_by = request.user
        review.reviewed_at = timezone.now()
        review.save()
        return success(request, EvaluationReviewRequestSerializer(review).data, '复核申请已处理')


class EvaluationExportView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request, cycle_id):
        cycle = manageable_cycles(request.user).filter(pk=cycle_id).first()
        if not cycle:
            return error(request, 'not_found', '评价周期不存在或无权管理', status=404)
        dashboard_response = EvaluationDashboardView().get(request, cycle_id)
        dashboard = dashboard_response.data['data']
        submissions = list(EvaluationSubmission.objects.filter(cycle=cycle).select_related(
            'student__account_profile', 'evaluator__account_profile',
        ).prefetch_related('scores__dimension'))
        results = list(EvaluationResult.objects.filter(cycle=cycle).select_related(
            'student__account_profile',
        ))

        workbook = Workbook(write_only=True)
        summary = workbook.create_sheet('班级汇总')
        summary.append([
            '学号', '姓名', '教师评价', '学生互评', '小叮当评价', '综合分',
            '完整性', '发布状态', '特殊发布原因', '异常提示',
        ])
        for row in dashboard['students']:
            summary.append(safe_row([
                row['student_number'], row['student_name'], row['teacher_score'], row['peer_score'],
                row['ai_score'], row['composite_score'], '完整' if row['is_complete'] else '不完整',
                ('特殊发布' if row['is_forced_publish'] else '已发布')
                if row['is_published'] else '未发布',
                row['publish_reason'],
                '；'.join(row['warnings']),
            ]))

        details = workbook.create_sheet('评价维度明细')
        details.append(['学号', '姓名', '维度', '教师分', '互评分', '小叮当分', '综合维度分'])
        for result in results:
            for item in result.dimension_results:
                details.append(safe_row([
                    result.student.account_profile.student_number,
                    result.student.get_full_name() or result.student.get_username(),
                    item.get('name'), item.get('teacher_score'), item.get('peer_score'),
                    item.get('ai_score'), item.get('score'),
                ]))

        peer_sheet = workbook.create_sheet('学生互评明细')
        peer_sheet.append(['被评价学号', '被评价学生', '评价人学号', '评价人姓名', '维度', '得分', '评语', '是否有效', '无效原因'])
        for submission in submissions:
            if submission.source != EvaluationSubmission.Source.PEER:
                continue
            evaluator_profile = getattr(submission.evaluator, 'account_profile', None)
            for score in submission.scores.all():
                peer_sheet.append(safe_row([
                    submission.student.account_profile.student_number,
                    submission.student.get_full_name() or submission.student.get_username(),
                    evaluator_profile.student_number if evaluator_profile else '',
                    submission.evaluator.get_full_name() or submission.evaluator.get_username(),
                    score.dimension.name, str(score.score), score.comment,
                    '是' if submission.is_valid else '否', submission.invalid_reason,
                ]))

        ai_sheet = workbook.create_sheet('小叮当评价依据')
        ai_sheet.append(['学号', '姓名', '审核状态', '数据是否充足', '指标', '数值', '生成规则', '生成时间'])
        for submission in submissions:
            if submission.source != EvaluationSubmission.Source.AI:
                continue
            metrics = submission.evidence.get('metrics', {})
            if not metrics:
                metrics = {'无可用指标': ''}
            for metric, value in metrics.items():
                ai_sheet.append(safe_row([
                    submission.student.account_profile.student_number,
                    submission.student.get_full_name() or submission.student.get_username(),
                    submission.get_status_display(), '是' if submission.data_sufficient else '否',
                    metric, value, submission.evidence.get('rule', ''),
                    submission.evidence.get('generated_at', ''),
                ]))

        exceptions = workbook.create_sheet('异常与完成情况')
        exceptions.append(['学号', '姓名', '已完成互评', '要求互评', '教师评价', '小叮当状态', '异常'])
        for row in dashboard['students']:
            exceptions.append(safe_row([
                row['student_number'], row['student_name'], row['peer_given'], row['peer_required'],
                '已完成' if row['teacher_done'] else '未完成', row['ai_status'], '；'.join(row['warnings']),
            ]))

        meta = workbook.create_sheet('导出说明')
        meta.append(safe_row(['评价周期', cycle.title]))
        meta.append(safe_row(['班级', cycle.learning_class.name]))
        meta.append(safe_row(['课程', cycle.course.name]))
        meta.append(safe_row(['导出教师', request.user.get_full_name() or request.user.get_username()]))
        meta.append(safe_row(['导出时间', timezone.localtime().strftime('%Y-%m-%d %H:%M:%S')]))
        output = BytesIO()
        workbook.save(output)
        EvaluationExportLog.objects.create(
            cycle=cycle, exported_by=request.user, row_count=len(dashboard['students']),
        )
        filename = f'evaluation-cycle-{cycle.id}.xlsx'
        response = HttpResponse(
            output.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response
