from django.conf import settings
from django.db import models
from django.utils import timezone


class AccountProfile(models.Model):
    class Role(models.TextChoices):
        STUDENT = 'student', '学生'
        TEACHER = 'teacher', '教师'

    class Status(models.TextChoices):
        PENDING = 'pending', '待审核或激活'
        ACTIVE = 'active', '已启用'
        DISABLED = 'disabled', '已停用'

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='account_profile')
    role = models.CharField(max_length=16, choices=Role.choices)
    status = models.CharField(max_length=16, choices=Status.choices,
                              default=Status.PENDING)
    student_number = models.CharField(max_length=32, unique=True, null=True, blank=True)
    teacher_number = models.CharField(max_length=32, unique=True, null=True, blank=True)
    must_change_password = models.BooleanField(default=False)
    password_version = models.PositiveIntegerField(default=1)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_account_profiles',
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(default=timezone.now, editable=False)

    def save(self, *args, **kwargs):
        self.updated_at = timezone.now()
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            kwargs['update_fields'] = set(update_fields) | {'updated_at'}
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.user.username} ({self.get_role_display()})'


class WechatIdentity(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='wechat_identity',
    )
    appid = models.CharField(max_length=64)
    openid = models.CharField(max_length=128)
    unionid = models.CharField(max_length=128, blank=True)
    bound_at = models.DateTimeField(default=timezone.now, editable=False)
    last_login_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('appid', 'openid'), name='unique_wechat_app_openid'),
        ]
        indexes = [models.Index(fields=('appid', 'openid'), name='acct_wechat_lookup')]

    def __str__(self):
        return f'{self.user} / {self.appid}'


class MiniProgramSession(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mini_program_sessions',
    )
    token_hash = models.CharField(max_length=64, unique=True)
    password_version = models.PositiveIntegerField()
    expires_at = models.DateTimeField()
    last_used_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        indexes = [
            models.Index(fields=('token_hash', 'expires_at'), name='acct_mini_token_exp'),
            models.Index(fields=('user', 'revoked_at'), name='acct_mini_user_rev'),
        ]

    def __str__(self):
        return f'{self.user} / {self.created_at:%Y-%m-%d}'
