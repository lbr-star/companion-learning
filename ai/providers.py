import json
import http.client
import urllib.error
import urllib.request
from dataclasses import dataclass

from django.conf import settings


class ProviderError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass
class CompletionResult:
    content: str
    request_id: str = ''
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    model_name: str = ''


class OpenAICompatibleClient:
    provider = 'openai_compatible'
    provider_label = '模型服务'

    def __init__(self, *, api_key, base_url, model, timeout, max_tokens):
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens

    @property
    def configured(self):
        return bool(self.api_key and self.model)

    def complete(self, messages):
        if not self.configured:
            raise ProviderError('not_configured', 'AI 服务尚未配置')
        return self._complete_with_model(messages, self.model)

    def _request_payload(self, messages, model):
        return {
            'model': model,
            'messages': messages,
            'stream': False,
            'temperature': 0.2,
            'max_tokens': self.max_tokens,
        }

    def _complete_with_model(self, messages, model, timeout=None):
        body = json.dumps(
            self._request_payload(messages, model),
            ensure_ascii=False,
        ).encode('utf-8')
        request = urllib.request.Request(
            f'{self.base_url}/chat/completions',
            data=body,
            headers={
                'Authorization': f'Bearer {self.api_key}',
                'Content-Type': 'application/json',
                'Accept': 'application/json',
            },
            method='POST',
        )
        try:
            with urllib.request.urlopen(
                request,
                timeout=self.timeout if timeout is None else timeout,
            ) as response:
                payload = json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            errors = {
                401: ('authentication_failed', f'{self.provider_label} API Key 无效或已过期'),
                403: ('authentication_failed', f'{self.provider_label} API Key 无权调用该模型'),
                402: ('insufficient_balance', f'{self.provider_label}账户余额不足或当前模型需要付费额度'),
                404: ('model_not_found', f'{self.provider_label}未找到所配置的模型'),
                429: ('provider_rate_limited', f'{self.provider_label}调用频率已达上限'),
            }
            code, message = errors.get(exc.code, ('provider_rejected', '模型服务拒绝了请求'))
            raise ProviderError(code, message) from exc
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            raise ProviderError('provider_unavailable', '模型服务暂时不可用') from exc
        except (ValueError, UnicodeDecodeError) as exc:
            raise ProviderError('invalid_provider_response', '模型服务返回格式异常') from exc
        try:
            content = payload['choices'][0]['message']['content'].strip()
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise ProviderError('invalid_provider_response', '模型服务未返回有效回答') from exc
        usage = payload.get('usage') or {}
        return CompletionResult(
            content=content,
            request_id=str(payload.get('id') or ''),
            prompt_tokens=usage.get('prompt_tokens'),
            completion_tokens=usage.get('completion_tokens'),
            model_name=str(payload.get('model') or model),
        )


class SiliconFlowClient(OpenAICompatibleClient):
    provider = 'siliconflow'
    provider_label = '硅基流动'

    def __init__(self):
        super().__init__(
            api_key=settings.SILICONFLOW_API_KEY,
            base_url=settings.SILICONFLOW_BASE_URL,
            model=settings.SILICONFLOW_MODEL,
            timeout=settings.SILICONFLOW_TIMEOUT,
            max_tokens=settings.SILICONFLOW_MAX_TOKENS,
        )


class ZhipuClient(OpenAICompatibleClient):
    provider = 'zhipu'
    provider_label = '智谱 AI'

    def __init__(self):
        super().__init__(
            api_key=settings.ZHIPU_API_KEY,
            base_url=settings.ZHIPU_BASE_URL,
            model=settings.ZHIPU_MODEL,
            timeout=settings.ZHIPU_TIMEOUT,
            max_tokens=settings.ZHIPU_MAX_TOKENS,
        )
        self.fallback_model = settings.ZHIPU_FALLBACK_MODEL.strip()
        self.primary_timeout = settings.ZHIPU_PRIMARY_TIMEOUT

    def _request_payload(self, messages, model):
        payload = super()._request_payload(messages, model)
        if model.lower().startswith('glm-4.7'):
            payload['thinking'] = {'type': settings.ZHIPU_THINKING_MODE}
        return payload

    def complete(self, messages):
        if not self.configured:
            raise ProviderError('not_configured', 'AI 服务尚未配置')
        try:
            return self._complete_with_model(messages, self.model, self.primary_timeout)
        except ProviderError as exc:
            fallback_allowed = exc.code in {
                'provider_rate_limited',
                'provider_unavailable',
            }
            if not fallback_allowed or not self.fallback_model or self.fallback_model == self.model:
                raise
            return self._complete_with_model(messages, self.fallback_model)


def get_ai_client():
    clients = {'siliconflow': SiliconFlowClient, 'zhipu': ZhipuClient}
    client_class = clients.get(settings.AI_PROVIDER)
    if not client_class:
        raise ProviderError('not_configured', 'AI 服务商配置不受支持')
    return client_class()
