import hashlib
import json
import secrets
from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from .models import AccountProfile, MiniProgramSession, WechatIdentity
from .services import can_access, profile_for

BIND_TICKET_SALT = 'accounts.mini.bind.v1'


class WechatLoginError(ValueError):
    pass


def exchange_wechat_code(code):
    if not settings.WECHAT_MINIAPP_ENABLED:
        raise WechatLoginError('小程序登录功能尚未启用')
    if not settings.WECHAT_APP_ID or not settings.WECHAT_APP_SECRET:
        raise WechatLoginError('服务器尚未配置微信小程序凭据')
    query = urlencode({
        'appid': settings.WECHAT_APP_ID,
        'secret': settings.WECHAT_APP_SECRET,
        'js_code': code,
        'grant_type': 'authorization_code',
    })
    try:
        with urlopen(
            f'https://api.weixin.qq.com/sns/jscode2session?{query}',
            timeout=settings.WECHAT_HTTP_TIMEOUT,
        ) as response:
            payload = json.loads(response.read(8192).decode('utf-8'))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise WechatLoginError('微信登录服务暂时不可用，请稍后重试') from exc
    if payload.get('errcode') or not payload.get('openid'):
        raise WechatLoginError('微信登录凭证无效或已过期')
    return {
        'appid': settings.WECHAT_APP_ID,
        'openid': payload['openid'],
        'unionid': payload.get('unionid', ''),
    }


def create_bind_ticket(identity_data):
    return signing.dumps(identity_data, salt=BIND_TICKET_SALT, compress=True)


def read_bind_ticket(ticket):
    try:
        return signing.loads(
            ticket, salt=BIND_TICKET_SALT, max_age=settings.WECHAT_BIND_TICKET_SECONDS,
        )
    except signing.BadSignature as exc:
        raise WechatLoginError('绑定凭证无效或已过期，请重新打开小程序') from exc


def issue_mini_token(user):
    profile = profile_for(user)
    if not profile:
        raise WechatLoginError('账号资料不存在')
    raw_token = secrets.token_urlsafe(32)
    session = MiniProgramSession.objects.create(
        user=user,
        token_hash=hashlib.sha256(raw_token.encode('ascii')).hexdigest(),
        password_version=profile.password_version,
        expires_at=timezone.now() + timedelta(days=settings.WECHAT_TOKEN_DAYS),
    )
    return raw_token, session


@transaction.atomic
def bind_wechat_identity(*, user, identity_data):
    profile = profile_for(user)
    if not profile or profile.role != AccountProfile.Role.STUDENT or not can_access(user):
        raise WechatLoginError('只有已启用的学生账号可以绑定小程序')
    appid = identity_data['appid']
    openid = identity_data['openid']
    existing = WechatIdentity.objects.select_for_update().filter(appid=appid, openid=openid).first()
    if existing and existing.user_id != user.pk:
        raise WechatLoginError('该微信账号已绑定其他学生账号')
    own = WechatIdentity.objects.select_for_update().filter(user=user).first()
    if own and (own.appid != appid or own.openid != openid):
        raise WechatLoginError('该学生账号已绑定其他微信账号，请联系教师解绑')
    identity, _ = WechatIdentity.objects.update_or_create(
        user=user,
        defaults={
            'appid': appid,
            'openid': openid,
            'unionid': identity_data.get('unionid', ''),
            'last_login_at': timezone.now(),
        },
    )
    return identity
