/** 六大行测模块。 */
export const MODULES = [
  '政治理论',
  '常识判断',
  '言语理解与表达',
  '数量关系',
  '判断推理',
  '资料分析',
] as const

export type ModuleName = (typeof MODULES)[number]

/** 难度取值。 */
export const DIFFICULTIES = ['easy', 'medium', 'hard'] as const

export type Difficulty = (typeof DIFFICULTIES)[number]

/** 难度中文映射。 */
export const DIFFICULTY_LABELS: Record<string, string> = {
  easy: '简单',
  medium: '中等',
  hard: '困难',
}

/** 会话状态中文映射。 */
export const SESSION_STATUS_LABELS: Record<string, string> = {
  active: '进行中',
  finished: '已完成',
}

export function difficultyLabel(key: string | undefined | null): string {
  if (!key) return '未知'
  return DIFFICULTY_LABELS[key] ?? key
}

export function sessionStatusLabel(key: string | undefined | null): string {
  if (!key) return '未知'
  return SESSION_STATUS_LABELS[key] ?? key
}
