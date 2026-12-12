import { request, ApiError } from '../../utils/api'

Page({
  data: { user: {} as any, initial: '学', currentPassword: '', newPassword: '', submitting: false, error: '' },
  onShow() {
    const user = wx.getStorageSync('mini_user') || {}
    this.setData({ user, initial: (user.display_name || user.username || '学').slice(0, 1) })
  },
  onCurrent(e: WechatMiniprogram.Input) { this.setData({ currentPassword: e.detail.value }) },
  onNew(e: WechatMiniprogram.Input) { this.setData({ newPassword: e.detail.value }) },
  async changePassword() {
    if (!this.data.currentPassword || !this.data.newPassword) return this.setData({ error: '请完整填写密码' })
    this.setData({ submitting: true, error: '' })
    try {
      await request('/auth/password/', 'POST', { current_password: this.data.currentPassword, new_password: this.data.newPassword })
      wx.removeStorageSync('mini_token')
      wx.removeStorageSync('mini_user')
      wx.showToast({ title: '密码已修改，请重新登录', icon: 'none', duration: 1800 })
      setTimeout(() => wx.reLaunch({ url: '/pages/login/index' }), 1800)
    } catch (error) { this.setData({ error: error instanceof ApiError ? error.message : '修改失败' }) }
    finally { this.setData({ submitting: false }) }
  },
  async logout() {
    try { await request('/mini/auth/logout/', 'POST', {}) } catch (_error) { /* 本地仍然退出 */ }
    wx.removeStorageSync('mini_token')
    wx.removeStorageSync('mini_user')
    wx.reLaunch({ url: '/pages/login/index' })
  },
})
