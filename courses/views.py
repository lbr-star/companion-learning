import uuid

from django.db.models import Count, Prefetch, Q
from django.db.models.deletion import ProtectedError
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView

from accounts.services import role_for
from core.api import error, success
from core.pagination import paginated_response
from .models import CourseClass, CourseSection, CourseTask, KnowledgePoint
from .selectors import manageable_courses, visible_courses
from .serializers import (
    CatalogReorderSerializer,
    CatalogTitleSerializer,
    CourseSectionSerializer,
    CourseSerializer,
    CourseWriteSerializer,
    KnowledgePointSerializer,
)
from .services import create_section, create_task, reorder_catalog, sync_catalog


def course_queryset(user, *, include_inactive=False):
    role = role_for(user)
    return visible_courses(user, include_inactive=include_inactive).annotate(
        class_count=Count('class_links', distinct=True),
        knowledge_point_count=Count(
            'knowledge_points',
            filter=Q(knowledge_points__is_published=True) if role == 'student' else Q(),
            distinct=True,
        ),
    ).prefetch_related(Prefetch(
        'class_links',
        queryset=CourseClass.objects.select_related('learning_class'),
        to_attr='_class_links_prefetch',
    )).distinct().order_by('code')


def manager_required(request):
    return role_for(request.user) in {'admin', 'teacher'}


def invalid(request, serializer):
    return error(request, 'invalid_request', '请检查提交内容', details=serializer.errors)


def catalog_item_in_use(request):
    return error(
        request,
        'catalog_item_in_use',
        '目录中有知识点已被预习或闯关主题使用，请先调整关联后再删除',
        status=409,
    )


class CourseListView(APIView):
    def get(self, request):
        include_inactive = request.query_params.get('include_inactive') == '1' and manager_required(request)
        return paginated_response(
            request, course_queryset(request.user, include_inactive=include_inactive), CourseSerializer,
        )

    def post(self, request):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权创建课程', status=403)
        serializer = CourseWriteSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return invalid(request, serializer)
        course = serializer.save()
        course = course_queryset(request.user, include_inactive=True).get(pk=course.pk)
        return success(request, CourseSerializer(course).data, '课程已创建', status=201)


class CourseDetailView(APIView):
    def get(self, request, course_id):
        course = course_queryset(request.user, include_inactive=True).filter(pk=course_id).first()
        if not course:
            return error(request, 'not_found', '课程不存在', status=404)
        return success(request, CourseSerializer(course).data)

    def patch(self, request, course_id):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权修改课程', status=403)
        course = manageable_courses(request.user).filter(pk=course_id).first()
        if not course:
            return error(request, 'not_found', '课程不存在或无权管理', status=404)
        serializer = CourseWriteSerializer(
            course, data=request.data, partial=True, context={'request': request},
        )
        if not serializer.is_valid():
            return invalid(request, serializer)
        serializer.save()
        course = course_queryset(request.user, include_inactive=True).get(pk=course_id)
        return success(request, CourseSerializer(course).data, '课程已更新')

    def delete(self, request, course_id):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权停用课程', status=403)
        course = manageable_courses(request.user).filter(pk=course_id).first()
        if not course:
            return error(request, 'not_found', '课程不存在或无权管理', status=404)
        course.is_active = False
        course.save(update_fields=['is_active', 'updated_at'])
        return success(request, message='课程已停用')


class KnowledgePointListView(APIView):
    def get(self, request, course_id):
        course = visible_courses(request.user, include_inactive=True).filter(pk=course_id).first()
        if not course:
            return error(request, 'not_found', '课程不存在', status=404)
        queryset = course.knowledge_points.all()
        if role_for(request.user) == 'student':
            queryset = queryset.filter(is_published=True)
        return paginated_response(
            request,
            queryset.select_related('task__section').order_by(
                'task__section__order', 'task__order', 'order', 'id',
            ),
            KnowledgePointSerializer,
        )

    def post(self, request, course_id):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权创建知识点', status=403)
        course = manageable_courses(request.user).filter(pk=course_id).first()
        if not course:
            return error(request, 'not_found', '课程不存在或无权管理', status=404)
        serializer = KnowledgePointSerializer(data=request.data, context={'course': course})
        if not serializer.is_valid():
            return invalid(request, serializer)
        knowledge_point = serializer.save(
            course=course,
            code=f'__catalog_new_{uuid.uuid4().hex[:24]}',
            order=serializer.validated_data['task'].knowledge_points.count() + 1,
        )
        sync_catalog(course)
        knowledge_point.refresh_from_db()
        return success(request, KnowledgePointSerializer(knowledge_point).data, '知识点已创建', status=201)


class KnowledgePointDetailView(APIView):
    def get_object(self, request, course_id, point_id, *, write=False):
        courses = manageable_courses(request.user) if write else visible_courses(request.user, include_inactive=True)
        course = courses.filter(pk=course_id).first()
        if not course:
            return None
        queryset = KnowledgePoint.objects.filter(course=course, pk=point_id)
        if not write and role_for(request.user) == 'student':
            queryset = queryset.filter(is_published=True)
        return queryset.first()

    def get(self, request, course_id, point_id):
        point = self.get_object(request, course_id, point_id)
        if not point:
            return error(request, 'not_found', '知识点不存在', status=404)
        return success(request, KnowledgePointSerializer(point).data)

    def patch(self, request, course_id, point_id):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权修改知识点', status=403)
        point = self.get_object(request, course_id, point_id, write=True)
        if not point:
            return error(request, 'not_found', '知识点不存在或无权管理', status=404)
        serializer = KnowledgePointSerializer(
            point, data=request.data, partial=True, context={'course': point.course},
        )
        if not serializer.is_valid():
            return invalid(request, serializer)
        if (
            point.is_published
            and serializer.validated_data.get('is_published') is False
            and (
                point.preview_tasks.filter(status='published').exists()
                or point.practices.filter(status='published').exists()
                or point.challenge_campaigns.filter(status='published', archived_at__isnull=True).exists()
            )
        ):
            return error(
                request,
                'knowledge_point_in_use',
                '该知识点正被已发布的预习、练习或闯关主题使用，不能取消发布',
                status=409,
            )
        point = serializer.save()
        sync_catalog(point.course)
        point.refresh_from_db()
        return success(request, KnowledgePointSerializer(point).data, '知识点已更新')

    def delete(self, request, course_id, point_id):
        if not manager_required(request):
            return error(request, 'permission_denied', '无权删除知识点', status=403)
        point = self.get_object(request, course_id, point_id, write=True)
        if not point:
            return error(request, 'not_found', '知识点不存在或无权管理', status=404)
        course = point.course
        try:
            point.delete()
        except ProtectedError:
            return catalog_item_in_use(request)
        sync_catalog(course)
        return success(request, message='知识点已删除')


def catalog_course(request, course_id):
    if not manager_required(request):
        return None
    return manageable_courses(request.user).filter(pk=course_id).first()


def catalog_sections(course):
    return course.catalog_sections.prefetch_related(Prefetch(
        'tasks',
        queryset=CourseTask.objects.order_by('order', 'id').prefetch_related(Prefetch(
            'knowledge_points',
            queryset=KnowledgePoint.objects.order_by('order', 'id'),
        )),
    )).order_by('order', 'id')


class CourseCatalogView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request, course_id):
        course = catalog_course(request, course_id)
        if not course:
            return error(request, 'not_found', '课程不存在或无权管理', status=404)
        return success(request, CourseSectionSerializer(catalog_sections(course), many=True).data)


class CourseSectionListView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, course_id):
        course = catalog_course(request, course_id)
        if not course:
            return error(request, 'not_found', '课程不存在或无权管理', status=404)
        serializer = CatalogTitleSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        section = create_section(course, serializer.validated_data['title'])
        return success(request, CourseSectionSerializer(section).data, '一级目录已创建', status=201)


class CourseSectionDetailView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get_object(self, request, course_id, section_id):
        course = catalog_course(request, course_id)
        if not course:
            return None
        return course.catalog_sections.filter(pk=section_id).first()

    def patch(self, request, course_id, section_id):
        section = self.get_object(request, course_id, section_id)
        if not section:
            return error(request, 'not_found', '一级目录不存在或无权管理', status=404)
        serializer = CatalogTitleSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        section.title = serializer.validated_data['title']
        section.save(update_fields=['title', 'updated_at'])
        return success(request, CourseSectionSerializer(section).data, '一级目录已更新')

    def delete(self, request, course_id, section_id):
        section = self.get_object(request, course_id, section_id)
        if not section:
            return error(request, 'not_found', '一级目录不存在或无权管理', status=404)
        course = section.course
        try:
            section.delete()
        except ProtectedError:
            return catalog_item_in_use(request)
        sync_catalog(course)
        return success(request, message='一级目录已删除')


class CourseTaskListView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, course_id, section_id):
        course = catalog_course(request, course_id)
        section = course.catalog_sections.filter(pk=section_id).first() if course else None
        if not section:
            return error(request, 'not_found', '一级目录不存在或无权管理', status=404)
        serializer = CatalogTitleSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        task = create_task(section, serializer.validated_data['title'])
        return success(request, {
            'id': task.id, 'title': task.title, 'order': task.order, 'knowledge_points': [],
        }, '二级目录已创建', status=201)


class CourseTaskDetailView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get_object(self, request, course_id, task_id):
        course = catalog_course(request, course_id)
        if not course:
            return None
        return CourseTask.objects.select_related('section__course').filter(
            section__course=course, pk=task_id,
        ).first()

    def patch(self, request, course_id, task_id):
        task = self.get_object(request, course_id, task_id)
        if not task:
            return error(request, 'not_found', '二级目录不存在或无权管理', status=404)
        serializer = CatalogTitleSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        task.title = serializer.validated_data['title']
        task.save(update_fields=['title', 'updated_at'])
        return success(request, {
            'id': task.id, 'title': task.title, 'order': task.order,
        }, '二级目录已更新')

    def delete(self, request, course_id, task_id):
        task = self.get_object(request, course_id, task_id)
        if not task:
            return error(request, 'not_found', '二级目录不存在或无权管理', status=404)
        course = task.section.course
        try:
            task.delete()
        except ProtectedError:
            return catalog_item_in_use(request)
        sync_catalog(course)
        return success(request, message='二级目录已删除')


class CourseCatalogReorderView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def post(self, request, course_id):
        course = catalog_course(request, course_id)
        if not course:
            return error(request, 'not_found', '课程不存在或无权管理', status=404)
        serializer = CatalogReorderSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(request, serializer)
        try:
            reorder_catalog(course, **serializer.validated_data)
        except ValidationError as exc:
            return error(request, 'invalid_order', '排序内容无效', details=exc.detail)
        return success(request, CourseSectionSerializer(catalog_sections(course), many=True).data, '目录排序已更新')
