import { request } from './client'

export type Role = 'admin' | 'teacher' | 'student'

export interface CurrentUser {
  id: number
  username: string
  display_name: string
  role: Role
  must_change_password: boolean
}

export interface TeacherRegistration {
  username: string
  display_name: string
  teacher_number: string
  password: string
}

export interface RegistrationResult {
  username: string
  status: 'pending'
  message: string
}

export interface TeacherApplication {
  id: number
  username: string
  display_name: string
  teacher_number: string
  status: 'pending' | 'active' | 'disabled'
  status_label: string
  created_at: string
  approved_at: string | null
  approved_by: string | null
}

export interface TeacherApplicationPage {
  items: TeacherApplication[]
  count: number
  page: number
  pages: number
  page_size: number
}

export const authApi = {
  me: () => request<CurrentUser>('/auth/me/'),
  login: (username: string, password: string) => request<CurrentUser>('/auth/login/', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  }),
  registerTeacher: (payload: TeacherRegistration) => request<RegistrationResult>('/auth/teacher-register/', {
    method: 'POST',
    body: JSON.stringify(payload),
  }),
  teacherApplications: (status: TeacherApplication['status'] = 'pending', page = 1) =>
    request<TeacherApplicationPage>(`/admin/teacher-applications/?status=${status}&page=${page}`),
  approveTeacher: (profileId: number) => request<TeacherApplication>(
    `/admin/teacher-applications/${profileId}/approve/`, { method: 'POST' },
  ),
  resetTeacherPassword: (profileId: number, newPassword: string) => request<Record<string, never>>(
    `/admin/teacher-applications/${profileId}/reset-password/`, {
      method: 'POST', body: JSON.stringify({ new_password: newPassword }),
    },
  ),
  changePassword: (currentPassword: string, newPassword: string) => request<CurrentUser>('/auth/password/', {
    method: 'POST',
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  }),
  logout: () => request<Record<string, never>>('/auth/logout/', { method: 'POST' }),
}
