import { request, ApiError } from '../../utils/api'

Page({
  data: {
    loading: true, sending: false, configured: false, model: '', courses: [] as any[],
    courseOptions: ['自由对话'], courseIndex: 0, points: [] as any[], pointOptions: ['不指定知识点'], pointIndex: 0,
    question: '', history: [] as any[], tutoring: null as any, followUps: [] as any[], followQuestion: '',
    error: '', message: '', attemptId: 0,
  },
  onLoad(options: Record<string, string | undefined>) {
    this.setData({ attemptId: Number(options.attemptId || 0) })
    void this.load()
  },
  onPullDownRefresh() { void this.load().finally(() => wx.stopPullDownRefresh()) },
  async load() {
    this.setData({ loading: true, error: '' })
    try {
      const [status, coursePage, historyPage] = await Promise.all([
        request<any>('/ai/status/'), request<any>('/courses/?page_size=100'), request<any>('/ai/questions/?page_size=50'),
      ])
      const courses = coursePage.items || []
      this.setData({ configured: status.configured, model: status.model, courses, courseOptions: ['自由对话', ...courses.map((item: any) => item.name)], history: historyPage.items || [] })
      if (this.data.attemptId && !this.data.tutoring) await this.generateTutoring()
    } catch (error) { this.setData({ error: error instanceof ApiError ? error.message : 'AI 助手加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  async changeCourse(e: WechatMiniprogram.PickerChange) {
    const courseIndex = Number(e.detail.value)
    this.setData({ courseIndex, pointIndex: 0, points: [], pointOptions: ['不指定知识点'] })
    if (!courseIndex) return
    try {
      const page = await request<any>(`/courses/${this.data.courses[courseIndex - 1].id}/knowledge-points/?page_size=100`)
      const points = page.items || []
      this.setData({ points, pointOptions: ['不指定知识点', ...points.map((item: any) => `${item.code} · ${item.title}`)] })
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '知识点加载失败' }) }
  },
  changePoint(e: WechatMiniprogram.PickerChange) { this.setData({ pointIndex: Number(e.detail.value) }) },
  onQuestion(e: WechatMiniprogram.Input) { this.setData({ question: e.detail.value }) },
  async ask() {
    const question = this.data.question.trim()
    if (!question) return
    const course = this.data.courseIndex ? this.data.courses[this.data.courseIndex - 1] : null
    const point = this.data.pointIndex ? this.data.points[this.data.pointIndex - 1] : null
    this.setData({ sending: true, error: '', message: '' })
    try {
      const interaction = await request<any>('/ai/questions/', 'POST', { course_id: course?.id || null, knowledge_point_id: point?.id || null, question }, 60000)
      this.setData({ history: [interaction, ...this.data.history], question: '', message: '小叮当已回答' })
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : 'AI 回答失败，请稍后重试' }) }
    finally { this.setData({ sending: false }) }
  },
  async generateTutoring() {
    if (!this.data.attemptId) return
    this.setData({ sending: true, error: '', message: '' })
    try {
      const tutoring = await request<any>('/ai/wrong-question-tutoring/', 'POST', { attempt_id: this.data.attemptId }, 120000)
      this.setData({ tutoring, message: '错题辅导已生成' })
      if (tutoring.status === 'succeeded') await this.loadFollowUps(tutoring.id)
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '错题辅导生成失败' }) }
    finally { this.setData({ sending: false }) }
  },
  async loadFollowUps(tutoringId: number) {
    const page = await request<any>(`/ai/wrong-question-tutoring/${tutoringId}/follow-ups/?page_size=20`)
    this.setData({ followUps: page.items || [] })
  },
  onFollowQuestion(e: WechatMiniprogram.Input) { this.setData({ followQuestion: e.detail.value }) },
  async askFollowUp() {
    if (!this.data.tutoring || !this.data.followQuestion.trim()) return
    this.setData({ sending: true, error: '', message: '' })
    try {
      const follow = await request<any>(`/ai/wrong-question-tutoring/${this.data.tutoring.id}/follow-ups/`, 'POST', { question: this.data.followQuestion.trim() }, 60000)
      this.setData({ followUps: [...this.data.followUps, follow], followQuestion: '', message: '追问已回答' })
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '追问失败' }) }
    finally { this.setData({ sending: false }) }
  },
})
