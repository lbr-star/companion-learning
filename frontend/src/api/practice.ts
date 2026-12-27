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
  error_line?: number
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

export interface OutputRules {
  preview_failed?: number[]
  preview_pending?: boolean
  ignore_case?: boolean
  collapse_whitespace?: boolean
  float_tolerance?: string
}

export interface ProgrammingDatasetSummary {
  id: number
  filename: string
  path: string
  size_bytes: number
}

export interface ProgrammingDatasetItem extends ProgrammingDatasetSummary {
  preview: string
  preview_truncated: boolean
  updated_at: string | null
  content?: string
}

export interface ProgrammingDatasetList {
  items: ProgrammingDatasetItem[]
  total_bytes: number
  max_total_bytes: number
  max_files: number
}

export interface Question {
  id: number
  practice_id?: number
  question_type: QuestionType
  prompt: string
  options: string[]
  correct_answer?: string
  answer_config?: OutputRules & { accepted_answers?: string[]; case_sensitive?: boolean; strict_code?: boolean }
  answer_format?: 'text' | 'code'
  test_cases?: ProgrammingTestCase[]
  programming_language?: string
  starter_code?: string
  datasets?: ProgrammingDatasetSummary[]
  explanation?: string
  points: string
  order: number
}

export type QuestionPayload = Omit<Question, 'id' | 'practice_id'> & {
  correct_answer: string
  explanation: string
  answer_config: NonNullable<Question['answer_config']>
  test_cases: ProgrammingTestCase[]
  programming_language: string
  starter_code: string
}

export interface PracticeCodeOutput {
  stdout: string
  stderr: string
  error_line?: number
}

export interface PreviewResult {
  passed_tests: number
  total_tests: number
  test_results: TestResult[]
}

export async function confirmProgrammingWarnings(kind: 'practices' | 'challenges', id: number) {
  const { warnings, more } = await request<{ warnings: { prompt: string; failed: number[] }[]; more: boolean }>(
    `/${kind}/${id}/preview-warnings/`,
  )
  if (!warnings.length) return true
  const summary = warnings.map(row => `「${row.prompt}」` + (row.failed.length
    ? `用例 ${row.failed.join('、')} 未通过` : '修改后尚未重新验证')).join('\n')
  return window.confirm(`发布前请检查以下编程题。\n${summary}${more ? '\n还有其他待检查的题目。' : ''}\n仍要发布吗？`)
}

export function previewProgram(
  source: string,
  test_cases: ProgrammingTestCase[],
  answer_config: OutputRules,
  datasetOwner?: { owner_type?: 'practice' | 'challenge'; question_id?: number | null },
) {
  const payload: Record<string, unknown> = { source, test_cases, answer_config }
  if (datasetOwner?.owner_type && datasetOwner?.question_id) {
    payload.owner_type = datasetOwner.owner_type
    payload.question_id = datasetOwner.question_id
  }
  return request<PreviewResult>('/programming/preview/', {
    method: 'POST', body: JSON.stringify(payload),
    signal: AbortSignal.timeout(35000),
  })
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
      method: 'POST', body: JSON.stringify({ source, stdin }), signal: AbortSignal.timeout(35000),
    }),
  datasets: (practiceId: number, questionId: number, includeContent = false) =>
    request<ProgrammingDatasetList>(
      `/practices/${practiceId}/questions/${questionId}/datasets/${includeContent ? '?include_content=1' : ''}`,
    ),
  uploadDataset: (practiceId: number, questionId: number, file: File) => {
    const body = new FormData()
    body.append('file', file)
    return request<ProgrammingDatasetItem>(`/practices/${practiceId}/questions/${questionId}/datasets/`, {
      method: 'POST', body,
    })
  },
  deleteDataset: (practiceId: number, questionId: number, datasetId: number) =>
    request<Record<string, never>>(`/practices/${practiceId}/questions/${questionId}/datasets/${datasetId}/`, {
      method: 'DELETE',
    }),
  submit: (id: number, answers: Record<string, string | string[]>) => request<Attempt>(`/practices/${id}/submit/`, {
    method: 'POST', body: JSON.stringify({ answers }), signal: AbortSignal.timeout(60000),
  }),
  attempts: (id: number) => request<Attempt[]>(`/practices/${id}/attempts/`),
  dashboard: (id: number) => request<{ rows: PracticeDashboardRow[]; student_count: number }>(
    `/practices/${id}/dashboard/`,
  ),
  exportClass: (courseId: number, classId: number) => downloadFile(
    `/learning-activities/export/?course_id=${courseId}&class_id=${classId}`, '班级学习数据.xlsx',
  ),
}
