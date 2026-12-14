export interface ApiErrorBody {
  code: string
  message: string
  details: Record<string, unknown>
}

export interface ApiResponse<T> {
  success: boolean
  data?: T
  message?: string
  error?: ApiErrorBody
  request_id: string
}

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly code: string,
    public readonly status: number,
    public readonly requestId?: string,
    public readonly details: Record<string, unknown> = {},
  ) {
    super(message)
  }
}

function csrfToken(): string | undefined {
  return document.cookie.split('; ').find((item) => item.startsWith('csrftoken='))?.split('=')[1]
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase()
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && !csrfToken()) {
    await fetch('/api/v1/auth/csrf/', { credentials: 'same-origin' })
  }

  const headers = new Headers(options.headers)
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && csrfToken()) {
    headers.set('X-CSRFToken', decodeURIComponent(csrfToken()!))
  }

  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
      ...options,
      method,
      credentials: 'same-origin',
      headers,
      signal: options.signal ?? AbortSignal.timeout(15000),
    })
  } catch (error) {
    if (path.endsWith('/submit/')) {
      throw new ApiError('未收到提交结果，请先刷新查看作答记录，避免重复提交。', 'submission_unconfirmed', 0)
    }
    if (error instanceof DOMException && error.name === 'TimeoutError') {
      throw new ApiError('等待响应超时，请稍后重试。', 'timeout', 0)
    }
    throw new ApiError('网络连接失败，请稍后重试', 'network_error', 0)
  }

  const body = (await response.json()) as ApiResponse<T>
  if (!response.ok || !body.success || body.data === undefined) {
    throw new ApiError(body.error?.message ?? '请求失败', body.error?.code ?? 'request_failed',
      response.status, body.request_id, body.error?.details)
  }
  return body.data
}

export async function downloadFile(path: string, fallbackName: string): Promise<void> {
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
      credentials: 'same-origin', signal: AbortSignal.timeout(60000),
    })
  } catch {
    throw new ApiError('网络连接失败，请稍后重试', 'network_error', 0)
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as ApiResponse<never>
    throw new ApiError(body.error?.message ?? '导出失败', body.error?.code ?? 'request_failed', response.status)
  }
  const disposition = response.headers.get('Content-Disposition') ?? ''
  const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  const fileName = encodedName ? decodeURIComponent(encodedName) : fallbackName
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.click()
  URL.revokeObjectURL(url)
}
