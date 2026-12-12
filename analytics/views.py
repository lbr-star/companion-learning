from django.conf import settings
from django.core.cache import cache
from rest_framework import serializers
from rest_framework.views import APIView

from core.api import success
from core.pagination import paginated_response
from .selectors import build_overview


class AnalyticsFilterSerializer(serializers.Serializer):
    course_id = serializers.IntegerField(required=False, min_value=1)
    class_id = serializers.IntegerField(required=False, min_value=1)
    student_id = serializers.IntegerField(required=False, min_value=1)


class AnalyticsOverviewView(APIView):
    def get(self, request):
        serializer = AnalyticsFilterSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        filters = serializer.validated_data
        cache_key = 'analytics-overview:' + ':'.join((
            str(request.user.pk),
            str(filters.get('course_id') or 0),
            str(filters.get('class_id') or 0),
            str(filters.get('student_id') or 0),
        ))
        overview = cache.get(cache_key) if settings.ANALYTICS_CACHE_SECONDS else None
        if overview is None:
            overview = build_overview(request.user, **filters)
            if settings.ANALYTICS_CACHE_SECONDS:
                cache.set(cache_key, overview, settings.ANALYTICS_CACHE_SECONDS)
        return success(request, overview)


CLASS_METRIC_FIELDS = (
    'preview_completion_rate', 'homework_completion_rate', 'practice_average_score',
    'challenge_average_score', 'challenge_completed_levels', 'attendance_rate', 'evaluation_average',
)


class AnalyticsStudentsFilterSerializer(serializers.Serializer):
    course_id = serializers.IntegerField(required=False, min_value=1)
    class_id = serializers.IntegerField(required=False, min_value=1)
    search = serializers.CharField(required=False, allow_blank=True, max_length=150, default='')
    attention_only = serializers.BooleanField(required=False, default=False)
    ordering = serializers.ChoiceField(
        choices=[prefix + field for field in ('student_name', 'student_number', *CLASS_METRIC_FIELDS, 'risk_count')
                 for prefix in ('', '-')],
        default='student_number',
    )


class AnalyticsStudentSerializer(serializers.Serializer):
    student_id = serializers.IntegerField()
    student_name = serializers.CharField()
    student_number = serializers.CharField(allow_blank=True)
    class_names = serializers.ListField(child=serializers.CharField())
    preview_task_count = serializers.IntegerField()
    preview_completed_count = serializers.IntegerField()
    preview_completion_rate = serializers.FloatField(allow_null=True)
    homework_completion_rate = serializers.FloatField(allow_null=True)
    practice_average_score = serializers.FloatField(allow_null=True)
    challenge_average_score = serializers.FloatField(allow_null=True)
    challenge_level_count = serializers.IntegerField()
    challenge_completed_levels = serializers.IntegerField()
    attendance_rate = serializers.FloatField(allow_null=True)
    evaluation_average = serializers.FloatField(allow_null=True)
    risk_count = serializers.IntegerField()
    concerns = serializers.ListField(child=serializers.CharField())


class AnalyticsStudentsView(APIView):
    allowed_roles = {'teacher', 'admin'}

    def get(self, request):
        serializer = AnalyticsStudentsFilterSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        filters = serializer.validated_data
        scope = {key: filters[key] for key in ('course_id', 'class_id') if key in filters}
        cache_key = f"analytics-students:v1:{request.user.pk}:{scope.get('course_id', 0)}:{scope.get('class_id', 0)}"
        rows = cache.get(cache_key) if settings.ANALYTICS_CACHE_SECONDS else None
        if rows is None:
            rows = build_overview(request.user, **scope, include_roster=True)
            if settings.ANALYTICS_CACHE_SECONDS:
                cache.set(cache_key, rows, settings.ANALYTICS_CACHE_SECONDS)
        term = filters['search'].casefold()
        rows = [row for row in rows if (
            not term or term in row['student_name'].casefold() or term in row['student_number'].casefold()
        ) and (not filters['attention_only'] or row['risk_count'] > 0)]
        ordering = filters['ordering']
        field = ordering.lstrip('-')
        # Keep missing values at the end in both directions and resolve equal values consistently.
        known = [row for row in rows if row[field] is not None]
        unknown = [row for row in rows if row[field] is None]
        known.sort(key=lambda row: (row['student_number'], row['student_id']))
        known.sort(key=lambda row: row[field], reverse=ordering.startswith('-'))
        unknown.sort(key=lambda row: (row['student_number'], row['student_id']))
        return paginated_response(request, known + unknown, AnalyticsStudentSerializer)
