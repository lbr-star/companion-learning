from django.contrib import admin

from .models import ChallengeAttempt, ChallengeBadgeAward, ChallengeCampaign, ChallengeLevel, ChallengeQuestion


class ChallengeLevelInline(admin.TabularInline):
    model = ChallengeLevel
    extra = 0


class ChallengeQuestionInline(admin.TabularInline):
    model = ChallengeQuestion
    extra = 0


@admin.register(ChallengeCampaign)
class ChallengeCampaignAdmin(admin.ModelAdmin):
    list_display = ('title', 'course', 'knowledge_point', 'learning_class', 'status', 'created_at')
    list_filter = ('status', 'course', 'learning_class')
    search_fields = ('title', 'course__name', 'learning_class__name')
    autocomplete_fields = ('course', 'learning_class', 'knowledge_point', 'created_by')
    inlines = (ChallengeLevelInline,)


@admin.register(ChallengeLevel)
class ChallengeLevelAdmin(admin.ModelAdmin):
    list_display = ('campaign', 'order', 'title', 'pass_score', 'points_reward')
    list_filter = ('campaign',)
    inlines = (ChallengeQuestionInline,)


@admin.register(ChallengeAttempt)
class ChallengeAttemptAdmin(admin.ModelAdmin):
    list_display = ('publication', 'class_at_submission', 'level', 'student', 'attempt_number', 'percentage', 'passed', 'stars', 'points_earned')
    list_filter = ('passed', 'stars', 'publication')
    readonly_fields = ('publication', 'class_at_submission', 'answers', 'result_details', 'score', 'total_score', 'percentage', 'passed', 'stars', 'points_earned')


@admin.register(ChallengeBadgeAward)
class ChallengeBadgeAwardAdmin(admin.ModelAdmin):
    list_display = ('campaign', 'student', 'title', 'awarded_at')
