import codecs
import hashlib
import zipfile
from pathlib import Path

from .models import StoredFile


MAX_UPLOAD_SIZE = 10 * 1024 * 1024
ALLOWED_TYPES = {
    '.pdf': {'application/pdf'},
    '.doc': {'application/msword', 'application/octet-stream'},
    '.docx': {'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'application/zip'},
    '.txt': {'text/plain'},
    '.png': {'image/png'},
    '.jpg': {'image/jpeg'},
    '.jpeg': {'image/jpeg'},
}


def validate_upload(uploaded_file):
    suffix = Path(uploaded_file.name).suffix.lower()
    if suffix not in ALLOWED_TYPES:
        raise ValueError('附件仅支持 PDF、Word、TXT、PNG 和 JPG')
    if uploaded_file.size > MAX_UPLOAD_SIZE:
        raise ValueError('附件不能超过 10 MB')
    content_type = (uploaded_file.content_type or 'application/octet-stream').lower()
    if content_type not in ALLOWED_TYPES[suffix]:
        raise ValueError('附件类型与文件扩展名不匹配')
    header = uploaded_file.read(16)
    uploaded_file.seek(0)
    valid_signature = True
    if suffix == '.pdf':
        valid_signature = header.startswith(b'%PDF-')
    elif suffix == '.png':
        valid_signature = header.startswith(b'\x89PNG\r\n\x1a\n')
    elif suffix in {'.jpg', '.jpeg'}:
        valid_signature = header.startswith(b'\xff\xd8\xff')
    elif suffix == '.doc':
        valid_signature = header.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1')
    elif suffix == '.docx':
        try:
            with zipfile.ZipFile(uploaded_file) as archive:
                valid_signature = 'word/document.xml' in archive.namelist()
        except (OSError, zipfile.BadZipFile):
            valid_signature = False
        finally:
            uploaded_file.seek(0)
    elif suffix == '.txt':
        try:
            decoder = codecs.getincrementaldecoder('utf-8-sig')()
            for chunk in uploaded_file.chunks():
                decoder.decode(chunk)
            decoder.decode(b'', final=True)
        except UnicodeDecodeError:
            valid_signature = False
        finally:
            uploaded_file.seek(0)
    if not valid_signature:
        raise ValueError('附件内容与文件扩展名不匹配或文件已损坏')


def save_private_file(*, owner, uploaded_file):
    validate_upload(uploaded_file)
    digest = hashlib.sha256()
    for chunk in uploaded_file.chunks():
        digest.update(chunk)
    uploaded_file.seek(0)
    return StoredFile.objects.create(
        owner=owner,
        file=uploaded_file,
        original_name=Path(uploaded_file.name).name[:255],
        content_type=(uploaded_file.content_type or 'application/octet-stream')[:100],
        size=uploaded_file.size,
        sha256=digest.hexdigest(),
    )


def delete_private_file(stored_file):
    storage = stored_file.file.storage
    name = stored_file.file.name
    stored_file.delete()
    if name:
        storage.delete(name)


def delete_private_file_safely(stored_file):
    try:
        delete_private_file(stored_file)
    except Exception:
        # A failed cleanup leaves an auditable orphan for the periodic cleanup job;
        # it must not roll back or corrupt the newly committed submission.
        return False
    return True
