from rest_framework.response import Response
from rest_framework.exceptions import NotAuthenticated
from rest_framework.views import exception_handler as drf_exception_handler


def success(request, data=None, message='', status=200):
    return Response({
        'success': True,
        'data': data if data is not None else {},
        'message': message,
        'request_id': request.request_id,
    }, status=status)


def error(request, code, message, status=400, details=None):
    return Response({
        'success': False,
        'error': {
            'code': code,
            'message': message,
            'details': details if details is not None else {},
        },
        'request_id': request.request_id,
    }, status=status)


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    request = context['request']
    codes = {
        400: 'invalid_request',
        401: 'not_authenticated',
        403: 'permission_denied',
        404: 'not_found',
        405: 'method_not_allowed',
        429: 'rate_limited',
    }
    detail = response.data.get('detail') if isinstance(response.data, dict) else None
    message = str(detail) if detail else '请求处理失败'
    if isinstance(exc, NotAuthenticated):
        return error(request, 'not_authenticated', '请先登录', status=401)
    return error(request, codes.get(response.status_code, 'request_failed'), message,
                 status=response.status_code)
