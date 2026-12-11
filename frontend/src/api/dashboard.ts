import { ApiError, api } from './index'
import type {
  Favorite,
  GenerateQuestionsPayload,
  GenerateQuestionsResult,
  HealthInfo,
  TrainingRecommendations,
  UserStats,
  WrongQuestion,
  WrongReviewRequest,
} from '@/types/api'

/** GET /stats?days= → 用户学习统计 */
export function stats(days?: number): Promise<UserStats> {
  return api.get<UserStats>('/stats', days !== undefined ? { days } : undefined)
}

/** GET /wrong-questions → 错题列表 */
export function wrongQuestions(include_resolved = false): Promise<WrongQuestion[]> {
  return api.get<WrongQuestion[]>('/wrong-questions', { include_resolved })
}

/** GET /wrong-questions/review → 复习队列 */
export function reviewQueue(limit = 20): Promise<unknown[]> {
  return api.get<unknown[]>('/wrong-questions/review', { limit })
}

/** POST /wrong-questions/{id}/review → 提交复习结果（兼容旧的无 body 接口） */
export function markReviewed(wrongId: number, payload?: WrongReviewRequest): Promise<WrongQuestion> {
  const url = `/wrong-questions/${wrongId}/review`
  if (!payload) return api.post<WrongQuestion>(url)
  return api
    .post<WrongQuestion>(url, payload)
    .catch((error: unknown) => {
      if (error instanceof ApiError && [404, 405, 422].includes(Number(error.status))) {
        return api.post<WrongQuestion>(url)
      }
      return Promise.reject(error)
    })
}

export const submitWrongReview = markReviewed

/** GET /training/recommendations → 基于真实 stats 的训练推荐 */
export function trainingRecommendations(): Promise<TrainingRecommendations> {
  return api
    .get<TrainingRecommendations>('/training/recommendations')
    .catch((error: unknown) => {
      if (error instanceof ApiError && [404, 405].includes(Number(error.status))) {
        return api.get<TrainingRecommendations>('/recommendations')
      }
      return Promise.reject(error)
    })
}

/** POST /training/generate-questions → AI 生成练习题（带校验结果） */
export function generateQuestions(payload: GenerateQuestionsPayload): Promise<GenerateQuestionsResult> {
  return api
    .post<GenerateQuestionsResult>('/training/generate-questions', payload)
    .catch((error: unknown) => {
      if (error instanceof ApiError && [404, 405].includes(Number(error.status))) {
        return api.post<GenerateQuestionsResult>('/training/questions/generate', payload)
      }
      return Promise.reject(error)
    })
}

/** GET /favorites → 收藏列表 */
export function favorites(): Promise<Favorite[]> {
  return api.get<Favorite[]>('/favorites')
}

/** POST /favorites → 添加收藏 */
export function addFavorite(questionId: number): Promise<Favorite> {
  return api.post<Favorite>('/favorites', { question_id: questionId })
}

/** DELETE /favorites/{id} → 取消收藏 */
export function removeFavorite(questionId: number): Promise<{ message: string }> {
  return api.delete<{ message: string }>(`/favorites/${questionId}`)
}

/** GET /health → 服务健康状态（无需登录） */
export function health(): Promise<HealthInfo> {
  return api.get<HealthInfo>('/health')
}
