from django.contrib import admin

from .models import Course, CourseClass, CourseSection, CourseTask, KnowledgePoint


class CourseClassInline(admin.TabularInline):
    model = CourseClass
    extra = 0


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'teacher', 'is_active', 'updated_at')
    list_filter = ('is_active',)
    search_fields = ('code', 'name', 'teacher__username', 'teacher__first_name')
    autocomplete_fields = ('teacher',)
    inlines = (CourseClassInline,)


@admin.register(CourseSection)
class CourseSectionAdmin(admin.ModelAdmin):
    list_display = ('title', 'course', 'order', 'updated_at')
    list_filter = ('course',)
    search_fields = ('title', 'course__code', 'course__name')
    autocomplete_fields = ('course',)


@admin.register(CourseTask)
class CourseTaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'section', 'order', 'updated_at')
    list_filter = ('section__course',)
    search_fields = ('title', 'section__title', 'section__course__code', 'section__course__name')
    autocomplete_fields = ('section',)


@admin.register(KnowledgePoint)
class KnowledgePointAdmin(admin.ModelAdmin):
    list_display = ('code', 'title', 'course', 'task', 'periods', 'order', 'is_published')
    list_filter = ('is_published', 'course')
    search_fields = ('code', 'title', 'course__code', 'course__name')
    autocomplete_fields = ('course', 'task')
    readonly_fields = ('code', 'order')
