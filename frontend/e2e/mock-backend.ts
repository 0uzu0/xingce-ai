import type { Page } from '@playwright/test'

/**
 * e2e 专用 mock 后端：拦截所有 /api/v1/** 请求，
 * 完全不接触真实 FastAPI / 正式库（任务要求：禁止 e2e 写正式库）。
 */
export const MOCK_USER = {
  id: 1,
  email: 'admin@example.com',
  full_name: '测试用户',
  role: 'user',
}

export const MOCK_QUESTIONS = [
  {
    id: 1,
    qid: 'Q2023_001',
    stem: '甲题：已知现期量与增长率求基期量',
    module: '资料分析',
    second_level: '增长率',
    difficulty: 'easy',
    options: { A: '选项甲', B: '选项乙', C: '选项丙', D: '选项丁' },
    answer: 'A',
    explanation: '基期量 = 现期量 / (1 + 增长率)。',
  },
  {
    id: 2,
    qid: 'Q2023_002',
    stem: '乙题：逻辑判断之充分条件推理',
    module: '判断推理',
    second_level: '逻辑判断',
    difficulty: 'hard',
    options: { A: '选项甲', B: '选项乙', C: '选项丙', D: '选项丁' },
    answer: 'B',
    explanation: '充分条件推理规则：肯定前件则肯定后件。',
  },
]

export const MOCK_SESSION = {
  id: 7,
  session_id: 7,
  user_id: 1,
  status: 'active',
  mode: 'practice',
  requested_mode: 'sequential',
  started_at: '2027-01-01T08:00:00',
  server_now: '2027-01-01T08:00:00Z',
  deadline_at: '2027-01-01T09:30:00Z',
  remaining_seconds: 5400,
  total_questions: 2,
  current_index: 0,
  finish_token: 'finish-7',
  questions: [
    {
      id: 1,
      question_id: 1,
      qid: 'Q2023_001',
      seq: 1,
      question_version_id: 11,
      answer: null,
      is_correct: null,
      answered_at: null,
      marked: false,
      time_spent_seconds: 0,
      answer_snapshot: { selected: null },
      question: MOCK_QUESTIONS[0],
    },
    {
      id: 2,
      question_id: 2,
      qid: 'Q2023_002',
      seq: 2,
      question_version_id: 12,
      answer: null,
      is_correct: null,
      answered_at: null,
      marked: false,
      time_spent_seconds: 0,
      answer_snapshot: { selected: null },
      question: MOCK_QUESTIONS[1],
    },
  ],
}

export const MOCK_FINISHED_SESSION = {
  ...MOCK_SESSION,
  status: 'finished',
  score_json: { answered: 2, correct: 2, accuracy: 1 },
  answered_count: 2,
  correct_count: 2,
}

export const MOCK_WRONGS = [
  {
    id: 1,
    user_id: 1,
    question_id: 2,
    qid: 'Q2023_002',
    wrong_count: 3,
    wrong_answer: 'A',
    resolved: false,
    last_wrong_at: '2026-12-01T10:00:00',
    question: { id: 2, qid: 'Q2023_002', stem: '乙题：逻辑判断之充分条件推理', module: '判断推理', difficulty: 'hard' },
  },
  {
    id: 2,
    user_id: 1,
    question_id: 1,
    qid: 'Q2023_001',
    wrong_count: 1,
    wrong_answer: 'C',
    resolved: false,
    last_wrong_at: '2026-12-05T10:00:00',
    question: { id: 1, qid: 'Q2023_001', stem: '甲题：已知现期量与增长率求基期量', module: '资料分析', difficulty: 'easy' },
  },
]

export const MOCK_CARD = {
  id: 3,
  point_id: 5,
  title: '增长类速算技巧',
  content: '**十字交叉法**\n适用增长率混合问题。',
  status: 'published',
  version: 2,
}

export const MOCK_POINT = { id: 5, name: '增长率', level: 2 }

/** 记录请求，供断言「保存调用确实发生」。 */
export interface CapturedRequest {
  method: string
  path: string
  body: unknown
}

type CustomHandler = (
  path: string,
  method: string,
  body: unknown,
  url: URL,
) => { status?: number; json?: unknown } | 'unhandled'

export interface MockBackend {
  /** e2e 期间捕获到的 /api/v1 请求（按顺序）。 */
  requests: CapturedRequest[]
  /** 动态替换处理器（离线恢复测试用）：传 null 恢复默认。 */
  override: (handler: CustomHandler | null) => void
}

function baseHandler(path: string, method: string): { status?: number; json?: unknown } {
  // —— 认证 ——
  if (path === '/auth/login' && method === 'POST') {
    return { json: { access_token: 'e2e-token', token_type: 'bearer' } }
  }
  if (path === '/auth/me') return { json: MOCK_USER }
  // —— 练习 ——
  if (path === '/practice/sessions' && method === 'POST') return { json: MOCK_SESSION }
  if (path === '/practice/sessions/7' && method === 'GET') return { json: MOCK_SESSION }
  if (path === '/practice/sessions/7/answers') return { json: { accepted: true } }
  if (path === '/practice/sessions/7/finish' && method === 'POST') return { json: MOCK_FINISHED_SESSION }
  // —— 错题 ——
  if (path === '/wrong-questions' && method === 'GET') return { json: MOCK_WRONGS }
  if (path === '/wrong-questions/review' && method === 'GET') return { json: [] }
  if (path.startsWith('/wrong-questions/') && method === 'POST') return { json: { ok: true } }
  // —— 收藏 ——
  if (path === '/favorites' && method === 'GET') return { json: [] }
  if (path === '/favorites' && method === 'POST') return { json: { id: 9, question_id: 1 } }
  // —— 知识 ——
  if (path === '/knowledge/points') return { json: [MOCK_POINT] }
  if (path === '/knowledge/cards') return { json: [MOCK_CARD] }
  if (path === '/knowledge/relations') return { json: [] }
  // —— AI ——
  if (path === '/tutor/ask' && method === 'POST') {
    return {
      json: {
        answer: '十字交叉法：先求基期量。',
        source: 'official',
        local: false,
        model: 'mock-model',
        citations: [],
        sections: [{ index: 0, title: '审题', content: '先读题干', kind: 'analysis' }],
      },
    }
  }
  if (path === '/ai/chat' || path === '/ai/explain') return { json: { answer: 'ok' } }
  // —— 仪表盘杂项 ——
  if (path === '/stats') {
    return { json: { sessions: 12, answered: 340, accuracy: 0.82, streak_days: 5, modules: [], trend: [] } }
  }
  if (path === '/health') return { json: { status: 'ok', version: 'e2e-mock' } }
  if (path === '/training/recommendations' || path === '/recommendations') {
    return { json: { plans: [], weaknesses: [] } }
  }
  if (method === 'GET') return { json: [] }
  return { json: { ok: true } }
}

export async function installMockBackend(page: Page): Promise<MockBackend> {
  const requests: CapturedRequest[] = []
  let custom: CustomHandler | null = null

  await page.route('**/api/v1/**', async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    const path = url.pathname.replace(/^\/api\/v1/, '') || '/'
    const method = req.method()
    let body: unknown = null
    try {
      body = req.postDataJSON()
    } catch {
      body = req.postData() ?? null
    }
    requests.push({ method, path, body })

    let result: { status?: number; json?: unknown } | 'unhandled' = 'unhandled'
    if (custom) result = custom(path, method, body, url)
    if (result === 'unhandled') {
      // 题库列表：按 q 参数过滤，验证筛选查询确实发生
      if (path === '/questions' && method === 'GET') {
        const q = url.searchParams.get('q') ?? ''
        const items = q ? MOCK_QUESTIONS.filter((item) => item.stem.includes(q)) : MOCK_QUESTIONS
        result = { json: { items, total: items.length } }
      } else {
        result = baseHandler(path, method)
      }
    }
    await route.fulfill({
      status: result.status ?? 200,
      contentType: 'application/json',
      body: JSON.stringify(result.json ?? {}),
    })
  })

  return {
    requests,
    override(handler) {
      custom = handler
    },
  }
}
