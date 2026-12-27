from collections import defaultdict
from urllib.parse import quote
from uuid import uuid4

from django.db import transaction
from django.db.models import Count, F, Q, Sum, OuterRef, Subquery
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers as drf_serializers
from rest_framework.views import APIView

from accounts.services import role_for
from classes.models import Enrollment
from core.api import error, success
from core.pagination import paginated_response
from practice.code_executor import CodeExecutionError, CodeExecutorBusy, SandboxUnavailable, execute_python
from practice.datasets import (
    MAX_DATASET_FILES,
    MAX_DATASET_TOTAL_BYTES,
    datasets_map_for_questions,
    delete_dataset,
    load_question_datasets,
    save_uploaded_dataset,
    serialize_dataset,
)
from practice.judge_queue import enqueue
from practice.models import ProgrammingDataset
from .imports import (
    build_markdown_template_text, build_xlsx_template_bytes,
    create_challenges_from_import, parse_challenge_file, validate_challenge_draft,
)
from .models import ChallengeAttempt, ChallengeCampaign, ChallengeLevel, ChallengeQuestion
from .selectors import best_attempts, best_challenge_records, manageable_campaigns, visible_campaigns
from .serializers import (
    BadgeSerializer, ChallengeAttemptSerializer, ChallengeCampaignSerializer,
    ChallengeCampaignWriteSerializer, ChallengeHistoryFilterSerializer, ChallengeHistorySerializer,
    ChallengeHistorySummarySerializer, ChallengeLevelSerializer, ChallengePublishToClassesSerializer, ChallengeQuestionSerializer,
    ChallengeRunCodeSerializer, ChallengeSubmitSerializer, StudentChallengeQuestionSerializer,
)
from .services import level_is_unlocked, publish_to_classes, submit_challenge
from .rewards import best_rewards


def invalid(request, serializer, message='请检查提交内容'):
    return error(request, 'invalid_request', message, details=serializer.errors)


def campaign_queryset(user):
    levels = ChallengeLevel.objects.filter(campaign_id=Coalesce(OuterRef('content_source_id'), OuterRef('pk')))
    level_counts = levels.order_by().values('campaign_id').annotate(total=Count('pk')).values('total')
    queryset = visible_campaigns(user).annotate(
        level_count=Coalesce(Subquery(level_counts), 0),
        participant_count=Count('attempts__student', distinct=True),
    ).order_by('-created_at', '-id')
    if role_for(user) == 'student':
        best_attempt = ChallengeAttempt.objects.filter(
            publication_id=OuterRef(OuterRef('pk')), class_at_submission_id=OuterRef(OuterRef('learning_class_id')),
            level_id=OuterRef('pk'), student=user,
        ).order_by('-stars', '-points_earned', '-id')
        rewards = levels.order_by().values('campaign_id').annotate(
            stars=Sum(Subquery(best_attempt.values('stars')[:1])),
            points=Sum(Subquery(best_attempt.values('points_earned')[:1])),
        )
        queryset = queryset.annotate(
            my_completed_levels=Count(
                'attempts__level', filter=Q(
                    attempts__student=user, attempts__passed=True, attempts__class_at_submission_id=F('learning_class_id'),
                ),
                distinct=True,
            ),
            my_stars=Subquery(rewards.values('stars')[:1]),
            my_points=Subquery(rewards.values('points')[:1]),
        )
    return queryset


class ChallengeImportTemplateView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request):
        fmt = str(request.query_params.get('template', 'xlsx')).strip().lower()
        if fmt == 'md':
            content = build_markdown_template_text().encode('utf-8')
            filename = '闯关导入模板.md'
            content_type = 'text/markdown; charset=utf-8'
        elif fmt == 'xlsx':
            content = build_xlsx_template_bytes()
            filename = '闯关导入模板.xlsx'
            content_type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        else:
            return error(request, 'invalid_format', '模板格式仅支持 xlsx 或 md')
        response = HttpResponse(content, content_type=content_type)
        response['Content-Disposition'] = f"attachment; filename*=UTF-8''{quote(filename)}"
        return response


class ChallengeImportPreviewView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request):
        uploaded_file = request.FILES.get('file')
        if uploaded_file is not None:
            try:
                parsed, parse_warnings = parse_challenge_file(uploaded_file)
            except ValueError as exc:
                return error(request, 'invalid_file', str(exc))
            for param, key in (
                ('course_id', 'course'),
                ('learning_class_id', 'learning_class'),
            ):
                raw_val = request.data.get(param)
                if raw_val not in (None, '', '0', 0):
                    parsed[key] = raw_val
            kp_val = request.data.get('knowledge_point_id')
            if kp_val not in (None, '', '0', 0) and len(parsed.get('campaigns', [])) == 1:
                parsed['campaigns'][0]['knowledge_point'] = kp_val
            checked = validate_challenge_draft(parsed, request.user, initial_warnings=parse_warnings)
            return success(request, checked)

        draft = request.data.get('draft')
        if isinstance(draft, dict):
            checked = validate_challenge_draft(draft, request.user)
            return success(request, checked)

        return error(request, 'file_required', '请上传导入文件或提供待校验的草稿数据')


class ChallengeImportConfirmView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request):
        draft = request.data.get('draft')
        if not isinstance(draft, dict):
            return error(request, 'invalid_request', '请提供确认导入的闯关草稿数据')
        try:
            campaigns, summary = create_challenges_from_import(draft, request.user)
        except drf_serializers.ValidationError as exc:
            return error(
                request, 'invalid_import', '导入数据存在未修正的错误，请检查后再提交',
                details=exc.detail if isinstance(exc.detail, dict) else {'errors': exc.detail},
            )
        ids = [c.pk for c in campaigns]
        by_id = {c.pk: c for c in campaign_queryset(request.user).filter(pk__in=ids)}
        ordered = [by_id[pk] for pk in ids if pk in by_id]
        serialized = ChallengeCampaignSerializer(ordered, many=True).data
        return success(
            request,
            {
                'campaigns': serialized,
                'campaign': serialized[0] if serialized else None,
                'summary': summary,
            },
            f'已生成 {len(serialized)} 个闯关草稿，请核对后按需发布',
            status=201,
        )


class ChallengeCampaignListView(APIView):
    def get(self, request):
        queryset = campaign_queryset(request.user)
        manager = role_for(request.user) in {'admin', 'teacher'}
        archived = manager and request.query_params.get('archived') == '1'
        queryset = queryset.filter(archived_at__isnull=not archived)
        for parameter, field in (
            ('course_id', 'course_id'), ('class_id', 'learning_class_id'), ('status', 'status'),
        ):
            value = request.query_params.get(parameter)
            if value:
                queryset = queryset.filter(**{field: value})
        grouped = manager and request.query_params.get('grouped') == '1'
        if grouped:
            first_publication = queryset.filter(
                publication_group=OuterRef('publication_group'), course_id=OuterRef('course_id'),
            ).order_by('id').values('id')[:1]
            queryset = queryset.filter(Q(publication_group=None) | Q(pk=Subquery(first_publication)))
        response = paginated_response(request, queryset, ChallengeCampaignSerializer)
        if grouped and response.status_code == 200:
            items = response.data['data']['items']
            rows_by_task = defaultdict(list)
            publications = manageable_campaigns(request.user).filter(
                Q(publication_group__in=[row['publication_group'] for row in items if row['publication_group']])
                | Q(pk__in=[row['id'] for row in items if not row['publication_group']]),
                archived_at__isnull=not archived,
            ).order_by('id').values(
                'id', 'course_id', 'publication_group', 'learning_class_id', 'learning_class__name', 'status', 'content_source_id',
            )
            for publication in publications:
                group = publication.pop('publication_group')
                key = (publication.pop('course_id'), str(group) if group else publication['id'])
                publication['learning_class_name'] = publication.pop('learning_class__name')
                rows_by_task[key].append(publication)
            for row in items:
                publications = rows_by_task[(row['course_id'], row['publication_group'] or row['id'])]
                content_id = publications[0]['id']
                row['publications'] = [
                    {**publication, 'uses_legacy_content': (publication['content_source_id'] or publication['id']) != content_id}
                    for publication in publications
                ]
        return response

    def post(self, request):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权创建闯关活动', status=403)
        serializer = ChallengeCampaignWriteSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return invalid(request, serializer)
        campaign = serializer.save(created_by=request.user)
        campaign.level_count = 0
        campaign.participant_count = 0
        return success(request, ChallengeCampaignSerializer(campaign).data, '闯关活动已创建', status=201)


class ChallengeCampaignDetailView(APIView):
    @transaction.atomic
    def patch(self, request, campaign_id):
        campaign = manageable_campaigns(request.user).select_related(None).select_for_update().filter(
            pk=campaign_id, archived_at__isnull=True,
        ).first()
        if not campaign:
            return error(request, 'not_found', '闯关活动不存在或无权管理', status=404)
        serializer = ChallengeCampaignWriteSerializer(
            campaign, data=request.data, partial=True, context={'request': request},
        )
        if not serializer.is_valid():
            return invalid(request, serializer)
        publication_group = campaign.publication_group
        if not publication_group and ChallengeCampaign.Status.PUBLISHED in (
            campaign.status, serializer.validated_data.get('status'),
        ):
            publication_group = uuid4()
        campaign = serializer.save(publication_group=publication_group)
        if not campaign.content_source_id:
            shared_fields = ('title', 'story', 'knowledge_point_id', 'two_star_score', 'three_star_score')
            campaign.shared_publications.update(**{field: getattr(campaign, field) for field in shared_fields})
        campaign = campaign_queryset(request.user).get(pk=campaign.pk)
        return success(request, ChallengeCampaignSerializer(campaign).data, '闯关活动已更新')

    def delete(self, request, campaign_id):
        updated = manageable_campaigns(request.user).filter(pk=campaign_id, archived_at__isnull=True).update(
            status=ChallengeCampaign.Status.CLOSED, updated_at=timezone.now(),
        )
        if not updated:
            return error(request, 'not_found', '闯关活动不存在或无权管理', status=404)
        return success(request, message='闯关活动已关闭')


class ChallengePublishToClassesView(APIView):
    allowed_roles = {'teacher', 'admin'}

    @transaction.atomic
    def post(self, request, campaign_id):
        campaign = manageable_campaigns(request.user).filter(pk=campaign_id).first()
        if not campaign:
            return error(request, 'not_found', '闯关活动不存在或无权管理', status=404)
        source = campaign.task_publications().select_for_update().order_by('id').first()
        if not source or source.archived_at:
            return error(request, 'not_found', '闯关活动不存在或无权管理', status=404)
        serializer = ChallengePublishToClassesSerializer(data=request.data, context={'campaign': source})
        if not serializer.is_valid():
            return invalid(request, serializer)
        class_ids = serializer.validated_data['class_ids']
        try:
            published = publish_to_classes(campaign=source, class_ids=class_ids, teacher=request.user)
        except ValueError as exc:
            return error(request, 'challenge_not_ready', str(exc), status=409)
        return success(request, {'published_class_ids': published, 'existing_class_ids': sorted(set(class_ids) - set(published))})


class ChallengeCampaignRemoveView(APIView):
    allowed_roles = {'teacher', 'admin'}

    @transaction.atomic
    def delete(self, request, campaign_id):
        campaign = manageable_campaigns(request.user).filter(pk=campaign_id).first()
        if not campaign:
            return error(request, 'not_found', '闯关活动不存在或无权管理', status=404)
        publications = campaign.task_publications()
        publication_ids = list(publications.select_for_update().order_by('pk').values_list('pk', flat=True))
        now = timezone.now()
        publications.filter(pk__in=publication_ids, archived_at__isnull=True).update(archived_at=now, updated_at=now)
        return success(request, message='任务已移除，闯关记录已保留')


class ChallengeCampaignRestoreView(APIView):
    allowed_roles = {'teacher', 'admin'}

    @transaction.atomic
    def post(self, request, campaign_id):
        campaign = manageable_campaigns(request.user).filter(pk=campaign_id).first()
        if not campaign:
            return error(request, 'not_found', '闯关活动不存在或无权管理', status=404)
        publications = campaign.task_publications()
        publication_ids = list(publications.select_for_update().order_by('pk').values_list('pk', flat=True))
        archived = publications.filter(pk__in=publication_ids, archived_at__isnull=False)
        archived.filter(status=ChallengeCampaign.Status.PUBLISHED).update(status=ChallengeCampaign.Status.CLOSED)
        archived.update(archived_at=None, updated_at=timezone.now())
        return success(request, message='任务已恢复到列表')


def serialized_levels(campaign, user):
    levels = list(campaign.playable_levels.annotate(question_count=Count('questions', filter=Q(questions__is_active=True)))
                  .order_by('order', 'id'))
    if role_for(user) != 'student':
        counts = dict(ChallengeAttempt.objects.filter(level_id__in=[level.id for level in levels])
                      .order_by().values('level_id').annotate(total=Count('pk')).values_list('level_id', 'total'))
        for level in levels:
            level.unlocked = True
            level.passed = False
            level.attempt_count = counts.get(level.id, 0)
            level.best_percentage = None
            level.best_stars = 0
        return ChallengeLevelSerializer(levels, many=True).data
    attempts = list(ChallengeAttempt.objects.filter(
        publication=campaign, student=user, class_at_submission_id=campaign.learning_class_id,
    ).order_by('level_id', '-percentage', '-submitted_at'))
    by_level = defaultdict(list)
    for attempt in attempts:
        by_level[attempt.level_id].append(attempt)
    all_prior_passed = True
    for level in levels:
        level_attempts = by_level[level.id]
        passed = any(item.passed for item in level_attempts)
        level.unlocked = all_prior_passed and campaign.status == ChallengeCampaign.Status.PUBLISHED
        level.passed = passed
        level.attempt_count = len(level_attempts)
        level.best_percentage = max((item.percentage for item in level_attempts), default=None)
        level.best_stars = max((item.stars for item in level_attempts), default=0)
        all_prior_passed = all_prior_passed and passed
    data = ChallengeLevelSerializer(levels, many=True).data
    for item in data:
        item['campaign_id'] = campaign.pk
    return data


class ChallengeLevelListView(APIView):
    def get(self, request, campaign_id):
        campaign = visible_campaigns(request.user).filter(pk=campaign_id).first()
        if not campaign:
            return error(request, 'not_found', '闯关活动不存在', status=404)
        return success(request, serialized_levels(campaign, request.user))

    def post(self, request, campaign_id):
        campaign = manageable_campaigns(request.user).filter(pk=campaign_id, archived_at__isnull=True).first()
        if not campaign:
            return error(request, 'not_found', '闯关活动不存在或无权管理', status=404)
        if campaign.content_source_id:
            return error(request, 'shared_content', '请在闯关任务中配置共用关卡', status=409)
        serializer = ChallengeLevelSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        if campaign.levels.filter(order=serializer.validated_data['order']).exists():
            return error(request, 'duplicate_level_order', '关卡顺序不能重复', status=409)
        level = serializer.save(campaign=campaign)
        level.question_count = 0
        level.unlocked = True
        return success(request, ChallengeLevelSerializer(level).data, '关卡已创建', status=201)


class ChallengeLevelDetailView(APIView):
    def get_object(self, request, campaign_id, level_id):
        campaign = manageable_campaigns(request.user).filter(pk=campaign_id, archived_at__isnull=True).first()
        return ChallengeLevel.objects.select_for_update().filter(campaign=campaign, pk=level_id).first() if campaign else None

    @transaction.atomic
    def patch(self, request, campaign_id, level_id):
        level = self.get_object(request, campaign_id, level_id)
        if not level:
            return error(request, 'not_found', '关卡不存在或无权管理', status=404)
        if level.attempts.exists():
            return error(request, 'level_in_use', '已有挑战记录，不能修改关卡', status=409)
        serializer = ChallengeLevelSerializer(level, data=request.data, partial=True)
        if not serializer.is_valid():
            return invalid(request, serializer)
        order = serializer.validated_data.get('order', level.order)
        if level.campaign.levels.filter(order=order).exclude(pk=level.pk).exists():
            return error(request, 'duplicate_level_order', '关卡顺序不能重复', status=409)
        return success(request, ChallengeLevelSerializer(serializer.save()).data, '关卡已更新')

    @transaction.atomic
    def delete(self, request, campaign_id, level_id):
        level = self.get_object(request, campaign_id, level_id)
        if not level:
            return error(request, 'not_found', '关卡不存在或无权管理', status=404)
        if level.attempts.exists():
            return error(request, 'level_in_use', '已有挑战记录，不能删除关卡', status=409)
        level.delete()
        return success(request, message='关卡已删除')


class ChallengeQuestionListView(APIView):
    def get(self, request, campaign_id, level_id):
        campaign = visible_campaigns(request.user).filter(pk=campaign_id).first()
        level = campaign.playable_levels.filter(pk=level_id).first() if campaign else None
        if not level:
            return error(request, 'not_found', '关卡不存在', status=404)
        if role_for(request.user) == 'student':
            levels = serialized_levels(campaign, request.user)
            state = next((item for item in levels if item['id'] == level.id), None)
            if not state or not state['unlocked']:
                return error(request, 'level_locked', '请先完成前置关卡', status=409)
            serializer = StudentChallengeQuestionSerializer
        else:
            serializer = ChallengeQuestionSerializer
        questions = list(level.active_questions.order_by('order', 'id'))
        datasets_map = datasets_map_for_questions(
            ProgrammingDataset.OwnerType.CHALLENGE,
            [q.pk for q in questions if q.question_type == ChallengeQuestion.Type.PROGRAMMING],
        )
        return success(request, serializer(questions, many=True, context={'datasets_map': datasets_map}).data)

    @transaction.atomic
    def post(self, request, campaign_id, level_id):
        campaign = manageable_campaigns(request.user).filter(pk=campaign_id, archived_at__isnull=True).first()
        level = ChallengeLevel.objects.select_for_update().filter(campaign=campaign, pk=level_id).first() if campaign else None
        if not level:
            return error(request, 'not_found', '关卡不存在或无权管理', status=404)
        if level.active_questions.exists() and (campaign.status == ChallengeCampaign.Status.CLOSED or level.attempts.exists()):
            return error(
                request, 'question_locked', '闯关已关闭或已有学生作答，不能继续添加题目',
                status=409,
            )
        serializer = ChallengeQuestionSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        question = serializer.save(level=level)
        return success(request, ChallengeQuestionSerializer(question).data, '题目已添加', status=201)


class ChallengeQuestionDetailView(APIView):
    def get_object(self, request, campaign_id, level_id, question_id, *, include_removed=False):
        campaign = manageable_campaigns(request.user).filter(pk=campaign_id, archived_at__isnull=True).first()
        level = campaign.playable_levels.select_for_update().filter(pk=level_id).first() if campaign else None
        if not level:
            return None
        questions = level.questions.all() if include_removed else level.active_questions
        return questions.filter(pk=question_id).first()

    @transaction.atomic
    def patch(self, request, campaign_id, level_id, question_id):
        question = self.get_object(request, campaign_id, level_id, question_id)
        if not question:
            return error(request, 'not_found', '题目不存在或无权管理', status=404)
        if (
            question.level.campaign.status == ChallengeCampaign.Status.CLOSED
            or question.level.attempts.exists()
        ):
            return error(
                request, 'question_locked', '闯关已关闭或已有学生作答，不能修改题目',
                status=409,
            )
        serializer = ChallengeQuestionSerializer(question, data=request.data, partial=True)
        if not serializer.is_valid():
            return invalid(request, serializer)
        return success(request, ChallengeQuestionSerializer(serializer.save()).data, '题目已更新')

    @transaction.atomic
    def delete(self, request, campaign_id, level_id, question_id):
        question = self.get_object(request, campaign_id, level_id, question_id, include_removed=True)
        if not question:
            return error(request, 'not_found', '题目不存在或无权管理', status=404)
        if not question.is_active:
            return success(request, message='题目已移除，历史作答已保留')
        level = question.level
        if not level.active_questions.exclude(pk=question.pk).exists() and ChallengeCampaign.objects.filter(
            Q(pk=level.campaign_id) | Q(content_source_id=level.campaign_id),
            status=ChallengeCampaign.Status.PUBLISHED, archived_at__isnull=True,
        ).exists():
            return error(request, 'last_question', '这是本关最后一道题。请先关闭使用该关卡的班级，再移除题目。', status=409)
        question.is_active = False
        question.save(update_fields=['is_active', 'updated_at'])
        return success(request, message='题目已移除，历史作答已保留')


class ChallengeRunCodeView(APIView):
    allowed_roles = {'student'}

    def post(self, request, campaign_id, level_id, question_id):
        campaign = visible_campaigns(request.user).filter(pk=campaign_id).first()
        question = ChallengeQuestion.objects.select_related('level').filter(
            pk=question_id, level_id=level_id, level__campaign_id=campaign.content_id,
            question_type=ChallengeQuestion.Type.PROGRAMMING, is_active=True,
        ).first() if campaign else None
        if not question:
            return error(request, 'not_found', '编程题不存在', status=404)
        if campaign.status != ChallengeCampaign.Status.PUBLISHED:
            return error(request, 'challenge_unavailable', '闯关活动当前不可挑战', status=409)
        if not level_is_unlocked(campaign=campaign, level=question.level, student=request.user):
            return error(request, 'challenge_unavailable', '请先完成前置关卡', status=409)
        serializer = ChallengeRunCodeSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        datasets = load_question_datasets(ProgrammingDataset.OwnerType.CHALLENGE, question.pk)
        try:
            output = execute_python(**serializer.validated_data, datasets=datasets)
        except SandboxUnavailable as exc:
            return error(request, 'code_sandbox_unavailable', str(exc), status=503)
        except CodeExecutorBusy as exc:
            return error(request, 'code_executor_busy', str(exc), status=429)
        except CodeExecutionError as exc:
            output = {'stdout': '', 'stderr': str(exc)}
        return success(request, output)


class ChallengeQuestionDatasetListView(APIView):
    def get(self, request, campaign_id, level_id, question_id):
        campaign = visible_campaigns(request.user).filter(pk=campaign_id).first()
        question = ChallengeQuestion.objects.select_related('level').filter(
            pk=question_id, level_id=level_id, level__campaign_id=campaign.content_id,
            question_type=ChallengeQuestion.Type.PROGRAMMING, is_active=True,
        ).first() if campaign else None
        if not question:
            return error(request, 'not_found', '编程题不存在', status=404)
        if role_for(request.user) == 'student':
            if not level_is_unlocked(campaign=campaign, level=question.level, student=request.user):
                return error(request, 'level_locked', '请先完成前置关卡', status=409)
        include_content = request.query_params.get('include_content') in {'1', 'true', 'yes'}
        rows = list(ProgrammingDataset.objects.filter(
            owner_type=ProgrammingDataset.OwnerType.CHALLENGE, question_id=question.pk,
        ).order_by('filename', 'id'))
        total_bytes = sum(item.size_bytes for item in rows)
        return success(request, {
            'items': [serialize_dataset(item, include_content=include_content) for item in rows],
            'total_bytes': total_bytes,
            'max_total_bytes': MAX_DATASET_TOTAL_BYTES,
            'max_files': MAX_DATASET_FILES,
        })

    def post(self, request, campaign_id, level_id, question_id):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权上传数据集', status=403)
        campaign = manageable_campaigns(request.user).filter(pk=campaign_id, archived_at__isnull=True).first()
        question = ChallengeQuestion.objects.select_related('level__campaign').filter(
            pk=question_id, level_id=level_id, level__campaign_id=campaign.content_id,
            question_type=ChallengeQuestion.Type.PROGRAMMING, is_active=True,
        ).first() if campaign else None
        if not question:
            return error(request, 'not_found', '编程题不存在或无权管理', status=404)
        if question.level.campaign.status == ChallengeCampaign.Status.CLOSED or question.level.attempts.exists():
            return error(request, 'question_locked', '闯关已关闭或已有学生作答，不能修改数据集', status=409)
        uploaded = request.FILES.get('file')
        try:
            dataset = save_uploaded_dataset(
                owner_type=ProgrammingDataset.OwnerType.CHALLENGE,
                question=question,
                uploaded_file=uploaded,
                user=request.user,
            )
        except ValueError as exc:
            return error(request, 'invalid_request', str(exc))
        return success(request, serialize_dataset(dataset), '数据集已上传', status=201)


class ChallengeQuestionDatasetDetailView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def delete(self, request, campaign_id, level_id, question_id, dataset_id):
        campaign = manageable_campaigns(request.user).filter(pk=campaign_id, archived_at__isnull=True).first()
        question = ChallengeQuestion.objects.select_related('level__campaign').filter(
            pk=question_id, level_id=level_id, level__campaign_id=campaign.content_id,
            question_type=ChallengeQuestion.Type.PROGRAMMING, is_active=True,
        ).first() if campaign else None
        if not question:
            return error(request, 'not_found', '编程题不存在或无权管理', status=404)
        if question.level.campaign.status == ChallengeCampaign.Status.CLOSED or question.level.attempts.exists():
            return error(request, 'question_locked', '闯关已关闭或已有学生作答，不能删除数据集', status=409)
        if not delete_dataset(
            owner_type=ProgrammingDataset.OwnerType.CHALLENGE, question=question, dataset_id=dataset_id,
        ):
            return error(request, 'not_found', '数据集文件不存在', status=404)
        return success(request, message='数据集已删除')


class ChallengeSubmitView(APIView):
    allowed_roles = {'student'}

    def post(self, request, campaign_id, level_id):
        campaign = visible_campaigns(request.user).filter(pk=campaign_id).first()
        level = campaign.playable_levels.filter(pk=level_id).first() if campaign else None
        if not level:
            return error(request, 'not_found', '关卡不存在', status=404)
        serializer = ChallengeSubmitSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        if 'judge_token' in request.data:
            if campaign.status != ChallengeCampaign.Status.PUBLISHED or not level_is_unlocked(
                campaign=campaign, level=level, student=request.user,
            ):
                return error(request, 'challenge_unavailable', '关卡未开放或尚未解锁', status=409)
            return enqueue(request, campaign, level.active_questions, serializer.validated_data['answers'], level.pk)
        try:
            attempt = submit_challenge(
                campaign=campaign, level=level, student=request.user, answers=serializer.validated_data['answers'],
            )
        except SandboxUnavailable as exc:
            return error(request, 'code_sandbox_unavailable', str(exc), status=503)
        except CodeExecutorBusy as exc:
            return error(request, 'code_executor_busy', str(exc), status=429)
        except ValueError as exc:
            return error(request, 'challenge_unavailable', str(exc), status=409)
        attempt = ChallengeAttempt.objects.select_related(
            'student', 'student__account_profile',
        ).get(pk=attempt.pk)
        return success(request, ChallengeAttemptSerializer(attempt).data, '挑战结果已生成')


class ChallengeProgressView(APIView):
    def get(self, request, campaign_id):
        campaign = visible_campaigns(request.user).filter(pk=campaign_id).first()
        if not campaign:
            return error(request, 'not_found', '闯关活动不存在', status=404)
        if role_for(request.user) == 'student':
            attempts = ChallengeAttempt.objects.filter(
                publication=campaign, student=request.user,
            ).select_related('level', 'student', 'student__account_profile')
            badges = campaign.badge_awards.filter(student=request.user).order_by('awarded_at')
            return success(request, {
                'levels': serialized_levels(campaign, request.user),
                'attempts': ChallengeAttemptSerializer(attempts, many=True).data,
                'badges': BadgeSerializer(badges, many=True).data,
            })
        managed = manageable_campaigns(request.user).filter(pk=campaign_id).exists()
        if not managed:
            return error(request, 'permission_denied', '无权查看班级进度', status=403)
        students = Enrollment.objects.filter(
            learning_class=campaign.learning_class, status=Enrollment.Status.ACTIVE,
        ).select_related('student', 'student__account_profile').order_by('student__account_profile__student_number')
        attempts = ChallengeAttempt.objects.filter(publication=campaign, class_at_submission_id=campaign.learning_class_id)
        attempt_counts = dict(attempts.order_by().values('student_id').annotate(total=Count('pk')).values_list('student_id', 'total'))
        by_student = defaultdict(list)
        for attempt in best_attempts(attempts).only('student_id', 'publication_id', 'level_id', 'passed', 'stars', 'points_earned'):
            by_student[attempt.student_id].append(attempt)
        rows = []
        total_levels = campaign.playable_levels.count()
        for enrollment in students:
            own = by_student[enrollment.student_id]
            passed_ids = {item.level_id for item in own if item.passed}
            rows.append({
                'student_id': enrollment.student_id,
                'student_number': enrollment.student.account_profile.student_number,
                'student_name': enrollment.student.get_full_name() or enrollment.student.username,
                'completed_levels': len(passed_ids), 'total_levels': total_levels,
                **best_rewards(own),
                'attempts': attempt_counts.get(enrollment.student_id, 0),
                'status': '已完成' if total_levels and len(passed_ids) == total_levels else ('进行中' if own else '未开始'),
            })
        return success(request, {'rows': rows, 'total_levels': total_levels})


class ChallengeHistoryView(APIView):
    allowed_roles = {'teacher', 'admin'}

    def get(self, request, campaign_id, attempt_id=None):
        campaign = manageable_campaigns(request.user).filter(pk=campaign_id).first()
        if not campaign:
            return error(request, 'not_found', '闯关任务不存在或无权查看', status=404)
        if attempt_id is not None:
            attempt = best_challenge_records(campaign, {}).filter(pk=attempt_id).first()
            if not attempt:
                return error(request, 'not_found', '没有找到该最佳记录，请返回列表重新筛选', status=404)
            return success(request, ChallengeHistorySerializer(attempt).data)
        filters = ChallengeHistoryFilterSerializer(data=request.query_params)
        if not filters.is_valid():
            return invalid(request, filters)
        attempts = best_challenge_records(campaign, filters.validated_data).order_by('-submitted_at', '-id')
        return paginated_response(
            request, attempts.defer('answers', 'result_details'), ChallengeHistorySummarySerializer,
        )
