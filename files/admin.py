from django.contrib import admin

from .models import StoredFile


@admin.register(StoredFile)
class StoredFileAdmin(admin.ModelAdmin):
    list_display = ('original_name', 'owner', 'content_type', 'size', 'created_at')
    search_fields = ('original_name', 'owner__username', 'sha256')
    readonly_fields = ('owner', 'file', 'original_name', 'content_type', 'size', 'sha256', 'created_at')

    def has_add_permission(self, request):
        return False
