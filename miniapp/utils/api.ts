import { API_BASE_URL } from './config'

type ApiEnvelope<T> = { success: boolean; data?: T; message?: string; error?: { code: string; message: string } }

export class ApiError extends Error {
  constructor(message: string, public code = 'request_failed', public status = 0) { super(message) }
}

export function request<T>(path: string, method: WechatMiniprogram.RequestOption['method'] = 'GET', data?: WechatMiniprogram.IAnyObject, timeout = 15000): Promise<T> {
  const token = wx.getStorageSync('mini_token') as string
  return new Promise((resolve, reject) => {
    wx.request<ApiEnvelope<T>>({
      url: `${API_BASE_URL}${path}`,
      method,
      data,
      timeout,
      header: token ? { Authorization: `Bearer ${token}` } : {},
      success(response) {
        const body = response.data
        if (response.statusCode >= 200 && response.statusCode < 300 && body.success && body.data !== undefined) {
          resolve(body.data)
          return
        }
        if (response.statusCode === 401 && !path.startsWith('/mini/auth/')) {
          wx.removeStorageSync('mini_token')
          wx.reLaunch({ url: '/pages/login/index' })
        }
        reject(new ApiError(body.error?.message || '请求失败', body.error?.code, response.statusCode))
      },
      fail(reason) {
        const detail = reason.errMsg ? `（${reason.errMsg}）` : ''
        reject(new ApiError(`网络连接失败，请检查开发者工具的“不校验合法域名”设置${detail}`, 'network_error'))
      },
    })
  })
}

export function loginWithWechat(): Promise<string> {
  return new Promise((resolve, reject) => wx.login({ success: r => r.code ? resolve(r.code) : reject(new Error('微信登录失败')), fail: reject }))
}

export function saveSession(payload: { token: string; user: unknown }) {
  wx.setStorageSync('mini_token', payload.token)
  wx.setStorageSync('mini_user', payload.user)
}

export function uploadFile<T>(path: string, filePath: string, formData: Record<string, string>): Promise<T> {
  const token = wx.getStorageSync('mini_token') as string
  return new Promise((resolve, reject) => {
    wx.uploadFile({
      url: `${API_BASE_URL}${path}`,
      filePath,
      name: 'attachment',
      formData,
      timeout: 30000,
      header: token ? { Authorization: `Bearer ${token}` } : {},
      success(response) {
        let body: ApiEnvelope<T>
        try { body = JSON.parse(response.data) as ApiEnvelope<T> }
        catch (_error) { return reject(new ApiError('服务器返回了无法识别的上传结果', 'invalid_response', response.statusCode)) }
        if (response.statusCode >= 200 && response.statusCode < 300 && body.success && body.data !== undefined) {
          resolve(body.data)
          return
        }
        reject(new ApiError(body.error?.message || '附件上传失败', body.error?.code, response.statusCode))
      },
      fail(reason) { reject(new ApiError(`附件上传失败（${reason.errMsg}）`, 'upload_failed')) },
    })
  })
}

export function openPrivateFile(path: string, fileName: string): Promise<void> {
  const token = wx.getStorageSync('mini_token') as string
  return new Promise((resolve, reject) => {
    wx.downloadFile({
      url: `${API_BASE_URL}${path.replace('/api/v1', '')}`,
      header: token ? { Authorization: `Bearer ${token}` } : {},
      timeout: 30000,
      success(response) {
        if (response.statusCode !== 200) return reject(new ApiError('附件下载失败', 'download_failed', response.statusCode))
        if (/\.(png|jpe?g)$/i.test(fileName)) {
          wx.previewImage({ urls: [response.tempFilePath], success: () => resolve(), fail: reject })
        } else {
          wx.openDocument({ filePath: response.tempFilePath, showMenu: true, success: () => resolve(), fail: reject })
        }
      },
      fail(reason) { reject(new ApiError(`附件下载失败（${reason.errMsg}）`, 'download_failed')) },
    })
  })
}
