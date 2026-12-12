from django.contrib import admin

from .models import BadgeAward


@admin.register(BadgeAward)
class BadgeAwardAdmin(admin.ModelAdmin):
    list_display = ('student', 'title', 'award_date', 'course', 'learning_class', 'status')
    list_filter = ('code', 'category', 'status', 'award_date')
    search_fields = ('student__username', 'student__first_name', 'source_label')
    readonly_fields = ('awarded_at', 'revoked_at', 'dedupe_key')

