from django.contrib.auth import authenticate
from django.utils import timezone
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from core.api import error, success
from classes.selectors import manageable_students
from .authentication import MiniProgramTokenAuthentication
from .mini_services import (
    WechatLoginError,
    bind_wechat_identity,
    create_bind_ticket,
    exchange_wechat_code,
    issue_mini_token,
    read_bind_ticket,
)
from .models import MiniProgramSession, WechatIdentity
from .permissions import ActiveAccountPermission
from .serializers import MiniBindSerializer, MiniLoginSerializer
from .services import can_access, role_for, user_data
from .throttles import MiniLoginRateThrottle


def token_payload(user, raw_token, session):
    return {
        'token': raw_token,
        'expires_at': session.expires_at,
        'user': user_data(user),
    }


class MiniLoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [MiniLoginRateThrottle]

    def post(self, request):
        serializer = MiniLoginSerializer(data=request.data)
        if not serializer.is_valid():
            return error(request, 'invalid_wechat_code', '请重新打开小程序', details=serializer.errors)
        try:
            identity_data = exchange_wechat_code(serializer.validated_data['code'])
        except WechatLoginError as exc:
            return error(request, 'wechat_login_unavailable', str(exc), status=503)
        identity = WechatIdentity.objects.select_related(
            'user', 'user__account_profile',
        ).filter(appid=identity_data['appid'], openid=identity_data['openid']).first()
        if not identity:
            return success(request, {
                'bound': False,
                'bind_ticket': create_bind_ticket(identity_data),
                'bind_ticket_expires_in': 600,
            })
        if role_for(identity.user) != 'student' or not can_access(identity.user):
            return error(request, 'account_unavailable', '绑定的学生账号尚未启用或已停用', status=403)
        identity.last_login_at = timezone.now()
        identity.save(update_fields=('last_login_at',))
        raw_token, session = issue_mini_token(identity.user)
        return success(request, {'bound': True, **token_payload(identity.user, raw_token, session)})


class MiniBindView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [MiniLoginRateThrottle]

    def post(self, request):
        serializer = MiniBindSerializer(data=request.data)
        if not serializer.is_valid():
            return error(request, 'invalid_bind_request', '请检查账号和绑定凭证', details=serializer.errors)
        try:
            identity_data = read_bind_ticket(serializer.validated_data['bind_ticket'])
        except WechatLoginError as exc:
            return error(request, 'bind_ticket_expired', str(exc), status=401)
        user = authenticate(
            request,
            username=serializer.validated_data['username'],
            password=serializer.validated_data['password'],
        )
        if not user:
            return error(request, 'invalid_credentials', '用户名或密码错误', status=401)
        try:
            bind_wechat_identity(user=user, identity_data=identity_data)
            raw_token, session = issue_mini_token(user)
        except WechatLoginError as exc:
            return error(request, 'bind_conflict', str(exc), status=409)
        return success(request, token_payload(user, raw_token, session), '微信绑定成功')


class MiniMeView(APIView):
    authentication_classes = [MiniProgramTokenAuthentication]
    permission_classes = [ActiveAccountPermission]
    allowed_roles = {'student'}

    def get(self, request):
        return success(request, user_data(request.user))


class MiniLogoutView(APIView):
    authentication_classes = [MiniProgramTokenAuthentication]
    permission_classes = [ActiveAccountPermission]
    allowed_roles = {'student'}

    def post(self, request):
        if isinstance(request.auth, MiniProgramSession) and not request.auth.revoked_at:
            request.auth.revoked_at = timezone.now()
            request.auth.save(update_fields=('revoked_at',))
        return success(request, message='已退出小程序')


class StudentWechatBindingView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get_profile(self, request, student_id):
        return manageable_students(request.user).filter(user_id=student_id).first()

    def get(self, request, student_id):
        profile = self.get_profile(request, student_id)
        if not profile:
            return error(request, 'not_found', '学生不存在或无权管理', status=404)
        identity = WechatIdentity.objects.filter(user_id=student_id).first()
        return success(request, {
            'bound': bool(identity),
            'bound_at': identity.bound_at if identity else None,
            'last_login_at': identity.last_login_at if identity else None,
        })

    def delete(self, request, student_id):
        profile = self.get_profile(request, student_id)
        if not profile:
            return error(request, 'not_found', '学生不存在或无权管理', status=404)
        WechatIdentity.objects.filter(user_id=student_id).delete()
        MiniProgramSession.objects.filter(user_id=student_id, revoked_at__isnull=True).update(
            revoked_at=timezone.now(),
        )
        return success(request, message='已解除微信绑定，小程序登录已失效')
