import { api } from './index'
import type { Question, QuestionListResult, SearchResult } from '@/types/api'

export interface QuestionListParams {
  q?: string
  module?: string
  second_level?: string
  qid?: string
  limit?: number
  offset?: number
}

/** GET /questions → 题目分页列表 */
export function list(params: QuestionListParams = {}): Promise<QuestionListResult> {
  return api.get<QuestionListResult>('/questions', params as Record<string, unknown>)
}

/** GET /search → 全文检索 */
export function search(q: string, limit = 20): Promise<SearchResult> {
  return api.get<SearchResult>('/search', { q, limit })
}

/**
 * 后端没有单题详情端点：用 list({qid}) 取 items[0]。
 *
 * 注意后端 `qid` 过滤是「包含匹配」（`Question.qid.contains(qid)`），
 * 因此返回列表里可能混有 qid 仅包含目标串的其它题目（例如 10123 命中 0123）。
 * 这里优先取 qid 完全相等的题目，取不到再退回列表首条。
 */
export async function getFromList(qid: string): Promise<Question | null> {
  const result = await list({ qid, limit: 200 })
  if (result.items.length === 0) return null
  const exact = result.items.find((item) => item.qid === qid)
  return exact ?? result.items[0]
}
