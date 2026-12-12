import { request } from './client'
import type { Paginated } from './learning'

export type AttendanceStatus = 'present' | 'late' | 'leave' | 'absent'
export type SessionStatus = 'draft' | 'open' | 'closed'

export interface AttendanceKnowledgePoint {
  id: number
  code: string
  title: string
  content?: string
}

export interface AttendanceBadgeAward {
  id: number
  code: string
  title: string
  awarded_at: string
}

export interface AttendanceCareDelivery {
  id: number
  message: string
  knowledge_points_snapshot: AttendanceKnowledgePoint[]
  delivered_at: string
  viewed_at: string | null
}

export interface AttendanceRecord {
  id: number
  student_id: number
  student_name: string
  student_number: string
  status: AttendanceStatus
  status_label: string
  source: 'self' | 'teacher' | 'leave' | 'system'
  source_label: string
  check_in_channel: 'web' | 'mini_qr' | 'teacher' | 'leave' | 'system'
  check_in_channel_label: string
  checked_at: string | null
  marked_by_name: string
  note: string
  badge_award: AttendanceBadgeAward | null
  care_delivery: AttendanceCareDelivery | null
  updated_at: string
}

export interface LeaveRequest {
  id: number
  session_id: number
  session_title: string
  student_id: number
  student_name: string
  student_number: string
  reason: string
  status: 'pending' | 'approved' | 'rejected'
  status_label: string
  reviewed_by_name: string
  reviewed_at: string | null
  review_note: string
  created_at: string
  updated_at: string
}

export interface AttendanceSession {
  id: number
  course_id: number
  course_name: string
  learning_class_id: number
  learning_class_name: string
  title: string
  starts_at: string
  ends_at: string
  grace_minutes: number
  knowledge_points: AttendanceKnowledgePoint[]
  care_message: string
  status: SessionStatus
  started_at: string | null
  created_by_name: string
  created_at: string
  updated_at: string
  student_count: number
  present_count: number
  late_count: number
  leave_count: number
  absent_count: number
  pending_leave_count: number
  my_record: AttendanceRecord | null
  my_leave: LeaveRequest | null
  can_check_in: boolean
}

export interface AttendancePayload {
  course: number
  learning_class: number
  title: string
  starts_at: string
  ends_at: string
  grace_minutes: number
  knowledge_point_ids: number[]
  care_message: string
  status: SessionStatus
}

export interface RosterRow {
  student_id: number
  student_name: string
  student_number: string
  record: AttendanceRecord | null
  leave_request: LeaveRequest | null
}

export interface AttendanceRoster {
  items: RosterRow[]
  student_count: number
  present_count: number
  late_count: number
  leave_count: number
  absent_count: number
  pending_count: number
}

export interface AttendanceQr {
  qr_token: string
  expires_at: string
  refresh_after_seconds: number
  session: { id: number; title: string; class_name: string; ends_at: string }
}

export const attendanceApi = {
  sessions: (status = '') => request<Paginated<AttendanceSession>>(
    `/attendance/sessions/?page_size=100${status ? `&status=${status}` : ''}`,
  ),
  create: (payload: AttendancePayload) => request<AttendanceSession>('/attendance/sessions/', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  update: (id: number, payload: Partial<AttendancePayload>) =>
    request<AttendanceSession>(`/attendance/sessions/${id}/`, {
      method: 'PATCH', body: JSON.stringify(payload),
    }),
  close: (id: number) => request<Record<string, never>>(`/attendance/sessions/${id}/`, {
    method: 'DELETE',
  }),
  start: (id: number) => request<AttendanceSession>(`/attendance/sessions/${id}/start/`, {
    method: 'POST', body: JSON.stringify({}),
  }),
  qr: (id: number) => request<AttendanceQr>(`/attendance/sessions/${id}/qr/`),
  checkIn: (id: number) => request<AttendanceRecord>(`/attendance/sessions/${id}/check-in/`, {
    method: 'POST', body: JSON.stringify({}),
  }),
  roster: (id: number) => request<AttendanceRoster>(`/attendance/sessions/${id}/roster/`),
  mark: (sessionId: number, studentId: number, status: AttendanceStatus, note: string) =>
    request<AttendanceRecord>(`/attendance/sessions/${sessionId}/records/${studentId}/`, {
      method: 'PATCH', body: JSON.stringify({ status, note }),
    }),
  leaves: (sessionId?: number) => request<Paginated<LeaveRequest>>(
    `/attendance/leaves/?page_size=100${sessionId ? `&session_id=${sessionId}` : ''}`,
  ),
  requestLeave: (sessionId: number, reason: string) => request<LeaveRequest>('/attendance/leaves/', {
    method: 'POST', body: JSON.stringify({ session_id: sessionId, reason }),
  }),
  reviewLeave: (leaveId: number, status: 'approved' | 'rejected', reviewNote = '') =>
    request<LeaveRequest>(`/attendance/leaves/${leaveId}/review/`, {
      method: 'PATCH', body: JSON.stringify({ status, review_note: reviewNote }),
    }),
}

