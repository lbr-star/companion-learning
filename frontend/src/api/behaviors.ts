import { downloadFile, request } from './client'
import type { Paginated } from './learning'

export interface BehaviorEvent {
  id: number
  event_code: string
  actor_id: number | null
  actor_name: string
  actor_number: string
  actor_role: 'student' | 'teacher' | 'admin' | 'system'
  student_id: number | null
  student_name: string
  student_number: string
  course_id: number | null
  course_name: string
  learning_class_id: number | null
  class_name: string
  knowledge_point_id: number | null
  knowledge_point_code: string
  knowledge_point_title: string
  task_type: string
  task_id: string
  task_title: string
  behavior_type: string
  behavior_label: string
  result_status: string
  result_summary: string
  score: string | null
  progress: number | null
  badge_title: string
  source_app: string
  source_model: string
  source_id: string
  previous_event_code: string
  origin_event_code: string
  occurred_at: string
}

export interface BehaviorOptions {
  behavior_types: Array<{ value: string; label: string }>
  source_apps: string[]
  result_statuses: Array<{ value: string; label: string }>
  export_fields: Array<{ value: string; label: string }>
  required_export_fields: Array<{ value: string; label: string }>
}

export type BehaviorFilters = {
  actor_role: string
  course_id: number
  class_id: number
  knowledge_point_id: number
  behavior_type: string
  result_status: string
  source_app: string
  date_from: string
  date_to: string
  search: string
}

function params(filters: BehaviorFilters, page = 1, pageSize = 20) {
  const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
  Object.entries(filters).forEach(([key, value]) => {
    if (value !== '' && value !== 0) query.set(key, String(value))
  })
  return query
}

export const behaviorApi = {
  list: (filters: BehaviorFilters, page = 1, pageSize = 20) =>
    request<Paginated<BehaviorEvent>>(`/behavior-events/?${params(filters, page, pageSize)}`),
  options: () => request<BehaviorOptions>('/behavior-events/options/'),
  export: (filters: BehaviorFilters, fields: string[], preset = '') => {
    const query = params(filters, 1, 100)
    if (fields.length) query.set('fields', fields.join(','))
    if (preset) query.set('preset', preset)
    query.delete('page')
    query.delete('page_size')
    return downloadFile(`/behavior-events/export/?${query}`, '行为关联数据.xlsx')
  },
}

