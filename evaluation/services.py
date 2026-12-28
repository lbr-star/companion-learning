from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from attendance.models import AttendanceRecord, AttendanceSession
from challenge.models import ChallengeAttempt, ChallengeCampaign
from challenge.selectors import best_attempts
from classes.models import Enrollment
from django.db.models import Q
from homework.models import Assignment, Submission
from practice.models import Attempt, Practice
from prestudy.models import PreviewRecord, PreviewTask

from .models import (
    EvaluationCycle,
    EvaluationCycleDimension,
    EvaluationResult,
    EvaluationResultVersion,
    EvaluationScore,
    EvaluationSubmission,
)


HUNDRED = Decimal('100.00')
TWO_PLACES = Decimal('0.01')

DEFAULT_DIMENSIONS = (
    ('学习态度', '学习投入、出勤和主动完成情况', Decimal('20.00')),
    ('知识掌握', '作业与练习反映出的知识理解程度', Decimal('25.00')),
    ('任务完成', '预习、作业和练习的完成情况', Decimal('25.00')),
    ('课堂参与', '课堂出勤、练习参与和学习互动情况', Decimal('15.00')),
    ('进步情况', '本周期内学习表现的变化趋势', Decimal('15.00')),
)

VALID_METRICS = frozenset({
    'preview_progress', 'preview_completion',
    'homework_completion', 'homework_score',
    'practice_participation', 'practice_score',
    'challenge_score',
    'progress', 'attendance_rate',
})

DEFAULT_DIMENSION_BINDINGS = {
    '学习态度': {'preview_progress': 1, 'attendance_rate': 1, 'homework_completion': 1},
    '知识掌握': {'homework_score': 1, 'practice_score': 1},
    '任务完成': {'preview_completion': 1, 'homework_completion': 1, 'practice_participation': 1},
    '课堂参与': {'attendance_rate': 1, 'practice_participation': 1},
    '进步情况': {'progress': 1},
}

MODULE_REPRESENTATIVE = {
    '预习': 'preview_progress',
    '作业': 'homework_score',
    '练习': 'practice_score',
    '出勤': 'attendance_rate',
}


def q2(value):
    return Decimal(str(value)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def dimension_score_label(normalized):
    if normalized is None:
        return '数据不足'
    if normalized >= 85:
        return '表现突出'
    if normalized < 60:
        return '仍有提升空间'
    return '表现稳定'


def normalize_metric_binding(raw):
    """Coerce a metric binding into a JSON-safe {metric_key: weight_string} map."""
    binding = {}
    if not isinstance(raw, dict):
        return binding
    for metric, weight in raw.items():
        metric = str(metric).strip()
        if metric not in VALID_METRICS:
            continue
        try:
            weight = Decimal(str(weight))
        except (InvalidOperation, TypeError, ValueError):
            continue
        if weight <= 0:
            continue
        binding[metric] = str(q2(weight))
    return binding


def resolve_dimension_binding(dimension):
    """Return the dimension's binding as {metric_key: Decimal weight} for scoring."""
    stored = normalize_metric_binding(getattr(dimension, 'metric_binding', None))
    if stored:
        return {metric: Decimal(weight) for metric, weight in stored.items()}
    return {key: Decimal('1') for key in DEFAULT_DIMENSION_BINDINGS.get(dimension.name, {})}


def enrolled_student_ids(cycle):
    return list(Enrollment.objects.filter(
        learning_class=cycle.learning_class,
        status=Enrollment.Status.ACTIVE,
        student__account_profile__status='active',
    ).values_list('student_id', flat=True))


@transaction.atomic
def create_cycle(*, user, validated_data, dimensions=None):
    cycle = EvaluationCycle.objects.create(created_by=user, **validated_data)
    raw_dimensions = dimensions or [
        {'name': name, 'description': description, 'weight': weight, 'max_score': HUNDRED}
        for name, description, weight in DEFAULT_DIMENSIONS
    ]
    EvaluationCycleDimension.objects.bulk_create([
        EvaluationCycleDimension(
            cycle=cycle,
            source_dimension=item.get('source_dimension'),
            name=item['name'].strip(),
            description=item.get('description', '').strip(),
            weight=item['weight'],
            max_score=item.get('max_score', HUNDRED),
            metric_binding=normalize_metric_binding(
                item.get('metric_binding')
                or DEFAULT_DIMENSION_BINDINGS.get(item['name'].strip(), {}),
            ),
            order=order,
            is_active=item.get('is_active', True),
        )
        for order, item in enumerate(raw_dimensions)
    ])
    return cycle


def _submission_score(submission):
    scored = list(submission.scores.all())
    total_weight = sum((item.dimension.weight for item in scored), Decimal('0.00'))
    if not total_weight:
        return None
    weighted = sum((
        item.score / item.dimension.max_score * item.dimension.weight
        for item in scored if item.dimension.max_score
    ), Decimal('0.00'))
    return q2(weighted / total_weight * HUNDRED)


def _source_average(submissions):
    values = [value for value in (_submission_score(item) for item in submissions) if value is not None]
    return q2(sum(values, Decimal('0.00')) / len(values)) if values else None


def _has_all_dimensions(submission, active_dimension_ids):
    return active_dimension_ids.issubset({item.dimension_id for item in submission.scores.all()})


def evaluation_completion(cycle, submissions, active_dimension_ids=None):
    """Return the publish prerequisites for one student without changing data."""
    submissions = [item for item in submissions if item.is_valid]
    if active_dimension_ids is None:
        active_dimension_ids = set(cycle.dimensions.filter(is_active=True).values_list('id', flat=True))
    else:
        active_dimension_ids = set(active_dimension_ids)

    teacher_items = [
        item for item in submissions
        if item.source == EvaluationSubmission.Source.TEACHER
        and item.status in {EvaluationSubmission.Status.SUBMITTED, EvaluationSubmission.Status.APPROVED}
        and _has_all_dimensions(item, active_dimension_ids)
    ]
    peer_items = [
        item for item in submissions
        if item.source == EvaluationSubmission.Source.PEER
        and item.status == EvaluationSubmission.Status.SUBMITTED
        and _has_all_dimensions(item, active_dimension_ids)
    ]
    ai_items = [
        item for item in submissions
        if item.source == EvaluationSubmission.Source.AI
        and item.status == EvaluationSubmission.Status.APPROVED
        and item.data_sufficient
        and _has_all_dimensions(item, active_dimension_ids)
    ]

    teacher_complete = bool(teacher_items)
    peer_received = len(peer_items)
    peer_complete = peer_received >= cycle.required_peer_count
    ai_complete = bool(ai_items)
    blockers = []
    if cycle.teacher_weight > 0 and not teacher_complete:
        blockers.append({'code': 'teacher_incomplete', 'message': '教师评价未完成'})
    if cycle.peer_weight > 0 and not peer_complete:
        blockers.append({
            'code': 'peer_incomplete',
            'message': f'有效互评不足（已收到 {peer_received}/{cycle.required_peer_count}）',
        })
    if cycle.ai_weight > 0 and not ai_complete:
        ai_submission = next((
            item for item in submissions if item.source == EvaluationSubmission.Source.AI
        ), None)
        if not ai_submission:
            message = '小叮当评价未生成'
        elif not ai_submission.data_sufficient:
            message = '小叮当学习数据不足'
        elif ai_submission.status != EvaluationSubmission.Status.APPROVED:
            message = '小叮当评价未批准'
        else:
            message = '小叮当评价维度不完整'
        blockers.append({'code': 'ai_incomplete', 'message': message})
    return {
        'is_complete': not blockers,
        'teacher_complete': teacher_complete,
        'peer_complete': peer_complete,
        'peer_received': peer_received,
        'ai_complete': ai_complete,
        'blockers': blockers,
        'teacher_items': teacher_items,
        'peer_items': peer_items,
        'ai_items': ai_items,
    }


@transaction.atomic
def recalculate_result(cycle, student_id, submissions=None, dimensions=None):
    if submissions is None:
        submissions = list(EvaluationSubmission.objects.filter(
            cycle=cycle, student_id=student_id, is_valid=True,
        ).prefetch_related('scores__dimension'))
    else:
        submissions = [item for item in submissions if item.is_valid]
    if dimensions is None:
        dimensions = list(cycle.dimensions.filter(is_active=True).order_by('order', 'id'))
    completion = evaluation_completion(cycle, submissions, {item.id for item in dimensions})
    teacher = completion['teacher_items']
    peer = completion['peer_items']
    ai = completion['ai_items']

    source_scores = {
        'teacher': _source_average(teacher),
        'peer': _source_average(peer),
        'ai': _source_average(ai),
    }
    source_weights = {
        'teacher': cycle.teacher_weight,
        'peer': cycle.peer_weight,
        'ai': cycle.ai_weight,
    }
    partial_credit = bool(getattr(cycle, 'partial_credit_enabled', False))
    composite = None
    is_provisional = False
    if completion['is_complete']:
        composite = q2(sum((
            value * source_weights[source]
            for source, value in source_scores.items() if value is not None
        ), Decimal('0.00')) / HUNDRED)
    elif partial_credit:
        available = {
            source: (source_scores[source], source_weights[source])
            for source in source_scores
            if source_scores[source] is not None and source_weights[source] > 0
        }
        weight_sum = sum((weight for _, weight in available.values()), Decimal('0'))
        if available and weight_sum > 0:
            composite = q2(sum((
                value * weight for value, weight in available.values()
            ), Decimal('0.00')) / weight_sum)
            is_provisional = True

    dimension_results = []
    for dimension in dimensions:
        sources = {}
        for source, source_submissions in (('teacher', teacher), ('peer', peer), ('ai', ai)):
            values = []
            for submission in source_submissions:
                item = next((score for score in submission.scores.all()
                             if score.dimension_id == dimension.id), None)
                if item:
                    values.append(item.score / dimension.max_score * HUNDRED)
            sources[source] = q2(sum(values, Decimal('0.00')) / len(values)) if values else None
        combined = None
        required_sources = [source for source, weight in source_weights.items() if weight > 0]
        if completion['is_complete'] and all(sources[source] is not None for source in required_sources):
            combined = q2(sum((
                value * source_weights[source]
                for source, value in sources.items() if value is not None
            ), Decimal('0.00')) / HUNDRED)
        elif partial_credit:
            available = {
                source: (sources[source], source_weights[source])
                for source in required_sources
                if sources[source] is not None
            }
            weight_sum = sum((weight for _, weight in available.values()), Decimal('0'))
            if available and weight_sum > 0:
                combined = q2(sum((
                    value * weight for value, weight in available.values()
                ), Decimal('0.00')) / weight_sum)
        dimension_results.append({
            'dimension_id': dimension.id,
            'name': dimension.name,
            'weight': str(dimension.weight),
            'teacher_score': str(sources['teacher']) if sources['teacher'] is not None else None,
            'peer_score': str(sources['peer']) if sources['peer'] is not None else None,
            'ai_score': str(sources['ai']) if sources['ai'] is not None else None,
            'score': str(combined) if combined is not None else None,
        })

    comments = {
        'teacher': [item.overall_comment for item in teacher if item.overall_comment],
        'peer': [item.overall_comment for item in peer if item.overall_comment],
        'ai': [item.overall_comment for item in ai if item.overall_comment],
    }
    evidence = {'ai': [item.evidence for item in ai if item.evidence]}
    result, _ = EvaluationResult.objects.update_or_create(
        cycle=cycle, student_id=student_id,
        defaults={
            'teacher_score': source_scores['teacher'],
            'peer_score': source_scores['peer'],
            'ai_score': source_scores['ai'],
            'composite_score': composite,
            'dimension_results': dimension_results,
            'comments': comments,
            'evidence': evidence,
            'is_complete': completion['is_complete'],
            'is_provisional': is_provisional,
        },
    )
    return result


@transaction.atomic
def save_submission(*, cycle, student, evaluator, source, scores, overall_comment='',
                    status=EvaluationSubmission.Status.SUBMITTED, evidence=None,
                    data_sufficient=True):
    if source in {EvaluationSubmission.Source.TEACHER, EvaluationSubmission.Source.AI}:
        submission = EvaluationSubmission.objects.filter(
            cycle=cycle, student=student, source=source,
        ).first()
    else:
        submission = EvaluationSubmission.objects.filter(
            cycle=cycle, student=student, source=source, evaluator=evaluator,
        ).first()
    if not submission:
        submission = EvaluationSubmission(
            cycle=cycle, student=student, source=source, evaluator=evaluator,
        )
    submission.evaluator = evaluator
    submission.status = status
    submission.overall_comment = overall_comment
    submission.evidence = evidence or {}
    submission.data_sufficient = data_sufficient
    submission.is_valid = True
    submission.invalid_reason = ''
    submission.submitted_at = timezone.now() if status != EvaluationSubmission.Status.DRAFT else None
    submission.save()

    dimension_map = {item.id: item for item in cycle.dimensions.filter(is_active=True)}
    submission.scores.all().delete()
    EvaluationScore.objects.bulk_create([
        EvaluationScore(
            submission=submission,
            dimension=dimension_map[item['dimension_id']],
            score=item['score'],
            comment=item.get('comment', ''),
        )
        for item in scores
    ])
    recalculate_result(cycle, student.id)
    return submission


def _ratio(value, total):
    return q2(Decimal(value) / Decimal(total) * HUNDRED) if total else None


def learning_metrics(cycle, student_ids):
    student_ids = list(student_ids)
    result = {student_id: {} for student_id in student_ids}
    date_range = (cycle.starts_at, cycle.ends_at)

    preview_tasks = PreviewTask.objects.filter(
        course=cycle.course, learning_class=cycle.learning_class,
        created_at__range=date_range,
    )
    preview_count = preview_tasks.count()
    preview_by_student = defaultdict(list)
    for row in PreviewRecord.objects.filter(
        task__in=preview_tasks, student_id__in=student_ids,
    ).values('student_id', 'progress'):
        preview_by_student[row['student_id']].append(row['progress'])

    assignments = Assignment.objects.filter(
        course=cycle.course, learning_class=cycle.learning_class,
        created_at__range=date_range,
    )
    assignment_count = assignments.count()
    homework_by_student = defaultdict(list)
    for row in Submission.objects.filter(
        assignment__in=assignments, student_id__in=student_ids,
    ).values('student_id', 'score', 'assignment__max_score'):
        homework_by_student[row['student_id']].append(row)

    practices = Practice.objects.filter(
        course=cycle.course, learning_class=cycle.learning_class,
        created_at__range=date_range,
    )
    practice_count = practices.count()
    attempts_by_student = defaultdict(list)
    for row in Attempt.objects.filter(
        practice__in=practices, student_id__in=student_ids,
    ).values('student_id', 'practice_id', 'percentage', 'attempt_number', 'submitted_at'):
        attempts_by_student[row['student_id']].append(row)

    challenge_by_student = defaultdict(list)
    challenge_attempts = ChallengeAttempt.objects.filter(
        publication__course=cycle.course, publication__created_at__range=date_range,
        student_id__in=student_ids,
    ).filter(
        Q(class_at_submission=cycle.learning_class)
        | Q(class_at_submission__isnull=True, publication__learning_class=cycle.learning_class)
    )
    for row in best_attempts(challenge_attempts).values('student_id', 'percentage'):
        challenge_by_student[row['student_id']].append(row['percentage'])

    sessions = AttendanceSession.objects.filter(
        course=cycle.course, learning_class=cycle.learning_class,
        starts_at__range=date_range,
    )
    session_count = sessions.count()
    attendance_by_student = defaultdict(list)
    for row in AttendanceRecord.objects.filter(
        session__in=sessions, student_id__in=student_ids,
    ).values('student_id', 'status'):
        attendance_by_student[row['student_id']].append(row)

    practice_policy = cycle.practice_score_policy
    practice_daily_cap = cycle.practice_daily_cap
    late_weight = cycle.attendance_late_weight

    for student_id in student_ids:
        metrics = result[student_id]
        scores = challenge_by_student[student_id]
        if scores:
            metrics['challenge_score'] = q2(sum(scores, Decimal('0')) / len(scores))
        preview = preview_by_student[student_id]
        if preview_count:
            metrics['preview_progress'] = q2(
                sum((Decimal(value) for value in preview), Decimal('0')) / preview_count
            )
            metrics['preview_completion'] = _ratio(sum(1 for value in preview if value >= 100), preview_count)

        homework = homework_by_student[student_id]
        if assignment_count:
            metrics['homework_completion'] = _ratio(len(homework), assignment_count)
        graded = [Decimal(str(row['score'])) / Decimal(str(row['assignment__max_score'])) * HUNDRED
                  for row in homework if row['score'] is not None and row['assignment__max_score']]
        if graded:
            metrics['homework_score'] = q2(sum(graded, Decimal('0')) / len(graded))

        student_attempts = attempts_by_student[student_id]
        if practice_count:
            metrics['practice_participation'] = _ratio(
                len({row['practice_id'] for row in student_attempts}), practice_count,
            )
        if student_attempts:
            grouped = defaultdict(list)
            for row in student_attempts:
                grouped[row['practice_id']].append(row)
            chosen = {}
            deltas = []
            for practice_id, rows in grouped.items():
                counted = _apply_practice_daily_cap(rows, practice_daily_cap)
                if not counted:
                    continue
                counted.sort(key=lambda item: (item['submitted_at'], item['attempt_number']))
                if practice_policy == EvaluationCycle.PracticeScorePolicy.LATEST:
                    chosen_value = Decimal(str(counted[-1]['percentage']))
                else:
                    chosen_value = max(
                        (Decimal(str(item['percentage'])) for item in counted), default=Decimal('0'),
                    )
                chosen[practice_id] = chosen_value
                if len(counted) > 1:
                    deltas.append(
                        Decimal(str(counted[-1]['percentage'])) - Decimal(str(counted[0]['percentage']))
                    )
            if chosen:
                metrics['practice_score'] = q2(sum(chosen.values(), Decimal('0')) / len(chosen))
            if deltas:
                average_delta = sum(deltas, Decimal('0')) / len(deltas)
                metrics['progress'] = q2(max(
                    Decimal('0'), min(HUNDRED, Decimal('50') + average_delta / 2),
                ))

        attendance = attendance_by_student[student_id]
        if session_count:
            credit = Decimal('0')
            for row in attendance:
                if row['status'] == AttendanceRecord.Status.PRESENT:
                    credit += Decimal('1')
                elif row['status'] == AttendanceRecord.Status.LATE:
                    credit += late_weight
            metrics['attendance_rate'] = q2(credit / Decimal(session_count) * HUNDRED)
    return result


def _apply_practice_daily_cap(rows, cap):
    """Dedupe by attempt and keep at most `cap` attempts per calendar day (0 = unlimited)."""
    unique = {}
    for row in rows:
        unique[row['attempt_number']] = row
    rows = list(unique.values())
    if not cap:
        return rows
    per_day = defaultdict(list)
    for row in rows:
        submitted = row.get('submitted_at')
        day = timezone.localtime(submitted).date() if submitted else None
        per_day[day].append(row)
    kept = []
    for day_rows in per_day.values():
        day_rows.sort(key=lambda item: (item['submitted_at'], item['attempt_number']))
        kept.extend(day_rows[:cap])
    return kept


def _mean(values):
    values = [value for value in values if value is not None]
    return q2(sum(values, Decimal('0')) / len(values)) if values else None


def _weighted_metric_value(binding, metrics):
    total_weight = Decimal('0')
    accumulated = Decimal('0')
    for metric, weight in binding.items():
        value = metrics.get(metric)
        if value is None:
            continue
        accumulated += Decimal(str(value)) * Decimal(str(weight))
        total_weight += Decimal(str(weight))
    if not total_weight:
        return None
    return q2(accumulated / total_weight)


def score_ai_dimensions(dimensions, metrics):
    scores = []
    for dimension in dimensions:
        # Dimensions are scored from their configured metric binding (falling
        # back to a name-based default). A dimension whose bound metrics are all
        # missing has no deterministic value and must be completed by a teacher
        # instead of receiving an invented average.
        binding = resolve_dimension_binding(dimension)
        normalized = _weighted_metric_value(binding, metrics)
        if normalized is None:
            continue
        raw_score = q2(normalized / HUNDRED * dimension.max_score)
        label = dimension_score_label(normalized)
        scores.append({
            'dimension_id': dimension.id,
            'score': raw_score,
            'comment': f'{dimension.name}{label}，数据得分 {normalized} 分。',
        })
    return scores


def learning_data_availability(cycle):
    """Which learning modules actually have data configured in this cycle range."""
    date_range = (cycle.starts_at, cycle.ends_at)
    scope = {'course': cycle.course, 'learning_class': cycle.learning_class}
    return {
        '预习': PreviewTask.objects.filter(created_at__range=date_range, **scope).exists(),
        '作业': Assignment.objects.filter(created_at__range=date_range, **scope).exists(),
        '练习': Practice.objects.filter(created_at__range=date_range, **scope).exists(),
        '出勤': AttendanceSession.objects.filter(starts_at__range=date_range, **scope).exists(),
    }


def data_sufficiency(cycle, metrics, dimensions=None):
    """Per-module coverage report. The sufficiency decision keeps the original
    threshold (at least two representative metrics present) so existing cycles
    behave exactly as before; the module breakdown only powers explicit gaps.
    A module counts as covered only when its representative metric reflects real
    engagement, so configured-but-untouched homework/practice surface as gaps."""
    availability = learning_data_availability(cycle)
    dimensions = dimensions if dimensions is not None else cycle.dimensions.filter(is_active=True)
    challenge_bound = any('challenge_score' in resolve_dimension_binding(dim) for dim in dimensions)
    representatives = dict(MODULE_REPRESENTATIVE)
    if challenge_bound:
        availability['闯关'] = ChallengeCampaign.objects.filter(
            course=cycle.course, learning_class=cycle.learning_class,
            created_at__range=(cycle.starts_at, cycle.ends_at),
        ).exists()
        representatives['闯关'] = 'challenge_score'
    expected = [module for module, available in availability.items() if available]
    covered = [
        module for module in expected
        if metrics.get(representatives[module]) is not None
    ]
    missing = [module for module in expected if module not in covered]
    representative_present = sum(
        1 for key in representatives.values() if metrics.get(key) is not None
    )
    sufficient = representative_present >= 2
    return {
        'sufficient': sufficient,
        'expected_modules': expected,
        'covered_modules': covered,
        'missing_modules': missing,
    }


@transaction.atomic
def generate_ai_drafts(*, cycle, evaluator, students):
    students = list(students)
    student_ids = [student.id for student in students]
    dimensions = list(cycle.dimensions.filter(is_active=True).order_by('order', 'id'))
    metrics_map = learning_metrics(cycle, student_ids)
    generated = []
    for student in students:
        metrics = metrics_map[student.id]
        sufficiency = data_sufficiency(cycle, metrics, dimensions)
        sufficient = sufficiency['sufficient']
        scores = score_ai_dimensions(dimensions, metrics) if sufficient else []
        normalized_scores = [
            item['score'] / next(dim.max_score for dim in dimensions if dim.id == item['dimension_id']) * HUNDRED
            for item in scores
        ]
        overall = _mean(normalized_scores)
        if sufficient and overall is not None:
            strengths = [dim.name for dim in dimensions if any(
                score['dimension_id'] == dim.id and score['score'] / dim.max_score * HUNDRED >= 80
                for score in scores
            )]
            needs = [dim.name for dim in dimensions if any(
                score['dimension_id'] == dim.id and score['score'] / dim.max_score * HUNDRED < 65
                for score in scores
            )]
            summary = (
                f'小叮当根据本周期学习数据生成草稿。'
                f'优势：{"、".join(strengths) if strengths else "整体表现较稳定"}；'
                f'建议重点提升：{"、".join(needs) if needs else "继续保持并巩固"}。'
            )
        elif not sufficiency['expected_modules']:
            summary = '本周期学习数据不足：尚未配置预习、作业、练习或出勤数据，请先发布学习任务后重试。'
        elif sufficiency['missing_modules']:
            summary = (
                f'本周期学习数据不足（已覆盖：{"、".join(sufficiency["covered_modules"]) or "无"}；'
                f'缺少：{"、".join(sufficiency["missing_modules"])}），'
                f'暂不生成数值评价，请补充学习记录后重试。'
            )
        else:
            summary = (
                f'本周期学习数据不足（仅覆盖：{"、".join(sufficiency["covered_modules"]) or "无"}），'
                f'需至少两类学习数据才能生成数值评价，请补充学习记录后重试。'
            )
        generated.append(save_submission(
            cycle=cycle,
            student=student,
            evaluator=evaluator,
            source=EvaluationSubmission.Source.AI,
            scores=scores,
            overall_comment=summary,
            status=EvaluationSubmission.Status.DRAFT,
            evidence={
                'metrics': {key: str(value) for key, value in metrics.items()},
                'data_range': [cycle.starts_at.isoformat(), cycle.ends_at.isoformat()],
                'generated_at': timezone.now().isoformat(),
                'rule': 'deterministic-learning-data-v2',
                'modules_available': sufficiency['expected_modules'],
                'modules_covered': sufficiency['covered_modules'],
                'modules_missing': sufficiency['missing_modules'],
                'practice_score_policy': cycle.practice_score_policy,
                'practice_daily_cap': cycle.practice_daily_cap,
                'attendance_late_weight': str(cycle.attendance_late_weight),
                'dimension_bindings': {
                    dimension.name: {
                        metric: str(weight)
                        for metric, weight in resolve_dimension_binding(dimension).items()
                    }
                    for dimension in dimensions
                },
            },
            data_sufficient=sufficient,
        ))
    return generated


@transaction.atomic
def build_rule_snapshot(cycle, dimensions):
    return {
        'rule_version': 'deterministic-learning-data-v2',
        'source_weights': {
            'teacher': str(cycle.teacher_weight),
            'peer': str(cycle.peer_weight),
            'ai': str(cycle.ai_weight),
        },
        'practice_score_policy': cycle.practice_score_policy,
        'practice_daily_cap': cycle.practice_daily_cap,
        'attendance_late_weight': str(cycle.attendance_late_weight),
        'partial_credit_enabled': bool(cycle.partial_credit_enabled),
        'required_peer_count': cycle.required_peer_count,
        'dimensions': [
            {
                'name': dimension.name,
                'weight': str(dimension.weight),
                'max_score': str(dimension.max_score),
                'metric_binding': dimension.metric_binding,
            }
            for dimension in dimensions
        ],
    }


def publish_results(*, cycle, user, student_ids, force=False, force_reason=''):
    now = timezone.now()
    published = []
    skipped = []
    force_reason = force_reason.strip()
    student_ids = list(dict.fromkeys(student_ids))
    dimensions = list(cycle.dimensions.filter(is_active=True).order_by('order', 'id'))
    active_dimension_ids = {item.id for item in dimensions}
    submissions_by_student = defaultdict(list)
    for submission in EvaluationSubmission.objects.filter(
        cycle=cycle, student_id__in=student_ids, is_valid=True,
    ).prefetch_related('scores__dimension'):
        submissions_by_student[submission.student_id].append(submission)
    for student_id in student_ids:
        submissions = submissions_by_student[student_id]
        result = recalculate_result(
            cycle, student_id, submissions=submissions, dimensions=dimensions,
        )
        completion = evaluation_completion(
            cycle, submissions, active_dimension_ids,
        )
        if force and not completion['teacher_complete']:
            skipped.append({
                'student_id': student_id,
                'blockers': [{'code': 'teacher_required', 'message': '特殊发布也必须先完成教师评价'}],
            })
            continue
        if not completion['is_complete'] and not force:
            skipped.append({'student_id': student_id, 'blockers': completion['blockers']})
            continue
        result.version += 1
        result.is_published = True
        result.is_forced_publish = bool(force and not completion['is_complete'])
        result.publish_reason = force_reason if result.is_forced_publish else ''
        result.published_by = user
        result.published_at = now
        result.save(update_fields=(
            'version', 'is_published', 'is_forced_publish', 'publish_reason',
            'published_by', 'published_at', 'updated_at',
        ))
        EvaluationResultVersion.objects.create(
            result=result,
            version=result.version,
            published_by=user,
            snapshot={
                'teacher_score': str(result.teacher_score) if result.teacher_score is not None else None,
                'peer_score': str(result.peer_score) if result.peer_score is not None else None,
                'ai_score': str(result.ai_score) if result.ai_score is not None else None,
                'composite_score': (
                    str(result.composite_score) if result.composite_score is not None else None
                ),
                'dimension_results': result.dimension_results,
                'comments': result.comments,
                'evidence': result.evidence,
                'is_complete': result.is_complete,
                'is_provisional': result.is_provisional,
                'is_forced_publish': result.is_forced_publish,
                'publish_reason': result.publish_reason,
                'completion_blockers': completion['blockers'],
                'rule_snapshot': build_rule_snapshot(cycle, dimensions),
            },
        )
        published.append(result)
    if published:
        enrolled_count = Enrollment.objects.filter(
            learning_class=cycle.learning_class, status=Enrollment.Status.ACTIVE,
            student__account_profile__status='active',
        ).count()
        published_count = EvaluationResult.objects.filter(
            cycle=cycle, is_published=True,
        ).count()
        cycle.status = (
            EvaluationCycle.Status.PUBLISHED
            if enrolled_count and published_count >= enrolled_count
            else EvaluationCycle.Status.REVIEW
        )
        cycle.published_at = now if cycle.status == EvaluationCycle.Status.PUBLISHED else None
        cycle.save(update_fields=('status', 'published_at', 'updated_at'))
    return published, skipped
