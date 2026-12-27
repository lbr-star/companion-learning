from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from badges.services import award_badge
from classes.models import Enrollment
from practice.services import grade_question_set
from .models import ChallengeAttempt, ChallengeBadgeAward, ChallengeCampaign


@transaction.atomic
def publish_to_classes(*, campaign, class_ids, teacher):
    if not campaign.knowledge_point_id or not campaign.knowledge_point.is_published:
        raise ValueError('发布闯关前请关联已发布的三级知识点')
    if not levels_ready_for_publication(campaign, lock=True):
        raise ValueError('发布前必须至少配置一个关卡，且每关至少有一道题')
    if not campaign.publication_group:
        campaign.publication_group = uuid4()
        campaign.save(update_fields=['publication_group'])

    published = []
    for class_id in class_ids:
        publication, created = ChallengeCampaign.objects.get_or_create(
            publication_group=campaign.publication_group, learning_class_id=class_id,
            defaults={
                'course_id': campaign.course_id, 'knowledge_point_id': campaign.knowledge_point_id,
                'title': campaign.title, 'story': campaign.story, 'two_star_score': campaign.two_star_score,
                'three_star_score': campaign.three_star_score, 'status': ChallengeCampaign.Status.PUBLISHED,
                'created_by': teacher, 'content_source_id': campaign.content_id,
            },
        )
        if not created and publication.status == ChallengeCampaign.Status.DRAFT:
            if publication.content_id != campaign.content_id:
                if not levels_ready_for_publication(publication, lock=True):
                    raise ValueError('选中的班级仍有独立草稿，请先完成该班级的题目配置')
            publication.status = ChallengeCampaign.Status.PUBLISHED
            publication.save(update_fields=['status', 'updated_at'])
            created = True
        if created:
            published.append(class_id)
    return published


def levels_ready_for_publication(campaign, *, lock=False):
    levels = campaign.playable_levels
    if lock:
        list(levels.select_for_update().order_by('pk').values_list('pk', flat=True))
    question_counts = list(levels.annotate(
        active_count=Count('questions', filter=Q(questions__is_active=True)),
    ).values_list('active_count', flat=True))
    return bool(question_counts) and all(question_counts)


def level_is_unlocked(*, campaign, level, student):
    prior_ids = list(campaign.playable_levels.filter(order__lt=level.order).values_list('id', flat=True))
    if not prior_ids:
        return True
    passed_ids = set(ChallengeAttempt.objects.filter(
        publication=campaign, class_at_submission_id=campaign.learning_class_id,
        level_id__in=prior_ids, student=student, passed=True,
    ).values_list('level_id', flat=True))
    return len(passed_ids) == len(prior_ids)


def _stars_for(campaign, level, percentage):
    if percentage < level.pass_score:
        return 0
    if percentage >= campaign.three_star_score:
        return 3
    if percentage >= campaign.two_star_score:
        return 2
    return 1


def _award_badges(campaign, student, *, attempt):
    awards = []
    if attempt.passed:
        awards.append(('first_clear', '初次通关'))
    if attempt.percentage == Decimal('100.00'):
        awards.append(('perfect', '完美答卷'))
    total_levels = campaign.playable_levels.count()
    cleared_levels = ChallengeAttempt.objects.filter(
        publication=campaign, class_at_submission_id=campaign.learning_class_id, student=student, passed=True,
    ).values('level_id').distinct().count()
    if total_levels and cleared_levels == total_levels:
        awards.append(('all_clear', '全关制霸'))
    for code, title in awards:
        ChallengeBadgeAward.objects.get_or_create(
            campaign=campaign, student=student, code=code, defaults={'title': title},
        )


def submit_challenge(*, campaign, level, student, answers, job=None):
    if campaign.archived_at or campaign.status != ChallengeCampaign.Status.PUBLISHED:
        raise ValueError('闯关活动当前不可挑战')
    if not level_is_unlocked(campaign=campaign, level=level, student=student):
        raise ValueError('请先完成前置关卡')
    questions = list(level.active_questions.order_by('order', 'id'))
    if job:
        job.check_revision(questions)
    normalized_answers, details, score, total_score, percentage = grade_question_set(
        questions=questions, answers=answers,
    )
    with transaction.atomic():
        campaign = ChallengeCampaign.objects.select_for_update().filter(pk=campaign.pk).first()
        if campaign is None:
            raise ValueError('关卡已删除，无法提交')
        if campaign.archived_at or campaign.status != ChallengeCampaign.Status.PUBLISHED:
            raise ValueError('闯关活动当前不可挑战')
        if not Enrollment.objects.filter(
            learning_class_id=campaign.learning_class_id, student=student, status=Enrollment.Status.ACTIVE,
        ).exists():
            raise ValueError('当前已不属于该班级')
        current_level = campaign.playable_levels.select_for_update().filter(pk=level.pk).first()
        if current_level is None:
            raise ValueError('关卡已删除，无法提交')
        current_questions = list(current_level.active_questions.order_by('order', 'id').values_list('pk', 'updated_at'))
        if current_questions != [(item.pk, item.updated_at) for item in questions]:
            raise ValueError('题目已更新，请重新打开关卡后提交')
        if not level_is_unlocked(campaign=campaign, level=current_level, student=student):
            raise ValueError('请先完成前置关卡')
        attempts = ChallengeAttempt.objects.select_for_update().filter(
            publication=campaign, level=current_level, student=student,
        )
        attempt_number = attempts.count() + 1
        stars = _stars_for(campaign, current_level, percentage)
        points = int((Decimal(current_level.points_reward) * Decimal(stars) / Decimal(3)).quantize(
            Decimal('1'), rounding=ROUND_HALF_UP,
        ))
        attempt = ChallengeAttempt.objects.create(
            publication=campaign, class_at_submission=campaign.learning_class,
            level=current_level, student=student, attempt_number=attempt_number,
            answers=normalized_answers, result_details=details, score=score,
            total_score=total_score, percentage=percentage,
            passed=percentage >= current_level.pass_score, stars=stars, points_earned=points,
        )
        _award_badges(campaign, student, attempt=attempt)
        badge_codes = {
            1: 'preprocessing_engineer',
            2: 'feature_engineering_expert',
            3: 'algorithm_achiever',
        }
        badge_code = badge_codes.get(current_level.order)
        if attempt.passed and badge_code:
            award_badge(
                code=badge_code, student=student, course=campaign.course,
                learning_class=campaign.learning_class,
                knowledge_point=campaign.knowledge_point,
                source_type='challenge', source_id=attempt.pk,
                source_label=f'通过第{current_level.order}关：{current_level.title}',
                evidence={'campaign_id': campaign.pk, 'level_id': current_level.pk,
                          'attempt_id': attempt.pk, 'stars': attempt.stars,
                          'percentage': str(attempt.percentage)},
                award_date=timezone.localdate(attempt.submitted_at),
            )
        if job:
            job.complete(attempt)
        return attempt
