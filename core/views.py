from django.db import connection
from django.db.utils import DatabaseError
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from .api import error, success


class HealthView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return success(request, {'status': 'ok'})


class ReadinessView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
                cursor.fetchone()
        except DatabaseError:
            return error(
                request, 'database_unavailable', '数据库暂不可用', status=503,
            )
        return success(request, {'status': 'ready', 'database': 'ok'})
from django.http import JsonResponse


def csrf_failure(request, reason=''):
    if request.path.startswith('/api/'):
        return JsonResponse({
            'success': False,
            'error': {
                'code': 'csrf_failed',
                'message': '安全校验失败，请刷新页面后重试',
                'details': {},
            },
            'request_id': getattr(request, 'request_id', ''),
        }, status=403)
    from django.views.csrf import csrf_failure as default_csrf_failure
    return default_csrf_failure(request, reason=reason)
