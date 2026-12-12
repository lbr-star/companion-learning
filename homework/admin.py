from django.contrib import admin

from .models import Assignment, Submission


class SubmissionInline(admin.TabularInline):
    model = Submission
    extra = 0
    fields = ('student', 'status', 'score', 'submitted_at', 'graded_at')
    readonly_fields = ('submitted_at', 'graded_at')


@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ('title', 'course', 'learning_class', 'status', 'due_at', 'max_score')
    list_filter = ('status', 'course', 'learning_class')
    search_fields = ('title', 'course__code', 'course__name', 'learning_class__name')
    autocomplete_fields = ('course', 'learning_class', 'knowledge_point', 'created_by')
    inlines = (SubmissionInline,)


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ('assignment', 'student', 'status', 'score', 'submitted_at', 'graded_at')
    list_filter = ('status', 'assignment__course')
    search_fields = ('assignment__title', 'student__username', 'student__first_name')
    autocomplete_fields = ('assignment', 'student', 'attachment', 'graded_by')
