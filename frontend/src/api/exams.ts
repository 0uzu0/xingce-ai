import { ApiError, api } from './index'
import { get as practiceGet } from './practice'
import type { ExamGenerateRequest, ExamReport, FinishRequest, PracticeSession } from '@/types/api'

/** POST /exams → 生成模考会话 */
export function generate(payload: ExamGenerateRequest): Promise<PracticeSession> {
  return api.post<PracticeSession>('/exams', payload)
}

/** GET /practice/sessions/{id} → 模考会话详情（复用 practice 端点） */
export function get(sessionId: number): Promise<PracticeSession> {
  return practiceGet(sessionId)
}

function postFinish(sessionId: number, payload: FinishRequest): Promise<PracticeSession> {
  const primary = `/exams/${sessionId}/finish`
  return api.post<PracticeSession>(primary, payload).catch((error: unknown) => {
    if (error instanceof ApiError && [404, 405].includes(Number(error.status))) {
      return api.post<PracticeSession>(`/practice/sessions/${sessionId}/submit`, payload)
    }
    return Promise.reject(error)
  })
}

/** POST /exams/{id}/finish → 交卷；兼容 /practice/sessions/{id}/submit，支持幂等 token。 */
export function finish(sessionId: number, payload?: FinishRequest): Promise<PracticeSession> {
  return postFinish(sessionId, payload ?? {})
}

/** GET /exams/{id}/report → 模考报告 */
export function report(sessionId: number): Promise<ExamReport> {
  return api.get<ExamReport>(`/exams/${sessionId}/report`)
}
