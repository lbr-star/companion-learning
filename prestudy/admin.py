from django.contrib import admin

from .models import PreviewRecord, PreviewTask


class PreviewRecordInline(admin.TabularInline):
    model = PreviewRecord
    extra = 0
    fields = ('student', 'status', 'progress', 'difficulty', 'duration_seconds', 'updated_at')
    readonly_fields = ('updated_at',)


@admin.register(PreviewTask)
class PreviewTaskAdmin(admin.ModelAdmin):
    list_display = (
        'title', 'course', 'learning_class', 'status', 'estimated_minutes', 'due_at',
    )
    list_filter = ('status', 'course', 'learning_class')
    search_fields = ('title', 'course__code', 'course__name', 'learning_class__name')
    autocomplete_fields = ('course', 'learning_class', 'knowledge_point', 'created_by')
    inlines = (PreviewRecordInline,)


@admin.register(PreviewRecord)
class PreviewRecordAdmin(admin.ModelAdmin):
    list_display = ('task', 'student', 'status', 'progress', 'difficulty', 'updated_at')
    list_filter = ('status', 'difficulty', 'task__course')
    search_fields = ('task__title', 'student__username', 'student__first_name')
    autocomplete_fields = ('task', 'student')
    readonly_fields = ('started_at', 'completed_at', 'updated_at')

