from django.db.models import Count, Prefetch, Q
from django.http import FileResponse
from django.utils import timezone
from rest_framework.views import APIView

from accounts.services import role_for
from classes.models import Enrollment
from core.api import error, success
from core.pagination import paginated_response
from .models import Assignment, Submission
from .selectors import manageable_assignments, visible_assignments
from .serializers import (
    AssignmentSerializer,
    AssignmentWriteSerializer,
    BatchGradeSerializer,
    GradeSerializer,
    SubmissionSerializer,
)
from .services import batch_grade_submissions, grade_submission, submit_assignment


def assignment_queryset(user):
    queryset = visible_assignments(user).annotate(
        submission_count=Count('submissions', distinct=True),
        graded_count=Count(
            'submissions', filter=Q(submissions__status=Submission.Status.GRADED), distinct=True,
        ),
    ).order_by('-created_at', '-id')
    if role_for(user) == 'student':
        queryset = queryset.prefetch_related(Prefetch(
            'submissions',
            queryset=Submission.objects.select_related(
                'student', 'student__account_profile', 'attachment', 'graded_by',
            ).filter(student=user),
            to_attr='_student_submission_prefetch',
        ))
    return queryset


def invalid(request, serializer, message='请检查提交内容'):
    return error(request, 'invalid_request', message, details=serializer.errors)


class AssignmentListView(APIView):
    def get(self, request):
        queryset = assignment_queryset(request.user)
        for parameter, field in (
            ('course_id', 'course_id'), ('class_id', 'learning_class_id'), ('status', 'status'),
        ):
            value = request.query_params.get(parameter)
            if value:
                queryset = queryset.filter(**{field: value})
        return paginated_response(
            request, queryset, AssignmentSerializer,
            serializer_context={'request': request},
        )

    def post(self, request):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权创建作业', status=403)
        serializer = AssignmentWriteSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return invalid(request, serializer)
        assignment = serializer.save(created_by=request.user)
        assignment.submission_count = 0
        assignment.graded_count = 0
        return success(
            request,
            AssignmentSerializer(assignment, context={'request': request}).data,
            '作业已创建', status=201,
        )


class AssignmentDetailView(APIView):
    def get(self, request, assignment_id):
        assignment = assignment_queryset(request.user).filter(pk=assignment_id).first()
        if not assignment:
            return error(request, 'not_found', '作业不存在', status=404)
        return success(
            request, AssignmentSerializer(assignment, context={'request': request}).data,
        )

    def patch(self, request, assignment_id):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权修改作业', status=403)
        assignment = manageable_assignments(request.user).filter(pk=assignment_id).first()
        if not assignment:
            return error(request, 'not_found', '作业不存在或无权管理', status=404)
        serializer = AssignmentWriteSerializer(
            assignment, data=request.data, partial=True, context={'request': request},
        )
        if not serializer.is_valid():
            return invalid(request, serializer)
        assignment = serializer.save()
        assignment = assignment_queryset(request.user).get(pk=assignment.pk)
        return success(
            request, AssignmentSerializer(assignment, context={'request': request}).data,
            '作业已更新',
        )

    def delete(self, request, assignment_id):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'permission_denied', '无权关闭作业', status=403)
        assignment = manageable_assignments(request.user).filter(pk=assignment_id).first()
        if not assignment:
            return error(request, 'not_found', '作业不存在或无权管理', status=404)
        assignment.status = Assignment.Status.CLOSED
        assignment.save(update_fields=('status', 'updated_at'))
        return success(request, message='作业已关闭')


class AssignmentSubmitView(APIView):
    allowed_roles = {'student'}

    def post(self, request, assignment_id):
        assignment = visible_assignments(request.user).filter(pk=assignment_id).first()
        if not assignment:
            return error(request, 'not_found', '作业不存在', status=404)
        if assignment.status != Assignment.Status.PUBLISHED:
            return error(request, 'assignment_closed', '作业当前不可提交', status=409)
        if assignment.due_at and assignment.due_at <= timezone.now():
            return error(request, 'assignment_expired', '作业已超过截止时间', status=409)
        content = request.data.get('content', '')
        if not isinstance(content, str):
            return error(request, 'invalid_content', '提交内容格式不正确')
        try:
            submission = submit_assignment(
                assignment=assignment,
                student=request.user,
                content=content,
                uploaded_file=request.FILES.get('attachment'),
            )
        except ValueError as exc:
            return error(request, 'invalid_submission', str(exc), status=409)
        submission = Submission.objects.select_related(
            'student', 'student__account_profile', 'attachment', 'graded_by',
        ).get(pk=submission.pk)
        return success(request, SubmissionSerializer(submission).data, '作业已提交')


class AssignmentSubmissionListView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request, assignment_id):
        assignment = manageable_assignments(request.user).filter(pk=assignment_id).first()
        if not assignment:
            return error(request, 'not_found', '作业不存在或无权管理', status=404)
        enrollments = Enrollment.objects.select_related(
            'student', 'student__account_profile',
        ).filter(
            learning_class=assignment.learning_class,
            status=Enrollment.Status.ACTIVE,
        ).order_by('student__account_profile__student_number', 'student_id')
        submissions = {
            item.student_id: item
            for item in Submission.objects.select_related(
                'student', 'student__account_profile', 'attachment', 'graded_by',
            ).filter(assignment=assignment)
        }
        items = []
        for enrollment in enrollments:
            student = enrollment.student
            submission = submissions.get(student.pk)
            items.append({
                'student_id': student.pk,
                'student_name': student.get_full_name() or student.get_username(),
                'student_number': student.account_profile.student_number,
                'submission': SubmissionSerializer(submission).data if submission else None,
            })
        return success(request, {
            'items': items,
            'student_count': len(items),
            'submitted_count': sum(item['submission'] is not None for item in items),
            'graded_count': sum(
                item['submission'] is not None
                and item['submission']['status'] == Submission.Status.GRADED
                for item in items
            ),
        })


class AssignmentGradeView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def patch(self, request, assignment_id, student_id):
        assignment = manageable_assignments(request.user).filter(pk=assignment_id).first()
        if not assignment:
            return error(request, 'not_found', '作业不存在或无权管理', status=404)
        submission = Submission.objects.select_related(
            'student', 'student__account_profile', 'attachment', 'graded_by',
        ).filter(assignment=assignment, student_id=student_id).first()
        if not submission:
            return error(request, 'not_found', '该学生尚未提交作业', status=404)
        serializer = GradeSerializer(data=request.data, context={'assignment': assignment})
        if not serializer.is_valid():
            return invalid(request, serializer, '评分不符合要求')
        submission = grade_submission(
            submission=submission,
            grader=request.user,
            score=serializer.validated_data['score'],
            feedback=serializer.validated_data['feedback'],
        )
        return success(request, SubmissionSerializer(submission).data, '批改结果已保存')


class AssignmentBatchGradeView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def patch(self, request, assignment_id):
        assignment = manageable_assignments(request.user).filter(pk=assignment_id).first()
        if not assignment:
            return error(request, 'not_found', '作业不存在或无权管理', status=404)
        serializer = BatchGradeSerializer(data=request.data, context={'assignment': assignment})
        if not serializer.is_valid():
            return invalid(request, serializer, '批量评分不符合要求')
        try:
            submissions = batch_grade_submissions(
                assignment=assignment,
                grader=request.user,
                grades=serializer.validated_data['grades'],
            )
        except ValueError as exc:
            return error(request, 'invalid_batch_grade', str(exc), status=409)
        submissions = Submission.objects.select_related(
            'student', 'student__account_profile', 'attachment', 'graded_by',
        ).filter(pk__in=[item.pk for item in submissions]).order_by('student_id')
        return success(request, {
            'count': len(serializer.validated_data['grades']),
            'items': SubmissionSerializer(submissions, many=True).data,
        }, '批量批改已保存')


class SubmissionAttachmentView(APIView):
    def get(self, request, assignment_id, student_id):
        assignment = visible_assignments(request.user).filter(pk=assignment_id).first()
        if not assignment:
            return error(request, 'not_found', '作业不存在或无权访问', status=404)
        if role_for(request.user) == 'student' and request.user.pk != student_id:
            return error(request, 'permission_denied', '无权下载该附件', status=403)
        submission = Submission.objects.select_related('attachment').filter(
            assignment=assignment, student_id=student_id, attachment__isnull=False,
        ).first()
        if not submission:
            return error(request, 'not_found', '附件不存在', status=404)
        stored_file = submission.attachment
        return FileResponse(
            stored_file.file.open('rb'),
            as_attachment=True,
            filename=stored_file.original_name,
            content_type=stored_file.content_type,
        )
