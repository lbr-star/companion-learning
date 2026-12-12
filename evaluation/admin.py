from django.contrib import admin

from .models import (
    EvaluationCycle,
    EvaluationCycleDimension,
    EvaluationDimension,
    EvaluationExportLog,
    EvaluationResult,
    EvaluationResultVersion,
    EvaluationReviewRequest,
    EvaluationScore,
    EvaluationSubmission,
    StudentEvaluation,
)


@admin.register(EvaluationDimension)
class EvaluationDimensionAdmin(admin.ModelAdmin):
    list_display = ('name', 'weight', 'max_score', 'created_by', 'is_active', 'updated_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'created_by__username')


@admin.register(StudentEvaluation)
class StudentEvaluationAdmin(admin.ModelAdmin):
    list_display = (
        'student', 'course', 'learning_class', 'dimension_name', 'period', 'score', 'evaluator', 'updated_at',
    )
    list_filter = ('period', 'course', 'learning_class')
    search_fields = ('student__username', 'student__first_name', 'dimension_name', 'comment')
    readonly_fields = ('dimension_name', 'weight_snapshot', 'max_score_snapshot', 'created_at', 'updated_at')


class CycleDimensionInline(admin.TabularInline):
    model = EvaluationCycleDimension
    extra = 0


@admin.register(EvaluationCycle)
class EvaluationCycleAdmin(admin.ModelAdmin):
    list_display = ('title', 'course', 'learning_class', 'status', 'starts_at', 'ends_at')
    list_filter = ('status', 'course', 'learning_class')
    search_fields = ('title', 'course__name', 'learning_class__name')
    inlines = (CycleDimensionInline,)


class EvaluationScoreInline(admin.TabularInline):
    model = EvaluationScore
    extra = 0


@admin.register(EvaluationSubmission)
class EvaluationSubmissionAdmin(admin.ModelAdmin):
    list_display = ('cycle', 'student', 'source', 'status', 'evaluator', 'is_valid', 'updated_at')
    list_filter = ('source', 'status', 'is_valid', 'cycle')
    search_fields = ('student__username', 'student__account_profile__student_number')
    inlines = (EvaluationScoreInline,)


@admin.register(EvaluationResult)
class EvaluationResultAdmin(admin.ModelAdmin):
    list_display = (
        'cycle', 'student', 'composite_score', 'is_complete', 'is_forced_publish',
        'is_published', 'version', 'published_at',
    )
    list_filter = ('is_published', 'is_complete', 'is_forced_publish', 'cycle')
    search_fields = ('student__username', 'student__account_profile__student_number')
    readonly_fields = ('dimension_results', 'comments', 'evidence', 'updated_at')


admin.site.register(EvaluationReviewRequest)
admin.site.register(EvaluationResultVersion)
admin.site.register(EvaluationExportLog)
