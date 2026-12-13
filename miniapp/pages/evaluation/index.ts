import { request, ApiError } from '../../utils/api'

Page({
  data: {
    loading: true, saving: false, cycles: [] as any[], cycleIndex: 0, selectedCycle: null as any,
    submissions: [] as any[], results: [] as any[], targetNumber: '', target: null as any,
    scoreRows: [] as any[], overallComment: '', reviewReasons: {} as Record<string, string>,
    versionsMap: {} as Record<string, any[]>, expandedVersions: {} as Record<string, boolean>,
    loadingVersionsId: 0,
    error: '', message: '',
  },
  onLoad() { void this.load() },
  onPullDownRefresh() { void this.load().finally(() => wx.stopPullDownRefresh()) },
  async load() {
    this.setData({ loading: true, error: '' })
    try {
      const [cyclePage, resultPage] = await Promise.all([
        request<any>('/evaluations/cycles/?page_size=100'),
        request<any>('/evaluations/results/?page_size=100'),
      ])
      const cycles = cyclePage.items || [], selectedCycle = cycles[this.data.cycleIndex] || cycles[0] || null
      const reviewLabels: Record<string, string> = { pending: '待老师处理', approved: '已处理并修正', rejected: '不予调整' }
      const results = (resultPage.items || []).map((item: any) => ({
        ...item,
        review_status_label: item.review_request ? (reviewLabels[item.review_request.status] || item.review_request.status) : '',
      }))
      this.setData({ cycles, selectedCycle, results, cycleIndex: selectedCycle ? Math.max(0, cycles.findIndex((item: any) => item.id === selectedCycle.id)) : 0 })
      if (selectedCycle) await this.loadSubmissions(selectedCycle.id)
    } catch (error) { this.setData({ error: error instanceof ApiError ? error.message : '评价数据加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  async loadSubmissions(cycleId: number) {
    const page = await request<any>(`/evaluations/cycles/${cycleId}/submissions/?page_size=100`)
    this.setData({ submissions: page.items || [] })
  },
  async changeCycle(e: WechatMiniprogram.PickerChange) {
    const cycleIndex = Number(e.detail.value), selectedCycle = this.data.cycles[cycleIndex]
    this.setData({ cycleIndex, selectedCycle, target: null, scoreRows: [], loading: true, error: '' })
    try { await this.loadSubmissions(selectedCycle.id) }
    catch (error) { this.setData({ error: error instanceof Error ? error.message : '互评记录加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  onTargetNumber(e: WechatMiniprogram.Input) { this.setData({ targetNumber: e.detail.value }) },
  async findTarget() {
    if (!this.data.selectedCycle || !this.data.targetNumber.trim()) return
    this.setData({ saving: true, error: '', message: '' })
    try {
      const target = await request<any>(`/evaluations/cycles/${this.data.selectedCycle.id}/peer-target/?student_number=${encodeURIComponent(this.data.targetNumber.trim())}`)
      const existing = this.data.submissions.find((item: any) => item.student_id === target.student_id && item.source === 'peer')
      const scoreRows = this.data.selectedCycle.dimensions.map((dimension: any) => {
        const score = existing?.scores?.find((item: any) => item.dimension_id === dimension.id)
        return { ...dimension, score: score?.score || '', comment: score?.comment || '' }
      })
      this.setData({ target, scoreRows, overallComment: existing?.overall_comment || '' })
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '未找到可评价的同学' }) }
    finally { this.setData({ saving: false }) }
  },
  onScore(e: WechatMiniprogram.Input) { this.setData({ [`scoreRows[${Number(e.currentTarget.dataset.index)}].score`]: e.detail.value }) },
  onComment(e: WechatMiniprogram.Input) { this.setData({ [`scoreRows[${Number(e.currentTarget.dataset.index)}].comment`]: e.detail.value }) },
  onOverall(e: WechatMiniprogram.Input) { this.setData({ overallComment: e.detail.value }) },
  cancelTarget() { this.setData({ target: null, scoreRows: [], overallComment: '' }) },
  async savePeer() {
    if (!this.data.selectedCycle || !this.data.target) return
    if (this.data.scoreRows.some((row: any) => row.score === '')) return this.setData({ error: '请为每个评价维度填写分数' })
    this.setData({ saving: true, error: '', message: '' })
    try {
      await request(`/evaluations/cycles/${this.data.selectedCycle.id}/submissions/`, 'POST', {
        source: 'peer', student_number: this.data.target.student_number,
        scores: this.data.scoreRows.map((row: any) => ({ dimension_id: row.id, score: row.score, comment: row.comment || '' })),
        overall_comment: this.data.overallComment.trim(),
      })
      this.setData({ message: this.data.target.already_evaluated ? '互评内容已更新' : '匿名互评已提交', target: null, targetNumber: '', scoreRows: [], overallComment: '' })
      await this.loadSubmissions(this.data.selectedCycle.id)
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '互评提交失败' }) }
    finally { this.setData({ saving: false }) }
  },
  async toggleVersions(e: WechatMiniprogram.TouchEvent) {
    const id = Number(e.currentTarget.dataset.id)
    const key = String(id)
    if (this.data.expandedVersions[key]) {
      this.setData({ [`expandedVersions.${key}`]: false })
      return
    }
    this.setData({ loadingVersionsId: id, error: '' })
    try {
      const list = await request<any[]>(`/evaluations/results/${id}/versions/`)
      const formatted = (list || []).map((item: any) => ({
        ...item,
        created_short: String(item.created_at || '').replace('T', ' ').slice(0, 16),
      }))
      this.setData({ [`versionsMap.${key}`]: formatted, [`expandedVersions.${key}`]: true })
    } catch (error) {
      this.setData({ error: error instanceof ApiError ? error.message : '历史版本加载失败' })
    } finally {
      this.setData({ loadingVersionsId: 0 })
    }
  },
  onReviewReason(e: WechatMiniprogram.Input) { this.setData({ [`reviewReasons.${e.currentTarget.dataset.id}`]: e.detail.value }) },
  async requestReview(e: WechatMiniprogram.TouchEvent) {
    const id = Number(e.currentTarget.dataset.id), reason = String(this.data.reviewReasons[String(id)] || '').trim()
    if (!reason) return this.setData({ error: '请先填写复核理由' })
    this.setData({ saving: true, error: '', message: '' })
    try {
      await request(`/evaluations/results/${id}/review-requests/`, 'POST', { reason })
      this.setData({ message: '复核申请已提交' })
      await this.load()
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '复核申请提交失败' }) }
    finally { this.setData({ saving: false }) }
  },
})
