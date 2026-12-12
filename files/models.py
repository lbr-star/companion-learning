import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.utils import timezone


def private_upload_path(instance, filename):
    suffix = Path(filename).suffix.lower()
    now = timezone.now()
    return f'{now:%Y/%m}/{uuid.uuid4().hex}{suffix}'


class StoredFile(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='owned_files',
    )
    file = models.FileField(upload_to=private_upload_path, max_length=255)
    original_name = models.CharField('原始文件名', max_length=255)
    content_type = models.CharField('内容类型', max_length=100)
    size = models.PositiveBigIntegerField('文件大小')
    sha256 = models.CharField('SHA-256', max_length=64, db_index=True)
    created_at = models.DateTimeField('上传时间', auto_now_add=True)

    class Meta:
        verbose_name = '私有文件'
        verbose_name_plural = '私有文件'
        ordering = ('-created_at',)

    def __str__(self):
        return self.original_name
