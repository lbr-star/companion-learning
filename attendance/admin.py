from django.contrib import admin

from .models import (
    AttendanceBadgeAward, AttendanceCareDelivery, AttendanceRecord,
    AttendanceSession, LeaveRequest,
)


class AttendanceRecordInline(admin.TabularInline):
    model = AttendanceRecord
    extra = 0
    fields = ('student', 'status', 'source', 'checked_at', 'marked_by', 'note')
    readonly_fields = ('checked_at',)


@admin.register(AttendanceSession)
class AttendanceSessionAdmin(admin.ModelAdmin):
    list_display = ('title', 'course', 'learning_class', 'status', 'starts_at', 'ends_at')
    list_filter = ('status', 'course', 'learning_class')
    search_fields = ('title', 'course__name', 'course__code', 'learning_class__name')
    autocomplete_fields = ('course', 'learning_class', 'created_by')
    filter_horizontal = ('knowledge_points',)
    inlines = (AttendanceRecordInline,)


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ('session', 'student', 'status', 'source', 'checked_at', 'marked_by')
    list_filter = ('status', 'source', 'session__course')
    search_fields = ('session__title', 'student__username', 'student__first_name')
    autocomplete_fields = ('session', 'student', 'marked_by')


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ('session', 'student', 'status', 'created_at', 'reviewed_by', 'reviewed_at')
    list_filter = ('status', 'session__course')
    search_fields = ('session__title', 'student__username', 'student__first_name', 'reason')
    autocomplete_fields = ('session', 'student', 'reviewed_by')


@admin.register(AttendanceBadgeAward)
class AttendanceBadgeAwardAdmin(admin.ModelAdmin):
    list_display = ('title', 'student', 'session', 'awarded_at')
    list_filter = ('code', 'session__course')
    search_fields = ('student__username', 'student__first_name', 'session__title')
    autocomplete_fields = ('attendance_record', 'session', 'student')


@admin.register(AttendanceCareDelivery)
class AttendanceCareDeliveryAdmin(admin.ModelAdmin):
    list_display = ('student', 'session', 'delivered_at', 'viewed_at')
    list_filter = ('session__course',)
    search_fields = ('student__username', 'student__first_name', 'session__title', 'message')
    autocomplete_fields = ('attendance_record', 'session', 'student')

