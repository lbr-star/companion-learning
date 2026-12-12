import hashlib

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

from .models import MiniProgramSession
from .services import can_access, profile_for


class MiniProgramTokenAuthentication(BaseAuthentication):
    keyword = b'bearer'

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if not parts or parts[0].lower() != self.keyword:
            return None
        if len(parts) != 2:
            raise AuthenticationFailed('无效的小程序登录凭证')
        try:
            raw_token = parts[1].decode('ascii')
        except UnicodeDecodeError as exc:
            raise AuthenticationFailed('无效的小程序登录凭证') from exc
        token_hash = hashlib.sha256(raw_token.encode('ascii')).hexdigest()
        session = MiniProgramSession.objects.select_related(
            'user', 'user__account_profile',
        ).filter(token_hash=token_hash).first()
        now = timezone.now()
        profile = profile_for(session.user) if session else None
        if (
            not session or session.revoked_at or session.expires_at <= now
            or not profile or session.password_version != profile.password_version
            or not can_access(session.user)
        ):
            raise AuthenticationFailed('小程序登录已失效，请重新登录')
        if session.last_used_at < now - timezone.timedelta(minutes=5):
            session.last_used_at = now
            session.save(update_fields=('last_used_at',))
        return session.user, session

    def authenticate_header(self, request):
        return 'Bearer'
