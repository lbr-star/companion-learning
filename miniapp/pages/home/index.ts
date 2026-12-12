import { request, ApiError } from '../../utils/api'

Page({
  data: { user: {} as any, message: '', error: '', attendanceOutcome: null as any },
  onShow() { this.setData({ user: wx.getStorageSync('mini_user') || {} }) },
  scan() {
    wx.scanCode({
      scanType: ['qrCode'],
      success: async result => {
        this.setData({ message: '', error: '', attendanceOutcome: null })
        try {
          const record = await request<any>('/mini/attendance/check-in/', 'POST', { qr_token: result.result })
          this.setData({
            message: `签到成功：${record.status_label}`,
            attendanceOutcome: record,
          })
          wx.vibrateShort({ type: 'medium' })
        } catch (error) { this.setData({ error: error instanceof ApiError ? error.message : '签到失败' }) }
      },
      fail: result => { if (!result.errMsg.includes('cancel')) this.setData({ error: '未能识别二维码' }) },
    })
  },
  attendance() { wx.switchTab({ url: '/pages/attendance/index' }) },
  homework() { wx.switchTab({ url: '/pages/homework/index' }) },
  openModule(e: WechatMiniprogram.TouchEvent) {
    const page = String(e.currentTarget.dataset.page || '')
    if (page) wx.navigateTo({ url: `/pages/${page}/index` })
  },
})
