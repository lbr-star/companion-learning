from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.api import error, success
from core.pagination import paginated_response
from accounts.services import role_for
from .models import AIInteraction, TutoringFollowUp, WrongQuestionTutoring
from .providers import ProviderError, get_ai_client
from .serializers import (
    AIInteractionSerializer,
    CourseQuestionSerializer,
    TutoringFollowUpRequestSerializer,
    TutoringFollowUpSerializer,
    WrongQuestionTutoringRequestSerializer,
    WrongQuestionTutoringSerializer,
)
from .services import (
    ask_course_question,
    ask_tutoring_follow_up,
    generate_wrong_question_tutoring,
)


class AIStatusView(APIView):
    def get(self, request):
        client = get_ai_client()
        return success(request, {
            'configured': client.configured,
            'provider': client.provider,
            'model': client.model,
        })


class CourseQuestionListView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'ai'

    def get(self, request):
        queryset = AIInteraction.objects.select_related('course', 'knowledge_point').filter(
            user=request.user, kind=AIInteraction.Kind.COURSE_QA,
        )
        return paginated_response(request, queryset, AIInteractionSerializer, default_size=20)

    def post(self, request):
        serializer = CourseQuestionSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return error(request, 'invalid_ai_question', '请检查提问内容', details=serializer.errors)
        data = serializer.validated_data
        try:
            interaction = ask_course_question(
                user=request.user,
                course=data['course'],
                knowledge_point=data['knowledge_point'],
                question=data['question'],
            )
        except ProviderError as exc:
            status = 429 if exc.code == 'busy' else 503 if exc.code in {
                'not_configured', 'provider_unavailable', 'insufficient_balance',
                'provider_rate_limited', 'model_not_found',
            } else 502
            return error(request, f'ai_{exc.code}', str(exc), status=status)
        return success(request, AIInteractionSerializer(interaction).data, 'AI 回答已生成', status=201)


class WrongQuestionTutoringView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'ai'

    def get(self, request):
        if role_for(request.user) != 'student':
            return error(request, 'permission_denied', '仅学生可以查看错题辅导', status=403)
        attempt_id = request.query_params.get('attempt_id')
        if not attempt_id or not str(attempt_id).isdigit():
            return error(request, 'invalid_attempt', '请提供有效的作答记录 ID')
        record = WrongQuestionTutoring.objects.select_related(
            'practice', 'course', 'knowledge_point',
        ).filter(attempt_id=attempt_id, student=request.user).first()
        if not record:
            return error(request, 'not_found', '该作答尚未生成错题辅导', status=404)
        return success(request, WrongQuestionTutoringSerializer(record).data)

    def post(self, request):
        serializer = WrongQuestionTutoringRequestSerializer(
            data=request.data, context={'request': request},
        )
        if not serializer.is_valid():
            code = 'permission_denied' if role_for(request.user) != 'student' else 'invalid_wrong_question_tutoring'
            status = 403 if code == 'permission_denied' else 400
            return error(request, code, '无法生成错题辅导', details=serializer.errors, status=status)
        attempt = serializer.context['attempt']
        try:
            record = generate_wrong_question_tutoring(
                student=request.user, attempt=attempt,
            )
        except ValueError as exc:
            return error(request, 'tutoring_unavailable', str(exc), status=409)
        except ProviderError as exc:
            status = 429 if exc.code == 'busy' else 503 if exc.code in {
                'not_configured', 'provider_unavailable', 'insufficient_balance',
                'provider_rate_limited', 'model_not_found',
            } else 502
            return error(request, f'ai_{exc.code}', str(exc), status=status)
        return success(
            request, WrongQuestionTutoringSerializer(record).data,
            'AI 错题辅导已生成', status=201,
        )


class TutoringFollowUpListView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'ai'

    def _record(self, request, tutoring_id):
        if role_for(request.user) != 'student':
            return None
        return WrongQuestionTutoring.objects.select_related(
            'attempt', 'practice', 'course', 'knowledge_point',
        ).filter(pk=tutoring_id, student=request.user).first()

    def get(self, request, tutoring_id):
        record = self._record(request, tutoring_id)
        if not record:
            status = 403 if role_for(request.user) != 'student' else 404
            code = 'permission_denied' if status == 403 else 'not_found'
            return error(request, code, '错题辅导记录不存在或无权访问', status=status)
        queryset = TutoringFollowUp.objects.filter(
            tutoring=record, student=request.user,
        )
        return paginated_response(
            request, queryset, TutoringFollowUpSerializer, default_size=20,
        )

    def post(self, request, tutoring_id):
        record = self._record(request, tutoring_id)
        if not record:
            status = 403 if role_for(request.user) != 'student' else 404
            code = 'permission_denied' if status == 403 else 'not_found'
            return error(request, code, '错题辅导记录不存在或无权访问', status=status)
        serializer = TutoringFollowUpRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return error(
                request, 'invalid_tutoring_follow_up', '请检查追问内容',
                details=serializer.errors,
            )
        try:
            follow_up = ask_tutoring_follow_up(
                student=request.user,
                tutoring=record,
                question=serializer.validated_data['question'],
            )
        except ValueError as exc:
            return error(request, 'tutoring_unavailable', str(exc), status=409)
        except ProviderError as exc:
            status = 429 if exc.code == 'busy' else 503 if exc.code in {
                'not_configured', 'provider_unavailable', 'insufficient_balance',
                'provider_rate_limited', 'model_not_found',
            } else 502
            return error(request, f'ai_{exc.code}', str(exc), status=status)
        return success(
            request, TutoringFollowUpSerializer(follow_up).data,
            '辅导回答已生成', status=201,
        )
