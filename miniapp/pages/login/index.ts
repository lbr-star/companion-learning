import { request, loginWithWechat, saveSession, ApiError } from '../../utils/api'

Page({
  data: { loading: true, submitting: false, bindTicket: '', username: '', password: '', error: '' },
  onLoad() { void this.wechatLogin() },
  onUsername(e: WechatMiniprogram.Input) { this.setData({ username: e.detail.value }) },
  onPassword(e: WechatMiniprogram.Input) { this.setData({ password: e.detail.value }) },
  async wechatLogin() {
    this.setData({ loading: true, error: '' })
    try {
      const code = await loginWithWechat()
      const result = await request<any>('/mini/auth/login/', 'POST', { code })
      if (result.bound) {
        saveSession(result)
        wx.switchTab({ url: '/pages/home/index' })
      } else this.setData({ bindTicket: result.bind_ticket })
    } catch (error) {
      this.setData({ error: error instanceof ApiError ? error.message : '微信登录失败' })
    } finally { this.setData({ loading: false }) }
  },
  async bindAccount() {
    if (!this.data.username || !this.data.password) return this.setData({ error: '请输入用户名和密码' })
    this.setData({ submitting: true, error: '' })
    try {
      const result = await request<any>('/mini/auth/bind/', 'POST', {
        bind_ticket: this.data.bindTicket, username: this.data.username, password: this.data.password,
      })
      saveSession(result)
      wx.switchTab({ url: '/pages/home/index' })
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '绑定失败' }) }
    finally { this.setData({ submitting: false }) }
  },
})
