import re

from django.db import IntegrityError, transaction
from django.utils import timezone

from classes.models import Enrollment

from .definitions import BADGE_MAP, BASE_BADGE_CODES
from .models import BadgeAward


CJK_CHARACTER_PATTERN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff]')
ASCII_ALNUM_PATTERN = re.compile(r'[A-Za-z0-9]')
QUESTION_GREETING_BLOCKLIST = {
    '你好', '您好', '你好老师', '老师你好', '老师您好', '您好老师',
    'hi', 'hello', 'hey', '在吗', '谢谢', '谢谢老师', '好的', '好', 'ok', 'okay',
    '不知道', '我不知道', '不会', '我不会',
}


def normalize_learning_question(value):
    return ' '.join(str(value or '').strip().split())


def is_valid_learning_question(value):
    question = normalize_learning_question(value)
    if not question:
        return False
    compact = ''.join(character for character in question.casefold() if character.isalnum())
    if not compact or compact in QUESTION_GREETING_BLOCKLIST:
        return False
    chinese_count = len(CJK_CHARACTER_PATTERN.findall(question))
    ascii_count = len(ASCII_ALNUM_PATTERN.findall(question))
    return chinese_count >= 4 or ascii_count >= 8


def student_course_class(*, student, course):
    enrollment = Enrollment.objects.select_related('learning_class').filter(
        student=student,
        status=Enrollment.Status.ACTIVE,
        learning_class__course_links__course=course,
        learning_class__is_active=True,
    ).order_by('-joined_at', '-id').first()
    return enrollment.learning_class if enrollment else None


def award_inquisitive_badge(*, student, course, question, source_type, source_id,
                            knowledge_point=None, learning_class=None, evidence=None):
    question = normalize_learning_question(question)
    if not course or not is_valid_learning_question(question):
        return None, False
    learning_class = learning_class or student_course_class(student=student, course=course)
    if learning_class is None:
        return None, False
    award_evidence = {'question': question[:240], **(evidence or {})}
    return award_badge(
        code='inquisitive_learner', student=student, course=course,
        learning_class=learning_class, knowledge_point=knowledge_point,
        source_type=source_type, source_id=source_id,
        source_label='提出有效学习问题', evidence=award_evidence,
    )


def _dedupe_key(*, definition, student, course, award_date):
    scope = course.pk if course else 0
    if definition.daily:
        return f'daily:{student.pk}:{definition.code}:{scope}:{award_date.isoformat()}'
    return f'once:{student.pk}:{definition.code}:{scope}'


@transaction.atomic
def award_badge(*, code, student, course=None, learning_class=None, knowledge_point=None,
                source_type, source_id='', source_label='', evidence=None, awarded_by=None,
                award_date=None, check_collection=True):
    definition = BADGE_MAP.get(code)
    if definition is None:
        raise ValueError('未知奖章类型')
    award_date = award_date or timezone.localdate()
    dedupe_key = _dedupe_key(
        definition=definition, student=student, course=course, award_date=award_date,
    )
    defaults = {
        'student': student,
        'code': definition.code,
        'title': definition.title,
        'category': definition.category,
        'points': definition.points,
        'award_date': award_date,
        'learning_class': learning_class,
        'course': course,
        'knowledge_point': knowledge_point,
        'source_type': source_type,
        'source_id': str(source_id or ''),
        'source_label': source_label or definition.description,
        'evidence': evidence or {},
        'awarded_by': awarded_by,
        'dedupe_key': dedupe_key,
    }
    try:
        award, created = BadgeAward.objects.get_or_create(dedupe_key=dedupe_key, defaults=defaults)
    except IntegrityError:
        award = BadgeAward.objects.get(dedupe_key=dedupe_key)
        created = False
    if created and check_collection and code in BASE_BADGE_CODES and course:
        _award_collection_star(
            student=student, course=course, learning_class=learning_class,
            awarded_by=awarded_by, award_date=award_date,
        )
    return award, created


def _award_collection_star(*, student, course, learning_class, awarded_by, award_date):
    collected = set(BadgeAward.objects.filter(
        student=student, course=course, status=BadgeAward.Status.ACTIVE,
        code__in=BASE_BADGE_CODES,
    ).values_list('code', flat=True).distinct())
    if set(BASE_BADGE_CODES).issubset(collected):
        award_badge(
            code='learning_companion_star', student=student, course=course,
            learning_class=learning_class, source_type='collection',
            source_label='集齐七枚基础奖章', evidence={'base_badges': sorted(collected)},
            awarded_by=awarded_by, award_date=award_date, check_collection=False,
        )


def revoke_badge(*, award, revoked_by, reason):
    if award.status == BadgeAward.Status.REVOKED:
        return award
    award.status = BadgeAward.Status.REVOKED
    award.revoked_at = timezone.now()
    award.revoked_by = revoked_by
    award.revoke_reason = reason.strip()
    award.dedupe_key = None
    award.save(update_fields=('status', 'revoked_at', 'revoked_by', 'revoke_reason', 'dedupe_key'))
    return award

