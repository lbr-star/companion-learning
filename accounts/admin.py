from django.contrib import admin
from django.utils import timezone

from .models import AccountProfile, MiniProgramSession, WechatIdentity
from .services import approve_teacher_profiles


@admin.register(AccountProfile)
class AccountProfileAdmin(admin.ModelAdmin):
    list_display = (
        'user', 'role', 'status', 'student_number', 'teacher_number',
        'approved_at', 'created_at',
    )
    list_filter = ('role', 'status')
    search_fields = ('user__username', 'user__email', 'student_number', 'teacher_number')
    readonly_fields = ('approved_at', 'approved_by', 'created_at', 'updated_at', 'password_version')
    actions = ('approve_accounts', 'enable_accounts', 'disable_accounts')
    ordering = ('-created_at',)
    list_per_page = 50
    date_hierarchy = 'created_at'

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('user', 'approved_by')

    @admin.action(description='审核通过所选账号')
    def approve_accounts(self, request, queryset):
        count = approve_teacher_profiles(queryset, request.user)
        self.message_user(request, f'已审核通过 {count} 个教师账号。')

    @admin.action(description='启用所选账号')
    def enable_accounts(self, request, queryset):
        count = queryset.update(status=AccountProfile.Status.ACTIVE, updated_at=timezone.now())
        self.message_user(request, f'已启用 {count} 个账号。')

    @admin.action(description='停用所选账号')
    def disable_accounts(self, request, queryset):
        count = queryset.update(status=AccountProfile.Status.DISABLED, updated_at=timezone.now())
        self.message_user(request, f'已停用 {count} 个账号。')


@admin.register(WechatIdentity)
class WechatIdentityAdmin(admin.ModelAdmin):
    list_display = ('user', 'appid', 'bound_at', 'last_login_at')
    search_fields = ('user__username', 'user__account_profile__student_number')
    readonly_fields = ('user', 'appid', 'openid', 'unionid', 'bound_at', 'last_login_at')

    def has_add_permission(self, request):
        return False


@admin.register(MiniProgramSession)
class MiniProgramSessionAdmin(admin.ModelAdmin):
    list_display = ('user', 'created_at', 'expires_at', 'last_used_at', 'revoked_at')
    search_fields = ('user__username',)
    readonly_fields = (
        'user', 'token_hash', 'password_version', 'expires_at',
        'last_used_at', 'revoked_at', 'created_at',
    )

    def has_add_permission(self, request):
        return False
