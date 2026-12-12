from rest_framework.exceptions import NotAuthenticated, PermissionDenied
from rest_framework.permissions import BasePermission

from .services import can_access, role_for


class ActiveAccountPermission(BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            raise NotAuthenticated()
        if not can_access(request.user):
            raise PermissionDenied('账号尚未启用或已停用')
        allowed_roles = getattr(view, 'allowed_roles', None)
        if allowed_roles and role_for(request.user) not in allowed_roles:
            raise PermissionDenied('无权访问该资源')
        return True
