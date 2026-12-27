import io
import re
import tokenize
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

from django.db import transaction
from django.utils import timezone

from badges.services import award_badge
from .code_executor import (
    CodeExecutionError,
    CodeExecutorBusy,
    SandboxUnavailable,
    execute_python_cases,
)
from .datasets import load_question_datasets
from .models import Attempt, Practice, ProgrammingDataset, Question


def _normalized_text(value, *, case_sensitive=False):
    text = ' '.join(str(value).strip().split())
    return text if case_sensitive else text.casefold()


def _normalized_output(value):
    # Judge the result, not harmless presentation differences. Keep meaningful
    # leading/interior whitespace, but ignore line-ending style, trailing spaces
    # on each line, and extra blank lines at the end.
    lines = str(value).replace('\r\n', '\n').replace('\r', '\n').split('\n')
    normalized = [line.rstrip() for line in lines]
    while normalized and not normalized[-1]:
        normalized.pop()
    return '\n'.join(normalized)


def _grade_standard_question(question, raw_answer):
    if question.question_type == Question.Type.MULTIPLE_CHOICE:
        if not isinstance(raw_answer, list):
            answer = []
        else:
            answer = [str(item) for item in raw_answer]
        expected = question.answer_config.get('accepted_answers', [])
        correct = len(answer) == len(expected) and set(answer) == set(expected)
        display_correct = expected
    elif question.question_type in {Question.Type.FILL_BLANK, Question.Type.SHORT_ANSWER}:
        config = question.answer_config
        expected = config.get('accepted_answers', [])
        if config.get('strict_code', False):
            answer = str(raw_answer or '')
            correct = answer in expected
        else:
            answer = str(raw_answer or '').strip()
            case_sensitive = bool(config.get('case_sensitive', False))
            normalized = _normalized_text(answer, case_sensitive=case_sensitive)
            correct = normalized in {
                _normalized_text(item, case_sensitive=case_sensitive) for item in expected
            }
        display_correct = expected
    else:
        # Choice and true/false answers must exactly match the option text saved by the teacher.
        answer = str(raw_answer or '')
        correct = answer == question.correct_answer
        display_correct = question.correct_answer
    awarded = question.points if correct else Decimal('0')
    return answer, correct, awarded, {
        'correct_answer': display_correct,
        'test_results': [],
    }


_NUMBER = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')


def _outputs_match(actual, expected, config):
    """Compare normalized lines, keeping whitespace and numeric tolerance independent."""
    if config.get('ignore_case'):
        actual, expected = actual.casefold(), expected.casefold()
    if config.get('collapse_whitespace'):
        actual, expected = (
            '\n'.join(' '.join(line.split()) for line in text.split('\n'))
            for text in (actual, expected)
        )
    if actual == expected:
        return True
    if not config.get('float_tolerance'):
        return False
    tolerance = Decimal(str(config['float_tolerance']))
    left, right = (re.split(r'([^\S\n]+|\n)', text) for text in (actual, expected))
    if len(left) != len(right):
        return False
    with localcontext() as ctx:
        for a, b in zip(left, right):
            if a == b:
                continue
            if not (_NUMBER.fullmatch(a) and _NUMBER.fullmatch(b)):
                return False
            try:
                x, y = Decimal(a), Decimal(b)
                if max(abs(x.adjusted()), abs(y.adjusted())) > 10000:
                    return False
                ctx.prec = max(len(a), len(b)) + abs(x.adjusted() - y.adjusted()) + 2
                if abs(x - y) > tolerance:
                    return False
            except InvalidOperation:
                return False
    return True


_IGNORED_TOKEN_TYPES = {
    tokenize.COMMENT,
    tokenize.NL,
    tokenize.NEWLINE,
    tokenize.ENCODING,
    tokenize.ENDMARKER,
}


def _code_signature(source):
    normalized = str(source or '').replace('\r\n', '\n').replace('\r', '\n').strip()
    if not normalized:
        return ()
    try:
        return tuple(
            (tok.type, tok.string)
            for tok in tokenize.generate_tokens(io.StringIO(normalized).readline)
            if tok.type not in _IGNORED_TOKEN_TYPES
        )
    except (tokenize.TokenError, IndentationError):
        return (normalized,)


def _is_unchanged_from_starter(source, starter_code):
    starter = str(starter_code or '')
    if not starter.strip():
        return False
    return _code_signature(source) == _code_signature(starter)


def _question_datasets(question):
    qid = getattr(question, 'pk', None)
    if not qid:
        return []
    model_name = type(question).__name__
    if model_name == 'Question':
        return load_question_datasets(ProgrammingDataset.OwnerType.PRACTICE, qid)
    if model_name == 'ChallengeQuestion':
        return load_question_datasets(ProgrammingDataset.OwnerType.CHALLENGE, qid)
    return []


def _grade_programming_question(question, raw_answer, *, preview=False, datasets=None):
    source = str(raw_answer or '')
    if not source.strip():
        return source, False, Decimal('0'), {'correct_answer': '', 'test_results': []}
    cases = list(question.test_cases) or [{'input': '', 'expected_output': '', 'is_hidden': False}]
    starter_code = getattr(question, 'starter_code', '')
    if not preview and _is_unchanged_from_starter(source, starter_code):
        return source, False, Decimal('0'), {
            'correct_answer': '',
            'test_results': [{
                'index': 1,
                'passed': False,
                'hidden': False,
                'input': '',
                'expected_output': '',
                'actual_output': '',
                'error': '请先完成初始代码模板中的任务后再提交，不能直接提交未修改的初始模板。',
            }],
            'passed_tests': 0,
            'total_tests': len(cases),
        }
    active_datasets = _question_datasets(question) if datasets is None else datasets
    results = []
    passed = 0
    try:
        kwargs = {'source': source, 'cases': [{'input': str(case.get('input', ''))} for case in cases]}
        if active_datasets:
            kwargs['datasets'] = active_datasets
        execution_results = execute_python_cases(**kwargs)
    except CodeExecutionError as exc:
        execution_results = [
            {'stdout': '', 'stderr': str(exc)} for _case in cases
        ]
    for index, (case, result) in enumerate(
        zip(cases, execution_results, strict=True), start=1,
    ):
        hidden = bool(case.get('is_hidden', False))
        actual = _normalized_output(result['stdout'])
        expected = _normalized_output(case.get('expected_output', ''))
        if expected:
            ok = not result['stderr'] and _outputs_match(
                actual, expected, getattr(question, 'answer_config', {}),
            )
        else:
            # 未配置期望输出（或未添加测试用例）时，运行无报错且产生非空标准输出即视为通过。
            ok = not result['stderr'] and bool(actual)
        error_text = result['stderr']
        passed += int(ok)
        item = {'index': index, 'passed': ok, 'hidden': hidden}
        if not hidden or preview:
            item.update({
                'input': str(case.get('input', '')),
                'expected_output': expected,
                'actual_output': actual,
                'error': error_text,
            })
            if result.get('error_line'):
                item['error_line'] = result['error_line']
        results.append(item)
    ratio = Decimal(passed) / Decimal(len(cases))
    awarded = (question.points * ratio).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return source, passed == len(cases), awarded, {
        'correct_answer': '',
        'test_results': results,
        'passed_tests': passed,
        'total_tests': len(cases),
    }


def grade_question_set(*, questions, answers):
    if not questions:
        raise ValueError('尚未配置题目')
    known_ids = {str(question.pk) for question in questions}
    if set(answers) - known_ids:
        raise ValueError('作答中包含无效题目')

    score = Decimal('0')
    total_score = sum((question.points for question in questions), Decimal('0'))
    details = []
    normalized_answers = {}
    for question in questions:
        raw_answer = answers.get(str(question.pk), '')
        if question.question_type == 'programming':
            answer, correct, awarded, extra = _grade_programming_question(question, raw_answer)
        else:
            answer, correct, awarded, extra = _grade_standard_question(question, raw_answer)
        normalized_answers[str(question.pk)] = answer
        score += awarded
        details.append({
            'question_id': question.pk,
            'question_type': question.question_type,
            'prompt': question.prompt,
            'answer': answer,
            'correct': correct,
            'points': str(question.points),
            'awarded': str(awarded),
            'explanation': question.explanation,
            **extra,
        })

    percentage = (
        score * Decimal('100') / total_score
    ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return normalized_answers, details, score, total_score, percentage


def grade_attempt(*, practice, student, answers, job=None):
    questions = list(practice.questions.order_by('order', 'id'))
    if job:
        job.check_revision(questions)
    normalized_answers, details, score, total_score, percentage = grade_question_set(
        questions=questions, answers=answers,
    )
    with transaction.atomic():
        current_practice = Practice.objects.select_for_update().get(pk=practice.pk)
        if current_practice.status != Practice.Status.PUBLISHED:
            raise ValueError('练习当前不可作答')
        submitted = job.created_at if job else timezone.now()
        if current_practice.due_at and current_practice.due_at <= submitted:
            raise ValueError('练习已超过截止时间')
        if job:
            from .selectors import visible_practices
            if not visible_practices(student).filter(pk=practice.pk).exists():
                raise ValueError('当前已不属于该班级')
            job.check_revision(current_practice.questions.order_by('order', 'id').only('id', 'updated_at'))
        previous_attempts = Attempt.objects.select_for_update().filter(
            practice=current_practice, student=student,
        )
        if previous_attempts.filter(passed=True).exists():
            raise ValueError('该练习已经通过，无需重复作答')
        attempt_number = previous_attempts.count() + 1
        attempt = Attempt.objects.create(
            practice=current_practice,
            student=student,
            attempt_number=attempt_number,
            answers=normalized_answers,
            result_details=details,
            score=score,
            total_score=total_score,
            percentage=percentage,
            passed=percentage >= current_practice.pass_score,
        )
        programming_details = [
            item for item in details if item['question_type'] == Question.Type.PROGRAMMING
        ]
        if attempt.passed and programming_details and all(item['correct'] for item in programming_details):
            award_badge(
                code='coding_helper', student=student, course=current_practice.course,
                learning_class=current_practice.learning_class,
                knowledge_point=current_practice.knowledge_point,
                source_type='practice', source_id=attempt.pk,
                source_label=f'完成编程练习：{current_practice.title}',
                evidence={'practice_id': current_practice.pk, 'attempt_id': attempt.pk,
                          'percentage': str(attempt.percentage)},
                award_date=timezone.localdate(attempt.submitted_at),
            )
        if job:
            job.complete(attempt)
        return attempt


__all__ = [
    'CodeExecutorBusy', 'SandboxUnavailable', 'grade_attempt', 'grade_question_set',
]
