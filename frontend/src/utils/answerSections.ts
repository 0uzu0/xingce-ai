import type { AnswerSection, AnswerSource, TutorCitation } from '@/types/api'

export const NINE_SECTION_TITLES = [
  '题意概览',
  '知识点定位',
  '解题切入',
  '分步推导',
  '最终答案',
  '计算校验',
  '易错提醒',
  '方法迁移',
  '来源与版本',
] as const

const HEADING_ALIASES: Record<string, string> = {
  题意: NINE_SECTION_TITLES[0],
  overview: NINE_SECTION_TITLES[0],
  summary: NINE_SECTION_TITLES[0],
  知识点: NINE_SECTION_TITLES[1],
  knowledge: NINE_SECTION_TITLES[1],
  考点: NINE_SECTION_TITLES[1],
  思路: NINE_SECTION_TITLES[2],
  approach: NINE_SECTION_TITLES[2],
  strategy: NINE_SECTION_TITLES[2],
  步骤: NINE_SECTION_TITLES[3],
  steps: NINE_SECTION_TITLES[3],
  derivation: NINE_SECTION_TITLES[3],
  答案: NINE_SECTION_TITLES[4],
  answer: NINE_SECTION_TITLES[4],
  结论: NINE_SECTION_TITLES[4],
  校验: NINE_SECTION_TITLES[5],
  verification: NINE_SECTION_TITLES[5],
  calculation: NINE_SECTION_TITLES[5],
  易错: NINE_SECTION_TITLES[6],
  pitfalls: NINE_SECTION_TITLES[6],
  mistakes: NINE_SECTION_TITLES[6],
  拓展: NINE_SECTION_TITLES[7],
  extension: NINE_SECTION_TITLES[7],
  extensions: NINE_SECTION_TITLES[7],
  来源: NINE_SECTION_TITLES[8],
  sources: NINE_SECTION_TITLES[8],
  references: NINE_SECTION_TITLES[8],
}

export function normalizeSection(section: AnswerSection | string | null | undefined, index: number): AnswerSection | null {
  if (!section) return null
  if (typeof section === 'string') {
    const lines = section.split('\n')
    const heading = lines.shift()?.trim() ?? ''
    return {
      index,
      title: heading || NINE_SECTION_TITLES[index] || `第 ${index + 1} 段`,
      content: lines.join('\n').trim(),
    }
  }
  const title = section.title || section.heading || section.key || NINE_SECTION_TITLES[index] || `第 ${index + 1} 段`
  const content = section.content ?? section.text ?? section.body ?? ''
  return {
    ...section,
    index: section.index ?? index,
    title: mapHeading(title),
    content,
    local: section.local ?? null,
    source: section.source ?? null,
  } as AnswerSection
}

function mapHeading(raw: string): string {
  const key = raw.trim().toLowerCase().replace(/^第[一二三四五六七八九\d]+段[:：\s]*/, '')
  if (HEADING_ALIASES[key]) return HEADING_ALIASES[key]
  if (/题意|概览/.test(key)) return NINE_SECTION_TITLES[0]
  if (/知识|考点/.test(key)) return NINE_SECTION_TITLES[1]
  if (/思路|切入/.test(key)) return NINE_SECTION_TITLES[2]
  if (/步骤|推导|过程/.test(key)) return NINE_SECTION_TITLES[3]
  if (/答案|结论/.test(key)) return NINE_SECTION_TITLES[4]
  if (/校验|验证|计算/.test(key)) return NINE_SECTION_TITLES[5]
  if (/易错|陷阱/.test(key)) return NINE_SECTION_TITLES[6]
  if (/拓展|迁移/.test(key)) return NINE_SECTION_TITLES[7]
  if (/来源|引用/.test(key)) return NINE_SECTION_TITLES[8]
  return raw
}

/** Backend sections win; otherwise split the flat answer into nine teaching blocks. */
export function buildAnswerSections(answer: string, rawSections?: AnswerSection[] | null): AnswerSection[] {
  if (Array.isArray(rawSections) && rawSections.length) {
    return rawSections
      .map((section, index) => normalizeSection(section, index))
      .filter((section): section is AnswerSection => section !== null)
  }
  const text = (answer || '').trim()
  if (!text) return []
  const paragraphs = text
    .split(/\n\s*\n+/)
    .map((part) => part.trim())
    .filter(Boolean)
  if (paragraphs.length === 1 && /[。；;！!?？]\s*\S/.test(paragraphs[0])) {
    paragraphs[0] = paragraphs[0]
      .replace(/([。；;！!?？])\s*(?=\S)/g, '$1\n')
      .trim()
  }
  return paragraphs.slice(0, 9).map((content, index) => ({
    index,
    title: NINE_SECTION_TITLES[index],
    content,
  }))
}

export function sourceLabel(source: string | null | undefined, local: boolean | null | undefined): string {
  if (local) return 'AI本地'
  const value = (source || '').toLowerCase()
  if (/official|官方|题库|knowledge/.test(value)) return '官方内容'
  if (/local|本地/.test(value)) return 'AI本地'
  if (value) return '模型'
  return '来源未标注'
}

export function modelLabel(model: string | null | undefined, local: boolean | null | undefined): string {
  if (local) return 'AI本地规则'
  return model || '模型未标注'
}

function typeOf(item: AnswerSource | TutorCitation): string {
  const value = String(item.type ?? item.source_type ?? item.source ?? '').toLowerCase()
  if (/question|题目|真题/.test(value)) return 'question'
  if (/card|knowledge|知识卡|考点/.test(value)) return 'knowledge'
  return ''
}

export interface CitationLink {
  label: string
  type: 'question' | 'knowledge' | 'unknown'
  route: { name: string; params?: Record<string, string>; query?: Record<string, string> } | null
}

export function citationLink(item: AnswerSource | TutorCitation): CitationLink {
  const label = item.label || item.title || (item as { name?: string }).name || '来源'
  const kind = typeOf(item)
  const questionId = item.question_id ?? (kind === 'question' ? item.id : null)
  const cardId = item.card_id ?? item.id
  const pointId = item.point_id ?? null
  if (kind === 'question' && questionId != null) {
    return {
      label,
      type: 'question',
      route: { name: 'question-detail', params: { id: String(questionId) } },
    }
  }
  if (kind === 'knowledge' && (cardId != null || pointId != null)) {
    return {
      label,
      type: 'knowledge',
      route: {
        name: 'knowledge',
        query: cardId != null ? { card: String(cardId) } : { point: String(pointId) },
      },
    }
  }
  if (item.url || item.href) {
    return { label, type: kind === 'question' ? 'question' : kind === 'knowledge' ? 'knowledge' : 'unknown', route: null }
  }
  return { label, type: 'unknown', route: null }
}
