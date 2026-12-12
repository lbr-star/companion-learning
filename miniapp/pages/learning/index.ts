import { request, ApiError } from '../../utils/api'

Page({
  data: { loading: true, courses: [] as any[], courseIndex: 0, sections: [] as any[], error: '' },
  onLoad() { void this.loadCourses() },
  onPullDownRefresh() { void this.loadCourses().finally(() => wx.stopPullDownRefresh()) },
  async loadCourses() {
    this.setData({ loading: true, error: '' })
    try {
      const page = await request<any>('/courses/?page_size=100')
      this.setData({ courses: page.items || [], courseIndex: 0 })
      if (page.items?.length) await this.loadCatalog(page.items[0].id)
    } catch (error) { this.setData({ error: error instanceof ApiError ? error.message : '课程加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  async loadCatalog(courseId: number) {
    const sections = await request<any[]>(`/courses/${courseId}/catalog/`)
    this.setData({ sections: sections.map((section: any, si: number) => ({
      ...section, expanded: si === 0,
      tasks: section.tasks.map((task: any, ti: number) => ({ ...task, expanded: si === 0 && ti === 0 })),
    })) })
  },
  async changeCourse(e: WechatMiniprogram.PickerChange) {
    const courseIndex = Number(e.detail.value)
    this.setData({ courseIndex, loading: true, error: '' })
    try { await this.loadCatalog(this.data.courses[courseIndex].id) }
    catch (error) { this.setData({ error: error instanceof Error ? error.message : '目录加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
  toggleSection(e: WechatMiniprogram.TouchEvent) {
    const index = Number(e.currentTarget.dataset.index)
    this.setData({ [`sections[${index}].expanded`]: !this.data.sections[index].expanded })
  },
  toggleTask(e: WechatMiniprogram.TouchEvent) {
    const section = Number(e.currentTarget.dataset.section), task = Number(e.currentTarget.dataset.task)
    this.setData({ [`sections[${section}].tasks[${task}].expanded`]: !this.data.sections[section].tasks[task].expanded })
  },
  openPoint(e: WechatMiniprogram.TouchEvent) {
    const id = Number(e.currentTarget.dataset.id), page = String(e.currentTarget.dataset.page)
    wx.navigateTo({ url: `/pages/${page}/index?knowledgePointId=${id}` })
  },
})
