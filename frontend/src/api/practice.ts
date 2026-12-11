import { ApiError, api } from './index'
import type {
  AnswerRequest,
  AnswerResult,
  FinishRequest,
  PracticeSession,
  PracticeStartRequest,
} from '@/types/api'

/** POST /practice/sessions → 创建练习会话 */
export function start(payload: PracticeStartRequest): Promise<PracticeSession> {
  return api.post<PracticeSession>('/practice/sessions', payload)
}

/** GET /practice/sessions/{id} → 会话详情 */
export function get(sessionId: number): Promise<PracticeSession> {
  return api.get<PracticeSession>(`/practice/sessions/${sessionId}`)
}

export interface AutosavePayload extends AnswerRequest {
  question_id: number
  answer: string
  time_spent_seconds?: number | null
  marked?: boolean | null
  answer_version?: number | string | null
}

function retryFallback(error: unknown, run: () => Promise<AnswerResult>): Promise<AnswerResult> {
  if (error instanceof ApiError && [404, 405, 422].includes(Number(error.status))) return run()
  return Promise.reject(error)
}

/**
 * 保存单题作答。
 * 兼容旧后端 POST；约定后端使用 PUT + time_spent_seconds/marked/answer_version。
 */
export function autosave(
  sessionId: number,
  questionId: number,
  answer: string,
  timeSpentSeconds?: number | null,
  options?: Pick<AnswerRequest, 'marked' | 'answer_version' | 'qid' | 'seq'>,
): Promise<AnswerResult> {
  const body: AutosavePayload = { question_id: questionId, answer }
  if (timeSpentSeconds !== undefined) body.time_spent_seconds = timeSpentSeconds
  if (options?.marked !== undefined) body.marked = options.marked
  if (options?.answer_version !== undefined) body.answer_version = options.answer_version
  if (options?.qid !== undefined) body.qid = options.qid
  if (options?.seq !== undefined) body.seq = options.seq
  const url = `/practice/sessions/${sessionId}/answers`
  return api
    .put<AnswerResult>(url, body)
    .catch((error: unknown) => retryFallback(error, () => api.post<AnswerResult>(url, body)))
}

export interface SaveAnswerOptions extends Partial<AnswerRequest> {
  question_id?: number | null
  answer?: string | unknown
}

/** Save the full answer payload (used by the reactive store). */
export function saveAnswer(sessionId: number, body: SaveAnswerOptions): Promise<AnswerResult> {
  const url = `/practice/sessions/${sessionId}/answers`
  return api
    .put<AnswerResult>(url, body)
    .catch((error: unknown) => retryFallback(error, () => api.post<AnswerResult>(url, body)))
}

/** POST or PUT /practice/sessions/{id}/finish|submit → 结束练习并计分（幂等） */
export function finish(sessionId: number, payload?: FinishRequest): Promise<PracticeSession> {
  const body = payload ?? {}
  const primary = `/practice/sessions/${sessionId}/finish`
  return api
    .post<PracticeSession>(primary, body)
    .catch((error: unknown) => {
      if (error instanceof ApiError && [404, 405].includes(Number(error.status))) {
        return api.post<PracticeSession>(`/practice/sessions/${sessionId}/submit`, body)
      }
      return Promise.reject(error)
    })
}

/** POST /practice/sessions/{id}/finish with an explicit reason. */
export function finishSession(sessionId: number, payload: FinishRequest): Promise<PracticeSession> {
  return finish(sessionId, payload)
}
