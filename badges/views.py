from datetime import date

from django.contrib.auth import get_user_model
from django.db.models import Count, Sum
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.views import APIView

from accounts.services import role_for
from classes.models import Enrollment
from classes.selectors import manageable_classes
from core.api import error, success
from courses.models import Course, CourseClass, KnowledgePoint
from courses.selectors import manageable_courses

from .definitions import BADGES, BADGE_MAP, BASE_BADGE_CODES, DAILY_BADGE_CODES, definition_data
from .models import BadgeAward
from .services import award_badge, revoke_badge


def _award_data(award):
    return {
        'id': award.pk,
        'code': award.code,
        'title': award.title,
        'category': award.category,
        'points': award.points,
        'award_date': award.award_date.isoformat(),
        'awarded_at': award.awarded_at.isoformat(),
        'class_id': award.learning_class_id,
        'class_name': award.learning_class.name if award.learning_class else '',
        'course_id': award.course_id,
        'course_name': award.course.name if award.course else '',
        'knowledge_point_id': award.knowledge_point_id,
        'knowledge_point_title': award.knowledge_point.title if award.knowledge_point else '',
        'source_type': award.source_type,
        'source_label': award.source_label,
        'evidence': award.evidence,
        'status': award.status,
        'revoke_reason': award.revoke_reason,
    }


def _tier_for(count):
    if count >= 6:
        return {'code': 'gold', 'title': '金章', 'next_at': 7}
    if count >= 3:
        return {'code': 'silver', 'title': '银章', 'next_at': 6}
    if count >= 1:
        return {'code': 'copper', 'title': '铜章', 'next_at': 3}
    return {'code': 'none', 'title': '待启程', 'next_at': 1}


def _date_param(request):
    raw = request.query_params.get('date', '')
    if not raw:
        return timezone.localdate()
    parsed = parse_date(raw)
    return parsed if isinstance(parsed, date) else None


class BadgeDefinitionListView(APIView):
    def get(self, request):
        return success(request, [definition_data(item) for item in BADGES])


class MyBadgeOverviewView(APIView):
    def get(self, request):
        if role_for(request.user) != 'student':
            return error(request, 'student_only', '仅学生可以查看个人奖章', status=403)
        today = timezone.localdate()
        awards = BadgeAward.objects.filter(
            student=request.user, status=BadgeAward.Status.ACTIVE,
        ).select_related('learning_class', 'course', 'knowledge_point')
        aggregates = {
            row['code']: row for row in awards.values('code').annotate(
                count=Count('id'), points=Sum('points'),
            )
        }
        today_codes = set(awards.filter(
            award_date=today, code__in=DAILY_BADGE_CODES,
        ).values_list('code', flat=True))
        cards = []
        for item in BADGES:
            aggregate = aggregates.get(item.code, {})
            card = definition_data(item)
            card.update({
                'count': aggregate.get('count', 0),
                'earned_today': item.code in today_codes,
                'total_points': aggregate.get('points', 0) or 0,
            })
            cards.append(card)
        distinct_count = awards.filter(code__in=BASE_BADGE_CODES).values('code').distinct().count()
        return success(request, {
            'today': today.isoformat(),
            'total_count': awards.count(),
            'total_points': awards.aggregate(value=Sum('points'))['value'] or 0,
            'distinct_base_count': distinct_count,
            'collection_target': len(BASE_BADGE_CODES),
            'tier': _tier_for(distinct_count),
            'badges': cards,
            'history': [_award_data(item) for item in awards[:200]],
        })


class ClassBadgeOverviewView(APIView):
    def get(self, request):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'manager_only', '仅教师或管理员可以查看班级奖章', status=403)
        class_id = request.query_params.get('class_id')
        award_date = _date_param(request)
        if not class_id or award_date is None:
            return error(request, 'invalid_filter', '请选择班级和有效日期')
        learning_class = manageable_classes(request.user).filter(pk=class_id).first()
        if learning_class is None:
            return error(request, 'class_not_found', '班级不存在或无权访问', status=404)
        course_id = request.query_params.get('course_id')
        course = None
        if course_id:
            course = manageable_courses(request.user).filter(
                pk=course_id, class_links__learning_class=learning_class,
            ).first()
            if course is None:
                return error(request, 'course_not_found', '课程不存在或不属于该班级', status=404)
        students = get_user_model().objects.filter(
            class_enrollments__learning_class=learning_class,
            class_enrollments__status=Enrollment.Status.ACTIVE,
        ).select_related('account_profile').order_by('account_profile__student_number', 'id')
        base = BadgeAward.objects.filter(
            learning_class=learning_class, status=BadgeAward.Status.ACTIVE,
        )
        if course:
            base = base.filter(course=course)
        rows = []
        for student in students:
            student_awards = base.filter(student=student)
            today_items = list(student_awards.filter(award_date=award_date).select_related(
                'learning_class', 'course', 'knowledge_point',
            ))
            distinct_count = student_awards.filter(
                code__in=BASE_BADGE_CODES,
            ).values('code').distinct().count()
            rows.append({
                'student_id': student.pk,
                'student_name': student.get_full_name() or student.username,
                'student_number': student.account_profile.student_number,
                'today_count': len(today_items),
                'today_awards': [_award_data(item) for item in today_items],
                'total_count': student_awards.count(),
                'total_points': student_awards.aggregate(value=Sum('points'))['value'] or 0,
                'distinct_base_count': distinct_count,
                'tier': _tier_for(distinct_count),
            })
        courses = Course.objects.filter(
            class_links__learning_class=learning_class,
        ).order_by('code').values('id', 'code', 'name')
        return success(request, {
            'date': award_date.isoformat(),
            'class': {'id': learning_class.pk, 'name': learning_class.name},
            'course': {'id': course.pk, 'name': course.name} if course else None,
            'courses': list(courses),
            'rows': rows,
        })


class ManualBadgeAwardView(APIView):
    def post(self, request):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'manager_only', '仅教师或管理员可以发放奖章', status=403)
        data = request.data
        code = str(data.get('code', ''))
        if code not in BADGE_MAP:
            return error(request, 'invalid_badge', '请选择有效奖章')
        if code == 'learning_companion_star':
            return error(request, 'automatic_badge', '伴学之星只能在集齐七枚基础奖章后自动获得')
        reason = str(data.get('reason', '')).strip()
        if not reason:
            return error(request, 'reason_required', '请填写发放理由')
        if len(reason) > 240:
            return error(request, 'reason_too_long', '发放理由不能超过240个字符')
        learning_class = manageable_classes(request.user).filter(pk=data.get('class_id')).first()
        if learning_class is None:
            return error(request, 'class_not_found', '班级不存在或无权访问', status=404)
        student = get_user_model().objects.filter(
            pk=data.get('student_id'), class_enrollments__learning_class=learning_class,
            class_enrollments__status=Enrollment.Status.ACTIVE,
        ).first()
        if student is None:
            return error(request, 'student_not_found', '学生不属于该班级', status=404)
        course = manageable_courses(request.user).filter(
            pk=data.get('course_id'), class_links__learning_class=learning_class,
        ).first()
        if course is None:
            return error(request, 'course_not_found', '请选择该班级的课程', status=404)
        point = None
        if data.get('knowledge_point_id'):
            point = KnowledgePoint.objects.filter(
                pk=data.get('knowledge_point_id'), course=course,
            ).first()
            if point is None:
                return error(request, 'point_not_found', '知识点不属于所选课程', status=404)
        award_date = parse_date(str(data.get('award_date', ''))) if data.get('award_date') else timezone.localdate()
        if award_date is None:
            return error(request, 'invalid_date', '奖章日期格式不正确')
        if award_date > timezone.localdate():
            return error(request, 'future_date', '不能提前发放未来日期的奖章')
        award, created = award_badge(
            code=code, student=student, course=course, learning_class=learning_class,
            knowledge_point=point, source_type='teacher_manual', source_label=reason,
            evidence={'reason': reason}, awarded_by=request.user, award_date=award_date,
        )
        award = BadgeAward.objects.select_related(
            'learning_class', 'course', 'knowledge_point',
        ).get(pk=award.pk)
        return success(request, {'created': created, 'award': _award_data(award)},
                       message='奖章已发放' if created else '该范围内已获得过此奖章')


class BadgeRevokeView(APIView):
    def post(self, request, award_id):
        if role_for(request.user) not in {'admin', 'teacher'}:
            return error(request, 'manager_only', '仅教师或管理员可以撤销奖章', status=403)
        reason = str(request.data.get('reason', '')).strip()
        if not reason:
            return error(request, 'reason_required', '请填写撤销理由')
        if len(reason) > 300:
            return error(request, 'reason_too_long', '撤销理由不能超过300个字符')
        award = BadgeAward.objects.select_related(
            'learning_class', 'course', 'knowledge_point',
        ).filter(pk=award_id, learning_class__in=manageable_classes(request.user)).first()
        if award is None:
            return error(request, 'award_not_found', '奖章不存在或无权操作', status=404)
        revoke_badge(award=award, revoked_by=request.user, reason=reason)
        return success(request, _award_data(award), message='奖章已撤销')

