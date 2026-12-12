import { request, ApiError } from '../../utils/api'

let sessionStartedAt = Date.now()

Page({
  data: {
    loading: true, groups: [] as any[], expandedGroup: '', selected: null as any,
    progress: 0, learningNote: '', question: '', difficulty: 0,
    difficultyOptions: ['未选择', '1 很容易', '2 较容易', '3 适中', '4 较难', '5 很难'],
    saving: false, error: '', message: '', pointFilter: 0,
  },
  onLoad(options: Record<string, string | undefined>) {
    this.setData({ pointFilter: Number(options.knowledgePointId || 0) })
    void this.load()
  },
  onPullDownRefresh() { void this.load().finally(() => wx.stopPullDownRefresh()) },
  async load() {
    this.setData({ loading: true, error: '' })
    try {
      const page = await request<any>('/prestudy/tasks/?page_size=100')
      const tasks = (page.items || []).filter((item: any) => !this.data.pointFilter || item.knowledge_point_id === this.data.pointFilter)
      const map = new Map<string, any>()
      tasks.forEach((item: any) => {
        const path = item.catalog_path
        const key = String(item.knowledge_point_id || `other-${item.course_id}`)
        if (!map.has(key)) map.set(key, {
          key, title: path?.display_name || item.knowledge_point_title || `${item.course_name} · 其他预习`,
          courseName: item.course_name, tasks: [], completed: 0,
        })
        const group = map.get(key)
        group.tasks.push(item)
        if (item.my_record?.status === 'completed') group.completed += 1
      })
      const groups = Array.from(map.values())
      this.setData({ groups, expandedGroup: groups[0]?.key || '' })
    } catch (error) { this.setData({ error: error instanceof ApiError ? error.message : '预习任务加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  toggleGroup(e: WechatMiniprogram.TouchEvent) {
    const key = String(e.currentTarget.dataset.key)
    this.setData({ expandedGroup: this.data.expandedGroup === key ? '' : key, selected: null })
  },
  openTask(e: WechatMiniprogram.TouchEvent) {
    const id = Number(e.currentTarget.dataset.id)
    const task = this.data.groups.flatMap((group: any) => group.tasks).find((item: any) => item.id === id)
    const record = task?.my_record
    sessionStartedAt = Date.now()
    this.setData({ selected: task, progress: record?.progress || 0, learningNote: record?.learning_note || '', question: record?.question || '', difficulty: record?.difficulty || 0, message: '', error: '' })
  },
  closeTask() { this.setData({ selected: null }) },
  onProgress(e: WechatMiniprogram.SliderChange) { this.setData({ progress: e.detail.value }) },
  onNote(e: WechatMiniprogram.Input) { this.setData({ learningNote: e.detail.value }) },
  onQuestion(e: WechatMiniprogram.Input) { this.setData({ question: e.detail.value }) },
  onDifficulty(e: WechatMiniprogram.PickerChange) { this.setData({ difficulty: Number(e.detail.value) }) },
  copyResource() {
    if (this.data.selected?.resource_url) wx.setClipboardData({ data: this.data.selected.resource_url })
  },
  async save() {
    if (!this.data.selected || !this.data.selected.can_update) return
    this.setData({ saving: true, error: '', message: '' })
    try {
      const record = await request<any>(`/prestudy/tasks/${this.data.selected.id}/progress/`, 'POST', {
        progress: this.data.progress,
        learning_note: this.data.learningNote.trim(),
        question: this.data.question.trim(),
        difficulty: this.data.difficulty || null,
        session_seconds: Math.min(3600, Math.floor((Date.now() - sessionStartedAt) / 1000)),
      })
      const selected = { ...this.data.selected, my_record: record }
      this.setData({ selected, message: record.status === 'completed' ? '预习已完成' : '学习进度已保存' })
      sessionStartedAt = Date.now()
      await this.load()
      this.setData({ selected })
    } catch (error) { this.setData({ error: error instanceof Error ? error.message : '保存失败' }) }
    finally { this.setData({ saving: false }) }
  },
})
