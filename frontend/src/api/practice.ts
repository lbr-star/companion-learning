import { downloadFile, request } from './client'
import type { CatalogPath, Paginated } from './learning'

export interface AttemptDetail {
  question_id: number
  prompt: string
  question_type: QuestionType
  answer: string | string[]
  correct_answer: string | string[]
  correct: boolean
  points: string
  awarded: string
  explanation: string
  test_results: TestResult[]
  passed_tests?: number
  total_tests?: number
}

export interface TestResult {
  index: number
  passed: boolean
  hidden: boolean
  input?: string
  expected_output?: string
  actual_output?: string
  error?: string
}

export interface Attempt {
  id: number
  student_id: number
  student_name: string
  student_number: string
  attempt_number: number
  answers: Record<string, string | string[]>
  result_details: AttemptDetail[]
  score: string
  total_score: string
  percentage: string
  passed: boolean
  submitted_at: string
}

export interface Practice {
  id: number
  course_id: number
  course_name: string
  learning_class_id: number
  learning_class_name: string
  knowledge_point_id: number | null
  knowledge_point_title: string
  catalog_path: CatalogPath | null
  title: string
  instructions: string
  pass_score: string
  max_attempts: number
  due_at: string | null
  status: 'draft' | 'published' | 'closed'
  question_count: number
  attempt_count: number
  participant_count: number
  my_attempt_count: number
  my_latest_attempt: Attempt | null
  can_attempt: boolean
}

export interface PracticePayload {
  course: number
  learning_class: number
  knowledge_point: number | null
  title: string
  instructions: string
  pass_score: string
  max_attempts: number
  due_at: string | null
  status: 'draft' | 'published' | 'closed'
}

export interface PracticeDashboardRow {
  student_id: number
  student_number: string
  student_name: string
  attempt_count: number
  best_percentage: string | null
  passed: boolean
  status: string
}

export type QuestionType = 'single_choice' | 'multiple_choice' | 'true_false' | 'fill_blank' | 'short_answer' | 'programming'

export interface ProgrammingTestCase {
  input: string
  expected_output: string
  is_hidden: boolean
}

export interface Question {
  id: number
  practice_id?: number
  question_type: QuestionType
  prompt: string
  options: string[]
  correct_answer?: string
  answer_config?: { accepted_answers?: string[]; case_sensitive?: boolean; strict_code?: boolean }
  answer_format?: 'text' | 'code'
  test_cases?: ProgrammingTestCase[]
  programming_language?: string
  starter_code?: string
  explanation?: string
  points: string
  order: number
}

export type QuestionPayload = Omit<Question, 'id' | 'practice_id'> & {
  correct_answer: string
  explanation: string
  answer_config: { accepted_answers?: string[]; case_sensitive?: boolean; strict_code?: boolean }
  test_cases: ProgrammingTestCase[]
  programming_language: string
  starter_code: string
}

export interface PracticeCodeOutput {
  stdout: string
  stderr: string
}

export const practiceApi = {
  practices: () => request<Paginated<Practice>>('/practices/?page_size=100'),
  create: (payload: PracticePayload) => request<Practice>('/practices/', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  update: (id: number, payload: Partial<PracticePayload>) => request<Practice>(`/practices/${id}/`, {
    method: 'PATCH', body: JSON.stringify(payload),
  }),
  close: (id: number) => request<Record<string, never>>(`/practices/${id}/`, { method: 'DELETE' }),
  questions: (id: number) => request<Question[]>(`/practices/${id}/questions/`),
  createQuestion: (id: number, payload: QuestionPayload) => request<Question>(`/practices/${id}/questions/`, {
    method: 'POST', body: JSON.stringify(payload),
  }),
  updateQuestion: (practiceId: number, questionId: number, payload: Partial<QuestionPayload>) =>
    request<Question>(`/practices/${practiceId}/questions/${questionId}/`, {
      method: 'PATCH', body: JSON.stringify(payload),
    }),
  deleteQuestion: (practiceId: number, questionId: number) =>
    request<Record<string, never>>(`/practices/${practiceId}/questions/${questionId}/`, { method: 'DELETE' }),
  runCode: (practiceId: number, questionId: number, source: string, stdin: string) =>
    request<PracticeCodeOutput>(`/practices/${practiceId}/questions/${questionId}/run/`, {
      method: 'POST', body: JSON.stringify({ source, stdin }),
    }),
  submit: (id: number, answers: Record<string, string | string[]>) => request<Attempt>(`/practices/${id}/submit/`, {
    method: 'POST', body: JSON.stringify({ answers }),
  }),
  attempts: (id: number) => request<Attempt[]>(`/practices/${id}/attempts/`),
  dashboard: (id: number) => request<{ rows: PracticeDashboardRow[]; student_count: number }>(
    `/practices/${id}/dashboard/`,
  ),
  exportClass: (courseId: number, classId: number) => downloadFile(
    `/learning-activities/export/?course_id=${courseId}&class_id=${classId}`, '班级学习数据.xlsx',
  ),
}
