import { api } from './index'
import type { KnowledgeCard, KnowledgePoint, KnowledgeRelation } from '@/types/api'

/** GET /knowledge/points → 知识点列表 */
export function listPoints(): Promise<KnowledgePoint[]> {
  return api.get<KnowledgePoint[]>('/knowledge/points')
}

/** GET /knowledge/cards → 知识卡片列表（可按知识点过滤） */
export function listCards(pointId?: number): Promise<KnowledgeCard[]> {
  return api.get<KnowledgeCard[]>('/knowledge/cards', pointId !== undefined ? { point_id: pointId } : undefined)
}

/** GET /knowledge/relations → 知识关联列表（可按题目过滤） */
export function listRelations(questionId?: number): Promise<KnowledgeRelation[]> {
  return api.get<KnowledgeRelation[]>(
    '/knowledge/relations',
    questionId !== undefined ? { question_id: questionId } : undefined,
  )
}

/** POST /knowledge/points → 新建知识点（管理端） */
export function createPoint(
  payload: { name: string; description?: string; subject?: string; level?: number; parent_id?: number | null },
): Promise<KnowledgePoint> {
  return api.post<KnowledgePoint>('/knowledge/points', payload)
}

/** POST /knowledge/cards → 新建知识卡片（管理端） */
export function createCard(
  payload: { point_id: number; title: string; content: string; status?: string },
): Promise<KnowledgeCard> {
  return api.post<KnowledgeCard>('/knowledge/cards', payload)
}

/** POST /knowledge/relations → 新建知识关联（管理端） */
export function createRelation(
  payload: {
    from_point_id?: number | null
    to_point_id?: number | null
    from_question_id?: number | null
    to_question_id?: number | null
    relation_type: string
    weight?: number | null
  },
): Promise<KnowledgeRelation> {
  return api.post<KnowledgeRelation>('/knowledge/relations', payload)
}
