from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.db.models import Count, Q
from rest_framework.views import APIView

from accounts.services import role_for
from core.api import error, success
from core.pagination import paginated_response
from .imports import parse_student_file, validate_student_rows
from .models import Enrollment
from .selectors import manageable_classes, manageable_students, visible_classes
from .serializers import (
    LearningClassSerializer,
    LearningClassWriteSerializer,
    StudentCreateSerializer,
    StudentPasswordSerializer,
    StudentSerializer,
    StudentUpdateSerializer,
)
from .services import delete_student, import_students, reset_student_password, set_student_status


def class_queryset(user, *, include_inactive=False):
    return visible_classes(user, include_inactive=include_inactive).annotate(
        student_count=Count(
            'enrollments', filter=Q(enrollments__status=Enrollment.Status.ACTIVE),
        )
    ).distinct().order_by('-academic_year', 'code')


def manager_required(request):
    return role_for(request.user) in {'admin', 'teacher'}


def invalid(request, serializer, message='请检查提交内容'):
    return error(request, 'invalid_request', message, details=serializer.errors)


class LearningClassListView(APIView):
    def get(self, request):
        include_inactive = request.query_params.get('include_inactive') == '1' and manager_required(request)
        return paginated_response(
            request, class_queryset(request.user, include_inactive=include_inactive),
            LearningClassSerializer,
        )

    def post(self, request):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权创建班级', status=403)
        serializer = LearningClassWriteSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return invalid(request, serializer)
        learning_class = serializer.save()
        return success(request, LearningClassSerializer(learning_class).data, '班级已创建', status=201)


class LearningClassDetailView(APIView):
    def get(self, request, class_id):
        learning_class = class_queryset(request.user, include_inactive=True).filter(pk=class_id).first()
        if not learning_class:
            return error(request, 'not_found', '班级不存在', status=404)
        return success(request, LearningClassSerializer(learning_class).data)

    def patch(self, request, class_id):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权修改班级', status=403)
        learning_class = manageable_classes(request.user).filter(pk=class_id).first()
        if not learning_class:
            return error(request, 'not_found', '班级不存在或无权管理', status=404)
        serializer = LearningClassWriteSerializer(
            learning_class, data=request.data, partial=True, context={'request': request},
        )
        if not serializer.is_valid():
            return invalid(request, serializer)
        learning_class = serializer.save()
        return success(request, LearningClassSerializer(learning_class).data, '班级已更新')

    def delete(self, request, class_id):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权停用班级', status=403)
        learning_class = manageable_classes(request.user).filter(pk=class_id).first()
        if not learning_class:
            return error(request, 'not_found', '班级不存在或无权管理', status=404)
        learning_class.is_active = False
        learning_class.save(update_fields=['is_active', 'updated_at'])
        return success(request, message='班级已停用')


class StudentListCreateView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request):
        queryset = manageable_students(request.user).order_by('student_number', 'user_id')
        class_id = request.query_params.get('class_id')
        if class_id:
            if not manageable_classes(request.user).filter(pk=class_id).exists():
                return error(request, 'not_found', '班级不存在或无权管理', status=404)
            queryset = queryset.filter(
                user__class_enrollments__learning_class_id=class_id,
                user__class_enrollments__status=Enrollment.Status.ACTIVE,
            )
        keyword = request.query_params.get('search', '').strip()
        if keyword:
            queryset = queryset.filter(
                Q(student_number__icontains=keyword)
                | Q(user__username__icontains=keyword)
                | Q(user__first_name__icontains=keyword)
            )
        return paginated_response(
            request, queryset.distinct(), StudentSerializer,
            serializer_context={'request': request},
        )

    def post(self, request):
        serializer = StudentCreateSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return invalid(request, serializer)
        profile = serializer.save()
        return success(
            request, StudentSerializer(profile, context={'request': request}).data,
            '学生账号已创建', status=201,
        )


class StudentDetailView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get_profile(self, request, student_id):
        return manageable_students(request.user).filter(user_id=student_id).first()

    def patch(self, request, student_id):
        profile = self.get_profile(request, student_id)
        if not profile:
            return error(request, 'not_found', '学生不存在或无权管理', status=404)
        serializer = StudentUpdateSerializer(data=request.data, partial=True)
        if not serializer.is_valid():
            return invalid(request, serializer)
        with transaction.atomic():
            user_fields = []
            if 'display_name' in serializer.validated_data:
                profile.user.first_name = serializer.validated_data['display_name'].strip()
                user_fields.append('first_name')
            if user_fields:
                profile.user.save(update_fields=user_fields)
            if 'status' in serializer.validated_data:
                set_student_status(profile, serializer.validated_data['status'])
        profile.refresh_from_db()
        return success(
            request, StudentSerializer(profile, context={'request': request}).data,
            '学生信息已更新',
        )

    def delete(self, request, student_id):
        if role_for(request.user) != 'admin':
            return error(request, 'permission_denied', '只有管理员可以删除学生', status=403)
        profile = self.get_profile(request, student_id)
        if not profile:
            return error(request, 'not_found', '学生不存在', status=404)
        try:
            delete_student(profile)
        except ValueError as exc:
            return error(request, 'student_delete_blocked', str(exc), status=409)
        except ProtectedError:
            return error(
                request, 'student_delete_blocked',
                '该学生仍有关联数据，暂时无法删除，请联系管理员检查数据关系', status=409,
            )
        return success(request, message='学生账号已删除')


class StudentResetPasswordView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, student_id):
        profile = manageable_students(request.user).filter(user_id=student_id).first()
        if not profile:
            return error(request, 'not_found', '学生不存在或无权管理', status=404)
        serializer = StudentPasswordSerializer(data=request.data, context={'profile': profile})
        if not serializer.is_valid():
            return invalid(request, serializer, '密码不符合要求')
        reset_student_password(profile, serializer.validated_data['new_password'])
        return success(request, message='密码已重置，学生可直接使用新密码登录')


class StudentImportPreviewView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request):
        uploaded_file = request.FILES.get('file')
        if not uploaded_file:
            return error(request, 'file_required', '请选择导入文件')
        try:
            class_id = int(request.data.get('learning_class_id', ''))
        except (TypeError, ValueError):
            return error(request, 'invalid_class', '请选择班级')
        learning_class = manageable_classes(request.user).filter(pk=class_id, is_active=True).first()
        if not learning_class:
            return error(request, 'not_found', '班级不存在或无权管理', status=404)
        try:
            rows = parse_student_file(uploaded_file)
        except ValueError as exc:
            return error(request, 'invalid_file', str(exc))
        valid_rows, errors = validate_student_rows(rows)
        return success(request, {
            'learning_class': {'id': learning_class.id, 'name': learning_class.name},
            'rows': valid_rows,
            'errors': errors,
            'can_confirm': bool(valid_rows) and not errors,
        })


class StudentImportConfirmView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request):
        try:
            class_id = int(request.data.get('learning_class_id', ''))
        except (TypeError, ValueError):
            return error(request, 'invalid_class', '请选择班级')
        learning_class = manageable_classes(request.user).filter(pk=class_id, is_active=True).first()
        if not learning_class:
            return error(request, 'not_found', '班级不存在或无权管理', status=404)
        rows = request.data.get('rows')
        if not isinstance(rows, list):
            return error(request, 'invalid_rows', '导入数据格式不正确')
        valid_rows, errors = validate_student_rows(rows)
        if errors:
            return error(request, 'invalid_rows', '导入数据校验失败', details={'rows': errors})
        clean_rows = [
            {key: row[key] for key in ('username', 'display_name', 'student_number', 'password')}
            for row in valid_rows
        ]
        result = import_students(learning_class=learning_class, rows=clean_rows)
        return success(request, result, '学生导入完成')
