import { request } from './client'

export interface Paginated<T> {
  items: T[]
  count: number
  page: number
  pages: number
  page_size: number
}

export interface LearningClass {
  id: number
  code: string
  name: string
  academic_year: string
  owner_name: string
  owner_id: number
  student_count: number
  is_active: boolean
}

export interface Course {
  id: number
  code: string
  name: string
  description: string
  teacher_id: number
  teacher_name: string
  class_count: number
  knowledge_point_count: number
  classes: Array<{ id: number; code: string; name: string; is_active?: boolean }>
  is_active: boolean
}

export interface Teacher {
  id: number
  username: string
  display_name: string
  teacher_number: string
}

export interface Student {
  id: number
  username: string
  display_name: string
  student_number: string
  status: 'active' | 'disabled'
  must_change_password: boolean
  classes: Array<{ id: number; code: string; name: string }>
  wechat_bound: boolean
  wechat_bound_at: string | null
  wechat_last_login_at: string | null
}

export interface KnowledgePoint {
  id: number
  course_id: number
  task_id: number
  code: string
  title: string
  content: string
  order: number
  periods: number
  is_published: boolean
}

export interface CatalogPath {
  section_id: number | null
  section_title: string
  task_id: number | null
  task_title: string
  knowledge_point_id: number
  knowledge_point_code: string
  knowledge_point_title: string
  display_name: string
}

export interface CourseCatalogTask {
  id: number
  title: string
  order: number
  knowledge_points: KnowledgePoint[]
}

export interface CourseCatalogSection {
  id: number
  title: string
  order: number
  tasks: CourseCatalogTask[]
}

export interface ImportRow {
  row_number: number
  username: string
  display_name: string
  student_number: string
  password: string
  action: 'create' | 'enroll'
}

export interface ImportPreview {
  learning_class: { id: number; name: string }
  rows: ImportRow[]
  errors: Array<{ row_number: number; messages: string[] }>
  can_confirm: boolean
}

type ClassPayload = {
  code: string
  name: string
  academic_year: string
  owner_id?: number
  is_active?: boolean
}

type CoursePayload = {
  code: string
  name: string
  description: string
  teacher_id?: number
  class_ids: number[]
  is_active?: boolean
}

export const learningApi = {
  classes: (includeInactive = false) => request<Paginated<LearningClass>>(
    `/classes/${includeInactive ? '?include_inactive=1&page_size=100' : ''}`,
  ),
  createClass: (payload: ClassPayload) => request<LearningClass>('/classes/', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  updateClass: (id: number, payload: Partial<ClassPayload>) => request<LearningClass>(`/classes/${id}/`, {
    method: 'PATCH', body: JSON.stringify(payload),
  }),
  disableClass: (id: number) => request<Record<string, never>>(`/classes/${id}/`, { method: 'DELETE' }),
  teachers: () => request<Teacher[]>('/teachers/'),
  students: (classId?: number, search = '') => {
    const params = new URLSearchParams({ page_size: '100' })
    if (classId) params.set('class_id', String(classId))
    if (search) params.set('search', search)
    return request<Paginated<Student>>(`/students/?${params}`)
  },
  createStudent: (payload: Record<string, unknown>) => request<Student>('/students/', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  updateStudent: (id: number, payload: Record<string, unknown>) => request<Student>(`/students/${id}/`, {
    method: 'PATCH', body: JSON.stringify(payload),
  }),
  resetStudentPassword: (id: number, newPassword: string) => request<Record<string, never>>(
    `/students/${id}/reset-password/`, { method: 'POST', body: JSON.stringify({ new_password: newPassword }) },
  ),
  unbindStudentWechat: (id: number) => request<Record<string, never>>(
    `/students/${id}/wechat-binding/`, { method: 'DELETE' },
  ),
  deleteStudent: (id: number) => request<Record<string, never>>(`/students/${id}/`, { method: 'DELETE' }),
  previewStudentImport: (classId: number, file: File) => {
    const body = new FormData()
    body.append('learning_class_id', String(classId))
    body.append('file', file)
    return request<ImportPreview>('/students/import/preview/', { method: 'POST', body })
  },
  confirmStudentImport: (classId: number, rows: ImportRow[]) => request<{
    created: number; enrolled_existing: number; total: number
  }>('/students/import/confirm/', {
    method: 'POST', body: JSON.stringify({ learning_class_id: classId, rows }),
  }),
  courses: (includeInactive = false) => request<Paginated<Course>>(
    `/courses/${includeInactive ? '?include_inactive=1&page_size=100' : ''}`,
  ),
  createCourse: (payload: CoursePayload) => request<Course>('/courses/', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  updateCourse: (id: number, payload: Partial<CoursePayload>) => request<Course>(`/courses/${id}/`, {
    method: 'PATCH', body: JSON.stringify(payload),
  }),
  disableCourse: (id: number) => request<Record<string, never>>(`/courses/${id}/`, { method: 'DELETE' }),
  courseCatalog: (courseId: number) => request<CourseCatalogSection[]>(`/courses/${courseId}/catalog/`),
  createCatalogSection: (courseId: number, title: string) => request<CourseCatalogSection>(
    `/courses/${courseId}/catalog/sections/`, {
      method: 'POST', body: JSON.stringify({ title }),
    },
  ),
  updateCatalogSection: (courseId: number, sectionId: number, title: string) => request<CourseCatalogSection>(
    `/courses/${courseId}/catalog/sections/${sectionId}/`, {
      method: 'PATCH', body: JSON.stringify({ title }),
    },
  ),
  deleteCatalogSection: (courseId: number, sectionId: number) => request<Record<string, never>>(
    `/courses/${courseId}/catalog/sections/${sectionId}/`, { method: 'DELETE' },
  ),
  createCatalogTask: (courseId: number, sectionId: number, title: string) => request<CourseCatalogTask>(
    `/courses/${courseId}/catalog/sections/${sectionId}/tasks/`, {
      method: 'POST', body: JSON.stringify({ title }),
    },
  ),
  updateCatalogTask: (courseId: number, taskId: number, title: string) => request<CourseCatalogTask>(
    `/courses/${courseId}/catalog/tasks/${taskId}/`, {
      method: 'PATCH', body: JSON.stringify({ title }),
    },
  ),
  deleteCatalogTask: (courseId: number, taskId: number) => request<Record<string, never>>(
    `/courses/${courseId}/catalog/tasks/${taskId}/`, { method: 'DELETE' },
  ),
  reorderCatalog: (
    courseId: number, level: 'section' | 'task' | 'point', parentId: number | null, itemIds: number[],
  ) => request<CourseCatalogSection[]>(`/courses/${courseId}/catalog/reorder/`, {
    method: 'POST', body: JSON.stringify({ level, parent_id: parentId, item_ids: itemIds }),
  }),
  knowledgePoints: (courseId: number) => request<Paginated<KnowledgePoint>>(
    `/courses/${courseId}/knowledge-points/?page_size=100`,
  ),
  createKnowledgePoint: (
    courseId: number,
    payload: Pick<KnowledgePoint, 'task_id' | 'title' | 'content' | 'periods' | 'is_published'>,
  ) =>
    request<KnowledgePoint>(`/courses/${courseId}/knowledge-points/`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  updateKnowledgePoint: (courseId: number, pointId: number, payload: Partial<KnowledgePoint>) =>
    request<KnowledgePoint>(`/courses/${courseId}/knowledge-points/${pointId}/`, {
      method: 'PATCH', body: JSON.stringify(payload),
    }),
  deleteKnowledgePoint: (courseId: number, pointId: number) =>
    request<Record<string, never>>(`/courses/${courseId}/knowledge-points/${pointId}/`, { method: 'DELETE' }),
}
