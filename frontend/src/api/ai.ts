import { request } from './client'
import type { Paginated } from './learning'

export interface AIStatus {
  configured: boolean
  provider: 'siliconflow' | 'zhipu'
  model: string
}

export interface AIInteraction {
  id: number
  kind: 'course_qa'
  status: 'pending' | 'succeeded' | 'failed'
  status_label: string
  course_id: number | null
  course_name: string | null
  knowledge_point_id: number | null
  knowledge_point_title: string | null
  model_name: string
  question: string
  answer: string
  citations: Array<{ knowledge_point_id: number; code: string; title: string }>
  latency_ms: number | null
  failure_code: string
  created_at: string
  completed_at: string | null
}

export interface TutoringExercise {
  question_type: 'single_choice' | 'true_false'
  prompt: string
  options: string[]
  answer: string
  explanation: string
}

export interface WrongQuestionTutoring {
  id: number
  attempt_id: number
  practice_id: number
  practice_title: string
  course_id: number
  course_name: string
  knowledge_point_id: number | null
  status: 'pending' | 'succeeded' | 'failed'
  status_label: string
  model_name: string
  wrong_question_count: number
  cause_analysis: string
  recommended_points: Array<{
    knowledge_point_id: number
    code: string
    title: string
    reason: string
  }>
  generated_exercises: TutoringExercise[]
  review_advice: string[]
  citations: Array<{ knowledge_point_id: number; code: string; title: string }>
  latency_ms: number | null
  failure_code: string
  created_at: string
  updated_at: string
  completed_at: string | null
}

export interface TutoringFollowUp {
  id: number
  tutoring_id: number
  status: 'pending' | 'succeeded' | 'failed'
  status_label: string
  model_name: string
  question: string
  answer: string
  citations: Array<{ knowledge_point_id: number; code: string; title: string }>
  latency_ms: number | null
  failure_code: string
  created_at: string
  completed_at: string | null
}

export const aiApi = {
  status: () => request<AIStatus>('/ai/status/'),
  history: () => request<Paginated<AIInteraction>>('/ai/questions/?page_size=50'),
  ask: (courseId: number | null, knowledgePointId: number | null, question: string) =>
    request<AIInteraction>('/ai/questions/', {
      method: 'POST',
      body: JSON.stringify({ course_id: courseId, knowledge_point_id: knowledgePointId, question }),
      signal: AbortSignal.timeout(60000),
    }),
  wrongQuestionTutoring: (attemptId: number) => request<WrongQuestionTutoring>(
    '/ai/wrong-question-tutoring/', {
      method: 'POST',
      body: JSON.stringify({ attempt_id: attemptId }),
      signal: AbortSignal.timeout(120000),
    },
  ),
  tutoringFollowUps: (tutoringId: number) => request<Paginated<TutoringFollowUp>>(
    `/ai/wrong-question-tutoring/${tutoringId}/follow-ups/?page_size=20`,
  ),
  askTutoringFollowUp: (tutoringId: number, question: string) => request<TutoringFollowUp>(
    `/ai/wrong-question-tutoring/${tutoringId}/follow-ups/`, {
      method: 'POST',
      body: JSON.stringify({ question }),
      signal: AbortSignal.timeout(60000),
    },
  ),
}
