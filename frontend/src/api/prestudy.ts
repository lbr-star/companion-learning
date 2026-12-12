import { request } from './client'
import type { CatalogPath, Paginated } from './learning'

export interface PreviewRecord {
  id: number
  student_id: number
  student_name: string
  student_number: string
  status: 'in_progress' | 'completed'
  status_label: string
  progress: number
  learning_note: string
  question: string
  difficulty: number | null
  duration_seconds: number
  started_at: string
  completed_at: string | null
  updated_at: string
}

export interface PreviewTask {
  id: number
  course_id: number
  course_code: string
  course_name: string
  learning_class_id: number
  learning_class_name: string
  knowledge_point_id: number | null
  knowledge_point_title: string
  catalog_path: CatalogPath | null
  title: string
  instructions: string
  resource_url: string
  estimated_minutes: number
  due_at: string | null
  status: 'draft' | 'published' | 'closed'
  created_by_name: string
  created_at: string
  updated_at: string
  student_count: number
  started_count: number
  completed_count: number
  average_progress: number
  question_count: number
  my_record: PreviewRecord | null
  can_update: boolean
}

export interface PreviewTaskPayload {
  course: number
  learning_class: number
  knowledge_point: number | null
  title: string
  instructions: string
  resource_url: string
  estimated_minutes: number
  due_at: string | null
  status: 'draft' | 'published' | 'closed'
}

export interface PreviewProgressPayload {
  progress: number
  learning_note: string
  question: string
  difficulty: number | null
  session_seconds: number
}

export interface PreviewRosterItem {
  student_id: number
  student_name: string
  student_number: string
  record: PreviewRecord | null
}

export interface PreviewRoster {
  items: PreviewRosterItem[]
  student_count: number
  started_count: number
  completed_count: number
  not_started_count: number
  question_count: number
  average_progress: number
  average_duration_seconds: number
  average_difficulty: number | null
}

export const prestudyApi = {
  tasks: () => request<Paginated<PreviewTask>>('/prestudy/tasks/?page_size=100'),
  createTask: (payload: PreviewTaskPayload) => request<PreviewTask>('/prestudy/tasks/', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  updateTask: (id: number, payload: Partial<PreviewTaskPayload>) =>
    request<PreviewTask>(`/prestudy/tasks/${id}/`, {
      method: 'PATCH', body: JSON.stringify(payload),
    }),
  closeTask: (id: number) => request<Record<string, never>>(`/prestudy/tasks/${id}/`, {
    method: 'DELETE',
  }),
  saveProgress: (id: number, payload: PreviewProgressPayload) =>
    request<PreviewRecord>(`/prestudy/tasks/${id}/progress/`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  records: (id: number) => request<PreviewRoster>(`/prestudy/tasks/${id}/records/`),
  exportUrl: (id: number) => `/api/v1/prestudy/tasks/${id}/export/`,
}

