import { request, uploadFile, openPrivateFile, ApiError } from '../../utils/api'

const format = (value: string | null) => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '不限时'
Page({
  data: { loading: true, submitting: false, items: [] as any[], selected: null as any, content: '', selectedFile: null as any, error: '', message: '' },
  onShow() { if (!this.data.selected) void this.load() },
  onPullDownRefresh() { void this.load().finally(() => wx.stopPullDownRefresh()) },
  async load() {
    this.setData({ loading: true, error: '' })
    try {
      const page = await request<any>('/assignments/?page_size=100')
      const items = page.items.map((x: any) => ({ ...x, due_text: format(x.due_at), state_text: x.my_submission?.status === 'graded' ? '已批改' : x.my_submission ? '已提交' : x.can_submit ? '待完成' : '已关闭' }))
      this.setData({ items })
    } catch (error) { this.setData({ error: error instanceof ApiError ? error.message : '加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  open(e: WechatMiniprogram.TouchEvent) {
    const selected = this.data.items.find((x: any) => x.id === Number(e.currentTarget.dataset.id))
    this.setData({ selected, content: selected?.my_submission?.content || '', selectedFile: null, message: '', error: '' })
  },
  back() { this.setData({ selected: null, content: '', selectedFile: null, message: '', error: '' }) },
  onContent(e: WechatMiniprogram.Input) { this.setData({ content: e.detail.value }) },
  chooseFile() {
    wx.chooseMessageFile({
      count: 1,
      type: 'file',
      extension: ['pdf', 'doc', 'docx', 'txt', 'png', 'jpg', 'jpeg'],
      success: result => {
        const file = result.tempFiles[0]
        if (file.size > 10 * 1024 * 1024) return wx.showToast({ title: '附件不能超过 10 MB', icon: 'none' })
        this.setData({ selectedFile: file })
      },
    })
  },
  async openAttachment() {
    const attachment = this.data.selected?.my_submission?.attachment
    if (!attachment) return
    wx.showLoading({ title: '下载中' })
    try { await openPrivateFile(attachment.download_url, attachment.name) }
    catch (error) { this.setData({ error: error instanceof Error ? error.message : '附件打开失败' }) }
    finally { wx.hideLoading() }
  },
  async submit() {
    if (!this.data.selected) return
    this.setData({ submitting: true, error: '' })
    try {
      if (this.data.selectedFile) {
        await uploadFile(`/assignments/${this.data.selected.id}/submit/`, this.data.selectedFile.path, { content: this.data.content })
      } else {
        await request(`/assignments/${this.data.selected.id}/submit/`, 'POST', { content: this.data.content })
      }
      this.setData({ selected: null, selectedFile: null, message: '作业已提交' })
      await this.load()
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '提交失败' }) }
    finally { this.setData({ submitting: false }) }
  },
})
