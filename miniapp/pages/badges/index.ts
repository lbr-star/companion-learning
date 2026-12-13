import { request, ApiError } from '../../utils/api'

const CATEGORY_LABELS: Record<string, string> = {
  daily: '每日坚持',
  challenge: '闯关成就',
  collection: '集章荣誉',
}

const BADGE_EMOJI: Record<string, string> = {
  'attendance-achiever': '⏰',
  'preview-pioneer': '📖',
  'coding-helper': '💻',
  'inquisitive-learner': '💡',
  'preprocessing-engineer': '🔧',
  'feature-engineering-expert': '🧩',
  'algorithm-achiever': '🏆',
  'learning-companion-star': '🌟',
}

Page({
  data: {
    loading: true,
    error: '',
    overview: null as any,
    collectionPercent: 0,
    badges: [] as any[],
    history: [] as any[],
  },
  onLoad() { void this.load() },
  onPullDownRefresh() { void this.load().finally(() => wx.stopPullDownRefresh()) },
  async load() {
    this.setData({ loading: true, error: '' })
    try {
      const overview = await request<any>('/badges/me/')
      const target = Number(overview.collection_target || 0)
      const distinct = Number(overview.distinct_base_count || 0)
      const collectionPercent = target > 0 ? Math.min(100, Math.round(distinct / target * 100)) : 0
      const badges = (overview.badges || []).map((item: any) => ({
        ...item,
        category_label: CATEGORY_LABELS[item.category] || '荣誉',
        emoji: BADGE_EMOJI[item.icon] || BADGE_EMOJI[item.code] || '🏅',
      }))
      const history = (overview.history || []).slice(0, 30)
      this.setData({ overview, collectionPercent, badges, history })
    } catch (error) {
      this.setData({ error: error instanceof ApiError ? error.message : '奖章数据加载失败' })
    } finally {
      this.setData({ loading: false })
    }
  },
})
