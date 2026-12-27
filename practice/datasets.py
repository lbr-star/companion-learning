from collections import defaultdict
from pathlib import Path
import re

from django.db import transaction

from .models import ProgrammingDataset

MAX_DATASET_TOTAL_BYTES = 512 * 1024  # 512 KB per programming question
MAX_DATASET_FILES = 10
ALLOWED_DATASET_EXTENSIONS = {'.txt', '.csv'}
_SAFE_FILENAME_RE = re.compile(r'^[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff._-]{0,79}\.(txt|csv)$')


def validate_dataset_filename(raw_name):
    name = Path(str(raw_name or '')).name.strip()
    if not name or '..' in name or '/' in name or '\\' in name:
        raise ValueError('文件名不合法，仅支持字母、数字、中文、点、下划线和短横线')
    stem, dot, ext = name.rpartition('.')
    if not dot or not stem:
        raise ValueError('仅支持上传 .txt 或 .csv 格式的数据集文件')
    normalized = f'{stem}.{ext.lower()}'
    if f'.{ext.lower()}' not in ALLOWED_DATASET_EXTENSIONS:
        raise ValueError('仅支持上传 .txt 或 .csv 格式的数据集文件')
    if not _SAFE_FILENAME_RE.fullmatch(normalized):
        raise ValueError('文件名不合法，请使用简短的英文、数字或中文文件名（不超过 80 个字符）')
    return normalized


def decode_dataset_bytes(raw_bytes):
    if not raw_bytes:
        raise ValueError('上传的数据集文件为空')
    if len(raw_bytes) > MAX_DATASET_TOTAL_BYTES:
        raise ValueError('单个文件不能超过 512 KB')
    if b'\x00' in raw_bytes:
        raise ValueError('不支持二进制文件，请上传纯文本 TXT 或 CSV 文件')
    text = None
    for encoding in ('utf-8-sig', 'gb18030'):
        try:
            text = raw_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError('文件编码无法识别，请保存为 UTF-8 或 GBK 编码的文本文件')
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    encoded_size = len(text.encode('utf-8'))
    if encoded_size > MAX_DATASET_TOTAL_BYTES:
        raise ValueError('转换为 UTF-8 后文件大小超过 512 KB 限制')
    return text, encoded_size


def dataset_preview_text(content, *, max_lines=20, max_chars=2000):
    lines = content.split('\n')
    clipped = '\n'.join(lines[:max_lines])
    truncated = len(lines) > max_lines or len(clipped) > max_chars
    if len(clipped) > max_chars:
        clipped = clipped[:max_chars]
    return clipped, truncated


def serialize_dataset(dataset, *, include_content=False):
    preview, truncated = dataset_preview_text(dataset.content)
    data = {
        'id': dataset.id,
        'filename': dataset.filename,
        'path': f'/data/{dataset.filename}',
        'size_bytes': dataset.size_bytes,
        'preview': preview,
        'preview_truncated': truncated,
        'updated_at': dataset.updated_at.isoformat() if dataset.updated_at else None,
    }
    if include_content:
        data['content'] = dataset.content
    return data


def datasets_map_for_questions(owner_type, question_ids):
    ids = [int(qid) for qid in question_ids if qid]
    if not ids:
        return {}
    result = defaultdict(list)
    rows = ProgrammingDataset.objects.filter(
        owner_type=owner_type, question_id__in=ids,
    ).order_by('filename', 'id').values('id', 'question_id', 'filename', 'size_bytes')
    for row in rows:
        result[row['question_id']].append({
            'id': row['id'],
            'filename': row['filename'],
            'path': f'/data/{row["filename"]}',
            'size_bytes': row['size_bytes'],
        })
    return dict(result)


def load_question_datasets(owner_type, question_id):
    if not owner_type or not question_id:
        return []
    return list(
        ProgrammingDataset.objects.filter(
            owner_type=owner_type, question_id=question_id,
        ).order_by('filename', 'id').values('filename', 'content')
    )


def save_uploaded_dataset(*, owner_type, question, uploaded_file, user):
    if not uploaded_file:
        raise ValueError('请选择要上传的 TXT 或 CSV 文件')
    filename = validate_dataset_filename(getattr(uploaded_file, 'name', ''))
    if getattr(uploaded_file, 'size', 0) > MAX_DATASET_TOTAL_BYTES:
        raise ValueError('单个文件不能超过 512 KB')
    raw_bytes = uploaded_file.read(MAX_DATASET_TOTAL_BYTES + 1)
    if len(raw_bytes) > MAX_DATASET_TOTAL_BYTES:
        raise ValueError('单个文件不能超过 512 KB')
    text, size_bytes = decode_dataset_bytes(raw_bytes)

    with transaction.atomic():
        existing = list(
            ProgrammingDataset.objects.select_for_update().filter(
                owner_type=owner_type, question_id=question.pk,
            )
        )
        same_name = next((item for item in existing if item.filename == filename), None)
        if not same_name and len(existing) >= MAX_DATASET_FILES:
            raise ValueError(f'单道编程题最多上传 {MAX_DATASET_FILES} 个数据集文件')
        other_bytes = sum(item.size_bytes for item in existing if item.filename != filename)
        if other_bytes + size_bytes > MAX_DATASET_TOTAL_BYTES:
            remain_kb = max(0, (MAX_DATASET_TOTAL_BYTES - other_bytes) // 1024)
            raise ValueError(f'单题数据集总大小不能超过 512 KB（当前剩余约 {remain_kb} KB）')

        if same_name:
            same_name.content = text
            same_name.size_bytes = size_bytes
            same_name.uploaded_by = user
            same_name.save(update_fields=['content', 'size_bytes', 'uploaded_by', 'updated_at'])
            dataset = same_name
        else:
            dataset = ProgrammingDataset.objects.create(
                owner_type=owner_type,
                question_id=question.pk,
                filename=filename,
                content=text,
                size_bytes=size_bytes,
                uploaded_by=user,
            )
        question.save(update_fields=['updated_at'])
    return dataset


def delete_dataset(*, owner_type, question, dataset_id):
    with transaction.atomic():
        deleted, _ = ProgrammingDataset.objects.filter(
            pk=dataset_id, owner_type=owner_type, question_id=question.pk,
        ).delete()
        if not deleted:
            return False
        question.save(update_fields=['updated_at'])
    return True


def delete_question_datasets(owner_type, question_id):
    if owner_type and question_id:
        ProgrammingDataset.objects.filter(
            owner_type=owner_type, question_id=question_id,
        ).delete()
