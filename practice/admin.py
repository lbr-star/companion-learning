from django.contrib import admin

from .models import Attempt, Practice, Question


class QuestionInline(admin.TabularInline):
    model = Question
    extra = 0


@admin.register(Practice)
class PracticeAdmin(admin.ModelAdmin):
    list_display = ('title', 'course', 'learning_class', 'status', 'pass_score', 'due_at')
    list_filter = ('status', 'course', 'learning_class')
    search_fields = ('title', 'course__code', 'course__name', 'learning_class__name')
    autocomplete_fields = ('course', 'learning_class', 'knowledge_point', 'created_by')
    inlines = (QuestionInline,)


@admin.register(Attempt)
class AttemptAdmin(admin.ModelAdmin):
    list_display = ('practice', 'student', 'attempt_number', 'percentage', 'passed', 'submitted_at')
    list_filter = ('passed', 'practice__course')
    search_fields = ('practice__title', 'student__username', 'student__first_name')
    readonly_fields = ('answers', 'result_details', 'score', 'total_score', 'percentage', 'passed', 'submitted_at')
