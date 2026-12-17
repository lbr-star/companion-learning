from collections import defaultdict
from io import BytesIO
from urllib.parse import quote

from django.db import transaction
from django.db.models import (
    Case, Count, ExpressionWrapper, F, FloatField, IntegerField, OuterRef,
    Prefetch, Q, Subquery, Sum, Value, When,
)
from django.db.models.functions import Cast, Coalesce
from django.http import HttpResponse
from django.utils.dateparse import parse_datetime
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from rest_framework.views import APIView

from accounts.services import role_for
from classes.models import Enrollment
from core.api import error, success
from core.pagination import paginated_response
from .models import PreviewRecord, PreviewTask
from .selectors import manageable_preview_tasks, visible_preview_tasks
from .serializers import (
    ManagerPreviewTaskSerializer,
    PreviewProgressSerializer,
    PreviewRecordSerializer,
    PreviewTaskSerializer,
    PreviewTaskWriteSerializer,
)
from .services import save_preview_progress, save_task_publications


def preview_task_queryset(user):
    student_count_query = Enrollment.objects.filter(
        learning_class_id=OuterRef('learning_class_id'),
        status=Enrollment.Status.ACTIVE,
    ).values('learning_class_id').annotate(total=Count('id')).values('total')[:1]
    progress_sum_query = PreviewRecord.objects.filter(
        task_id=OuterRef('pk'),
    ).values('task_id').annotate(total=Sum('progress')).values('total')[:1]
    queryset = visible_preview_tasks(user).annotate(
        student_count=Coalesce(
            Subquery(student_count_query, output_field=IntegerField()), Value(0),
        ),
        progress_sum=Coalesce(
            Subquery(progress_sum_query, output_field=IntegerField()), Value(0),
        ),
        started_count=Count('records', distinct=True),
        completed_count=Count(
            'records', filter=Q(records__status=PreviewRecord.Status.COMPLETED), distinct=True,
        ),
        question_count=Count(
            'records', filter=~Q(records__question=''), distinct=True,
        ),
    ).annotate(
        average_progress=Case(
            When(
                student_count__gt=0,
                then=ExpressionWrapper(
                    Cast(F('progress_sum'), FloatField())
                    / Cast(F('student_count'), FloatField()),
                    output_field=FloatField(),
                ),
            ),
            default=Value(0.0), output_field=FloatField(),
        ),
    ).order_by('-created_at', '-id')
    if role_for(user) == 'student':
        queryset = queryset.prefetch_related(Prefetch(
            'records',
            queryset=PreviewRecord.objects.select_related(
                'student', 'student__account_profile',
            ).filter(student=user),
            to_attr='_student_record_prefetch',
        ))
    return queryset


def invalid(request, serializer, message='请检查提交内容'):
    return error(request, 'invalid_request', message, details=serializer.errors)


def preview_roster(task):
    enrollments = Enrollment.objects.select_related(
        'student', 'student__account_profile',
    ).filter(
        learning_class=task.learning_class,
        status=Enrollment.Status.ACTIVE,
    ).order_by('student__account_profile__student_number', 'student_id')
    record_list = list(PreviewRecord.objects.select_related(
        'student', 'student__account_profile',
    ).filter(task=task))
    records = {item.student_id: item for item in record_list}
    items = []
    for enrollment in enrollments:
        student = enrollment.student
        record = records.get(student.pk)
        items.append({
            'student_id': student.pk,
            'student_name': student.get_full_name() or student.get_username(),
            'student_number': student.account_profile.student_number,
            'record': PreviewRecordSerializer(record).data if record else None,
        })
    started_count = sum(item['record'] is not None for item in items)
    completed_count = sum(
        bool(item['record'] and item['record']['status'] == PreviewRecord.Status.COMPLETED)
        for item in items
    )
    progress_total = sum(item['record']['progress'] for item in items if item['record'])
    difficulty_values = [item.difficulty for item in record_list if item.difficulty is not None]
    return {
        'items': items,
        'student_count': len(items),
        'started_count': started_count,
        'completed_count': completed_count,
        'not_started_count': len(items) - started_count,
        'question_count': sum(bool(item['record'] and item['record']['question']) for item in items),
        'average_progress': round(progress_total / len(items), 1) if items else 0,
        'average_duration_seconds': round(
            sum(item.duration_seconds for item in record_list) / len(record_list),
        ) if record_list else 0,
        'average_difficulty': round(
            sum(difficulty_values) / len(difficulty_values), 1,
        ) if difficulty_values else None,
    }


def attach_publications(items, user):
    groups = {row['publication_group'] for row in items if row['publication_group']}
    publications = defaultdict(list)
    fields = ('id', 'learning_class_id', 'status', 'student_count', 'completed_count',
              'started_count', 'average_progress', 'question_count')
    if groups:
        rows = preview_task_queryset(user).filter(publication_group__in=groups).order_by('id')
        for row in rows.values(*fields, 'course_id', 'publication_group', 'learning_class__name'):
            key = (row.pop('course_id'), str(row.pop('publication_group')))
            row['learning_class_name'] = row.pop('learning_class__name')
            publications[key].append(row)
    for item in items:
        group = item.pop('publication_group')
        item['publications'] = publications[(item['course_id'], group)] if group else [
            {field: item[field] for field in (*fields, 'learning_class_name')}
        ]


def locked_task(user, task_id):
    tasks = manageable_preview_tasks(user).select_related(None)
    target = tasks.filter(pk=task_id).values('course_id', 'publication_group').first()
    if not target:
        return None
    # Always lock a shared task in the same order, even when editing different classes.
    if target['publication_group']:
        rows = tasks.filter(**target).order_by('pk').select_for_update()
        return next((row for row in list(rows) if row.pk == task_id), None)
    return tasks.select_for_update().filter(pk=task_id).first()


class PreviewTaskListView(APIView):
    def get(self, request):
        queryset = preview_task_queryset(request.user)
        for parameter, field in (
            ('course_id', 'course_id'), ('class_id', 'learning_class_id'), ('status', 'status'),
        ):
            value = request.query_params.get(parameter)
            if value:
                queryset = queryset.filter(**{field: value})
        grouped = role_for(request.user) in {'teacher', 'admin'} and request.query_params.get('grouped') == '1'
        if grouped:
            first = queryset.filter(
                publication_group=OuterRef('publication_group'), course_id=OuterRef('course_id'),
            ).order_by('pk').values('pk')[:1]
            queryset = queryset.filter(Q(publication_group=None) | Q(pk=Subquery(first)))
        response = paginated_response(
            request, queryset, ManagerPreviewTaskSerializer if grouped else PreviewTaskSerializer,
            serializer_context={'request': request},
        )
        if grouped and response.status_code == 200:
            attach_publications(response.data['data']['items'], request.user)
        return response

    def post(self, request):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权创建预习任务', status=403)
        serializer = PreviewTaskWriteSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return invalid(request, serializer)
        task, _ = save_task_publications(serializer=serializer, teacher=request.user)
        task.student_count = Enrollment.objects.filter(
            learning_class=task.learning_class, status=Enrollment.Status.ACTIVE,
        ).count()
        task.started_count = 0
        task.completed_count = 0
        task.average_progress = 0
        task.question_count = 0
        return success(
            request, PreviewTaskSerializer(task, context={'request': request}).data,
            '预习任务已创建', status=201,
        )


class PreviewTaskDetailView(APIView):
    def get(self, request, task_id):
        task = preview_task_queryset(request.user).filter(pk=task_id).first()
        if not task:
            return error(request, 'not_found', '预习任务不存在', status=404)
        return success(request, PreviewTaskSerializer(task, context={'request': request}).data)

    @transaction.atomic
    def patch(self, request, task_id):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权修改预习任务', status=403)
        task = locked_task(request.user, task_id)
        if not task:
            return error(request, 'not_found', '预习任务不存在或无权管理', status=404)
        serializer = PreviewTaskWriteSerializer(
            task, data=request.data, partial=True, context={'request': request},
        )
        if not serializer.is_valid():
            return invalid(request, serializer)
        save_task_publications(serializer=serializer, teacher=request.user)
        task = preview_task_queryset(request.user).get(pk=task.pk)
        return success(
            request, PreviewTaskSerializer(task, context={'request': request}).data,
            '预习任务已更新',
        )

    def delete(self, request, task_id):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权关闭预习任务', status=403)
        task = manageable_preview_tasks(request.user).filter(pk=task_id).first()
        if not task:
            return error(request, 'not_found', '预习任务不存在或无权管理', status=404)
        task.status = PreviewTask.Status.CLOSED
        task.save(update_fields=('status', 'updated_at'))
        return success(request, message='预习任务已关闭')


class PreviewPublishToClassesView(APIView):
    allowed_roles = {'teacher', 'admin'}

    @transaction.atomic
    def post(self, request, task_id):
        if not isinstance(request.data, dict):
            return error(request, 'invalid_request', '请提供要发布的班级列表')
        task = locked_task(request.user, task_id)
        if not task:
            return error(request, 'not_found', '预习任务不存在或无权管理', status=404)
        draft = task.status == PreviewTask.Status.DRAFT
        serializer = PreviewTaskWriteSerializer(
            task, data={'class_ids': request.data.get('class_ids'), 'status': PreviewTask.Status.PUBLISHED},
            partial=True, context={'request': request},
        )
        if not serializer.is_valid():
            return invalid(request, serializer)
        task, published = save_task_publications(serializer=serializer, teacher=request.user)
        if draft:
            published.insert(0, task.learning_class_id)
        return success(request, {
            'published_class_ids': published,
            'existing_class_ids': sorted(set(serializer.target_class_ids) - set(published)),
        })


class PreviewProgressView(APIView):
    allowed_roles = {'student'}

    def post(self, request, task_id):
        task = visible_preview_tasks(request.user).filter(pk=task_id).first()
        if not task:
            return error(request, 'not_found', '预习任务不存在', status=404)
        if task.status != PreviewTask.Status.PUBLISHED:
            return error(request, 'preview_closed', '预习任务已关闭', status=409)
        if task.due_at and task.due_at <= timezone.now():
            return error(request, 'preview_expired', '预习任务已超过截止时间', status=409)
        serializer = PreviewProgressSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer, '预习数据不符合要求')
        record = save_preview_progress(
            task=task, student=request.user, validated_data=serializer.validated_data,
        )
        record = PreviewRecord.objects.select_related(
            'student', 'student__account_profile',
        ).get(pk=record.pk)
        return success(request, PreviewRecordSerializer(record).data, '预习进度已保存')


class PreviewRecordListView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request, task_id):
        task = manageable_preview_tasks(request.user).filter(pk=task_id).first()
        if not task:
            return error(request, 'not_found', '预习任务不存在或无权管理', status=404)
        return success(request, preview_roster(task))


def safe_excel_text(value):
    text = '' if value is None else str(value)
    return f"'{text}" if text.startswith(('=', '+', '-', '@')) else text


def local_time_text(value):
    if isinstance(value, str):
        value = parse_datetime(value)
    return timezone.localtime(value).strftime('%Y-%m-%d %H:%M:%S') if value else ''


class PreviewExportView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request, task_id):
        task = manageable_preview_tasks(request.user).filter(pk=task_id).first()
        if not task:
            return error(request, 'not_found', '预习任务不存在或无权管理', status=404)
        roster = preview_roster(task)
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = '预习数据'
        sheet.freeze_panes = 'A12'
        summary = [
            ('预习任务', task.title),
            ('课程', task.course.name),
            ('班级', task.learning_class.name),
            ('截止时间', local_time_text(task.due_at) or '不限时'),
            ('班级人数', roster['student_count']),
            ('已开始', roster['started_count']),
            ('已完成', roster['completed_count']),
            ('未开始', roster['not_started_count']),
            ('平均进度', f"{roster['average_progress']}%"),
            ('有疑问人数', roster['question_count']),
        ]
        for row in summary:
            sheet.append(row)
        headers = (
            '学号', '姓名', '状态', '完成进度', '难度感受', '学习时长（分钟）',
            '预习笔记', '存在疑问', '开始时间', '完成时间', '最后更新',
        )
        sheet.append(headers)
        for cell in sheet[11]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='5269DB')
            cell.alignment = Alignment(horizontal='center')
        for item in roster['items']:
            record = item['record']
            sheet.append((
                safe_excel_text(item['student_number']), safe_excel_text(item['student_name']),
                record['status_label'] if record else '未开始',
                f"{record['progress']}%" if record else '0%',
                record['difficulty'] if record and record['difficulty'] else '',
                round(record['duration_seconds'] / 60, 1) if record else 0,
                safe_excel_text(record['learning_note']) if record else '',
                safe_excel_text(record['question']) if record else '',
                local_time_text(record['started_at']) if record else '',
                local_time_text(record['completed_at']) if record else '',
                local_time_text(record['updated_at']) if record else '',
            ))
        widths = (15, 14, 12, 12, 12, 20, 35, 35, 20, 20, 20)
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[chr(64 + index)].width = width
        for row in sheet.iter_rows(min_row=12):
            for cell in row:
                cell.alignment = Alignment(vertical='top', wrap_text=True)

        output = BytesIO()
        workbook.save(output)
        filename = f'{task.learning_class.name}-{task.title}-预习数据.xlsx'
        response = HttpResponse(
            output.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = (
            f"attachment; filename=prestudy-{task.pk}.xlsx; filename*=UTF-8''{quote(filename)}"
        )
        response['Cache-Control'] = 'private, no-store'
        return response

