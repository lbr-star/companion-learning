from django.contrib import admin

from .models import BehaviorEvent


@admin.register(BehaviorEvent)
class BehaviorEventAdmin(admin.ModelAdmin):
    list_display = ('event_code', 'actor_role', 'behavior_label', 'actor', 'student', 'course', 'occurred_at')
    list_filter = ('actor_role', 'behavior_type', 'source_app')
    search_fields = ('event_id', 'actor__username', 'student__username', 'task_title', 'result_summary')
    readonly_fields = ('event_id', 'created_at')

