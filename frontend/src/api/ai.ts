import { ApiError, api } from './index'
import type { TutorReply } from '@/types/api'

export interface TutorAskPayload {
  message?: string
  question?: string
  question_id?: number
  question_version_id?: number | null
  qid?: string
  user_answer?: string
  history?: { role: string; content: string }[]
  provider?: string | null
  model?: string | null
  module?: string | null
  record_id?: number | null
  local_fallback?: boolean
  force_refresh?: boolean
}

/**
 * POST /tutor/ask → AI 辅导问答。
 * 若后端只提供 /ai/explain 或 /ai/chat，则在 404/405 时自动回退。
 */
export function ask(payload: TutorAskPayload): Promise<TutorReply> {
  return api.post<TutorReply>('/tutor/ask', payload).catch((error: unknown) => {
    if (!(error instanceof ApiError) || ![404, 405].includes(Number(error.status))) {
      return Promise.reject(error)
    }
    const fallback = payload.question_id
      ? '/ai/explain'
      : payload.history?.length
        ? '/ai/chat'
        : '/ai/chat'
    return api.post<TutorReply>(fallback, payload)
  })
}

export const chat = ask
export const explain = ask

/** Named facade kept for views/tests; individual exports remain unchanged. */
export const aiApi = { ask, chat, explain, explainQuestion, chatWithAi }

/** Explicit explain endpoint with the same tolerant fallback. */
export function explainQuestion(payload: TutorAskPayload): Promise<TutorReply> {
  return api
    .post<TutorReply>('/ai/explain', payload)
    .catch((error: unknown) => {
      if (error instanceof ApiError && [404, 405].includes(Number(error.status))) {
        return api.post<TutorReply>('/tutor/ask', payload)
      }
      return Promise.reject(error)
    })
}

/** Explicit chat endpoint with the same tolerant fallback. */
export function chatWithAi(payload: TutorAskPayload): Promise<TutorReply> {
  return api
    .post<TutorReply>('/ai/chat', payload)
    .catch((error: unknown) => {
      if (error instanceof ApiError && [404, 405].includes(Number(error.status))) {
        return api.post<TutorReply>('/tutor/ask', payload)
      }
      return Promise.reject(error)
    })
}
