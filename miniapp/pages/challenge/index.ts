import { request, ApiError } from '../../utils/api'

type CodeOutput = { stdout: string; stderr: string }

const decorateLevels = (levels: any[]) => levels.map((level: any) => ({
  ...level, stars_text: level.best_stars ? `${'★'.repeat(level.best_stars)}` : (level.unlocked ? '开始' : '锁定'),
}))

Page({
  data: {
    loading: true, saving: false, campaigns: [] as any[], selected: null as any,
    levels: [] as any[], selectedLevel: null as any, questions: [] as any[],
    answers: {} as Record<string, string | string[]>, result: null as any,
    codeInputs: {} as Record<string, string>, codeOutputs: {} as Record<string, CodeOutput | null>, runningQuestion: 0,
    pointFilter: 0, error: '', message: '',
  },
  onLoad(options: Record<string, string | undefined>) {
    this.setData({ pointFilter: Number(options.knowledgePointId || 0) })
    void this.load()
  },
  onPullDownRefresh() { void this.load().finally(() => wx.stopPullDownRefresh()) },
  async load() {
    this.setData({ loading: true, error: '' })
    try {
      const page = await request<any>('/challenges/?page_size=100')
      const campaigns = (page.items || []).filter((item: any) => !this.data.pointFilter || item.knowledge_point_id === this.data.pointFilter)
      this.setData({ campaigns })
    } catch (error) { this.setData({ error: error instanceof ApiError ? error.message : '闯关任务加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  async openCampaign(e: WechatMiniprogram.TouchEvent) {
    const id = Number(e.currentTarget.dataset.id), selected = this.data.campaigns.find((item: any) => item.id === id)
    this.setData({ selected, loading: true, selectedLevel: null, result: null, error: '', message: '' })
    try { this.setData({ levels: decorateLevels(await request<any[]>(`/challenges/${id}/levels/`)) }) }
    catch (error) { this.setData({ error: error instanceof Error ? error.message : '关卡加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  back() {
    if (this.data.saving || this.data.runningQuestion) return
    if (this.data.selectedLevel) this.setData({ selectedLevel: null, questions: [], answers: {}, result: null, message: '' })
    else this.setData({ selected: null, levels: [], message: '', error: '' })
  },
  async openLevel(e: WechatMiniprogram.TouchEvent) {
    const id = Number(e.currentTarget.dataset.id), level = this.data.levels.find((item: any) => item.id === id)
    if (!level?.unlocked) return wx.showToast({ title: '请先通过上一关', icon: 'none' })
    this.setData({ loading: true, error: '', message: '', result: null })
    try {
      const questions = await request<any[]>(`/challenges/${this.data.selected.id}/levels/${id}/questions/`)
      const answers: Record<string, string | string[]> = {}
      questions.forEach((question: any) => { answers[String(question.id)] = question.question_type === 'multiple_choice' ? [] : '' })
      this.setData({ selectedLevel: level, questions, answers, codeInputs: {}, codeOutputs: {} })
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '题目加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  onChoice(e: WechatMiniprogram.CustomEvent<{ value: string }>) { this.setData({ [`answers.${e.currentTarget.dataset.id}`]: e.detail.value }) },
  onMultiple(e: WechatMiniprogram.CustomEvent<{ value: string[] }>) { this.setData({ [`answers.${e.currentTarget.dataset.id}`]: e.detail.value }) },
  onText(e: WechatMiniprogram.Input) { this.setData({ [`answers.${e.currentTarget.dataset.id}`]: e.detail.value }) },
  onCodeInput(e: WechatMiniprogram.Input) {
    this.setData({ [`codeInputs.${e.currentTarget.dataset.id}`]: e.detail.value })
  },
  async runCode(e: WechatMiniprogram.TouchEvent) {
    const { selected, selectedLevel, saving, runningQuestion } = this.data
    const id = Number(e.currentTarget.dataset.id)
    const source = this.data.answers[String(id)]
    if (!selected || !selectedLevel || saving || runningQuestion || typeof source !== 'string') return
    if (!source.trim()) {
      wx.showToast({ title: '请输入 Python 代码', icon: 'none' })
      return
    }
    const outputPath = `codeOutputs.${id}`
    this.setData({ runningQuestion: id, [outputPath]: null, error: '' })
    try {
      const path = `/challenges/${selected.id}/levels/${selectedLevel.id}/questions/${id}/run/`
      const output = await request<CodeOutput>(path, 'POST', { source, stdin: this.data.codeInputs[String(id)] || '' })
      this.setData({ [outputPath]: output })
    } catch (error) {
      this.setData({ error: error instanceof Error ? error.message : '运行失败，请稍后重试' })
    } finally { this.setData({ runningQuestion: 0 }) }
  },
  async submit() {
    if (!this.data.selected || !this.data.selectedLevel || this.data.saving || this.data.runningQuestion) return
    this.setData({ saving: true, error: '', message: '' })
    try {
      const result = await request<any>(`/challenges/${this.data.selected.id}/levels/${this.data.selectedLevel.id}/submit/`, 'POST', { answers: this.data.answers })
      const levels = decorateLevels(await request<any[]>(`/challenges/${this.data.selected.id}/levels/`))
      result.stars_text = `${'★'.repeat(result.stars)}${'☆'.repeat(3 - result.stars)}`
      this.setData({ result, levels, message: result.passed ? `本次通关 ${result.stars} 星，可继续挑战；累计奖励按各关最佳成绩统计。` : '本次未通关，查看解析后可以再次挑战。' })
      await this.load()
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '提交失败' }) }
    finally { this.setData({ saving: false }) }
  },
  retry() {
    const answers: Record<string, string | string[]> = {}
    this.data.questions.forEach((question: any) => { answers[String(question.id)] = question.question_type === 'multiple_choice' ? [] : '' })
    this.setData({ answers, result: null, message: '', codeInputs: {}, codeOutputs: {} })
  },
})
