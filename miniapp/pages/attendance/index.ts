import { request, ApiError } from '../../utils/api'

const format = (value: string) => new Date(value).toLocaleString('zh-CN', { hour12: false })
Page({
  data: { loading: true, items: [] as any[], error: '', message: '', leaveSessionId: 0, reason: '' },
  onShow() { void this.load() },
  onPullDownRefresh() { void this.load().finally(() => wx.stopPullDownRefresh()) },
  async load() {
    this.setData({ loading: true, error: '' })
    try {
      const page = await request<any>('/attendance/sessions/?page_size=100')
      this.setData({ items: page.items.map((x: any) => ({ ...x, status_label: x.status === 'open' ? '签到中' : '已结束', starts_text: format(x.starts_at), ends_text: format(x.ends_at) })) })
    } catch (error) { this.setData({ error: error instanceof ApiError ? error.message : '加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  scan() { wx.switchTab({ url: '/pages/home/index', success: () => wx.showToast({ title: '请点击扫码签到', icon: 'none' }) }) },
  openLeave(e: WechatMiniprogram.TouchEvent) { this.setData({ leaveSessionId: Number(e.currentTarget.dataset.id), reason: '' }) },
  onReason(e: WechatMiniprogram.Input) { this.setData({ reason: e.detail.value }) },
  cancelLeave() { this.setData({ leaveSessionId: 0, reason: '' }) },
  async submitLeave() {
    if (!this.data.reason.trim()) return wx.showToast({ title: '请填写请假原因', icon: 'none' })
    try {
      await request('/attendance/leaves/', 'POST', { session_id: this.data.leaveSessionId, reason: this.data.reason })
      this.setData({ leaveSessionId: 0, reason: '', message: '请假申请已提交' })
      await this.load()
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '提交失败' }) }
  },
})
