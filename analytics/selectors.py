from collections import defaultdict
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum, Max, Q
from django.utils import timezone

from accounts.models import AccountProfile
from accounts.services import role_for
from attendance.models import AttendanceRecord, AttendanceSession
from classes.models import Enrollment
from classes.selectors import visible_classes
from challenge.models import ChallengeAttempt, ChallengeCampaign, ChallengeLevel
from challenge.selectors import best_attempts
from courses.selectors import visible_courses
from evaluation.models import EvaluationResult, EvaluationSubmission, StudentEvaluation
from homework.models import Assignment, Submission
from practice.models import Attempt, Practice
from prestudy.models import PreviewRecord, PreviewTask


def _percent(numerator, denominator):
    return round(float(numerator) * 100 / float(denominator), 1) if denominator else 0.0


def _average(values):
    values = list(values)
    return round(sum(values) / len(values), 1) if values else 0.0


def _normalize(score, maximum):
    return float(score) * 100 / float(maximum) if maximum else 0.0


def _attendance_rollup(*, records, expected_count):
    status_counts = defaultdict(int)
    for record in records:
        status_counts[record.status] += 1
    present_count = status_counts[AttendanceRecord.Status.PRESENT]
    late_count = status_counts[AttendanceRecord.Status.LATE]
    leave_count = status_counts[AttendanceRecord.Status.LEAVE]
    explicit_absent_count = status_counts[AttendanceRecord.Status.ABSENT]
    recorded_denominator = present_count + late_count + explicit_absent_count
    denominator = max(expected_count - leave_count, recorded_denominator)
    implicit_absent_count = max(0, denominator - recorded_denominator)
    return {
        'record_count': max(expected_count, len(records)),
        'present_count': present_count,
        'late_count': late_count,
        'leave_count': leave_count,
        'absent_count': explicit_absent_count + implicit_absent_count,
        'denominator': denominator,
        'attendance_rate': _percent(present_count + late_count, denominator),
    }


def _validated_scope(user, *, course_id=None, class_id=None, student_id=None):
    role = role_for(user)
    courses = visible_courses(user)
    classes = visible_classes(user)

    if course_id:
        course = courses.filter(pk=course_id).first()
        if not course:
            raise PermissionDenied('无权查看该课程的学情数据')
        courses = courses.filter(pk=course.pk)
        classes = classes.filter(course_links__course=course).distinct()

    if class_id:
        learning_class = classes.filter(pk=class_id).first()
        if not learning_class:
            raise PermissionDenied('无权查看该班级的学情数据')
        classes = classes.filter(pk=learning_class.pk)
        courses = courses.filter(class_links__learning_class=learning_class).distinct()

    users = get_user_model().objects.select_related('account_profile')
    if role == 'student':
        students = users.filter(pk=user.pk)
        if student_id and student_id != user.pk:
            raise PermissionDenied('学生只能查看本人的学情数据')
    else:
        students = users.filter(
            account_profile__role=AccountProfile.Role.STUDENT,
            account_profile__status=AccountProfile.Status.ACTIVE,
            class_enrollments__learning_class__in=classes,
            class_enrollments__status=Enrollment.Status.ACTIVE,
        ).distinct()
        if student_id:
            if not students.filter(pk=student_id).exists():
                raise PermissionDenied('无权查看该学生的学情数据')
            students = students.filter(pk=student_id)

    return role, courses.distinct(), classes.distinct(), students.distinct()


def _latest_attempts(attempts):
    latest = {}
    ordered_attempts = sorted(
        attempts, key=lambda item: (item.practice_id, item.student_id, -item.attempt_number),
    )
    for attempt in ordered_attempts:
        latest.setdefault((attempt.practice_id, attempt.student_id), attempt)
    return list(latest.values())


def _build_personal_profile(student, *, course_ids, class_ids):
    published_results = list(EvaluationResult.objects.filter(
        student=student, is_published=True, composite_score__isnull=False,
        cycle__course_id__in=course_ids, cycle__learning_class_id__in=class_ids,
    ).select_related('cycle', 'cycle__course').order_by('-cycle__starts_at', '-id')[:12])
    published_results.reverse()
    cycle_ids = [item.cycle_id for item in published_results]
    peer_counts = {
        item['cycle_id']: item['count']
        for item in EvaluationSubmission.objects.filter(
            cycle_id__in=cycle_ids, student=student,
            source=EvaluationSubmission.Source.PEER, is_valid=True,
            status__in=(EvaluationSubmission.Status.SUBMITTED, EvaluationSubmission.Status.APPROVED),
        ).values('cycle_id').annotate(count=Count('id'))
    }
    evaluation_trend = [{
        'label': item.cycle.title,
        'occurred_at': (item.published_at or item.cycle.ends_at).isoformat(),
        'course_name': item.cycle.course.name,
        'composite': float(item.composite_score) if item.composite_score is not None else None,
        'teacher': float(item.teacher_score) if item.teacher_score is not None else None,
        'peer': float(item.peer_score) if item.peer_score is not None else None,
        'ai': float(item.ai_score) if item.ai_score is not None else None,
        'peer_received_count': peer_counts.get(item.cycle_id, 0),
    } for item in published_results]

    preview_tasks = list(PreviewTask.objects.filter(
        course_id__in=course_ids, learning_class_id__in=class_ids,
        status__in=(PreviewTask.Status.PUBLISHED, PreviewTask.Status.CLOSED),
    ).select_related('course').order_by('-created_at', '-id')[:100])
    preview_tasks.reverse()
    preview_records = list(PreviewRecord.objects.filter(
        task_id__in=[item.id for item in preview_tasks], student=student,
    ).select_related('task', 'task__course').order_by('task__created_at', 'id'))
    record_by_task = {item.task_id: item for item in preview_records}
    preview_trend = []
    completed_so_far = 0
    for index, task in enumerate(preview_tasks, start=1):
        record = record_by_task.get(task.id)
        if record and record.status == PreviewRecord.Status.COMPLETED:
            completed_so_far += 1
        preview_trend.append({
            'label': task.title,
            'occurred_at': (record.completed_at if record and record.completed_at else task.created_at).isoformat(),
            'course_name': task.course.name,
            'progress': record.progress if record else 0,
            'completion_rate': round(completed_so_far * 100 / index, 1),
            'duration_minutes': round(record.duration_seconds / 60, 1) if record else 0,
            'difficulty': record.difficulty if record else None,
        })
    preview_trend = preview_trend[-30:]

    campaigns = list(ChallengeCampaign.objects.filter(
        course_id__in=course_ids, learning_class_id__in=class_ids,
        status__in=(ChallengeCampaign.Status.PUBLISHED, ChallengeCampaign.Status.CLOSED),
    ).order_by('-created_at', '-id')[:50])
    level_counts = dict(ChallengeLevel.objects.filter(campaign_id__in={item.content_id for item in campaigns})
                        .order_by().values('campaign_id').annotate(total=Count('pk')).values_list('campaign_id', 'total'))
    attempts = ChallengeAttempt.objects.filter(
        publication__in=campaigns, student=student, class_at_submission_id__in=class_ids,
    )
    challenge_summary = attempts.order_by().values('publication_id', 'level_id').annotate(
        best_stars=Max('stars'), best_points=Max('points_earned'),
    ).aggregate(stars=Sum('best_stars'), points=Sum('best_points'))
    completed_levels = attempts.filter(passed=True).order_by().values('publication_id', 'level_id').distinct().count()
    challenge_attempts = list(attempts.select_related('level', 'publication').order_by('-submitted_at', '-id')[:200])
    challenge_attempts.reverse()
    cleared = set()
    best_by_level = {}
    if challenge_attempts:
        first = challenge_attempts[0]
        earlier = attempts.filter(Q(submitted_at__lt=first.submitted_at) | Q(submitted_at=first.submitted_at, id__lt=first.id))
        for row in earlier.order_by().values('publication_id', 'level_id').annotate(
            stars=Max('stars'), points=Max('points_earned'), cleared=Max('passed'),
        ):
            key = (row['publication_id'], row['level_id'])
            best_by_level[key] = (row['stars'], row['points'])
            if row['cleared']:
                cleared.add(key)
    cumulative_stars = sum(value[0] for value in best_by_level.values())
    cumulative_points = sum(value[1] for value in best_by_level.values())
    challenge_trend = []
    for item in challenge_attempts:
        key = (item.publication_id, item.level_id)
        previous_stars, previous_points = best_by_level.get(key, (0, 0))
        cumulative_stars += max(0, item.stars - previous_stars)
        cumulative_points += max(0, item.points_earned - previous_points)
        best_by_level[key] = (max(previous_stars, item.stars), max(previous_points, item.points_earned))
        if item.passed:
            cleared.add(key)
        challenge_trend.append({
            'label': item.level.title,
            'occurred_at': item.submitted_at.isoformat(),
            'campaign_title': item.publication.title,
            'percentage': float(item.percentage),
            'stars': item.stars,
            'cumulative_stars': cumulative_stars,
            'cumulative_points': cumulative_points,
            'completed_levels': len(cleared),
        })
    challenge_trend = challenge_trend[-30:]

    latest_result = published_results[-1] if published_results else None
    previous_result = published_results[-2] if len(published_results) > 1 else None
    latest_composite = float(latest_result.composite_score) if latest_result else None
    previous_composite = float(previous_result.composite_score) if previous_result else None
    peer_values = [float(item.peer_score) for item in published_results if item.peer_score is not None]
    preview_completed = sum(
        1 for item in preview_records if item.status == PreviewRecord.Status.COMPLETED
    )
    total_duration = sum(item.duration_seconds for item in preview_records)
    return {
        'student': {
            'id': student.id,
            'name': student.get_full_name() or student.get_username(),
            'student_number': getattr(student.account_profile, 'student_number', '') or '',
        },
        'summary': {
            'latest_composite_score': latest_composite,
            'composite_change': (
                round(latest_composite - previous_composite, 1)
                if latest_composite is not None and previous_composite is not None else None
            ),
            'evaluation_cycle_count': len(published_results),
            'peer_average': _average(peer_values) if peer_values else None,
            'peer_received_count': sum(peer_counts.values()),
            'preview_task_count': len(preview_tasks),
            'preview_completed_count': preview_completed,
            'preview_completion_rate': _percent(preview_completed, len(preview_tasks)),
            'preview_total_minutes': round(total_duration / 60, 1),
            'challenge_campaign_count': len(campaigns),
            'challenge_level_count': sum(level_counts.get(item.content_id, 0) for item in campaigns),
            'challenge_completed_levels': completed_levels,
            'challenge_stars': challenge_summary['stars'] or 0,
            'challenge_points': challenge_summary['points'] or 0,
        },
        'trends': {
            'evaluation': evaluation_trend,
            'prestudy': preview_trend,
            'challenge': challenge_trend,
            'peer': [{
                'label': item['label'], 'occurred_at': item['occurred_at'],
                'score': item['peer'], 'received_count': item['peer_received_count'],
            } for item in evaluation_trend if item['peer'] is not None],
        },
        'limits': {'evaluation_points': 12, 'activity_points': 30},
    }


def _add_class_activity_metrics(rows, *, course_ids, class_ids, student_classes):
    previews = dict(PreviewTask.objects.filter(
        course_id__in=course_ids, learning_class_id__in=class_ids,
        status__in=(PreviewTask.Status.PUBLISHED, PreviewTask.Status.CLOSED),
    ).values_list('pk', 'learning_class_id'))
    preview_counts = defaultdict(int)
    for preview_class in previews.values():
        preview_counts[preview_class] += 1
    preview_completed = defaultdict(int)
    for student_id, task_id in PreviewRecord.objects.filter(
        task_id__in=previews, student_id__in=student_classes, status=PreviewRecord.Status.COMPLETED,
    ).values_list('student_id', 'task_id'):
        if previews[task_id] in student_classes[student_id]:
            preview_completed[student_id] += 1

    campaigns = list(ChallengeCampaign.objects.filter(
        course_id__in=course_ids, learning_class_id__in=class_ids,
        status__in=(ChallengeCampaign.Status.PUBLISHED, ChallengeCampaign.Status.CLOSED),
    ).values('pk', 'learning_class_id', 'content_source_id'))
    content_ids = {item['content_source_id'] or item['pk'] for item in campaigns}
    level_counts = dict(ChallengeLevel.objects.filter(campaign_id__in=content_ids).order_by()
                        .values('campaign_id').annotate(total=Count('pk')).values_list('campaign_id', 'total'))
    challenge_counts = defaultdict(int)
    for campaign in campaigns:
        challenge_counts[campaign['learning_class_id']] += level_counts.get(
            campaign['content_source_id'] or campaign['pk'], 0,
        )
    challenge_scores = defaultdict(list)
    challenge_passed = defaultdict(int)
    records = best_attempts(ChallengeAttempt.objects.filter(
        publication_id__in=[item['pk'] for item in campaigns], student_id__in=student_classes,
    )).values('student_id', 'class_at_submission_id', 'publication__learning_class_id', 'percentage', 'passed')
    for record in records:
        student_id = record['student_id']
        class_id = record['class_at_submission_id']
        if class_id != record['publication__learning_class_id'] or class_id not in student_classes[student_id]:
            continue
        challenge_scores[student_id].append(record['percentage'])
        challenge_passed[student_id] += int(record['passed'])

    for row in rows:
        student_id = row['student_id']
        own_classes = student_classes[student_id]
        preview_total = sum(preview_counts[class_id] for class_id in own_classes)
        challenge_total = sum(challenge_counts[class_id] for class_id in own_classes)
        row.update({
            'preview_task_count': preview_total,
            'preview_completed_count': preview_completed[student_id],
            'preview_completion_rate': _percent(preview_completed[student_id], preview_total) if preview_total else None,
            'challenge_level_count': challenge_total,
            'challenge_completed_levels': challenge_passed[student_id],
            'challenge_average_score': _average(challenge_scores[student_id]) if challenge_scores[student_id] else None,
        })
        if preview_total and row['preview_completion_rate'] < 60:
            row['concerns'].append('预习完成率低于60%')
        if challenge_scores[student_id] and row['challenge_average_score'] < 60:
            row['concerns'].append('闯关最佳成绩均分低于60%')
        row['risk_count'] = len(row['concerns'])


def build_overview(user, *, course_id=None, class_id=None, student_id=None, include_roster=False):
    role, courses, classes, students = _validated_scope(
        user, course_id=course_id, class_id=class_id, student_id=student_id,
    )
    course_list = list(courses.prefetch_related('class_links').order_by('code'))
    course_ids = [course.id for course in course_list]
    class_names = dict(classes.values_list('id', 'name'))
    class_ids = list(class_names)
    student_list = list(students)
    student_ids = [student.id for student in student_list]

    active_enrollments = Enrollment.objects.filter(
        learning_class_id__in=class_ids,
        student_id__in=student_ids,
        status=Enrollment.Status.ACTIVE,
    ).values_list('learning_class_id', 'student_id')
    class_students = defaultdict(set)
    student_classes = defaultdict(set)
    for linked_class_id, linked_student_id in active_enrollments:
        class_students[linked_class_id].add(linked_student_id)
        student_classes[linked_student_id].add(linked_class_id)

    assignments = list(Assignment.objects.filter(
        course_id__in=course_ids,
        learning_class_id__in=class_ids,
        status__in=(Assignment.Status.PUBLISHED, Assignment.Status.CLOSED),
    ).select_related('course', 'learning_class'))
    assignment_ids = [item.id for item in assignments]
    submissions = list(Submission.objects.filter(
        assignment_id__in=assignment_ids, student_id__in=student_ids,
    ).select_related('student', 'assignment__course'))
    expected_homework = sum(len(class_students[item.learning_class_id]) for item in assignments)
    graded_submissions = [item for item in submissions if item.score is not None]

    practices = list(Practice.objects.filter(
        course_id__in=course_ids,
        learning_class_id__in=class_ids,
        status__in=(Practice.Status.PUBLISHED, Practice.Status.CLOSED),
    ).select_related('course', 'learning_class'))
    practice_ids = [item.id for item in practices]
    attempts_queryset = Attempt.objects.filter(
        practice_id__in=practice_ids, student_id__in=student_ids,
    ).select_related('student', 'practice__course')
    attempts = list(attempts_queryset)
    latest_attempts = _latest_attempts(attempts)
    expected_practices = sum(len(class_students[item.learning_class_id]) for item in practices)

    sessions = list(AttendanceSession.objects.filter(
        course_id__in=course_ids,
        learning_class_id__in=class_ids,
        status__in=(AttendanceSession.Status.OPEN, AttendanceSession.Status.CLOSED),
    ).select_related('course', 'learning_class'))
    session_ids = [item.id for item in sessions]
    attendance_records = list(AttendanceRecord.objects.filter(
        session_id__in=session_ids, student_id__in=student_ids,
    ).select_related('student', 'session__course'))
    expected_attendance = sum(
        len(class_students[item.learning_class_id]) for item in sessions
    )
    attendance_rollup = _attendance_rollup(
        records=attendance_records,
        expected_count=expected_attendance,
    )

    evaluations = list(StudentEvaluation.objects.filter(
        course_id__in=course_ids,
        learning_class_id__in=class_ids,
        student_id__in=student_ids,
    ).select_related('student', 'course'))
    evaluation_results = list(EvaluationResult.objects.filter(
        cycle__course_id__in=course_ids,
        cycle__learning_class_id__in=class_ids,
        student_id__in=student_ids,
        is_published=True,
        composite_score__isnull=False,
    ).select_related('student', 'cycle', 'cycle__course'))
    evaluation_scores = (
        [float(item.composite_score) for item in evaluation_results]
        if evaluation_results else
        [_normalize(item.score, item.max_score_snapshot) for item in evaluations]
    )

    homework_score = _average(
        _normalize(item.score, item.assignment.max_score) for item in graded_submissions
    )
    practice_score = _average(item.percentage for item in latest_attempts)
    passed_latest = sum(1 for item in latest_attempts if item.passed)

    summary = {
        'student_count': len(student_ids),
        'course_count': len(course_ids),
        'homework_completion_rate': _percent(len(submissions), expected_homework),
        'practice_pass_rate': _percent(passed_latest, len(latest_attempts)),
        'attendance_rate': attendance_rollup['attendance_rate'],
        'evaluation_average': _average(evaluation_scores),
    }

    modules = {
        'homework': {
            'task_count': len(assignments),
            'expected_count': expected_homework,
            'submitted_count': len(submissions),
            'graded_count': len(graded_submissions),
            'completion_rate': summary['homework_completion_rate'],
            'average_score': homework_score,
        },
        'practice': {
            'task_count': len(practices),
            'expected_count': expected_practices,
            'participation_count': len(latest_attempts),
            'attempt_count': len(attempts),
            'passed_count': passed_latest,
            'completion_rate': _percent(len(latest_attempts), expected_practices),
            'pass_rate': summary['practice_pass_rate'],
            'average_score': practice_score,
        },
        'attendance': {
            'session_count': len(sessions),
            'record_count': attendance_rollup['record_count'],
            'present_count': attendance_rollup['present_count'],
            'late_count': attendance_rollup['late_count'],
            'leave_count': attendance_rollup['leave_count'],
            'absent_count': attendance_rollup['absent_count'],
            'attendance_rate': summary['attendance_rate'],
        },
        'evaluation': {
            'record_count': len(evaluation_results) if evaluation_results else len(evaluations),
            'average_score': summary['evaluation_average'],
        },
    }

    course_breakdown = []
    for course in course_list:
        course_assignments = [item for item in assignments if item.course_id == course.id]
        course_assignment_ids = {item.id for item in course_assignments}
        course_expected_homework = sum(
            len(class_students[item.learning_class_id]) for item in course_assignments
        )
        course_submissions = [
            item for item in submissions if item.assignment_id in course_assignment_ids
        ]
        course_practice_ids = {item.id for item in practices if item.course_id == course.id}
        course_attempts = [item for item in latest_attempts if item.practice_id in course_practice_ids]
        course_sessions = [item for item in sessions if item.course_id == course.id]
        course_records = [item for item in attendance_records if item.session.course_id == course.id]
        course_attendance = _attendance_rollup(
            records=course_records,
            expected_count=sum(
                len(class_students[item.learning_class_id]) for item in course_sessions
            ),
        )
        course_results = [item for item in evaluation_results if item.cycle.course_id == course.id]
        course_evaluations = [item for item in evaluations if item.course_id == course.id]
        linked_student_ids = set()
        for link in course.class_links.filter(learning_class_id__in=class_ids):
            linked_student_ids.update(class_students[link.learning_class_id])
        course_breakdown.append({
            'course_id': course.id,
            'course_code': course.code,
            'course_name': course.name,
            'student_count': len(linked_student_ids),
            'homework_expected_count': course_expected_homework,
            'practice_participation_count': len(course_attempts),
            'attendance_record_count': course_attendance['denominator'],
            'evaluation_record_count': len(course_results) if course_results else len(course_evaluations),
            'homework_completion_rate': _percent(len(course_submissions), course_expected_homework),
            'practice_pass_rate': _percent(
                sum(1 for item in course_attempts if item.passed), len(course_attempts),
            ),
            'attendance_rate': course_attendance['attendance_rate'],
            'evaluation_average': (
                _average(float(item.composite_score) for item in course_results)
                if course_results else _average(
                    _normalize(item.score, item.max_score_snapshot) for item in course_evaluations
                )
            ),
        })

    submissions_by_student = defaultdict(list)
    attempts_by_student = defaultdict(list)
    attendance_by_student = defaultdict(list)
    evaluations_by_student = defaultdict(list)
    evaluation_results_by_student = defaultdict(list)
    for item in submissions:
        submissions_by_student[item.student_id].append(item)
    for item in latest_attempts:
        attempts_by_student[item.student_id].append(item)
    for item in attendance_records:
        attendance_by_student[item.student_id].append(item)
    for item in evaluations:
        evaluations_by_student[item.student_id].append(item)
    for item in evaluation_results:
        evaluation_results_by_student[item.student_id].append(item)

    student_metrics = []
    for student in student_list:
        eligible_assignments = [
            item for item in assignments if item.learning_class_id in student_classes[student.id]
        ]
        eligible_practices = [
            item for item in practices if item.learning_class_id in student_classes[student.id]
        ]
        eligible_assignment_ids = {item.pk for item in eligible_assignments}
        eligible_practice_ids = {item.pk for item in eligible_practices}
        student_submissions = [item for item in submissions_by_student[student.id] if item.assignment_id in eligible_assignment_ids]
        student_attempts = [item for item in attempts_by_student[student.id] if item.practice_id in eligible_practice_ids]
        eligible_sessions = [
            item for item in sessions if item.learning_class_id in student_classes[student.id]
        ]
        eligible_session_ids = {item.pk for item in eligible_sessions}
        student_attendance = [item for item in attendance_by_student[student.id] if item.session_id in eligible_session_ids]
        student_attendance_rollup = _attendance_rollup(
            records=student_attendance,
            expected_count=len(eligible_sessions),
        )
        student_results = [
            item for item in evaluation_results_by_student[student.id]
            if item.cycle.learning_class_id in student_classes[student.id]
        ]
        student_evaluations = [
            item for item in evaluations_by_student[student.id]
            if item.learning_class_id in student_classes[student.id]
        ]
        metrics = {
            'student_id': student.id,
            'student_name': student.get_full_name() or student.get_username(),
            'student_number': getattr(student.account_profile, 'student_number', '') or '',
            'class_names': [class_names[class_id] for class_id in sorted(student_classes[student.id])],
            'practice_average_score': _average(item.percentage for item in student_attempts) if student_attempts else None,
            'homework_task_count': len(eligible_assignments),
            'practice_task_count': len(eligible_practices),
            'attendance_record_count': student_attendance_rollup['denominator'],
            'evaluation_record_count': (
                len(student_results) if student_results else len(student_evaluations)
            ),
            'homework_completion_rate': _percent(len(student_submissions), len(eligible_assignments)),
            'practice_pass_rate': _percent(
                sum(1 for item in student_attempts if item.passed), len(student_attempts),
            ),
            'attendance_rate': student_attendance_rollup['attendance_rate'],
            'evaluation_average': (
                _average(
                    float(item.composite_score)
                    for item in student_results
                ) if student_results else _average(
                    _normalize(item.score, item.max_score_snapshot)
                    for item in student_evaluations
                )
            ),
        }
        risk_checks = (
            (metrics['homework_task_count'] > 0, metrics['homework_completion_rate']),
            (metrics['practice_task_count'] > 0, metrics['practice_pass_rate']),
            (metrics['attendance_record_count'] > 0, metrics['attendance_rate']),
        )
        metrics['risk_count'] = sum(
            1 for has_data, rate in risk_checks if has_data and rate < 60
        )
        student_metrics.append(metrics)

    if include_roster:
        for metrics in student_metrics:
            metrics['concerns'] = [
                label for count, value, label in (
                    (metrics['homework_task_count'], metrics['homework_completion_rate'], '作业完成率低于60%'),
                    (metrics['practice_task_count'], metrics['practice_pass_rate'], '练习通过率低于60%'),
                    (metrics['attendance_record_count'], metrics['attendance_rate'], '出勤率低于60%'),
                ) if count and value < 60
            ]
            for metric, count in (
                ('homework_completion_rate', 'homework_task_count'), ('practice_pass_rate', 'practice_task_count'),
                ('attendance_rate', 'attendance_record_count'), ('evaluation_average', 'evaluation_record_count'),
            ):
                if not metrics[count]:
                    metrics[metric] = None
        _add_class_activity_metrics(
            student_metrics, course_ids=course_ids, class_ids=class_ids, student_classes=student_classes,
        )
        return student_metrics

    attention_students = []
    if role in ('admin', 'teacher'):
        attention_students = sorted(
            (item for item in student_metrics if item['risk_count']),
            key=lambda item: (-item['risk_count'], item['attendance_rate'], item['student_name']),
        )[:10]

    recommendations = []
    if role == 'student' and student_metrics:
        metrics = student_metrics[0]
        has_learning_data = any((
            metrics['homework_task_count'], metrics['practice_task_count'],
            metrics['attendance_record_count'], metrics['evaluation_record_count'],
        ))
        if metrics['homework_task_count'] and metrics['homework_completion_rate'] < 80:
            recommendations.append('优先完成尚未提交的作业，保持学习任务连续性。')
        if metrics['practice_task_count'] and metrics['practice_pass_rate'] < 70:
            recommendations.append('复习错题对应知识点后再次挑战练习。')
        if metrics['attendance_record_count'] and metrics['attendance_rate'] < 90:
            recommendations.append('关注课堂时间与签到状态，避免迟到或缺勤。')
        if not has_learning_data:
            recommendations.append('暂无足够学习数据，完成课程任务后将生成个性化建议。')
        elif not recommendations:
            recommendations.append('当前学习节奏稳定，继续保持并及时复盘薄弱知识点。')

    activities = []
    for item in submissions:
        activities.append({
            'type': 'homework', 'occurred_at': item.updated_at,
            'title': f'提交作业：{item.assignment.title}',
            'detail': item.assignment.course.name,
            'student_name': item.student.get_full_name() or item.student.get_username(),
        })
    for item in attempts:
        activities.append({
            'type': 'practice', 'occurred_at': item.submitted_at,
            'title': f'完成练习：{item.practice.title}',
            'detail': f'{item.percentage}% · {"已通过" if item.passed else "未通过"}',
            'student_name': item.student.get_full_name() or item.student.get_username(),
        })
    for item in attendance_records:
        activities.append({
            'type': 'attendance', 'occurred_at': item.updated_at,
            'title': f'考勤：{item.session.title}',
            'detail': item.get_status_display(),
            'student_name': item.student.get_full_name() or item.student.get_username(),
        })
    for item in evaluations:
        if evaluation_results:
            break
        activities.append({
            'type': 'evaluation', 'occurred_at': item.updated_at,
            'title': f'收到评价：{item.dimension_name}',
            'detail': f'{item.course.name} · {item.period}',
            'student_name': item.student.get_full_name() or item.student.get_username(),
        })
    for item in evaluation_results:
        activities.append({
            'type': 'evaluation', 'occurred_at': item.published_at or item.updated_at,
            'title': f'收到综合评价：{item.cycle.title}',
            'detail': f'{item.cycle.course.name} · {item.composite_score}分',
            'student_name': item.student.get_full_name() or item.student.get_username(),
        })
    recent_activity = sorted(
        activities, key=lambda item: item['occurred_at'], reverse=True,
    )[:12]
    for item in recent_activity:
        item['occurred_at'] = item['occurred_at'].isoformat()

    personal_profile = (
        _build_personal_profile(student_list[0], course_ids=course_ids, class_ids=class_ids)
        if len(student_list) == 1 and (role == 'student' or student_id) else None
    )

    return {
        'role': role,
        'generated_at': timezone.now().isoformat(),
        'filters': {
            'course_id': course_id,
            'class_id': class_id,
            'student_id': student_id,
        },
        'summary': summary,
        'modules': modules,
        'course_breakdown': course_breakdown,
        'attention_students': attention_students,
        'recommendations': recommendations,
        'recent_activity': recent_activity,
        'personal_profile': personal_profile,
    }
