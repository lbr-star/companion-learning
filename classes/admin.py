from django.contrib import admin

from .models import Enrollment, LearningClass


class EnrollmentInline(admin.TabularInline):
    model = Enrollment
    extra = 0
    autocomplete_fields = ('student',)


@admin.register(LearningClass)
class LearningClassAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'academic_year', 'owner', 'is_active')
    list_filter = ('academic_year', 'is_active')
    search_fields = ('code', 'name', 'owner__username', 'owner__first_name')
    autocomplete_fields = ('owner',)
    inlines = (EnrollmentInline,)


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ('student', 'learning_class', 'status', 'joined_at')
    list_filter = ('status', 'learning_class')
    search_fields = ('student__username', 'student__first_name', 'learning_class__code')
    autocomplete_fields = ('student', 'learning_class')
