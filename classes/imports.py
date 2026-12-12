import csv
import io
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db.models.functions import Lower
from openpyxl import load_workbook

from accounts.models import AccountProfile


HEADER_ALIASES = {
    'username': ('username', '用户名', '登录名'),
    'display_name': ('display_name', '姓名', '昵称'),
    'student_number': ('student_number', '学号'),
    'password': ('password', '初始密码', '密码'),
}
MAX_ROWS = 500
MAX_FILE_SIZE = 2 * 1024 * 1024


def _normalize_headers(headers):
    lookup = {str(header).strip(): index for index, header in enumerate(headers) if header is not None}
    mapping = {}
    for field, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if alias in lookup:
                mapping[field] = lookup[alias]
                break
    return mapping


def _rows_from_matrix(matrix):
    matrix = list(matrix)
    if not matrix:
        return []
    mapping = _normalize_headers(matrix[0])
    missing = [field for field in ('username', 'display_name', 'student_number') if field not in mapping]
    if missing:
        raise ValueError('缺少必需列：用户名、姓名、学号')
    rows = []
    for row_number, values in enumerate(matrix[1:], start=2):
        if not any(value not in (None, '') for value in values):
            continue
        item = {'row_number': row_number}
        for field in HEADER_ALIASES:
            index = mapping.get(field)
            value = values[index] if index is not None and index < len(values) else ''
            item[field] = str(value).strip() if value is not None else ''
        rows.append(item)
    return rows


def parse_student_file(uploaded_file):
    if uploaded_file.size > MAX_FILE_SIZE:
        raise ValueError('文件不能超过 2 MB')
    suffix = Path(uploaded_file.name).suffix.lower()
    if suffix == '.csv':
        try:
            text = uploaded_file.read().decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError('CSV 文件必须使用 UTF-8 编码') from exc
        return _rows_from_matrix(csv.reader(io.StringIO(text)))
    if suffix == '.xlsx':
        workbook = load_workbook(uploaded_file, read_only=True, data_only=True)
        try:
            return _rows_from_matrix(workbook.active.iter_rows(values_only=True))
        finally:
            workbook.close()
    raise ValueError('仅支持 .csv 和 .xlsx 文件')


def validate_student_rows(rows):
    if not rows:
        return [], [{'row_number': 0, 'messages': ['文件中没有学生数据']}]
    if len(rows) > MAX_ROWS:
        return [], [{'row_number': 0, 'messages': [f'单次最多导入 {MAX_ROWS} 名学生']}]

    valid_rows = []
    errors = []
    seen_usernames = set()
    seen_numbers = set()
    user_model = get_user_model()
    requested_numbers = [str(row.get('student_number', '')).strip() for row in rows]
    requested_usernames = [str(row.get('username', '')).strip().lower() for row in rows]
    existing_profiles = {
        profile.student_number: profile
        for profile in AccountProfile.objects.select_related('user').filter(
            role=AccountProfile.Role.STUDENT,
            student_number__in=requested_numbers,
        )
    }
    existing_usernames = set(
        user_model.objects.annotate(username_lower=Lower('username')).filter(
            username_lower__in=requested_usernames,
        ).values_list('username_lower', flat=True)
    )

    for position, source in enumerate(rows, start=2):
        row_number = source.get('row_number', position)
        row = {
            'username': str(source.get('username', '')).strip(),
            'display_name': str(source.get('display_name', '')).strip(),
            'student_number': str(source.get('student_number', '')).strip(),
            'password': str(source.get('password', '')),
        }
        messages = []
        for field, label in (
            ('username', '用户名'), ('display_name', '姓名'), ('student_number', '学号'),
        ):
            if not row[field]:
                messages.append(f'{label}不能为空')
        username_key = row['username'].lower()
        if username_key in seen_usernames:
            messages.append('用户名在文件中重复')
        if row['student_number'] in seen_numbers:
            messages.append('学号在文件中重复')
        seen_usernames.add(username_key)
        seen_numbers.add(row['student_number'])

        existing_profile = existing_profiles.get(row['student_number'])
        if existing_profile:
            if existing_profile.user.username.lower() != username_key:
                messages.append('该学号已属于其他用户名')
            action = 'enroll'
        else:
            action = 'create'
            if username_key in existing_usernames:
                messages.append('用户名已被使用')
            if not row['password']:
                messages.append('新学生必须填写初始密码')

        if messages:
            errors.append({'row_number': row_number, 'messages': messages})
        else:
            valid_rows.append({**row, 'row_number': row_number, 'action': action})
    return valid_rows, errors
