import { request, ApiError } from '../../utils/api'

Page({
  data: {
    loading: true, saving: false, items: [] as any[], selected: null as any,
    questions: [] as any[], answers: {} as Record<string, string | string[]>,
    result: null as any, error: '', message: '', pointFilter: 0,
  },
  onLoad(options: Record<string, string | undefined>) {
    this.setData({ pointFilter: Number(options.knowledgePointId || 0) })
    void this.load()
  },
  onPullDownRefresh() { void this.load().finally(() => wx.stopPullDownRefresh()) },
  async load() {
    this.setData({ loading: true, error: '' })
    try {
      const page = await request<any>('/practices/?page_size=100')
      const items = (page.items || []).filter((item: any) => !this.data.pointFilter || item.knowledge_point_id === this.data.pointFilter)
      this.setData({ items })
    } catch (error) { this.setData({ error: error instanceof ApiError ? error.message : '练习加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  async open(e: WechatMiniprogram.TouchEvent) {
    const id = Number(e.currentTarget.dataset.id), selected = this.data.items.find((item: any) => item.id === id)
    this.setData({ loading: true, error: '', message: '', result: selected?.my_latest_attempt || null })
    try {
      const questions = await request<any[]>(`/practices/${id}/questions/`)
      const answers: Record<string, string | string[]> = {}
      questions.forEach((question: any) => { answers[String(question.id)] = question.question_type === 'multiple_choice' ? [] : '' })
      this.setData({ selected, questions, answers })
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '题目加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  back() { this.setData({ selected: null, questions: [], answers: {}, result: null, message: '', error: '' }) },
  onChoice(e: WechatMiniprogram.CustomEvent<{ value: string }>) {
    const id = String(e.currentTarget.dataset.id)
    this.setData({ [`answers.${id}`]: e.detail.value })
  },
  onMultiple(e: WechatMiniprogram.CustomEvent<{ value: string[] }>) {
    const id = String(e.currentTarget.dataset.id)
    this.setData({ [`answers.${id}`]: e.detail.value })
  },
  onText(e: WechatMiniprogram.Input) {
    const id = String(e.currentTarget.dataset.id)
    this.setData({ [`answers.${id}`]: e.detail.value })
  },
  async submit() {
    if (!this.data.selected) return
    const practiceId = this.data.selected.id
    this.setData({ saving: true, error: '', message: '' })
    try {
      const result = await request<any>(`/practices/${practiceId}/submit/`, 'POST', { answers: this.data.answers })
      this.setData({ result, message: result.passed ? '练习已通过！' : '本次未通过，请查看解析后再练习。' })
      await this.load()
      this.setData({ selected: this.data.items.find((item: any) => item.id === practiceId) || this.data.selected, result })
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '提交失败' }) }
    finally { this.setData({ saving: false }) }
  },
  retry() {
    const answers: Record<string, string | string[]> = {}
    this.data.questions.forEach((question: any) => { answers[String(question.id)] = question.question_type === 'multiple_choice' ? [] : '' })
    this.setData({ answers, result: null, message: '' })
  },
  askAi() {
    if (this.data.result?.id) wx.navigateTo({ url: `/pages/ai/index?attemptId=${this.data.result.id}` })
  },
})
