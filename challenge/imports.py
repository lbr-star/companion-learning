"""闯关题目批量导入：解析（.xlsx / .md）、校验、模板生成与事务化草稿落库。"""

from __future__ import annotations

import io
import re
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.db import transaction
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException
from rest_framework import serializers

from courses.models import CourseClass, KnowledgePoint
from courses.selectors import manageable_courses
from practice.serializers import validate_question_payload
from .models import ChallengeCampaign, ChallengeLevel, ChallengeQuestion

MAX_IMPORT_FILE_SIZE = 2 * 1024 * 1024
MAX_IMPORT_LEVELS = 20
MAX_IMPORT_QUESTIONS_PER_LEVEL = 50
MAX_IMPORT_TOTAL_QUESTIONS = 200

QUESTION_TYPE_ALIASES = {
    'single_choice': 'single_choice',
    '单选': 'single_choice',
    '单选题': 'single_choice',
    'multiple_choice': 'multiple_choice',
    '多选': 'multiple_choice',
    '多选题': 'multiple_choice',
    'true_false': 'true_false',
    '判断': 'true_false',
    '判断题': 'true_false',
    'fill_blank': 'fill_blank',
    '填空': 'fill_blank',
    '填空题': 'fill_blank',
    'short_answer': 'short_answer',
    '简答': 'short_answer',
    '简答题': 'short_answer',
    'programming': 'programming',
    '编程': 'programming',
    '编程题': 'programming',
    'python编程题': 'programming',
    'python 编程题': 'programming',
}

TRUE_VALUES = {'1', 'true', 'yes', 'y', '是', '对', '正确', '√', 't'}
FALSE_VALUES = {'0', 'false', 'no', 'n', '否', '错', '错误', '×', 'f', ''}


def _parse_bool(value, *, default=False):
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in TRUE_VALUES:
        return True
    if text in FALSE_VALUES:
        return False
    return default


def _cell_str(value, *, preserve_whitespace=False):
    if value is None:
        return ''
    if isinstance(value, bool):
        return '是' if value else '否'
    if isinstance(value, float) and value.is_integer():
        text = str(int(value))
    else:
        text = str(value)
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    return text if preserve_whitespace else text.strip()


def _parse_int(value, default):
    if value is None or str(value).strip() == '':
        return default
    try:
        return int(Decimal(str(value).strip()))
    except (InvalidOperation, ValueError):
        return default


def _parse_decimal_str(value, default):
    if value is None or str(value).strip() == '':
        return default
    text = str(value).strip()
    try:
        parsed = Decimal(text)
    except InvalidOperation:
        return text
    return f'{parsed.quantize(Decimal("0.01"))}'


def _normalize_question_type(raw):
    key = re.sub(r'\s+', ' ', str(raw or '').strip()).lower()
    if key in QUESTION_TYPE_ALIASES:
        return QUESTION_TYPE_ALIASES[key]
    compact = key.replace(' ', '')
    return QUESTION_TYPE_ALIASES.get(compact, str(raw or '').strip())


def _normalize_true_false(raw):
    text = str(raw or '').strip()
    low = text.lower()
    if low in {'正确', '对', 'true', 't', '是', '√', '1'}:
        return '正确'
    if low in {'错误', '错', 'false', 'f', '否', '×', '0'}:
        return '错误'
    return text


def _resolve_option_token(token, options):
    text = str(token or '').strip()
    if not text or not options:
        return text
    if text in options:
        return text
    # 支持用 A-H 字母指代选项（仅在精确文本不匹配时映射）
    upper = text.upper()
    if len(upper) == 1 and 'A' <= upper <= 'H':
        idx = ord(upper) - ord('A')
        if 0 <= idx < len(options):
            return options[idx]
    return text


def _split_multi_answers(raw, options):
    if isinstance(raw, list):
        items = [str(item).strip() for item in raw if str(item).strip()]
    else:
        text = str(raw or '').replace('\r\n', '\n').strip()
        if not text:
            return []
        if '\n' in text:
            items = [line.strip() for line in text.split('\n') if line.strip()]
        elif any(sep in text for sep in ('、', ',', '，', ';', '；', '|')):
            items = [part.strip() for part in re.split(r'[、,，;；|]+', text) if part.strip()]
        elif options and re.fullmatch(r'[A-Ha-h]{2,8}', text):
            items = list(text.upper())
        else:
            items = [text]
    return [_resolve_option_token(item, options) for item in items]


def _parse_output_rules(raw):
    if isinstance(raw, dict):
        return dict(raw)
    text = str(raw or '').strip()
    if not text:
        return {}
    rules = {}
    for token in re.split(r'[;；,，\n]+', text):
        part = token.strip()
        if not part:
            continue
        low = part.lower()
        if any(k in low for k in ('忽略大小写', 'ignore_case', '不区分大小写')):
            rules['ignore_case'] = True
        elif any(k in low for k in ('合并空白', '合并行内空白', '灵活空格', 'collapse_whitespace')):
            rules['collapse_whitespace'] = True
        else:
            match = re.search(r'(?:浮点误差|绝对误差|误差|float_tolerance)\s*[=≤<=:]\s*([^\s]+)', part, re.I)
            if match:
                rules['float_tolerance'] = match.group(1).strip()
    return rules


def _make_question_dict(
    *, order, question_type, prompt, points='10.00', options=None,
    correct_answer='', accepted_answers=None, strict_code=False, case_sensitive=False,
    starter_code='', output_rules=None, test_cases=None, explanation='', source_ref='',
):
    qtype = _normalize_question_type(question_type)
    opts = [str(o).strip() for o in (options or []) if str(o).strip()]
    answer_config = {}
    resolved_correct = ''
    resolved_cases = list(test_cases or [])
    resolved_starter = ''
    programming_language = ''

    if qtype == 'true_false':
        opts = ['正确', '错误']
        resolved_correct = _normalize_true_false(correct_answer)
    elif qtype == 'single_choice':
        resolved_correct = _resolve_option_token(correct_answer, opts)
    elif qtype == 'multiple_choice':
        raw_multi = accepted_answers if accepted_answers is not None else correct_answer
        answer_config = {'accepted_answers': _split_multi_answers(raw_multi, opts)}
    elif qtype in {'fill_blank', 'short_answer'}:
        if strict_code:
            if isinstance(accepted_answers, list) and accepted_answers:
                code_ans = str(accepted_answers[0])
            else:
                code_ans = str(correct_answer or '')
            answer_config = {
                'accepted_answers': [code_ans] if code_ans.strip() else [],
                'case_sensitive': True,
                'strict_code': True,
            }
        else:
            if isinstance(accepted_answers, list):
                cleaned = [str(a).strip() for a in accepted_answers if str(a).strip()]
            else:
                text = str(correct_answer or '').replace('\r\n', '\n')
                cleaned = [line.strip() for line in text.split('\n') if line.strip()]
            answer_config = {
                'accepted_answers': cleaned,
                'case_sensitive': bool(case_sensitive),
                'strict_code': False,
            }
    elif qtype == 'programming':
        programming_language = 'python'
        resolved_starter = str(starter_code or '')
        answer_config = _parse_output_rules(output_rules)
        opts = []
    else:
        resolved_correct = str(correct_answer or '').strip()

    return {
        'order': order,
        'question_type': qtype,
        'prompt': str(prompt or '').strip(),
        'points': _parse_decimal_str(points, '10.00'),
        'options': opts,
        'correct_answer': resolved_correct,
        'answer_config': answer_config,
        'test_cases': resolved_cases,
        'programming_language': programming_language,
        'starter_code': resolved_starter,
        'explanation': str(explanation or '').strip(),
        'source_ref': source_ref,
    }


# ---------------------------------------------------------------------------
# Excel (.xlsx) Parser
# ---------------------------------------------------------------------------

XLSX_CAMPAIGN_SHEETS = ('闯关信息', '基本信息', '主题信息', 'campaign')
XLSX_LEVEL_SHEETS = ('关卡配置', '关卡列表', '关卡', 'levels')
XLSX_QUESTION_SHEETS = ('题目列表', '题目明细', '题目', 'questions')
XLSX_CASE_SHEETS = ('编程测试用例', '测试用例', 'test_cases', 'cases')

CAMPAIGN_KEY_ALIASES = {
    'title': ('闯关主题', '标题', '主题名称', '主题', 'title'),
    'story': ('情境说明', '故事情境', '说明', 'story'),
    'knowledge_point_code': ('三级知识点编码', '知识点编码', '知识点', 'knowledge_point_code'),
    'two_star_score': ('二星分数', '二星线', 'two_star_score'),
    'three_star_score': ('三星分数', '三星线', 'three_star_score'),
}

LEVEL_HEADER_ALIASES = {
    'order': ('关卡顺序', '关卡序号', '关卡号', '关卡', '顺序', 'order'),
    'title': ('关卡名称', '关卡名', '名称', '标题', 'title'),
    'story': ('关卡说明', '说明', 'story'),
    'pass_score': ('通关分数', '及格分', '及格线', 'pass_score'),
    'points_reward': ('满星积分', '积分奖励', '积分', 'points_reward'),
}

QUESTION_HEADER_ALIASES = {
    'level_order': ('关卡顺序', '关卡序号', '关卡号', '所属关卡', '关卡', 'level_order'),
    'order': ('题号', '题目顺序', '排序', '序号', 'order'),
    'question_type': ('题型', '题目类型', '类型', 'question_type'),
    'points': ('分值', '分数', 'points'),
    'prompt': ('题干', '题目', '题目内容', 'prompt'),
    'options': ('选项', '选项列表', 'options'),
    'correct_answer': ('正确答案', '参考答案', '答案', 'correct_answer'),
    'strict_code': ('严格代码格式', '代码片段格式', 'strict_code'),
    'case_sensitive': ('区分大小写', '区分英文大小写', 'case_sensitive'),
    'starter_code': (
        '学生初始代码框架', '学生初始代码框架（学生可见，勿填答案）',
        '初始代码模板', '初始代码', 'starter_code',
    ),
    'output_rules': ('编程判分规则', '判分规则', '输出判分规则', 'output_rules'),
    'test_input': ('标准输入', '测试输入', 'input'),
    'test_expected': ('期望输出', '测试输出', 'expected_output'),
    'test_hidden': ('是否隐藏', '隐藏用例', 'is_hidden'),
    'explanation': ('答案解析', '解析', 'explanation'),
}

CASE_HEADER_ALIASES = {
    'level_order': ('关卡顺序', '关卡序号', '关卡号', '所属关卡', '关卡', 'level_order'),
    'question_order': ('题号', '题目序号', '题目顺序', '所属题号', 'question_order', 'order'),
    'input': ('标准输入', '输入', 'input'),
    'expected_output': ('期望输出', '输出', 'expected_output'),
    'is_hidden': ('是否隐藏', '隐藏用例', '隐藏', 'is_hidden'),
}


def _find_sheet(workbook, candidates):
    by_lower = {name.strip().lower(): name for name in workbook.sheetnames}
    for candidate in candidates:
        matched = by_lower.get(candidate.lower())
        if matched:
            return workbook[matched]
    return None


def _match_headers(header_row, aliases):
    lookup = {}
    option_cols = {}
    for idx, cell in enumerate(header_row):
        if cell is None:
            continue
        raw = str(cell).strip()
        if not raw:
            continue
        low = raw.lower()
        # 去除括号里的补充说明方便匹配表头
        stripped = re.sub(r'[（(].*?[)）]', '', low).strip()
        lookup.setdefault(low, idx)
        if stripped:
            lookup.setdefault(stripped, idx)
        opt_match = re.fullmatch(r'(?:选项|option)\s*([a-h])', stripped)
        if opt_match:
            option_cols[opt_match.group(1).upper()] = idx
    mapping = {}
    for field, names in aliases.items():
        for name in names:
            key = name.lower()
            if key in lookup:
                mapping[field] = lookup[key]
                break
    return mapping, option_cols


def _parse_xlsx_challenge(uploaded_file, fallback_title):
    try:
        workbook = load_workbook(uploaded_file, read_only=True, data_only=True)
    except (zipfile.BadZipFile, InvalidFileException, OSError, ValueError) as exc:
        raise ValueError('Excel 文件损坏或不是有效的 .xlsx 格式，请使用模板文件') from exc

    parse_warnings = []
    try:
        campaign = {
            'title': '',
            'story': '',
            'knowledge_point_code': '',
            'two_star_score': '75.00',
            'three_star_score': '90.00',
        }

        info_sheet = _find_sheet(workbook, XLSX_CAMPAIGN_SHEETS)
        if info_sheet is not None:
            key_lookup = {
                alias.lower(): field
                for field, aliases in CAMPAIGN_KEY_ALIASES.items()
                for alias in aliases
            }
            for row in info_sheet.iter_rows(values_only=True):
                if not row or row[0] is None:
                    continue
                raw_key = re.sub(r'[（(].*?[)）]', '', str(row[0]).strip()).strip().lower()
                field = key_lookup.get(raw_key)
                if field and len(row) > 1:
                    val = _cell_str(row[1])
                    if field in {'two_star_score', 'three_star_score'}:
                        campaign[field] = _parse_decimal_str(val, campaign[field])
                    elif val:
                        campaign[field] = val

        levels_by_order = {}
        level_sheet = _find_sheet(workbook, XLSX_LEVEL_SHEETS)
        if level_sheet is not None:
            rows = list(level_sheet.iter_rows(values_only=True))
            if rows:
                header_map, _ = _match_headers(rows[0], LEVEL_HEADER_ALIASES)
                next_order = 1
                for row_num, values in enumerate(rows[1:], start=2):
                    if not any(v not in (None, '') for v in values):
                        continue
                    def lval(field):
                        idx = header_map.get(field)
                        return values[idx] if idx is not None and idx < len(values) else None

                    order = _parse_int(lval('order'), next_order)
                    next_order = max(next_order, order) + 1
                    levels_by_order[order] = {
                        'order': order,
                        'title': _cell_str(lval('title')) or f'第 {order} 关',
                        'story': _cell_str(lval('story')),
                        'pass_score': _parse_decimal_str(lval('pass_score'), '60.00'),
                        'points_reward': _parse_int(lval('points_reward'), 100),
                        'questions': [],
                        'source_ref': f'{level_sheet.title} 第 {row_num} 行',
                    }

        question_sheet = _find_sheet(workbook, XLSX_QUESTION_SHEETS)
        if question_sheet is None:
            if len(workbook.sheetnames) == 1:
                question_sheet = workbook.active
            else:
                raise ValueError('未找到「题目列表」工作表，请下载标准 Excel 模板后填写')

        q_rows = list(question_sheet.iter_rows(values_only=True))
        if not q_rows:
            raise ValueError('「题目列表」工作表为空')
        q_map, option_cols = _match_headers(q_rows[0], QUESTION_HEADER_ALIASES)
        if 'prompt' not in q_map or 'question_type' not in q_map:
            raise ValueError('「题目列表」缺少必需列：题型、题干（请参考导入模板表头）')

        questions_by_key = {}
        per_level_seq = {}
        for row_num, values in enumerate(q_rows[1:], start=2):
            if not any(v not in (None, '') for v in values):
                continue

            def qval(field, preserve=False):
                idx = q_map.get(field)
                raw = values[idx] if idx is not None and idx < len(values) else None
                return _cell_str(raw, preserve_whitespace=preserve)

            level_order = _parse_int(qval('level_order'), 1)
            if level_order not in levels_by_order:
                levels_by_order[level_order] = {
                    'order': level_order,
                    'title': f'第 {level_order} 关',
                    'story': '',
                    'pass_score': '60.00',
                    'points_reward': 100,
                    'questions': [],
                    'source_ref': f'{question_sheet.title} 第 {row_num} 行',
                }
            seq = per_level_seq.get(level_order, 0) + 1
            q_order = _parse_int(qval('order'), seq)
            per_level_seq[level_order] = max(seq, q_order)

            options = []
            raw_opts = qval('options')
            if raw_opts:
                options = [line.strip() for line in raw_opts.split('\n') if line.strip()]
            elif option_cols:
                for letter in sorted(option_cols):
                    idx = option_cols[letter]
                    if idx < len(values):
                        text = _cell_str(values[idx])
                        if text:
                            options.append(text)

            strict_code = _parse_bool(qval('strict_code'))
            case_sensitive = _parse_bool(qval('case_sensitive'))
            raw_answer = qval('correct_answer', preserve=strict_code)

            inline_cases = []
            t_in = qval('test_input', preserve=True)
            t_out = qval('test_expected', preserve=True)
            t_hid = _parse_bool(qval('test_hidden'))
            if t_in != '' or t_out != '':
                inline_cases.append({'input': t_in, 'expected_output': t_out, 'is_hidden': t_hid})

            question = _make_question_dict(
                order=q_order,
                question_type=qval('question_type'),
                prompt=qval('prompt', preserve=True).strip(),
                points=qval('points') or '10.00',
                options=options,
                correct_answer=raw_answer,
                strict_code=strict_code,
                case_sensitive=case_sensitive,
                starter_code=qval('starter_code', preserve=True),
                output_rules=qval('output_rules'),
                test_cases=inline_cases,
                explanation=qval('explanation', preserve=True).strip(),
                source_ref=f'{question_sheet.title} 第 {row_num} 行',
            )
            levels_by_order[level_order]['questions'].append(question)
            questions_by_key[(level_order, q_order)] = question

        case_sheet = _find_sheet(workbook, XLSX_CASE_SHEETS)
        if case_sheet is not None:
            c_rows = list(case_sheet.iter_rows(values_only=True))
            if c_rows:
                c_map, _ = _match_headers(c_rows[0], CASE_HEADER_ALIASES)
                for row_num, values in enumerate(c_rows[1:], start=2):
                    if not any(v not in (None, '') for v in values):
                        continue

                    def cval(field, preserve=False):
                        idx = c_map.get(field)
                        raw = values[idx] if idx is not None and idx < len(values) else None
                        return _cell_str(raw, preserve_whitespace=preserve)

                    l_order = _parse_int(cval('level_order'), 1)
                    q_order = _parse_int(cval('question_order'), 0)
                    target = questions_by_key.get((l_order, q_order))
                    if not target:
                        parse_warnings.append({
                            'scope': 'campaign',
                            'location': f'{case_sheet.title} 第 {row_num} 行',
                            'message': f'未找到对应的第 {l_order} 关第 {q_order} 题，该测试用例已跳过',
                        })
                        continue
                    if target['question_type'] != 'programming':
                        parse_warnings.append({
                            'scope': 'campaign',
                            'location': f'{case_sheet.title} 第 {row_num} 行',
                            'message': f'第 {l_order} 关第 {q_order} 题不是编程题，该测试用例已跳过',
                        })
                        continue
                    target['test_cases'].append({
                        'input': cval('input', preserve=True),
                        'expected_output': cval('expected_output', preserve=True),
                        'is_hidden': _parse_bool(cval('is_hidden')),
                    })
    finally:
        workbook.close()

    if not campaign['title'] and fallback_title:
        campaign['title'] = fallback_title
        parse_warnings.append({
            'scope': 'campaign',
            'location': '闯关信息',
            'message': f'文件未填写闯关主题，已默认使用文件名「{fallback_title}」，请在下方确认或修改',
        })

    levels = [levels_by_order[key] for key in sorted(levels_by_order)]
    return {'campaign': campaign, 'levels': levels}, parse_warnings


# ---------------------------------------------------------------------------
# Markdown (.md) Parser
# ---------------------------------------------------------------------------

_MD_H1 = re.compile(r'^#\s+(?:(?:闯关|主题)\s*[：:]\s*)?(.+?)\s*$')
_MD_H2 = re.compile(r'^##\s+(?:(?:第\s*(\d+)\s*关|关卡\s*(\d+))\s*[：:.\-、]?\s*)?(.*?)\s*$')
_MD_H3 = re.compile(
    r'^###\s+(?:题目\s*(\d+)|第\s*(\d+)\s*题|(\d+)\s*[.、])?\s*'
    r'(?:[\[【]\s*([^\]】]+?)\s*[\]】])?\s*'
    r'(?:[(（]\s*([0-9]+(?:\.[0-9]+)?)\s*分?\s*[)）])?\s*(.*?)\s*$'
)
_MD_KEY = re.compile(r'^(?:[-*]\s+)?([^：:]+?)\s*[：:]\s*(.*)$')
_MD_CASE_KEY = re.compile(
    r'^(?:测试)?用例\s*(\d+)\s*(?:[\[【](隐藏)[\]】])?\s*(输入|标准输入|期望输出|输出|隐藏|是否隐藏)$'
)
_MD_FENCE = re.compile(r'^(\s*)(`{3,}|~{3,})')

_QUESTION_DIRECTIVE_KEYS = {
    '题型', '题目类型', '分值', '分数', '选项', '选项列表',
    '答案', '正确答案', '参考答案', '严格代码格式', '代码片段格式',
    '区分大小写', '区分英文大小写', '学生初始代码框架', '初始代码模板', '初始代码',
    '判分规则', '编程判分规则', '输出判分规则', '解析', '答案解析',
}


def _strip_key_parens(key):
    return re.sub(r'[（(].*?[)）]', '', key).strip()


def _parse_markdown_challenge(uploaded_file, fallback_title):
    try:
        text = uploaded_file.read().decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValueError('Markdown 文件必须使用 UTF-8 编码') from exc

    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    campaign = {
        'title': '',
        'story': '',
        'knowledge_point_code': '',
        'two_star_score': '75.00',
        'three_star_score': '90.00',
    }
    levels = []
    parse_warnings = []

    current_level = None
    current_q = None
    # block_mode: None | 'prompt' | 'options' | 'answer' | 'starter_code' | 'explanation' | ('case_in', n) | ('case_out', n)
    block_mode = None
    in_fence = False
    in_comment = False
    fence_char = ''
    fence_indent = 0
    fence_lines = []

    def ensure_level(line_no):
        nonlocal current_level
        if current_level is None:
            current_level = {
                'order': 1,
                'title': '第 1 关',
                'story': '',
                'pass_score': '60.00',
                'points_reward': 100,
                'questions': [],
                'source_ref': f'第 {line_no} 行',
            }
            levels.append(current_level)
        return current_level

    def flush_question():
        nonlocal current_q
        if current_q is None:
            return
        cases = []
        for idx in sorted(current_q['cases_map']):
            c = current_q['cases_map'][idx]
            cases.append({
                'input': c.get('input', ''),
                'expected_output': c.get('expected_output', ''),
                'is_hidden': bool(c.get('is_hidden', False)),
            })
        prompt_text = '\n'.join(current_q['prompt_lines']).strip()
        explanation_text = '\n'.join(current_q['explanation_lines']).strip()
        answer_val = current_q['answer_list'] if current_q['answer_list'] else current_q['answer_text']
        q_dict = _make_question_dict(
            order=current_q['order'],
            question_type=current_q['question_type'],
            prompt=prompt_text,
            points=current_q['points'],
            options=current_q['options'],
            correct_answer=answer_val if isinstance(answer_val, str) else '',
            accepted_answers=answer_val if isinstance(answer_val, list) else None,
            strict_code=current_q['strict_code'],
            case_sensitive=current_q['case_sensitive'],
            starter_code=current_q['starter_code'],
            output_rules=current_q['output_rules'],
            test_cases=cases,
            explanation=explanation_text,
            source_ref=current_q['source_ref'],
        )
        current_q['level']['questions'].append(q_dict)
        current_q = None

    def apply_fenced_content(content):
        if current_q is None:
            return
        if block_mode == 'prompt':
            current_q['prompt_lines'].append(f'```\n{content}\n```')
        elif block_mode == 'starter_code':
            current_q['starter_code'] = content
        elif block_mode == 'answer':
            current_q['answer_text'] = content
        elif block_mode == 'explanation':
            current_q['explanation_lines'].append(content)
        elif block_mode == 'options':
            current_q['options'].extend([line.strip() for line in content.split('\n') if line.strip()])
        elif isinstance(block_mode, tuple):
            kind, case_no = block_mode
            slot = current_q['cases_map'].setdefault(case_no, {})
            slot[kind] = content

    for line_no, raw_line in enumerate(lines, start=1):
        # 跳过 HTML 注释（单行或多行模板说明注释）
        if not in_fence:
            if in_comment:
                if '-->' in raw_line:
                    in_comment = False
                continue
            if raw_line.strip().startswith('<!--'):
                if '-->' not in raw_line:
                    in_comment = True
                continue

        fence_match = _MD_FENCE.match(raw_line)
        if fence_match:
            if not in_fence:
                in_fence = True
                fence_indent = len(fence_match.group(1))
                fence_char = fence_match.group(2)[0]
                fence_lines = []
                continue
            elif fence_match.group(2)[0] == fence_char and raw_line.strip() == fence_match.group(2):
                in_fence = False
                dedented = []
                for fl in fence_lines:
                    if fence_indent and fl.startswith(' ' * fence_indent):
                        dedented.append(fl[fence_indent:])
                    else:
                        dedented.append(fl)
                apply_fenced_content('\n'.join(dedented))
                fence_lines = []
                continue

        if in_fence:
            fence_lines.append(raw_line)
            continue

        stripped = raw_line.strip()

        # Heading 1: Campaign
        if raw_line.startswith('# ') and not raw_line.startswith('##'):
            flush_question()
            block_mode = None
            m = _MD_H1.match(raw_line)
            if m and not campaign['title']:
                campaign['title'] = m.group(1).strip()
            continue

        # Heading 2: Level
        if raw_line.startswith('## ') and not raw_line.startswith('###'):
            flush_question()
            block_mode = None
            m = _MD_H2.match(raw_line)
            if m:
                raw_num = m.group(1) or m.group(2)
                order = int(raw_num) if raw_num else (len(levels) + 1)
                title = m.group(3).strip() or f'第 {order} 关'
                current_level = {
                    'order': order,
                    'title': title,
                    'story': '',
                    'pass_score': '60.00',
                    'points_reward': 100,
                    'questions': [],
                    'source_ref': f'第 {line_no} 行',
                }
                levels.append(current_level)
            continue

        # Heading 3: Question
        if raw_line.startswith('### '):
            flush_question()
            lvl = ensure_level(line_no)
            m = _MD_H3.match(raw_line)
            q_num = (m.group(1) or m.group(2) or m.group(3)) if m else None
            q_order = int(q_num) if q_num else (len(lvl['questions']) + 1)
            q_type = (m.group(4) or '').strip() if m else ''
            q_points = (m.group(5) or '10.00').strip() if m else '10.00'
            trailing = (m.group(6) or '').strip() if m else ''
            current_q = {
                'level': lvl,
                'order': q_order,
                'question_type': q_type,
                'points': q_points,
                'prompt_lines': [trailing] if trailing else [],
                'options': [],
                'answer_text': '',
                'answer_list': [],
                'strict_code': False,
                'case_sensitive': False,
                'starter_code': '',
                'output_rules': '',
                'cases_map': {},
                'explanation_lines': [],
                'source_ref': f'第 {line_no} 行',
            }
            block_mode = 'prompt'
            continue

        # Campaign metadata before any level/question
        if current_level is None and current_q is None:
            km = _MD_KEY.match(stripped)
            if km:
                key = _strip_key_parens(km.group(1)).lower()
                val = km.group(2).strip()
                if key in {'闯关主题', '标题', '主题'}:
                    campaign['title'] = val
                elif key in {'情境说明', '故事情境', '说明'}:
                    campaign['story'] = val
                elif key in {'三级知识点编码', '知识点编码', '知识点'}:
                    campaign['knowledge_point_code'] = val
                elif key in {'二星分数', '二星线'}:
                    campaign['two_star_score'] = _parse_decimal_str(val, '75.00')
                elif key in {'三星分数', '三星线'}:
                    campaign['three_star_score'] = _parse_decimal_str(val, '90.00')
            continue

        # Level metadata before first question in level
        if current_q is None and current_level is not None:
            km = _MD_KEY.match(stripped)
            if km:
                key = _strip_key_parens(km.group(1)).lower()
                val = km.group(2).strip()
                if key in {'关卡说明', '说明'}:
                    current_level['story'] = val
                elif key in {'通关分数', '及格分', '及格线'}:
                    current_level['pass_score'] = _parse_decimal_str(val, '60.00')
                elif key in {'满星积分', '积分奖励', '积分'}:
                    current_level['points_reward'] = _parse_int(val, 100)
            continue

        # Inside a Question
        if current_q is not None:
            # Indented list items belong to current list block (options or multi-answers)
            if re.match(r'^\s{2,}[-*]\s+', raw_line) and block_mode in {'options', 'answer'}:
                item = re.sub(r'^\s+[-*]\s+', '', raw_line).strip()
                if item:
                    if block_mode == 'options':
                        current_q['options'].append(item)
                    else:
                        current_q['answer_list'].append(item)
                continue

            km = _MD_KEY.match(stripped)
            if km:
                raw_key = _strip_key_parens(km.group(1))
                val = km.group(2).strip()
                case_match = _MD_CASE_KEY.match(raw_key)
                if case_match:
                    case_no = int(case_match.group(1))
                    is_hid_tag = bool(case_match.group(2))
                    kind_label = case_match.group(3)
                    slot = current_q['cases_map'].setdefault(case_no, {})
                    if is_hid_tag:
                        slot['is_hidden'] = True
                    if kind_label in {'输入', '标准输入'}:
                        block_mode = ('input', case_no)
                        if val:
                            slot['input'] = val
                    elif kind_label in {'期望输出', '输出'}:
                        block_mode = ('expected_output', case_no)
                        if val:
                            slot['expected_output'] = val
                    else:
                        slot['is_hidden'] = _parse_bool(val, default=True)
                        block_mode = None
                    continue

                if raw_key in _QUESTION_DIRECTIVE_KEYS:
                    if raw_key in {'题型', '题目类型'}:
                        current_q['question_type'] = val
                        block_mode = None
                    elif raw_key in {'分值', '分数'}:
                        current_q['points'] = re.sub(r'分$', '', val).strip() or '10.00'
                        block_mode = None
                    elif raw_key in {'选项', '选项列表'}:
                        block_mode = 'options'
                        if val:
                            current_q['options'].extend(
                                [p.strip() for p in re.split(r'[|｜]+', val) if p.strip()]
                            )
                    elif raw_key in {'答案', '正确答案', '参考答案'}:
                        block_mode = 'answer'
                        if val:
                            current_q['answer_text'] = val
                    elif raw_key in {'严格代码格式', '代码片段格式'}:
                        current_q['strict_code'] = _parse_bool(val)
                        block_mode = None
                    elif raw_key in {'区分大小写', '区分英文大小写'}:
                        current_q['case_sensitive'] = _parse_bool(val)
                        block_mode = None
                    elif raw_key in {'学生初始代码框架', '初始代码模板', '初始代码'}:
                        block_mode = 'starter_code'
                        if val:
                            current_q['starter_code'] = val
                    elif raw_key in {'判分规则', '编程判分规则', '输出判分规则'}:
                        current_q['output_rules'] = val
                        block_mode = None
                    elif raw_key in {'解析', '答案解析'}:
                        block_mode = 'explanation'
                        if val:
                            current_q['explanation_lines'].append(val)
                    continue

            if block_mode == 'prompt':
                if stripped or current_q['prompt_lines']:
                    current_q['prompt_lines'].append(raw_line)
            elif block_mode == 'explanation' and stripped:
                current_q['explanation_lines'].append(raw_line)
            elif block_mode == 'options' and stripped.startswith(('- ', '* ')):
                current_q['options'].append(stripped[2:].strip())
            elif block_mode == 'answer' and stripped.startswith(('- ', '* ')):
                current_q['answer_list'].append(stripped[2:].strip())

    flush_question()

    if not campaign['title'] and fallback_title:
        campaign['title'] = fallback_title
        parse_warnings.append({
            'scope': 'campaign',
            'location': '闯关信息',
            'message': f'文件未填写闯关主题，已默认使用文件名「{fallback_title}」，请在下方确认或修改',
        })

    if not levels:
        raise ValueError('未在 Markdown 文件中解析到任何关卡或题目，请先下载标准 Markdown 模板对照格式')

    return {'campaign': campaign, 'levels': levels}, parse_warnings


def parse_challenge_file(uploaded_file):
    if uploaded_file.size > MAX_IMPORT_FILE_SIZE:
        raise ValueError('导入文件不能超过 2 MB')
    path = Path(uploaded_file.name or '')
    suffix = path.suffix.lower()
    fallback_title = path.stem.strip()[:160]
    if suffix == '.xlsx':
        return _parse_xlsx_challenge(uploaded_file, fallback_title)
    if suffix in {'.md', '.markdown'}:
        return _parse_markdown_challenge(uploaded_file, fallback_title)
    raise ValueError('仅支持 .xlsx 和 .md 格式的导入文件')


# ---------------------------------------------------------------------------
# Unified Validation & Atomic Persistence
# ---------------------------------------------------------------------------

def _flatten_serializer_errors(detail):
    messages = []
    if isinstance(detail, dict):
        for field, value in detail.items():
            for msg in _flatten_serializer_errors(value):
                messages.append((str(field), msg))
    elif isinstance(detail, list):
        for item in detail:
            if isinstance(item, (dict, list)):
                messages.extend(_flatten_serializer_errors(item))
            else:
                messages.append(('', str(item)))
    else:
        messages.append(('', str(detail)))
    return messages


def validate_challenge_draft(raw_draft, user, *, initial_warnings=None):
    errors = []
    warnings = list(initial_warnings or [])

    if not isinstance(raw_draft, dict):
        return {
            'draft': {'campaign': {}, 'levels': []},
            'summary': {
                'level_count': 0, 'question_count': 0, 'programming_count': 0,
                'error_count': 1, 'warning_count': len(warnings),
            },
            'errors': [{'scope': 'campaign', 'location': '文件结构', 'field': 'draft', 'message': '导入数据格式不正确'}],
            'warnings': warnings,
            'can_confirm': False,
        }

    raw_campaign = raw_draft.get('campaign') if isinstance(raw_draft.get('campaign'), dict) else {}
    raw_levels = raw_draft.get('levels') if isinstance(raw_draft.get('levels'), list) else []

    course_id = _parse_int(raw_campaign.get('course'), 0)
    class_id = _parse_int(raw_campaign.get('learning_class'), 0)
    kp_id = _parse_int(raw_campaign.get('knowledge_point'), 0)
    kp_code = str(raw_campaign.get('knowledge_point_code') or '').strip()
    title = str(raw_campaign.get('title') or '').strip()
    story = str(raw_campaign.get('story') or '').strip()
    two_star_raw = str(raw_campaign.get('two_star_score') or '75.00').strip()
    three_star_raw = str(raw_campaign.get('three_star_score') or '90.00').strip()

    course = None
    if course_id:
        course = manageable_courses(user).filter(pk=course_id).first()
        if not course:
            errors.append({
                'scope': 'campaign', 'location': '基本信息', 'field': 'course',
                'message': '所选课程不存在或无权管理',
            })
    else:
        errors.append({
            'scope': 'campaign', 'location': '基本信息', 'field': 'course',
            'message': '请选择所属课程',
        })

    learning_class = None
    if class_id and course:
        binding = CourseClass.objects.select_related('learning_class').filter(
            course=course, learning_class_id=class_id, learning_class__is_active=True,
        ).first()
        if binding:
            learning_class = binding.learning_class
        else:
            errors.append({
                'scope': 'campaign', 'location': '基本信息', 'field': 'learning_class',
                'message': '所选班级未绑定到该课程或已停用',
            })
    elif not class_id:
        errors.append({
            'scope': 'campaign', 'location': '基本信息', 'field': 'learning_class',
            'message': '请选择所属班级',
        })

    knowledge_point = None
    if course:
        if kp_id:
            knowledge_point = KnowledgePoint.objects.filter(pk=kp_id, course=course).first()
            if not knowledge_point:
                errors.append({
                    'scope': 'campaign', 'location': '基本信息', 'field': 'knowledge_point',
                    'message': '所选知识点不属于当前课程',
                })
        elif kp_code:
            knowledge_point = KnowledgePoint.objects.filter(
                course=course, code=kp_code, is_published=True,
            ).first()
            if knowledge_point:
                kp_id = knowledge_point.pk
            else:
                warnings.append({
                    'scope': 'campaign', 'location': '基本信息',
                    'message': f'未在当前课程中找到已发布的知识点编码「{kp_code}」，可在此手动补选（保存草稿不强制，发布前必选）',
                })
        if not knowledge_point:
            warnings.append({
                'scope': 'campaign', 'location': '基本信息',
                'message': '尚未关联三级知识点（可先生成草稿，正式发布前必须补选已发布的三级知识点）',
            })

    if not title:
        errors.append({
            'scope': 'campaign', 'location': '基本信息', 'field': 'title',
            'message': '请填写闯关主题标题',
        })
    elif len(title) > 160:
        errors.append({
            'scope': 'campaign', 'location': '基本信息', 'field': 'title',
            'message': '闯关主题不能超过 160 个字符',
        })

    two_star = None
    three_star = None
    for field, label, raw_val in (
        ('two_star_score', '二星分数', two_star_raw),
        ('three_star_score', '三星分数', three_star_raw),
    ):
        try:
            dec = Decimal(raw_val)
            if not (Decimal('0') <= dec <= Decimal('100')):
                raise InvalidOperation
            if field == 'two_star_score':
                two_star = dec.quantize(Decimal('0.01'))
            else:
                three_star = dec.quantize(Decimal('0.01'))
        except InvalidOperation:
            errors.append({
                'scope': 'campaign', 'location': '基本信息', 'field': field,
                'message': f'{label}必须是 0 至 100 之间的数字',
            })
    if two_star is not None and three_star is not None and two_star > three_star:
        errors.append({
            'scope': 'campaign', 'location': '基本信息', 'field': 'three_star_score',
            'message': '三星分数不能低于二星分数',
        })

    normalized_campaign = {
        'course': course.pk if course else course_id,
        'learning_class': learning_class.pk if learning_class else class_id,
        'knowledge_point': knowledge_point.pk if knowledge_point else None,
        'knowledge_point_code': kp_code,
        'title': title,
        'story': story,
        'two_star_score': str(two_star) if two_star is not None else two_star_raw,
        'three_star_score': str(three_star) if three_star is not None else three_star_raw,
    }

    if not raw_levels:
        errors.append({
            'scope': 'campaign', 'location': '关卡列表', 'field': 'levels',
            'message': '至少需要包含 1 个关卡',
        })
    elif len(raw_levels) > MAX_IMPORT_LEVELS:
        errors.append({
            'scope': 'campaign', 'location': '关卡列表', 'field': 'levels',
            'message': f'单次导入最多支持 {MAX_IMPORT_LEVELS} 个关卡',
        })

    normalized_levels = []
    seen_level_orders = set()
    total_questions = 0
    programming_count = 0

    for lvl_idx, raw_lvl in enumerate(raw_levels[:MAX_IMPORT_LEVELS]):
        if not isinstance(raw_lvl, dict):
            errors.append({
                'scope': 'level', 'level_index': lvl_idx,
                'location': f'第 {lvl_idx + 1} 关', 'field': 'level', 'message': '关卡数据格式不正确',
            })
            continue
        lvl_order = _parse_int(raw_lvl.get('order'), lvl_idx + 1)
        lvl_title = str(raw_lvl.get('title') or '').strip()
        lvl_story = str(raw_lvl.get('story') or '').strip()
        pass_raw = str(raw_lvl.get('pass_score') or '60.00').strip()
        points_reward = _parse_int(raw_lvl.get('points_reward'), 100)
        lvl_ref = str(raw_lvl.get('source_ref') or '')
        lvl_loc = f'第 {lvl_order} 关' + (f'（{lvl_ref}）' if lvl_ref else '')

        if lvl_order < 1:
            errors.append({
                'scope': 'level', 'level_index': lvl_idx,
                'location': lvl_loc, 'field': 'order', 'message': '关卡顺序必须大于等于 1',
            })
        elif lvl_order in seen_level_orders:
            errors.append({
                'scope': 'level', 'level_index': lvl_idx,
                'location': lvl_loc, 'field': 'order', 'message': f'关卡顺序 {lvl_order} 重复',
            })
        seen_level_orders.add(lvl_order)

        if not lvl_title:
            errors.append({
                'scope': 'level', 'level_index': lvl_idx,
                'location': lvl_loc, 'field': 'title', 'message': '关卡名称不能为空',
            })
        elif len(lvl_title) > 160:
            errors.append({
                'scope': 'level', 'level_index': lvl_idx,
                'location': lvl_loc, 'field': 'title', 'message': '关卡名称不能超过 160 个字符',
            })

        try:
            pass_dec = Decimal(pass_raw)
            if not (Decimal('0') <= pass_dec <= Decimal('100')):
                raise InvalidOperation
            pass_score_str = str(pass_dec.quantize(Decimal('0.01')))
        except InvalidOperation:
            pass_score_str = pass_raw
            errors.append({
                'scope': 'level', 'level_index': lvl_idx,
                'location': lvl_loc, 'field': 'pass_score', 'message': '通关分数必须是 0 至 100 之间的数字',
            })

        if points_reward < 0:
            errors.append({
                'scope': 'level', 'level_index': lvl_idx,
                'location': lvl_loc, 'field': 'points_reward', 'message': '满星积分不能为负数',
            })

        raw_questions = raw_lvl.get('questions') if isinstance(raw_lvl.get('questions'), list) else []
        if not raw_questions:
            errors.append({
                'scope': 'level', 'level_index': lvl_idx,
                'location': lvl_loc, 'field': 'questions', 'message': '该关卡至少需要 1 道题目',
            })
        elif len(raw_questions) > MAX_IMPORT_QUESTIONS_PER_LEVEL:
            errors.append({
                'scope': 'level', 'level_index': lvl_idx,
                'location': lvl_loc, 'field': 'questions',
                'message': f'单关最多导入 {MAX_IMPORT_QUESTIONS_PER_LEVEL} 道题目',
            })

        normalized_questions = []
        for q_idx, raw_q in enumerate(raw_questions[:MAX_IMPORT_QUESTIONS_PER_LEVEL]):
            if not isinstance(raw_q, dict):
                errors.append({
                    'scope': 'question', 'level_index': lvl_idx, 'question_index': q_idx,
                    'location': f'第 {lvl_order} 关 第 {q_idx + 1} 题', 'field': 'question',
                    'message': '题目数据格式不正确',
                })
                continue
            total_questions += 1
            q_order = _parse_int(raw_q.get('order'), q_idx + 1)
            q_type = _normalize_question_type(raw_q.get('question_type'))
            q_prompt = str(raw_q.get('prompt') or '').strip()
            q_points_raw = str(raw_q.get('points') or '10.00').strip()
            q_options = raw_q.get('options') if isinstance(raw_q.get('options'), list) else []
            q_correct = str(raw_q.get('correct_answer') or '')
            q_config = raw_q.get('answer_config') if isinstance(raw_q.get('answer_config'), dict) else {}
            q_cases = raw_q.get('test_cases') if isinstance(raw_q.get('test_cases'), list) else []
            q_starter = str(raw_q.get('starter_code') or '')
            q_explanation = str(raw_q.get('explanation') or '').strip()
            q_ref = str(raw_q.get('source_ref') or '')
            q_loc = f'第 {lvl_order} 关 第 {q_idx + 1} 题' + (f'（{q_ref}）' if q_ref else '')

            if q_type == 'programming':
                programming_count += 1

            if not q_prompt:
                errors.append({
                    'scope': 'question', 'level_index': lvl_idx, 'question_index': q_idx,
                    'location': q_loc, 'field': 'prompt', 'message': '题干不能为空',
                })

            try:
                pts_dec = Decimal(q_points_raw)
                if pts_dec < Decimal('0.01') or pts_dec >= Decimal('10000'):
                    raise InvalidOperation
                q_points_str = str(pts_dec.quantize(Decimal('0.01')))
            except InvalidOperation:
                q_points_str = q_points_raw
                errors.append({
                    'scope': 'question', 'level_index': lvl_idx, 'question_index': q_idx,
                    'location': q_loc, 'field': 'points', 'message': '分值必须是大于 0 的数字',
                })

            candidate = {
                'question_type': q_type,
                'options': q_options,
                'correct_answer': q_correct,
                'answer_config': dict(q_config),
                'test_cases': q_cases,
                'starter_code': q_starter,
            }
            try:
                validated = validate_question_payload(candidate)
            except serializers.ValidationError as exc:
                validated = candidate
                for err_field, msg in _flatten_serializer_errors(exc.detail):
                    errors.append({
                        'scope': 'question', 'level_index': lvl_idx, 'question_index': q_idx,
                        'location': q_loc, 'field': err_field or 'question_type', 'message': msg,
                    })

            norm_q = {
                'order': max(0, q_order),
                'question_type': q_type,
                'prompt': q_prompt,
                'points': q_points_str,
                'options': validated.get('options', q_options),
                'correct_answer': validated.get('correct_answer', q_correct),
                'answer_config': validated.get('answer_config', q_config),
                'test_cases': validated.get('test_cases', q_cases),
                'programming_language': validated.get(
                    'programming_language', 'python' if q_type == 'programming' else '',
                ),
                'starter_code': validated.get('starter_code', q_starter if q_type == 'programming' else ''),
                'explanation': q_explanation,
                'source_ref': q_ref,
            }
            normalized_questions.append(norm_q)

            # 非阻塞二次检查提醒
            if q_type == 'programming':
                if norm_q['starter_code'].strip():
                    warnings.append({
                        'scope': 'question', 'level_index': lvl_idx, 'question_index': q_idx,
                        'location': q_loc,
                        'message': '填写了「学生初始代码框架」，学生答题时会直接显示在代码框中，请确认未误填完整答案',
                    })
                t_cases = norm_q['test_cases']
                if not t_cases or any(not str(c.get('expected_output', '')).strip() for c in t_cases):
                    warnings.append({
                        'scope': 'question', 'level_index': lvl_idx, 'question_index': q_idx,
                        'location': q_loc,
                        'message': '未配置期望输出：提交时将仅校验代码运行无报错且产生非空输出',
                    })
            if not q_explanation:
                warnings.append({
                    'scope': 'question', 'level_index': lvl_idx, 'question_index': q_idx,
                    'location': q_loc,
                    'message': '未填写答案解析（可选，建议补充以便学生交卷后复盘）',
                })

        normalized_levels.append({
            'order': lvl_order,
            'title': lvl_title,
            'story': lvl_story,
            'pass_score': pass_score_str,
            'points_reward': max(0, points_reward),
            'questions': normalized_questions,
            'source_ref': lvl_ref,
        })

    if total_questions > MAX_IMPORT_TOTAL_QUESTIONS:
        errors.append({
            'scope': 'campaign', 'location': '题目总数', 'field': 'levels',
            'message': f'单次导入总题数不能超过 {MAX_IMPORT_TOTAL_QUESTIONS} 道（当前 {total_questions} 道）',
        })

    return {
        'draft': {'campaign': normalized_campaign, 'levels': normalized_levels},
        'summary': {
            'level_count': len(normalized_levels),
            'question_count': total_questions,
            'programming_count': programming_count,
            'error_count': len(errors),
            'warning_count': len(warnings),
        },
        'errors': errors,
        'warnings': warnings,
        'can_confirm': len(errors) == 0 and len(normalized_levels) > 0 and total_questions > 0,
    }


def create_challenge_draft_from_import(raw_draft, user):
    checked = validate_challenge_draft(raw_draft, user)
    if not checked['can_confirm']:
        raise serializers.ValidationError({'errors': checked['errors']})

    draft = checked['draft']
    camp_data = draft['campaign']
    with transaction.atomic():
        campaign = ChallengeCampaign.objects.create(
            course_id=camp_data['course'],
            learning_class_id=camp_data['learning_class'],
            knowledge_point_id=camp_data['knowledge_point'],
            title=camp_data['title'],
            story=camp_data['story'],
            two_star_score=Decimal(camp_data['two_star_score']),
            three_star_score=Decimal(camp_data['three_star_score']),
            status=ChallengeCampaign.Status.DRAFT,
            created_by=user,
        )
        for lvl_data in draft['levels']:
            level = ChallengeLevel.objects.create(
                campaign=campaign,
                title=lvl_data['title'],
                story=lvl_data['story'],
                order=lvl_data['order'],
                pass_score=Decimal(lvl_data['pass_score']),
                max_attempts=0,
                points_reward=lvl_data['points_reward'],
            )
            ChallengeQuestion.objects.bulk_create([
                ChallengeQuestion(
                    level=level,
                    question_type=q['question_type'],
                    prompt=q['prompt'],
                    options=q['options'],
                    correct_answer=q['correct_answer'],
                    answer_config=q['answer_config'],
                    test_cases=q['test_cases'],
                    programming_language=q['programming_language'],
                    starter_code=q['starter_code'],
                    explanation=q['explanation'],
                    points=Decimal(q['points']),
                    order=q['order'],
                    is_active=True,
                )
                for q in lvl_data['questions']
            ])
    return campaign, checked['summary']


# ---------------------------------------------------------------------------
# Template Generators (.xlsx and .md)
# ---------------------------------------------------------------------------

def build_xlsx_template_bytes():
    wb = Workbook()
    header_fill = PatternFill('solid', fgColor='E8EFF9')
    warn_fill = PatternFill('solid', fgColor='FFF4E5')
    header_font = Font(bold=True, color='1D3557')
    wrap_align = Alignment(vertical='top', wrap_text=True)

    # Sheet 1: 闯关信息
    ws_info = wb.active
    ws_info.title = '闯关信息'
    ws_info.append(['配置项', '填写内容', '说明（请勿修改左侧配置项名称）'])
    info_rows = [
        ['闯关主题', '中文分词与文本预处理闯关', '必填；留空时默认使用上传文件名'],
        ['情境说明', '通过两关练习掌握 jieba 分词、停用词清洗与基础文本统计', '可选；展示给学生的闯关背景'],
        ['三级知识点编码', '', '可选；如填写课程目录中已发布的编码（如 1.1.1），系统会自动匹配；也可在上传后网页端下拉选择'],
        ['二星分数', 75, '0~100，默认 75'],
        ['三星分数', 90, '0~100 且不低于二星分数，默认 90'],
    ]
    for row in info_rows:
        ws_info.append(row)
    for col, width in (('A', 22), ('B', 42), ('C', 56)):
        ws_info.column_dimensions[col].width = width
    for cell in ws_info[1]:
        cell.fill = header_fill
        cell.font = header_font

    # Sheet 2: 关卡配置
    ws_lvl = wb.create_sheet('关卡配置')
    ws_lvl.append(['关卡顺序', '关卡名称', '关卡说明', '通关分数', '满星积分'])
    ws_lvl.append([1, '基础概念与分词', '熟悉分词模式与常见文本预处理操作', 60, 100])
    ws_lvl.append([2, 'Python 分词实战', '动手完成中文分词与词频统计编程题', 60, 150])
    for col, width in (('A', 12), ('B', 24), ('C', 42), ('D', 12), ('E', 12)):
        ws_lvl.column_dimensions[col].width = width
    for cell in ws_lvl[1]:
        cell.fill = header_fill
        cell.font = header_font

    # Sheet 3: 题目列表
    ws_q = wb.create_sheet('题目列表')
    q_headers = [
        '关卡顺序', '题号', '题型', '分值', '题干', '选项', '正确答案',
        '严格代码格式', '区分大小写', '学生初始代码框架（学生可见，勿填答案）',
        '编程判分规则', '答案解析',
    ]
    ws_q.append(q_headers)
    q_examples = [
        [
            1, 1, '单选题', 10,
            'jieba.lcut() 默认采用哪种中文分词模式？',
            '精确模式\n全模式\n搜索引擎模式',
            '精确模式', '否', '否', '', '',
            'jieba.lcut 默认 cut_all=False，即精确模式。',
        ],
        [
            1, 2, '多选题', 15,
            '以下哪些步骤属于常见的 NLP 文本预处理？',
            '中文分词\n去除停用词\n大小写归一化\n购买显卡',
            '中文分词\n去除停用词\n大小写归一化', '否', '否', '', '',
            '分词、去停用词和大小写归一化都是典型预处理操作。',
        ],
        [
            1, 3, '判断题', 10,
            'TF-IDF 能够降低常见停用词在文档向量中的权重。',
            '', '正确', '否', '否', '', '',
            '逆文档频率 IDF 会压低高频常见词的权重。',
        ],
        [
            1, 4, '填空题', 15,
            '在 Python 中，导入 jieba 分词库的标准语句是 ______。',
            '', 'import jieba', '是', '是', '', '',
            '开启「严格代码格式」后按代码文本精确匹配。',
        ],
        [
            2, 1, '编程题', 50,
            '读入一行中文句子，使用 jieba 精确模式分词，并用单个空格拼接后输出。',
            '', '', '否', '否',
            'import jieba\n\ntext = input().strip()\n# TODO: 请在此补全分词与打印输出\n',
            '合并空白',
            "参考写法：\nimport jieba\ntext = input().strip()\nprint(' '.join(jieba.lcut(text)))",
        ],
    ]
    for row in q_examples:
        ws_q.append(row)
    widths = {'A': 10, 'B': 8, 'C': 12, 'D': 8, 'E': 36, 'F': 24, 'G': 22, 'H': 14, 'I': 12, 'J': 34, 'K': 22, 'L': 34}
    for col, width in widths.items():
        ws_q.column_dimensions[col].width = width
    for idx, cell in enumerate(ws_q[1], start=1):
        cell.fill = warn_fill if idx == 10 else header_fill
        cell.font = header_font
    for row in ws_q.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = wrap_align

    # Sheet 4: 编程测试用例
    ws_case = wb.create_sheet('编程测试用例')
    ws_case.append(['关卡顺序', '题号', '标准输入', '期望输出', '是否隐藏'])
    ws_case.append([2, 1, '自然语言处理', '自然语言 处理', '否'])
    ws_case.append([2, 1, '我爱学习自然语言处理', '我 爱 学习 自然语言 处理', '是'])
    for col, width in (('A', 12), ('B', 10), ('C', 30), ('D', 30), ('E', 12)):
        ws_case.column_dimensions[col].width = width
    for cell in ws_case[1]:
        cell.fill = header_fill
        cell.font = header_font
    for row in ws_case.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = wrap_align

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_markdown_template_text():
    return """<!-- 闯关导入 Markdown 模板（UTF-8 编码）
提示：
1. 可直接按此格式手工编辑，或发给 AI 让它按相同结构生成整套闯关题目。
2. 题型支持：[单选题] [多选题] [判断题] [填空题] [简答题] [编程题]。
3. 注意：「学生初始代码框架」会直接显示在学生代码框里，切勿填入完整答案！参考代码请写在「解析」中。
4. 编程题如不写「期望输出」（或不写用例），提交时默认按「运行无报错且有非空输出」判分。
-->

# 闯关：中文分词与文本预处理闯关
- 情境说明：通过两关练习掌握 jieba 分词、停用词清洗与基础文本统计
- 三级知识点编码：
- 二星分数：75
- 三星分数：90

## 关卡 1：基础概念与分词
- 关卡说明：熟悉分词模式与常见文本预处理操作
- 通关分数：60
- 满星积分：100

### 题目 1 [单选题] (10分)
jieba.lcut() 默认采用哪种中文分词模式？
- 选项：
  - 精确模式
  - 全模式
  - 搜索引擎模式
- 答案：精确模式
- 解析：jieba.lcut 默认 cut_all=False，即精确模式。

### 题目 2 [多选题] (15分)
以下哪些步骤属于常见的 NLP 文本预处理？
- 选项：
  - 中文分词
  - 去除停用词
  - 大小写归一化
  - 购买显卡
- 答案：
  - 中文分词
  - 去除停用词
  - 大小写归一化
- 解析：分词、去停用词和大小写归一化都是典型预处理操作。

### 题目 3 [判断题] (10分)
TF-IDF 能够降低常见停用词在文档向量中的权重。
- 答案：正确
- 解析：逆文档频率 IDF 会压低高频常见词的权重。

### 题目 4 [填空题] (15分)
在 Python 中，导入 jieba 分词库的标准语句是 ______。
- 严格代码格式：是
- 答案：import jieba
- 解析：开启「严格代码格式」后按代码文本精确匹配。

## 关卡 2：Python 分词实战
- 关卡说明：动手完成中文分词与词频统计编程题
- 通关分数：60
- 满星积分：150

### 题目 1 [编程题] (50分)
读入一行中文句子，使用 jieba 精确模式分词，并用单个空格拼接后输出。
- 学生初始代码框架：
  ```python
  import jieba

  text = input().strip()
  # TODO: 请在此补全分词与打印输出
  ```
- 判分规则：合并空白
- 用例 1 输入：
  ```text
  自然语言处理
  ```
- 用例 1 期望输出：
  ```text
  自然语言 处理
  ```
- 用例 2 [隐藏] 输入：
  ```text
  我爱学习自然语言处理
  ```
- 用例 2 期望输出：
  ```text
  我 爱 学习 自然语言 处理
  ```
- 解析：
  ```python
  import jieba
  text = input().strip()
  print(' '.join(jieba.lcut(text)))
  ```
"""
