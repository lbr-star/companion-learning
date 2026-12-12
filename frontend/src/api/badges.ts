import { request } from './client'

export interface BadgeDefinition {
  code: string
  title: string
  category: 'daily' | 'challenge' | 'collection'
  description: string
  points: number
  icon: string
  daily: boolean
}

export interface BadgeAward {
  id: number
  code: string
  title: string
  category: string
  points: number
  award_date: string
  awarded_at: string
  class_id: number | null
  class_name: string
  course_id: number | null
  course_name: string
  knowledge_point_id: number | null
  knowledge_point_title: string
  source_type: string
  source_label: string
  evidence: Record<string, unknown>
  status: 'active' | 'revoked'
  revoke_reason: string
}

export interface BadgeCard extends BadgeDefinition {
  count: number
  earned_today: boolean
  total_points: number
}

export interface StudentBadgeOverview {
  today: string
  total_count: number
  total_points: number
  distinct_base_count: number
  collection_target: number
  tier: { code: string; title: string; next_at: number }
  badges: BadgeCard[]
  history: BadgeAward[]
}

export interface ClassBadgeRow {
  student_id: number
  student_name: string
  student_number: string
  today_count: number
  today_awards: BadgeAward[]
  total_count: number
  total_points: number
  distinct_base_count: number
  tier: { code: string; title: string; next_at: number }
}

export interface ClassBadgeOverview {
  date: string
  class: { id: number; name: string }
  course: { id: number; name: string } | null
  courses: Array<{ id: number; code: string; name: string }>
  rows: ClassBadgeRow[]
}

export const badgeApi = {
  definitions: () => request<BadgeDefinition[]>('/badges/definitions/'),
  mine: () => request<StudentBadgeOverview>('/badges/me/'),
  classOverview: (classId: number, date: string, courseId?: number) => {
    const params = new URLSearchParams({ class_id: String(classId), date })
    if (courseId) params.set('course_id', String(courseId))
    return request<ClassBadgeOverview>(`/badges/class-overview/?${params}`)
  },
  manualAward: (payload: Record<string, unknown>) => request<{ created: boolean; award: BadgeAward }>(
    '/badges/manual-award/', { method: 'POST', body: JSON.stringify(payload) },
  ),
  revoke: (id: number, reason: string) => request<BadgeAward>(`/badges/awards/${id}/revoke/`, {
    method: 'POST', body: JSON.stringify({ reason }),
  }),
}

