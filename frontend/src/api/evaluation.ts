import { request } from './client'
import type { Paginated } from './learning'

export interface EvaluationDimension {
  id: number
  name: string
  description: string
  weight: string
  max_score: string
  created_by_name: string
  is_active: boolean
}

export interface StudentEvaluation {
  id: number
  dimension_id: number
  dimension_name: string
  weight_snapshot: string
  max_score_snapshot: string
  course_id: number
  course_name: string
  learning_class_id: number
  learning_class_name: string
  student_id: number
  student_name: string
  student_number: string
  evaluator_name: string
  period: string
  score: string
  weighted_score: string
  comment: string
  created_at: string
  updated_at: string
}

export interface EvaluationPayload {
  dimension_id: number
  course_id: number
  learning_class_id: number
  student_id: number
  period: string
  score: string
  comment: string
}

export interface CycleDimension {
  id: number
  name: string
  description: string
  weight: string
  max_score: string
  order: number
  is_active: boolean
  metric_binding: Record<string, string>
}

export interface EvaluationCycle {
  id: number
  course_id: number
  course_name: string
  learning_class_id: number
  learning_class_name: string
  title: string
  starts_at: string
  ends_at: string
  status: 'draft' | 'open' | 'review' | 'published' | 'archived'
  status_label: string
  required_peer_count: number
  teacher_weight: string
  peer_weight: string
  ai_weight: string
  practice_score_policy: 'best' | 'latest'
  practice_daily_cap: number
  attendance_late_weight: string
  partial_credit_enabled: boolean
  dimensions: CycleDimension[]
  published_at: string | null
  created_at: string
  updated_at: string
}

export interface EvaluationScoreInput {
  dimension_id: number
  score: string
  comment: string
}

export interface CycleSubmission {
  id: number
  cycle_id: number
  student_id: number
  student_name: string
  student_number: string
  evaluator_name: string | null
  evaluator_number: string | null
  source: 'teacher' | 'peer' | 'ai'
  source_label: string
  status: 'draft' | 'submitted' | 'approved' | 'rejected'
  status_label: string
  overall_comment: string
  evidence: Record<string, unknown>
  data_sufficient: boolean
  is_valid: boolean
  invalid_reason: string
  scores: Array<{
    dimension_id: number
    dimension_name: string
    score: string
    max_score: string
    comment: string
  }>
  submitted_at: string | null
  updated_at: string
}

export interface EvaluationDashboardRow {
  student_id: number
  student_name: string
  student_number: string
  result_id: number | null
  peer_given: number
  peer_required: number
  peer_received: number
  teacher_done: boolean
  ai_status: 'missing' | 'draft' | 'approved' | 'rejected'
  ai_data_sufficient: boolean | null
  ai_missing_modules: string[]
  teacher_score: string | null
  peer_score: string | null
  ai_score: string | null
  composite_score: string | null
  is_complete: boolean
  completion_blockers: Array<{ code: string; message: string }>
  can_publish: boolean
  can_force_publish: boolean
  is_published: boolean
  version: number
  is_forced_publish: boolean
  publish_reason: string
  review_request: null | {
    id: number
    reason: string
    status: 'pending' | 'approved' | 'rejected'
    response: string
  }
  warnings: string[]
}

export interface EvaluationDashboard {
  summary: {
    student_count: number
    peer_completed: number
    teacher_completed: number
    ai_generated: number
    ai_pending_review: number
    published: number
    pending_reviews: number
  }
  students: EvaluationDashboardRow[]
}

export interface TeacherBatchPlan {
  requested: number
  eligible: number
  will_create: number
  will_overwrite: number
  will_skip: number
  skipped_students: Array<{
    student_id: number
    student_name: string
    reason: string
  }>
  created?: number
  overwritten?: number
  skipped?: number
}

export interface EvaluationResult {
  id: number
  cycle_id: number
  cycle_title: string
  course_name: string
  learning_class_name: string
  student_id: number
  student_name: string
  student_number: string
  teacher_score: string | null
  peer_score: string | null
  ai_score: string | null
  composite_score: string | null
  dimension_results: Array<{
    dimension_id: number
    name: string
    weight: string
    teacher_score: string | null
    peer_score: string | null
    ai_score: string | null
    score: string | null
  }>
  comments: { teacher: string[]; peer: string[]; ai: string[] }
  evidence: Record<string, unknown>
  is_complete: boolean
  is_provisional: boolean
  is_forced_publish: boolean
  publish_reason: string
  is_published: boolean
  version: number
  published_at: string | null
  review_request: null | {
    id: number
    result_version: number
    reason: string
    status: 'pending' | 'approved' | 'rejected'
    response: string
    created_at: string
  }
}

export interface EvaluationResultVersionItem {
  id: number
  version: number
  published_by_name: string
  created_at: string
  snapshot: {
    teacher_score: string | null
    peer_score: string | null
    ai_score: string | null
    composite_score: string | null
    dimension_results?: Array<{
      dimension_id: number
      name: string
      weight: string
      teacher_score: string | null
      peer_score: string | null
      ai_score: string | null
      score: string | null
    }>
    is_complete?: boolean
    is_provisional?: boolean
    is_forced_publish?: boolean
    publish_reason?: string
    completion_blockers?: Array<{ code: string; message: string }>
    rule_snapshot?: {
      rule_version?: string
      source_weights?: { teacher: string; peer: string; ai: string }
      practice_score_policy?: string
      practice_daily_cap?: number
      attendance_late_weight?: string
      partial_credit_enabled?: boolean
      required_peer_count?: number
    }
  }
}

export const evaluationApi = {
  dimensions: (includeInactive = false) => request<EvaluationDimension[]>(
    `/evaluations/dimensions/${includeInactive ? '?include_inactive=1' : ''}`,
  ),
  createDimension: (payload: Omit<EvaluationDimension, 'id' | 'created_by_name'>) =>
    request<EvaluationDimension>('/evaluations/dimensions/', {
      method: 'POST', body: JSON.stringify(payload),
    }),
  updateDimension: (id: number, payload: Partial<EvaluationDimension>) =>
    request<EvaluationDimension>(`/evaluations/dimensions/${id}/`, {
      method: 'PATCH', body: JSON.stringify(payload),
    }),
  records: (params: Record<string, string | number | undefined> = {}) => {
    const query = new URLSearchParams({ page_size: '100' })
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== '') query.set(key, String(value))
    })
    return request<Paginated<StudentEvaluation>>(`/evaluations/records/?${query}`)
  },
  saveRecord: (payload: EvaluationPayload) => request<StudentEvaluation>('/evaluations/records/', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  cycles: (params: Record<string, string | number | undefined> = {}) => {
    const query = new URLSearchParams({ page_size: '100' })
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== '') query.set(key, String(value))
    })
    return request<Paginated<EvaluationCycle>>(`/evaluations/cycles/?${query}`)
  },
  createCycle: (payload: Record<string, unknown>) => request<EvaluationCycle>('/evaluations/cycles/', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  updateCycle: (id: number, payload: Record<string, unknown>) =>
    request<EvaluationCycle>(`/evaluations/cycles/${id}/`, {
      method: 'PATCH', body: JSON.stringify(payload),
    }),
  peerTarget: (cycleId: number, studentNumber: string) => request<{
    student_id: number
    student_number: string
    student_name: string
    already_evaluated: boolean
  }>(`/evaluations/cycles/${cycleId}/peer-target/?student_number=${encodeURIComponent(studentNumber)}`),
  submissions: (cycleId: number, params: Record<string, string | number | undefined> = {}) => {
    const query = new URLSearchParams({ page_size: '100' })
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== '') query.set(key, String(value))
    })
    return request<Paginated<CycleSubmission>>(
      `/evaluations/cycles/${cycleId}/submissions/?${query}`,
    )
  },
  saveSubmission: (cycleId: number, payload: Record<string, unknown>) =>
    request<CycleSubmission>(`/evaluations/cycles/${cycleId}/submissions/`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  teacherBatch: (cycleId: number, payload: Record<string, unknown>) =>
    request<TeacherBatchPlan>(`/evaluations/cycles/${cycleId}/teacher-batch/`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  dashboard: (cycleId: number) =>
    request<EvaluationDashboard>(`/evaluations/cycles/${cycleId}/dashboard/`),
  generateAi: (cycleId: number, studentIds: number[]) =>
    request<{ generated: number; data_insufficient: number }>(
      `/evaluations/cycles/${cycleId}/ai/generate/`, {
        method: 'POST', body: JSON.stringify({ student_ids: studentIds }),
      },
    ),
  reviewAi: (cycleId: number, studentId: number, action: 'approve' | 'reject') =>
    request<Record<string, never>>(`/evaluations/cycles/${cycleId}/ai/${studentId}/review/`, {
      method: 'POST', body: JSON.stringify({ action }),
    }),
  editAi: (cycleId: number, studentId: number, payload: Record<string, unknown>) =>
    request<CycleSubmission>(`/evaluations/cycles/${cycleId}/ai/${studentId}/review/`, {
      method: 'PATCH', body: JSON.stringify(payload),
    }),
  narrativeAi: (cycleId: number, studentId: number) =>
    request<CycleSubmission>(`/evaluations/cycles/${cycleId}/ai/${studentId}/narrative/`, {
      method: 'POST', body: JSON.stringify({}),
    }),
  setPeerValidity: (cycleId: number, submissionId: number, isValid: boolean, reason = '') =>
    request<Record<string, never>>(
      `/evaluations/cycles/${cycleId}/peer/${submissionId}/validity/`, {
        method: 'POST', body: JSON.stringify({ is_valid: isValid, reason }),
      },
    ),
  publish: (cycleId: number, studentIds?: number[], force = false, forceReason = '') =>
    request<{
      requested: number
      published: number
      skipped: number
      skipped_students: Array<{
        student_id: number
        blockers: Array<{ code: string; message: string }>
      }>
    }>(
      `/evaluations/cycles/${cycleId}/publish/`, {
        method: 'POST',
        body: JSON.stringify({
          ...(studentIds ? { student_ids: studentIds } : {}),
          ...(force ? { force: true, force_reason: forceReason } : {}),
        }),
      },
    ),
  results: (cycleId?: number) => request<Paginated<EvaluationResult>>(
    `/evaluations/results/?page_size=100${cycleId ? `&cycle_id=${cycleId}` : ''}`,
  ),
  resultVersions: (resultId: number) => request<EvaluationResultVersionItem[]>(
    `/evaluations/results/${resultId}/versions/`,
  ),
  requestReview: (resultId: number, reason: string) =>
    request<Record<string, unknown>>(`/evaluations/results/${resultId}/review-requests/`, {
      method: 'POST', body: JSON.stringify({ reason }),
    }),
  handleReview: (reviewId: number, status: 'approved' | 'rejected', response: string) =>
    request<Record<string, unknown>>(`/evaluations/review-requests/${reviewId}/`, {
      method: 'PATCH', body: JSON.stringify({ status, response }),
    }),
  withdrawResult: (resultId: number) => request<Record<string, never>>(
    `/evaluations/results/${resultId}/withdraw/`, { method: 'POST' },
  ),
  exportUrl: (cycleId: number) => `/api/v1/evaluations/cycles/${cycleId}/export/`,
}
