import { downloadFile, request } from './client'
import type { CatalogPath, Paginated } from './learning'
import type { Attempt, Question, QuestionPayload } from './practice'

export interface ChallengeCampaign {
  id: number
  course_id: number
  course_name: string
  learning_class_id: number
  learning_class_name: string
  knowledge_point_id: number | null
  knowledge_point_title: string
  catalog_path: CatalogPath | null
  title: string
  story: string
  two_star_score: string
  three_star_score: string
  status: 'draft' | 'published' | 'closed'
  publication_group: string | null
  archived_at: string | null
  publications?: ChallengePublication[]
  level_count: number
  participant_count: number
  my_completed_levels: number
  my_stars: number
  my_points: number
}

export type ChallengePublication = Pick<ChallengeCampaign, 'id' | 'learning_class_id' | 'learning_class_name' | 'status'> & {
  uses_legacy_content: boolean
}

export interface ChallengeHistoryRow extends Omit<ChallengeAttempt, 'answers' | 'result_details'> {
  class_id: number | null
  class_name: string
  level_order: number
  level_title: string
}

export type ChallengeHistoryDetail = ChallengeHistoryRow & Pick<ChallengeAttempt, 'answers' | 'result_details'>
export interface ChallengeHistoryFilters { class_id: string; student: string; level: string }

export interface ChallengePayload {
  course: number
  learning_class: number
  knowledge_point: number | null
  title: string
  story: string
  two_star_score: string
  three_star_score: string
  status: 'draft' | 'published' | 'closed'
}

export interface ChallengeLevel {
  id: number
  campaign_id: number
  title: string
  story: string
  order: number
  pass_score: string
  max_attempts: number
  points_reward: number
  question_count: number
  attempt_count: number
  passed: boolean
  unlocked: boolean
  best_percentage: string | null
  best_stars: number
}

export interface ChallengeLevelPayload {
  title: string
  story: string
  order: number
  pass_score: string
  max_attempts: number
  points_reward: number
}

export interface ChallengeAttempt extends Attempt {
  level_id: number
  stars: number
  points_earned: number
}

export interface ChallengeProgressRow {
  student_id: number
  student_number: string
  student_name: string
  completed_levels: number
  total_levels: number
  stars: number
  points: number
  attempts: number
  status: string
}

export interface ChallengeBadge { code: string; title: string; awarded_at: string }
export interface ChallengeCodeOutput { stdout: string; stderr: string; error_line?: number }

function historyQuery(filters: ChallengeHistoryFilters) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) if (value.trim()) query.set(key, value.trim())
  return query
}

export const challengeApi = {
  campaigns: (grouped: boolean, page: number, archived = false) => request<Paginated<ChallengeCampaign>>(
    `/challenges/?page_size=30&page=${page}${grouped ? '&grouped=1' : ''}${archived ? '&archived=1' : ''}`,
  ),
  create: (payload: ChallengePayload) => request<ChallengeCampaign>('/challenges/', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  update: (id: number, payload: Partial<ChallengePayload>) => request<ChallengeCampaign>(`/challenges/${id}/`, {
    method: 'PATCH', body: JSON.stringify(payload),
  }),
  close: (id: number) => request<Record<string, never>>(`/challenges/${id}/`, { method: 'DELETE' }),
  remove: (id: number) => request<Record<string, never>>(`/challenges/${id}/remove/`, { method: 'DELETE' }),
  restore: (id: number) => request<Record<string, never>>(`/challenges/${id}/restore/`, { method: 'POST' }),
  publishToClasses: (id: number, classIds: number[]) => request<{
    published_class_ids: number[]; existing_class_ids: number[]
  }>(`/challenges/${id}/publish-to/`, { method: 'POST', body: JSON.stringify({ class_ids: classIds }) }),
  levels: (campaignId: number) => request<ChallengeLevel[]>(`/challenges/${campaignId}/levels/`),
  createLevel: (campaignId: number, payload: ChallengeLevelPayload) => request<ChallengeLevel>(`/challenges/${campaignId}/levels/`, {
    method: 'POST', body: JSON.stringify(payload),
  }),
  updateLevel: (campaignId: number, levelId: number, payload: Partial<ChallengeLevelPayload>) =>
    request<ChallengeLevel>(`/challenges/${campaignId}/levels/${levelId}/`, {
      method: 'PATCH', body: JSON.stringify(payload),
    }),
  deleteLevel: (campaignId: number, levelId: number) => request<Record<string, never>>(
    `/challenges/${campaignId}/levels/${levelId}/`, { method: 'DELETE' },
  ),
  questions: (campaignId: number, levelId: number) => request<Question[]>(
    `/challenges/${campaignId}/levels/${levelId}/questions/`,
  ),
  createQuestion: (campaignId: number, levelId: number, payload: QuestionPayload) => request<Question>(
    `/challenges/${campaignId}/levels/${levelId}/questions/`, { method: 'POST', body: JSON.stringify(payload) },
  ),
  updateQuestion: (
    campaignId: number, levelId: number, questionId: number, payload: Partial<QuestionPayload>,
  ) => request<Question>(
    `/challenges/${campaignId}/levels/${levelId}/questions/${questionId}/`, {
      method: 'PATCH', body: JSON.stringify(payload),
    },
  ),
  deleteQuestion: (campaignId: number, levelId: number, questionId: number) => request<Record<string, never>>(
    `/challenges/${campaignId}/levels/${levelId}/questions/${questionId}/`, { method: 'DELETE' },
  ),
  runCode: (campaignId: number, levelId: number, questionId: number, source: string, stdin: string) =>
    request<ChallengeCodeOutput>(`/challenges/${campaignId}/levels/${levelId}/questions/${questionId}/run/`, {
      method: 'POST', body: JSON.stringify({ source, stdin }), signal: AbortSignal.timeout(35000),
    }),
  submit: (campaignId: number, levelId: number, answers: Record<string, string | string[]>) =>
    request<ChallengeAttempt>(`/challenges/${campaignId}/levels/${levelId}/submit/`, {
      method: 'POST', body: JSON.stringify({ answers }), signal: AbortSignal.timeout(60000),
    }),
  managerProgress: (campaignId: number) => request<{ rows: ChallengeProgressRow[]; total_levels: number }>(
    `/challenges/${campaignId}/progress/`,
  ),
  history: (campaignId: number, filters: ChallengeHistoryFilters, page: number) => {
    const query = historyQuery(filters)
    query.set('page', String(page))
    return request<Paginated<ChallengeHistoryRow>>(`/challenges/${campaignId}/history/?${query}`)
  },
  attempt: (campaignId: number, attemptId: number) => request<ChallengeHistoryDetail>(
    `/challenges/${campaignId}/history/${attemptId}/`,
  ),
  exportBestResults: (campaignId: number, filters: ChallengeHistoryFilters) => downloadFile(
    `/challenges/${campaignId}/history/export/?${historyQuery(filters)}`, '闯关最佳成绩.xlsx',
  ),
  studentProgress: (campaignId: number) => request<{
    levels: ChallengeLevel[]; attempts: ChallengeAttempt[]; badges: ChallengeBadge[]
  }>(`/challenges/${campaignId}/progress/`),
  exportClass: (courseId: number, classId: number) => downloadFile(
    `/learning-activities/export/?course_id=${courseId}&class_id=${classId}`, '班级学习数据.xlsx',
  ),
}
