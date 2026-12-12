import re
import tempfile
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.db.models import Max
from django.http import FileResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.utils import get_column_letter
from rest_framework.views import APIView

from accounts.services import role_for
from classes.models import Enrollment, LearningClass
from core.api import error
from courses.models import Course
from courses.selectors import manageable_courses
from practice.models import Attempt as PracticeAttempt, Practice
from .models import ChallengeAttempt, ChallengeCampaign
from .rewards import best_rewards
from .selectors import best_attempts, best_challenge_records, manageable_campaigns, student_search
from .serializers import ChallengeHistoryFilterSerializer


def safe_cell(sheet, value):
    if isinstance(value, str):
        cell = WriteOnlyCell(sheet, value=ILLEGAL_CHARACTERS_RE.sub('', value))
        cell.data_type = 's'
        return cell
    return value


def append(sheet, values):
    sheet.append([safe_cell(sheet, value) for value in values])


def local_time(value):
    return timezone.localtime(value).strftime('%Y-%m-%d %H:%M:%S') if value else ''


def workbook_response(workbook, filename):
    output = tempfile.TemporaryFile()
    try:
        workbook.save(output)
        output.seek(0)
    except Exception:
        output.close()
        raise
    filename = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', filename)
    return FileResponse(
        output, as_attachment=True, filename=filename,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


def student_fields(student):
    profile = getattr(student, 'account_profile', None)
    return (getattr(profile, 'student_number', None) or '', student.get_full_name() or student.get_username())


def answer_text(answer):
    if isinstance(answer, list):
        return '\n'.join(map(str, answer))
    return '' if answer is None else str(answer)


def recorded_score(value):
    try:
        score = Decimal(str(value))
    except InvalidOperation:
        return None
    return score if score.is_finite() else None


def create_score_sheet(workbook, label, headers, widths):
    sheet = workbook.create_sheet(label)
    sheet.freeze_panes = 'D2'
    for column, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    append(sheet, headers)
    return sheet


def unsubmitted_score_rows(campaign, filters, submitted):
    if filters.get('class_id') == 0:
        return
    publications = campaign.task_publications().exclude(status=ChallengeCampaign.Status.DRAFT)
    if 'class_id' in filters:
        publications = publications.filter(learning_class_id=filters['class_id'])
    enrollments = Enrollment.objects.filter(
        learning_class_id__in=publications.values('learning_class_id'), status=Enrollment.Status.ACTIVE,
    ).select_related('student__account_profile').order_by('student__account_profile__student_number', 'student_id')
    if filters.get('student'):
        enrollments = enrollments.filter(student_search(filters['student']))
    by_class = defaultdict(list)
    for enrollment in enrollments:
        by_class[enrollment.learning_class_id].append(enrollment)
    for publication in publications.select_related('learning_class', 'content_source').prefetch_related('levels', 'content_source__levels'):
        levels = (publication.content_source or publication).levels.all()
        for level in levels:
            if 'level' in filters and filters['level'] != level.order:
                continue
            for enrollment in by_class[publication.learning_class_id]:
                if (publication.pk, level.pk, enrollment.student_id) not in submitted:
                    yield (publication.learning_class.name, *student_fields(enrollment.student), level.order, level.title)


class ChallengeBestResultsExportView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request, campaign_id):
        campaign = manageable_campaigns(request.user).filter(pk=campaign_id).first()
        if not campaign:
            return error(request, 'not_found', '闯关任务不存在或无权导出', status=404)
        serializer = ChallengeHistoryFilterSerializer(data=request.query_params)
        if not serializer.is_valid():
            return error(request, 'invalid_request', '请检查闯关筛选条件', details=serializer.errors)
        filters = serializer.validated_data
        records = best_challenge_records(campaign, filters).order_by(
            'class_at_submission__name', 'level__order', 'student__account_profile__student_number', 'pk',
        )
        workbook = Workbook(write_only=True)
        summary = create_score_sheet(workbook, '最佳成绩', [
            '班级', '学号', '姓名', '关卡序号', '关卡', '最佳尝试', '得分', '满分', '得分率（%）',
            '通关状态', '星级', '积分', '提交时间（北京时间）',
        ], [17, 17, 17, 12, 26, 12, 12, 12, 14, 14, 9, 10, 24])
        details = create_score_sheet(workbook, '最佳作答明细', [
            '班级', '学号', '姓名', '关卡序号', '关卡', '最佳尝试', '题目编号', '题型', '题目', '学生作答',
            '参考答案', '题目得分', '题目满分', '判定', '测试通过数', '测试总数', '解析',
        ], [17, 17, 17, 12, 26, 12, 12, 16, 36, 48, 33, 12, 12, 14, 13, 12, 38])
        submitted = set()
        for attempt in records.iterator(chunk_size=100):
            class_name = attempt.class_at_submission.name if attempt.class_at_submission else '待核对'
            row = (class_name, *student_fields(attempt.student), attempt.level.order, attempt.level.title, attempt.attempt_number)
            append(summary, (*row, attempt.score, attempt.total_score, attempt.percentage,
                             '已通关' if attempt.passed else '未通关', attempt.stars, attempt.points_earned, local_time(attempt.submitted_at)))
            if attempt.class_at_submission_id is not None:
                submitted.add((attempt.publication_id, attempt.level_id, attempt.student_id))
            answers = attempt.answers or {}
            details_by_question = {str(detail.get('question_id', '')): detail for detail in attempt.result_details or []}
            for question_id in dict.fromkeys((*details_by_question, *answers)):
                detail = details_by_question.get(question_id, {})
                correct = detail.get('correct')
                judgement = {True: '正确', False: '未完全通过'}.get(correct, '')
                append(details, (
                    *row, question_id, detail.get('question_type', ''), detail.get('prompt', ''),
                    answer_text(detail.get('answer', answers.get(question_id))), answer_text(detail.get('correct_answer')),
                    recorded_score(detail.get('awarded')), recorded_score(detail.get('points')), judgement,
                    detail.get('passed_tests'), detail.get('total_tests'), detail.get('explanation', ''),
                ))
        for row in unsubmitted_score_rows(campaign, filters, submitted):
            append(summary, (*row, None, None, None, None, '未作答', None, None, None))
        suffix = f'-第{filters["level"]}关' if 'level' in filters else ''
        return workbook_response(workbook, f'{campaign.title}{suffix}-最佳成绩-{timezone.localdate():%Y%m%d}.xlsx')


class LearningActivityExportView(APIView):
    allowed_roles = {'admin', 'teacher'}

    def get(self, request):
        try:
            class_id = int(request.query_params.get('class_id', ''))
            course_id = int(request.query_params.get('course_id', ''))
        except (TypeError, ValueError):
            return error(request, 'invalid_request', '请选择课程和班级', status=400)
        course = manageable_courses(request.user).filter(pk=course_id).first()
        learning_class = LearningClass.objects.filter(
            pk=class_id,
        ).first() if course else None
        if not course or not learning_class:
            return error(request, 'not_found', '课程或班级不存在，或无权导出', status=404)
        if not course.class_links.filter(learning_class=learning_class).exists():
            return error(request, 'not_found', '课程或班级不存在，或无权导出', status=404)

        enrollments = list(Enrollment.objects.filter(
            learning_class=learning_class, status=Enrollment.Status.ACTIVE,
        ).select_related('student', 'student__account_profile').order_by('student__account_profile__student_number'))
        student_ids = [item.student_id for item in enrollments]
        practices = list(Practice.objects.filter(course=course, learning_class=learning_class).order_by('id'))
        practice_ids = [item.id for item in practices]
        practice_attempts = list(PracticeAttempt.objects.filter(
            practice_id__in=practice_ids, student_id__in=student_ids,
        ).select_related('practice', 'student', 'student__account_profile').order_by('student_id', 'practice_id', 'attempt_number'))
        campaigns = list(ChallengeCampaign.objects.filter(
            course=course, learning_class=learning_class,
        ).select_related('content_source').prefetch_related('levels', 'content_source__levels').order_by('id'))
        levels_by_publication = {item.pk: list((item.content_source or item).levels.all()) for item in campaigns}
        challenge_submissions = ChallengeAttempt.objects.filter(
            publication__in=campaigns, class_at_submission=learning_class,
        )
        challenge_attempts = list(best_attempts(challenge_submissions).select_related(
            'level', 'publication', 'student', 'student__account_profile',
        ).order_by('student_id', 'publication_id', 'level_id'))
        last_challenge_times = dict(challenge_submissions.filter(student_id__in=student_ids).order_by().values(
            'student_id',
        ).annotate(latest=Max('submitted_at')).values_list('student_id', 'latest'))

        practice_by_student = defaultdict(list)
        challenge_by_student = defaultdict(list)
        for attempt in practice_attempts:
            practice_by_student[attempt.student_id].append(attempt)
        for attempt in challenge_attempts:
            challenge_by_student[attempt.student_id].append(attempt)

        workbook = Workbook(write_only=True)
        summary = workbook.create_sheet('全班汇总')
        append(summary, [
            '学号', '姓名', '练习总数', '已参与练习', '已通过练习', '练习尝试次数', '最佳成绩均值',
            '编程题通过数', '编程题作答数', '错题数', '闯关总关数', '已通关数', '累计星星',
            '累计积分', '闯关状态', '最后学习时间',
        ])
        total_levels = sum(map(len, levels_by_publication.values()))
        for enrollment in enrollments:
            student = enrollment.student
            own_practice = practice_by_student[student.id]
            grouped = defaultdict(list)
            programming_total = programming_passed = wrong_count = 0
            for attempt in own_practice:
                grouped[attempt.practice_id].append(attempt)
                for detail in attempt.result_details:
                    if detail.get('question_type') == 'programming':
                        programming_total += 1
                        programming_passed += int(bool(detail.get('correct')))
                    wrong_count += int(not bool(detail.get('correct')))
            best_scores = [max(item.percentage for item in items) for items in grouped.values()]
            practice_average = round(sum(float(item) for item in best_scores) / len(best_scores), 2) if best_scores else 0
            own_challenge = challenge_by_student[student.id]
            passed_levels = {(item.publication_id, item.level_id) for item in own_challenge if item.passed}
            last_times = [item.submitted_at for item in own_practice]
            if student.id in last_challenge_times:
                last_times.append(last_challenge_times[student.id])
            append(summary, [
                student.account_profile.student_number,
                student.get_full_name() or student.username,
                len(practices), len(grouped),
                len({item.practice_id for item in own_practice if item.passed}), len(own_practice),
                practice_average, programming_passed, programming_total, wrong_count,
                total_levels, len(passed_levels), best_rewards(own_challenge)['stars'],
                best_rewards(own_challenge)['points'],
                '已完成' if total_levels and len(passed_levels) == total_levels else ('进行中' if own_challenge else '未开始'),
                local_time(max(last_times)) if last_times else '',
            ])

        detail_sheet = workbook.create_sheet('练习明细')
        append(detail_sheet, ['学号', '姓名', '练习', '第几次', '得分', '总分', '百分比', '是否通过', '提交时间'])
        for item in practice_attempts:
            append(detail_sheet, [
                item.student.account_profile.student_number, item.student.get_full_name() or item.student.username,
                item.practice.title, item.attempt_number, item.score, item.total_score, item.percentage,
                '是' if item.passed else '否', local_time(item.submitted_at),
            ])

        wrong_sheet = workbook.create_sheet('错题与编程题')
        append(wrong_sheet, ['学号', '姓名', '练习', '题型', '题目', '是否正确', '通过用例', '用例总数', '提交时间'])
        for item in practice_attempts:
            for question in item.result_details:
                if question.get('correct') and question.get('question_type') != 'programming':
                    continue
                append(wrong_sheet, [
                    item.student.account_profile.student_number, item.student.get_full_name() or item.student.username,
                    item.practice.title, question.get('question_type', ''), question.get('prompt', ''),
                    '是' if question.get('correct') else '否', question.get('passed_tests', ''),
                    question.get('total_tests', ''), local_time(item.submitted_at),
                ])

        progress_sheet = workbook.create_sheet('闯关进度')
        append(progress_sheet, ['学号', '姓名', '闯关主题', '总关数', '已通关数', '星星', '积分', '状态'])
        for enrollment in enrollments:
            student = enrollment.student
            for campaign in campaigns:
                levels = levels_by_publication[campaign.pk]
                own = [item for item in challenge_by_student[student.id] if item.publication_id == campaign.id]
                passed = {item.level_id for item in own if item.passed}
                append(progress_sheet, [
                    student.account_profile.student_number, student.get_full_name() or student.username,
                    campaign.title, len(levels), len(passed), best_rewards(own)['stars'],
                    best_rewards(own)['points'],
                    '已完成' if levels and len(passed) == len(levels) else ('进行中' if own else '未开始'),
                ])

        attempt_sheet = workbook.create_sheet('闯关记录')
        append(attempt_sheet, ['学号', '姓名', '闯关主题', '关卡', '最佳尝试', '得分', '满分', '得分率（%）', '是否通关', '星星', '积分', '提交时间'])
        for item in challenge_attempts:
            append(attempt_sheet, [
                *student_fields(item.student), item.publication.title, item.level.title, item.attempt_number,
                item.score, item.total_score, item.percentage,
                '是' if item.passed else '否', item.stars, item.points_earned, local_time(item.submitted_at),
            ])

        filename = f'{learning_class.name}-{course.name}-学习活动数据-{timezone.localdate():%Y%m%d}.xlsx'
        return workbook_response(workbook, filename)
