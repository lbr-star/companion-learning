import { request, ApiError } from '../../utils/api'

const clamp = (value: unknown) => Math.max(0, Math.min(100, Number(value || 0)))

Page({
  data: { loading: true, overview: null as any, profile: null as any, evaluation: [] as any[], prestudy: [] as any[], challenge: [] as any[], peer: [] as any[], error: '' },
  onLoad() { void this.load() },
  onPullDownRefresh() { void this.load().finally(() => wx.stopPullDownRefresh()) },
  async load() {
    this.setData({ loading: true, error: '' })
    try {
      const overview = await request<any>('/analytics/overview/')
      const profile = overview.personal_profile
      if (profile) profile.initial = String(profile.student.name || '学').slice(0, 1)
      this.setData({
        overview, profile,
        evaluation: (profile?.trends?.evaluation || []).map((item: any) => ({ ...item, width: clamp(item.composite), value: item.composite ?? '—' })),
        prestudy: (profile?.trends?.prestudy || []).map((item: any) => ({ ...item, width: clamp(item.progress), value: `${item.progress}%` })),
        challenge: (profile?.trends?.challenge || []).map((item: any) => ({ ...item, width: clamp(item.percentage), value: `${item.percentage}%` })),
        peer: (profile?.trends?.peer || []).map((item: any) => ({ ...item, width: clamp(item.score), value: item.score ?? '—' })),
      })
    } catch (error) { this.setData({ error: error instanceof ApiError ? error.message : '成长档案加载失败' }) }
    finally { this.setData({ loading: false }) }
  },
})
