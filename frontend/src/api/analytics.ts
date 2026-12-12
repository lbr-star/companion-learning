import { request } from './client'
import type { Paginated } from './learning'

export interface AnalyticsFilters {
  course_id?: number
  class_id?: number
  student_id?: number
}

export interface MetricSummary {
  student_count: number
  course_count: number
  homework_completion_rate: number
  practice_pass_rate: number
  attendance_rate: number
  evaluation_average: number
}

export interface ClassStudentLearning {
  student_id: number
  student_name: string
  student_number: string
  class_names: string[]
  preview_task_count: number
  preview_completed_count: number
  preview_completion_rate: number | null
  homework_completion_rate: number | null
  practice_average_score: number | null
  challenge_average_score: number | null
  challenge_level_count: number
  challenge_completed_levels: number
  attendance_rate: number | null
  evaluation_average: number | null
  risk_count: number
  concerns: string[]
}

export interface ClassLearningFilters {
  class_id?: number
  course_id?: number
  search: string
  attention_only: boolean
  ordering: string
  page: number
}

export interface PersonalLearningProfile {
  student: { id: number; name: string; student_number: string }
  summary: {
    latest_composite_score: number | null
    composite_change: number | null
    evaluation_cycle_count: number
    peer_average: number | null
    peer_received_count: number
    preview_task_count: number
    preview_completed_count: number
    preview_completion_rate: number
    preview_total_minutes: number
    challenge_campaign_count: number
    challenge_level_count: number
    challenge_completed_levels: number
    challenge_stars: number
    challenge_points: number
  }
  trends: {
    evaluation: Array<{
      label: string; occurred_at: string; course_name: string
      composite: number | null; teacher: number | null; peer: number | null; ai: number | null
      peer_received_count: number
    }>
    prestudy: Array<{
      label: string; occurred_at: string; course_name: string
      progress: number; completion_rate: number; duration_minutes: number; difficulty: number | null
    }>
    challenge: Array<{
      label: string; occurred_at: string; campaign_title: string
      percentage: number; stars: number; cumulative_stars: number
      cumulative_points: number; completed_levels: number
    }>
    peer: Array<{
      label: string; occurred_at: string; score: number | null; received_count: number
    }>
  }
  limits: { evaluation_points: number; activity_points: number }
}

export interface AnalyticsOverview {
  role: 'admin' | 'teacher' | 'student'
  generated_at: string
  filters: { course_id: number | null; class_id: number | null; student_id: number | null }
  summary: MetricSummary
  modules: {
    homework: { task_count: number; expected_count: number; submitted_count: number; graded_count: number; completion_rate: number; average_score: number }
    practice: { task_count: number; expected_count: number; participation_count: number; attempt_count: number; passed_count: number; completion_rate: number; pass_rate: number; average_score: number }
    attendance: { session_count: number; record_count: number; present_count: number; late_count: number; leave_count: number; absent_count: number; attendance_rate: number }
    evaluation: { record_count: number; average_score: number }
  }
  course_breakdown: Array<{
    course_id: number; course_code: string; course_name: string; student_count: number
    homework_expected_count: number; practice_participation_count: number
    attendance_record_count: number; evaluation_record_count: number
    homework_completion_rate: number; practice_pass_rate: number; attendance_rate: number; evaluation_average: number
  }>
  attention_students: Array<{
    student_id: number; student_name: string; student_number: string; risk_count: number
    homework_task_count: number; practice_task_count: number
    attendance_record_count: number; evaluation_record_count: number
    homework_completion_rate: number; practice_pass_rate: number; attendance_rate: number; evaluation_average: number
  }>
  recommendations: string[]
  recent_activity: Array<{
    type: 'homework' | 'practice' | 'attendance' | 'evaluation'
    occurred_at: string; title: string; detail: string; student_name: string
  }>
  personal_profile: PersonalLearningProfile | null
}

export const analyticsApi = {
  students: (filters: ClassLearningFilters) => {
    const params = new URLSearchParams({
      search: filters.search, attention_only: String(filters.attention_only),
      ordering: filters.ordering, page: String(filters.page),
    })
    if (filters.class_id) params.set('class_id', String(filters.class_id))
    if (filters.course_id) params.set('course_id', String(filters.course_id))
    return request<Paginated<ClassStudentLearning>>(`/analytics/students/?${params}`)
  },
  overview: (filters: AnalyticsFilters = {}) => {
    const params = new URLSearchParams()
    Object.entries(filters).forEach(([key, value]) => { if (value) params.set(key, String(value)) })
    const query = params.size ? `?${params}` : ''
    return request<AnalyticsOverview>(`/analytics/overview/${query}`)
  },
}
