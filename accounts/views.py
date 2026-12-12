from django.contrib.auth import authenticate, login, logout
from django.db import IntegrityError
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.api import error, success
from core.pagination import paginated_response
from .permissions import ActiveAccountPermission
from .models import AccountProfile
from .serializers import (
    PasswordChangeSerializer,
    TeacherApplicationSerializer,
    TeacherPasswordResetSerializer,
    TeacherRegistrationSerializer,
    TeacherSummarySerializer,
)
from .services import (
    approve_teacher_profiles,
    can_access,
    change_password,
    register_teacher,
    reset_teacher_password,
    user_data,
)
from .throttles import LoginAccountRateThrottle


@method_decorator(ensure_csrf_cookie, name='dispatch')
class CsrfView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return success(request)


@method_decorator(csrf_protect, name='dispatch')
class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [LoginAccountRateThrottle]

    def post(self, request):
        username = request.data.get('username')
        password = request.data.get('password')
        if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
            return error(request, 'invalid_credentials', '请输入用户名和密码')
        user = authenticate(request, username=username, password=password)
        if user is None:
            return error(request, 'invalid_credentials', '用户名或密码错误', status=401)
        if not can_access(user):
            return error(request, 'account_unavailable', '账号尚未启用或已停用', status=403)
        login(request, user)
        return success(request, user_data(user))


@method_decorator(csrf_protect, name='dispatch')
class TeacherRegistrationView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'register'

    def post(self, request):
        serializer = TeacherRegistrationSerializer(data=request.data)
        if not serializer.is_valid():
            return error(
                request,
                'invalid_registration',
                '请检查注册信息',
                details=serializer.errors,
            )
        try:
            profile = register_teacher(serializer.validated_data)
        except IntegrityError:
            return error(request, 'registration_conflict', '用户名或工号已被使用', status=409)
        return success(request, {
            'username': profile.user.username,
            'status': profile.status,
            'message': '注册申请已提交，请等待管理员审核通过后再登录',
        }, status=201)


@method_decorator(csrf_protect, name='dispatch')
class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)
        return success(request)


class MeView(APIView):
    permission_classes = [ActiveAccountPermission]

    def get(self, request):
        return success(request, user_data(request.user))


@method_decorator(csrf_protect, name='dispatch')
class PasswordChangeView(APIView):
    permission_classes = [ActiveAccountPermission]

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return error(
                request,
                'invalid_password',
                '密码修改失败，请检查输入',
                details=serializer.errors,
            )
        user = change_password(request, serializer.validated_data['new_password'])
        return success(request, user_data(user), message='密码已修改')


class TeacherListView(APIView):
    allowed_roles = {'admin'}

    def get(self, request):
        queryset = AccountProfile.objects.select_related('user').filter(
            role=AccountProfile.Role.TEACHER,
            status=AccountProfile.Status.ACTIVE,
        ).order_by('teacher_number', 'user_id')
        return success(request, TeacherSummarySerializer(queryset, many=True).data)


class TeacherApplicationListView(APIView):
    allowed_roles = {'admin'}

    def get(self, request):
        status = request.query_params.get('status', AccountProfile.Status.PENDING)
        if status not in AccountProfile.Status.values:
            return error(request, 'invalid_status', '教师账号状态不正确')
        queryset = AccountProfile.objects.select_related('user', 'approved_by').filter(
            role=AccountProfile.Role.TEACHER,
            status=status,
        ).order_by('-created_at', '-id')
        return paginated_response(request, queryset, TeacherApplicationSerializer)


class TeacherApplicationApproveView(APIView):
    allowed_roles = {'admin'}

    def post(self, request, profile_id):
        profile = AccountProfile.objects.select_related('user').filter(
            pk=profile_id,
            role=AccountProfile.Role.TEACHER,
        ).first()
        if not profile:
            return error(request, 'not_found', '教师申请不存在', status=404)
        if profile.status != AccountProfile.Status.PENDING:
            return error(request, 'already_reviewed', '该教师申请已经处理', status=409)
        updated = approve_teacher_profiles(
            AccountProfile.objects.filter(pk=profile.pk), request.user,
        )
        if not updated:
            return error(request, 'already_reviewed', '该教师申请已经处理', status=409)
        profile.refresh_from_db()
        return success(
            request,
            TeacherApplicationSerializer(profile).data,
            message='教师申请已审核通过',
        )


class TeacherPasswordResetView(APIView):
    allowed_roles = {'admin'}

    def post(self, request, profile_id):
        profile = AccountProfile.objects.select_related('user').filter(
            pk=profile_id,
            role=AccountProfile.Role.TEACHER,
        ).first()
        if not profile:
            return error(request, 'not_found', '教师账号不存在', status=404)
        serializer = TeacherPasswordResetSerializer(
            data=request.data, context={'profile': profile},
        )
        if not serializer.is_valid():
            return error(
                request, 'invalid_password', '密码不符合要求', details=serializer.errors,
            )
        reset_teacher_password(profile, serializer.validated_data['new_password'])
        return success(request, message='密码已重置，教师可直接使用新密码登录')
