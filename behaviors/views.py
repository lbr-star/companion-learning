import tempfile
from urllib.parse import quote

from django.db.models import Q
from django.http import FileResponse
from django.utils import timezone
from openpyxl import Workbook
from rest_framework.views import APIView

from core.api import error, success
from core.export_utils import safe_cell
from core.pagination import paginated_response
from .models import BehaviorEvent
from .selectors import manageable_behavior_events
from .serializers import BehaviorEventFilterSerializer, BehaviorEventSerializer


RESULT_STATUS_LABELS = {
    'pending': '等待处理', 'running': '处理中', 'succeeded': '成功', 'failed': '失败',
    'draft': '草稿', 'published': '已发布', 'closed': '已关闭', 'open': '开放评价',
    'review': '教师审核', 'archived': '已归档', 'submitted': '已提交',
    'approved': '已批准', 'rejected': '已驳回', 'graded': '已批改',
    'in_progress': '进行中', 'completed': '已完成', 'passed': '通过',
    'awarded': '已授予', 'present': '出勤', 'late': '迟到', 'absent': '缺勤',
    'leave': '请假', 'excused': '已请假', 'cancelled': '已取消',
}


def validated_filter_params(request):
    serializer = BehaviorEventFilterSerializer(data=request.query_params)
    if serializer.is_valid():
        return serializer.validated_data, None
    return None, error(
        request, 'invalid_behavior_filters', '行为筛选条件无效',
        details=serializer.errors,
    )


def apply_filters(queryset, params):
    scalar_filters = {
        'actor_role': 'actor_role',
        'actor_id': 'actor_id',
        'student_id': 'student_id',
        'course_id': 'course_id',
        'class_id': 'learning_class_id',
        'knowledge_point_id': 'knowledge_point_id',
        'behavior_type': 'behavior_type',
        'result_status': 'result_status',
        'source_app': 'source_app',
    }
    for parameter, field in scalar_filters.items():
        value = params.get(parameter)
        if value not in (None, ''):
            queryset = queryset.filter(**{field: value})
    search = params.get('search') or ''
    if search:
        queryset = queryset.filter(
            Q(actor__username__icontains=search)
            | Q(actor__first_name__icontains=search)
            | Q(actor__account_profile__student_number__icontains=search)
            | Q(actor__account_profile__teacher_number__icontains=search)
            | Q(student__username__icontains=search)
            | Q(student__first_name__icontains=search)
            | Q(student__account_profile__student_number__icontains=search)
            | Q(actor_name_snapshot__icontains=search)
            | Q(actor_number_snapshot__icontains=search)
            | Q(student_name_snapshot__icontains=search)
            | Q(student_number_snapshot__icontains=search)
            | Q(task_title__icontains=search)
            | Q(result_summary__icontains=search)
        )
    date_from = params.get('date_from')
    date_to = params.get('date_to')
    if date_from:
        queryset = queryset.filter(occurred_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(occurred_at__date__lte=date_to)
    return queryset


class BehaviorEventListView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request):
        params, filter_error = validated_filter_params(request)
        if filter_error:
            return filter_error
        queryset = apply_filters(manageable_behavior_events(request.user), params)
        return paginated_response(
            request, queryset, BehaviorEventSerializer, default_size=20, max_size=100,
        )


class BehaviorEventOptionsView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request):
        queryset = manageable_behavior_events(request.user)
        behavior_types = [
            {'value': item['behavior_type'], 'label': item['behavior_label']}
            for item in queryset.order_by('behavior_type', 'behavior_label').values(
                'behavior_type', 'behavior_label',
            ).distinct()
        ]
        source_apps = list(queryset.order_by('source_app').values_list('source_app', flat=True).distinct())
        statuses = queryset.exclude(result_status='').order_by('result_status').values_list(
            'result_status', flat=True,
        ).distinct()
        return success(request, {
            'behavior_types': behavior_types,
            'source_apps': source_apps,
            'result_statuses': [
                {'value': value, 'label': RESULT_STATUS_LABELS.get(value, value)}
                for value in statuses
            ],
            'export_fields': [
                {'value': key, 'label': label}
                for key, (label, _getter) in EXPORT_FIELDS.items()
                if key not in REQUIRED_EXPORT_FIELDS
            ],
            'required_export_fields': [
                {'value': key, 'label': EXPORT_FIELDS[key][0]} for key in REQUIRED_EXPORT_FIELDS
            ],
        })


def _name(user):
    return (user.get_full_name() or user.get_username()) if user else ''


def _number(user):
    if not user:
        return ''
    profile = getattr(user, 'account_profile', None)
    return getattr(profile, 'student_number', '') or getattr(profile, 'teacher_number', '')


def _local_time(value):
    return timezone.localtime(value).strftime('%Y-%m-%d %H:%M:%S') if value else ''


EXPORT_FIELDS = {
    'event_code': ('行为事件ID', lambda x: x.event_code),
    'occurred_at': ('发生时间', lambda x: _local_time(x.occurred_at)),
    'actor_role': ('主体类型', lambda x: x.get_actor_role_display()),
    'behavior_type': ('行为类型', lambda x: x.behavior_label),
    'actor_name': ('行为人姓名', lambda x: _name(x.actor) or x.actor_name_snapshot),
    'actor_number': ('行为人学号/工号', lambda x: _number(x.actor) or x.actor_number_snapshot),
    'student_name': ('关联学生姓名', lambda x: _name(x.student) or x.student_name_snapshot),
    'student_number': ('关联学生学号', lambda x: _number(x.student) or x.student_number_snapshot),
    'course_name': ('课程', lambda x: x.course.name if x.course else x.course_name_snapshot),
    'class_name': ('班级', lambda x: x.learning_class.name if x.learning_class else x.class_name_snapshot),
    'knowledge_point_code': ('知识点编号', lambda x: x.knowledge_point.code if x.knowledge_point else x.knowledge_point_code_snapshot),
    'knowledge_point_title': ('三级知识点', lambda x: x.knowledge_point.title if x.knowledge_point else x.knowledge_point_title_snapshot),
    'task_type': ('任务类型', lambda x: x.task_type),
    'task_id': ('任务ID', lambda x: x.task_id),
    'task_title': ('任务名称', lambda x: x.task_title),
    'result_status': ('结果状态', lambda x: x.result_status),
    'result_summary': ('结果摘要', lambda x: x.result_summary),
    'score': ('分数', lambda x: x.score),
    'progress': ('完成度', lambda x: x.progress),
    'badge_title': ('奖章', lambda x: x.badge_title),
    'source_app': ('来源模块', lambda x: x.source_app),
    'source_record': ('来源记录', lambda x: f'{x.source_model}#{x.source_id}'),
    'previous_event': ('上一行为事件', lambda x: x.previous_event.event_code if x.previous_event_id else ''),
    'origin_event': ('来源教师事件', lambda x: x.origin_event.event_code if x.origin_event_id else ''),
}
REQUIRED_EXPORT_FIELDS = ('event_code', 'occurred_at', 'actor_role', 'behavior_type')
EXPORT_PRESETS = {
    'brief': ('actor_name', 'actor_number', 'student_name', 'student_number', 'result_status'),
    'learning': (
        'student_name', 'student_number', 'course_name', 'class_name',
        'knowledge_point_code', 'knowledge_point_title', 'task_type', 'task_id',
        'task_title', 'result_status', 'result_summary', 'score', 'progress', 'badge_title',
        'previous_event', 'origin_event',
    ),
    'audit': tuple(key for key in EXPORT_FIELDS if key not in REQUIRED_EXPORT_FIELDS),
}


class BehaviorEventExportView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request):
        params, filter_error = validated_filter_params(request)
        if filter_error:
            return filter_error
        queryset = apply_filters(manageable_behavior_events(request.user), params)
        preset = request.query_params.get('preset', 'brief')
        requested = [item.strip() for item in request.query_params.get('fields', '').split(',') if item.strip()]
        optional_fields = requested or list(EXPORT_PRESETS.get(preset, EXPORT_PRESETS['brief']))
        unknown = [item for item in optional_fields if item not in EXPORT_FIELDS]
        if unknown:
            return error(
                request, 'invalid_export_fields', '导出字段无效',
                details={'fields': unknown},
            )
        fields = list(REQUIRED_EXPORT_FIELDS)
        fields.extend(item for item in optional_fields if item not in fields)
        if len(fields) > 28:
            return error(request, 'too_many_export_fields', '导出字段数量过多')

        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet('行为关联明细')
        sheet.append([EXPORT_FIELDS[field][0] for field in fields])
        for event in queryset.iterator(chunk_size=200):
            sheet.append([safe_cell(EXPORT_FIELDS[field][1](event)) for field in fields])

        output = tempfile.TemporaryFile()
        workbook.save(output)
        output.seek(0)
        filename = f'行为关联数据-{timezone.localdate():%Y%m%d}.xlsx'
        response = FileResponse(
            output, as_attachment=True,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f"attachment; filename*=UTF-8''{quote(filename)}"
        return response

