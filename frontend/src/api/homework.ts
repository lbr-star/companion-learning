import { request } from './client'
import type { Paginated } from './learning'

export interface Attachment {
  id: number
  name: string
  size: number
  download_url: string
}

export interface Submission {
  id: number
  student_id: number
  student_name: string
  student_number: string
  content: string
  attachment: Attachment | null
  status: 'submitted' | 'graded'
  submitted_at: string
  updated_at: string
  score: string | null
  feedback: string
  graded_by_name: string
  graded_at: string | null
}

export interface Assignment {
  id: number
  course_id: number
  course_code: string
  course_name: string
  learning_class_id: number
  learning_class_name: string
  knowledge_point_id: number | null
  knowledge_point_title: string
  title: string
  description: string
  due_at: string | null
  max_score: string
  status: 'draft' | 'published' | 'closed'
  created_by_name: string
  created_at: string
  updated_at: string
  submission_count: number
  graded_count: number
  my_submission: Submission | null
  can_submit: boolean
}

export interface AssignmentPayload {
  course: number
  learning_class: number
  knowledge_point: number | null
  title: string
  description: string
  due_at: string | null
  max_score: string
  status: 'draft' | 'published' | 'closed'
}

export interface RosterItem {
  student_id: number
  student_name: string
  student_number: string
  submission: Submission | null
}

export interface SubmissionRoster {
  items: RosterItem[]
  student_count: number
  submitted_count: number
  graded_count: number
}

export const homeworkApi = {
  assignments: () => request<Paginated<Assignment>>('/assignments/?page_size=100'),
  createAssignment: (payload: AssignmentPayload) => request<Assignment>('/assignments/', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  updateAssignment: (id: number, payload: Partial<AssignmentPayload>) =>
    request<Assignment>(`/assignments/${id}/`, {
      method: 'PATCH', body: JSON.stringify(payload),
    }),
  closeAssignment: (id: number) => request<Record<string, never>>(`/assignments/${id}/`, {
    method: 'DELETE',
  }),
  submit: (id: number, content: string, attachment?: File | null) => {
    const body = new FormData()
    body.append('content', content)
    if (attachment) body.append('attachment', attachment)
    return request<Submission>(`/assignments/${id}/submit/`, { method: 'POST', body })
  },
  submissions: (id: number) => request<SubmissionRoster>(`/assignments/${id}/submissions/`),
  grade: (assignmentId: number, studentId: number, score: string, feedback: string) =>
    request<Submission>(`/assignments/${assignmentId}/submissions/${studentId}/grade/`, {
      method: 'PATCH', body: JSON.stringify({ score, feedback }),
    }),
  batchGrade: (assignmentId: number, grades: Array<{ student_id: number; score: string; feedback: string }>) =>
    request<{ count: number; items: Submission[] }>(`/assignments/${assignmentId}/submissions/batch-grade/`, {
      method: 'PATCH', body: JSON.stringify({ grades }),
    }),
}
