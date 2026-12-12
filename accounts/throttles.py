import hashlib

from rest_framework.throttling import SimpleRateThrottle


class LoginAccountRateThrottle(SimpleRateThrottle):
    """Limit repeated attempts per IP/account pair without blocking a classroom NAT."""

    scope = 'login'

    def get_cache_key(self, request, view):
        username = request.data.get('username', '') if hasattr(request, 'data') else ''
        normalized_username = str(username).strip().casefold()[:150] or '<missing>'
        raw_ident = f'{self.get_ident(request)}:{normalized_username}'.encode('utf-8')
        ident = hashlib.sha256(raw_ident).hexdigest()
        return self.cache_format % {'scope': self.scope, 'ident': ident}


class MiniLoginRateThrottle(SimpleRateThrottle):
    scope = 'mini_login'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}
