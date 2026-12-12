from django.contrib import admin

from .models import AIInteraction, TutoringFollowUp, WrongQuestionTutoring


@admin.register(AIInteraction)
class AIInteractionAdmin(admin.ModelAdmin):
    list_display = ('user', 'course', 'knowledge_point', 'kind', 'status', 'model_name', 'latency_ms', 'created_at')
    list_filter = ('status', 'kind', 'provider', 'model_name')
    search_fields = ('user__username', 'course__name', 'question', 'answer')
    readonly_fields = (
        'user', 'course', 'knowledge_point', 'kind', 'status', 'provider', 'model_name',
        'question', 'answer', 'citations', 'prompt_tokens', 'completion_tokens', 'latency_ms',
        'provider_request_id', 'failure_code', 'created_at', 'completed_at',
    )


@admin.register(WrongQuestionTutoring)
class WrongQuestionTutoringAdmin(admin.ModelAdmin):
    list_display = (
        'student', 'practice', 'course', 'wrong_question_count', 'status',
        'model_name', 'latency_ms', 'created_at',
    )
    list_filter = ('status', 'provider', 'model_name', 'course')
    search_fields = ('student__username', 'practice__title', 'course__name', 'cause_analysis')
    readonly_fields = (
        'student', 'attempt', 'practice', 'course', 'knowledge_point', 'status',
        'provider', 'model_name', 'wrong_question_count', 'cause_analysis',
        'recommended_points', 'generated_exercises', 'review_advice', 'citations',
        'prompt_tokens', 'completion_tokens', 'latency_ms', 'provider_request_id',
        'failure_code', 'created_at', 'updated_at', 'completed_at',
    )


@admin.register(TutoringFollowUp)
class TutoringFollowUpAdmin(admin.ModelAdmin):
    list_display = (
        'student', 'tutoring', 'status', 'model_name', 'latency_ms', 'created_at',
    )
    list_filter = ('status', 'provider', 'model_name')
    search_fields = ('student__username', 'question', 'answer')
    readonly_fields = (
        'tutoring', 'student', 'status', 'provider', 'model_name', 'question',
        'answer', 'citations', 'prompt_tokens', 'completion_tokens', 'latency_ms',
        'provider_request_id', 'failure_code', 'created_at', 'completed_at',
    )
