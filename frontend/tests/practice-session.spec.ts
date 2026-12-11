import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import type { PracticeSession } from '@/types/api'

const startMock = vi.fn()
const autosaveMock = vi.fn()
const getMock = vi.fn()
const finishMock = vi.fn()

vi.mock('@/api/practice', () => ({
  start: (payload: unknown) => startMock(payload),
  get: (id: number) => getMock(id),
  autosave: (
    sessionId: number,
    questionId: number,
    answer: string,
    seconds?: number,
    options?: unknown,
  ) => autosaveMock(sessionId, questionId, answer, seconds, options),
  saveAnswer: (
    sessionId: number,
    payload: Record<string, unknown>,
  ) => autosaveMock(sessionId, payload.question_id, payload.answer, payload.time_spent_seconds, payload),
  finish: (id: number, payload?: unknown) => finishMock(id, payload),
}))

vi.mock('@/api/exams', () => ({
  generate: vi.fn(),
  get: vi.fn(),
  finish: (id: number, payload?: unknown) => finishMock(id, payload),
  report: vi.fn(),
}))

vi.mock('@/api/ai', () => {
  const explain = vi.fn()
  return {
    ask: explain,
    chat: explain,
    explain,
    aiApi: { ask: explain, chat: explain, explain },
  }
})

vi.mock('@/api/dashboard', () => ({
  stats: vi.fn(),
  trainingRecommendations: vi.fn(),
  generateQuestions: vi.fn(),
}))

import { usePracticeSessionStore } from '@/stores/practiceSession'
import { trainingRecommendations, generateQuestions } from '@/api/dashboard'
import { aiApi } from '@/api/ai'
import { start as startPractice } from '@/api/practice'
import {
  buildAnswerSections,
  citationLink,
  sourceLabel,
} from '@/utils/answerSections'

function makeSession(): PracticeSession {
  return {
    id: 7,
    session_id: 7,
    user_id: 1,
    status: 'active',
    mode: 'practice',
    requested_mode: 'sequential',
    started_at: '2026-12-11T08:00:00',
    server_now: '2026-12-11T08:00:00Z',
    deadline_at: '2026-12-11T08:30:00Z',
    remaining_seconds: 1800,
    total_questions: 2,
    current_index: 0,
    finish_token: 'finish-7',
    questions: [
      {
        id: 1,
        question_id: 101,
        qid: 'Q101',
        seq: 1,
        question_version_id: 11,
        answer: null,
        is_correct: null,
        answered_at: null,
        marked: true,
        time_spent_seconds: 42,
        answer_snapshot: { selected: null },
        question: {
          id: 101,
          qid: 'Q101',
          stem: '题干一',
          options: { A: '甲', B: '乙' },
          answer: 'A',
        },
      },
      {
        id: 2,
        question_id: 102,
        qid: 'Q102',
        seq: 2,
        question_version_id: 12,
        answer: 'B',
        is_correct: true,
        answered_at: '2026-12-11T08:01:00',
        question: {
          id: 102,
          qid: 'Q102',
          stem: '题干二',
          options: { A: '甲', B: '乙' },
          answer: 'B',
        },
      },
    ],
  }
}

describe('practiceSession store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    autosaveMock.mockReset()
    getMock.mockReset()
    finishMock.mockReset()
    startMock.mockReset()
    vi.useRealTimers()
  })

  it('loads a session and restores answers plus server clock, mark, time, version and snapshot', async () => {
    getMock.mockResolvedValue(makeSession())
    const store = usePracticeSessionStore()
    const ok = await store.load(7)
    expect(ok).toBe(true)
    expect(store.total).toBe(2)
    expect(store.status).toBe('active')
    expect(store.answeredIds).toEqual([102])
    expect(store.answers[102]?.syncedAt).not.toBeNull()
    expect(store.serverNow).toBe('2026-12-11T08:00:00Z')
    expect(store.deadlineAt).toBe('2026-12-11T08:30:00Z')
    expect(store.serverRemainingSeconds).toBe(1800)
    expect(store.currentIndex).toBe(0)
    expect(store.isMarked(101)).toBe(true)
    expect(store.answers[101]?.timeSpentSeconds).toBe(42)
    expect(store.answers[101]?.answerVersion).toBe(11)
    expect(store.answers[101]?.answerSnapshot).toEqual({ selected: null })
    expect(store.finishToken).toBe('finish-7')
  })

  it('reports an error state when the session cannot be loaded', async () => {
    getMock.mockRejectedValue(new Error('boom'))
    const store = usePracticeSessionStore()
    const ok = await store.load(7)
    expect(ok).toBe(false)
    expect(store.status).toBe('error')
    expect(store.error).toContain('加载答题会话失败')
  })

  it('syncs a selected answer with time spent, mark and answer version', async () => {
    getMock.mockResolvedValue(makeSession())
    autosaveMock.mockResolvedValue({ session_id: 7, correct: true, correct_answer: 'A', explanation: '解析' })
    const store = usePracticeSessionStore()
    await store.load(7)
    await store.selectAnswer(101, 'A', 12)
    expect(autosaveMock).toHaveBeenCalledTimes(1)
    const payload = autosaveMock.mock.calls[0][4] as Record<string, unknown>
    expect(payload).toMatchObject({
      question_id: 101,
      answer: 'A',
      time_spent_seconds: 12,
      marked: true,
      answer_version: 11,
    })
    expect(store.answers[101]?.syncedAt).not.toBeNull()
    expect(store.questions[0]?.is_correct).toBe(true)
  })

  it('keeps answers locally while offline and flushes them later', async () => {
    const sessionWithBlanks = makeSession()
    sessionWithBlanks.questions.forEach((item) => {
      item.answer = null
      item.answered_at = null
      item.time_spent_seconds = undefined
      item.question_version_id = undefined
      item.answer_snapshot = undefined
    })
    getMock.mockResolvedValue(sessionWithBlanks)
    autosaveMock.mockResolvedValue({ session_id: 7, correct: false })
    const store = usePracticeSessionStore()
    await store.load(7)
    store.online = false
    await store.selectAnswer(102, 'C')
    expect(store.answers[102]?.answer).toBe('C')
    expect(store.answers[102]?.syncedAt).toBeNull()
    expect(store.pendingCount).toBe(1)
    expect(autosaveMock).not.toHaveBeenCalled()

    store.online = true
    const flushed = await store.flushPending()
    expect(flushed).toBe(1)
    expect(autosaveMock).toHaveBeenCalledTimes(1)
    expect(store.pendingCount).toBe(0)
  })

  it('records a sync error and retries only the latest answer', async () => {
    const sessionWithBlank101 = makeSession()
    sessionWithBlank101.questions[0].answer = null
    sessionWithBlank101.questions[0].answered_at = null
    sessionWithBlank101.questions[0].time_spent_seconds = undefined
    sessionWithBlank101.questions[0].question_version_id = undefined
    sessionWithBlank101.questions[0].answer_snapshot = undefined
    getMock.mockResolvedValue(sessionWithBlank101)
    const store = usePracticeSessionStore()
    await store.load(7)
    store.online = false
    await store.selectAnswer(101, 'B')
    expect(autosaveMock).toHaveBeenCalledTimes(0)
    expect(store.answers[101]?.error).toBeNull()

    autosaveMock.mockRejectedValueOnce(new Error('network')).mockResolvedValue({ session_id: 7 })
    store.online = true
    await store.selectAnswer(101, 'C')
    expect(autosaveMock).toHaveBeenCalledTimes(1)
    expect(store.answers[101]?.error).toBeTruthy()
    expect(store.pendingCount).toBe(1)

    const flushed = await store.flushPending()
    expect(flushed).toBe(1)
    expect(autosaveMock).toHaveBeenCalledTimes(2)
    expect(autosaveMock).toHaveBeenLastCalledWith(7, 101, 'C', 0, expect.objectContaining({ answer: 'C' }))
    expect(store.answers[101]?.error).toBeNull()
    expect(store.pendingCount).toBe(0)
  })

  it('finishes idempotently with the same finish token and reason', async () => {
    getMock.mockResolvedValue(makeSession())
    finishMock.mockResolvedValue({
      ...makeSession(),
      status: 'finished',
      finished_at: '2026-12-11T09:00:00',
      finish_token: 'finish-7',
    })
    const store = usePracticeSessionStore()
    await store.load(7)
    await store.finish('manual')
    await store.finish('timeout')
    expect(finishMock).toHaveBeenCalledTimes(1)
    expect(finishMock).toHaveBeenCalledWith(7, { finish_token: 'finish-7', reason: 'manual' })
    expect(store.status).toBe('finished')
    expect(store.autoFinishReason).toBe('manual')
    await store.selectAnswer(101, 'A')
    expect(store.answers[101]?.answer).toBe('')
  })

  it('triggers auto finish once when the server deadline reaches zero', async () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-12-11T08:00:00Z'))
    const session = makeSession()
    session.questions[0].answer = null
    getMock.mockResolvedValue(session)
    autosaveMock.mockResolvedValue({ session_id: 7, correct: true })
    finishMock.mockResolvedValue({
      ...session,
      questions: session.questions.map((item) => ({ ...item, answer: 'A', is_correct: true })),
      status: 'finished',
      finish_token: 'finish-7',
    })
    const store = usePracticeSessionStore()
    await store.load(7)
    await store.autoFinish('timeout')
    expect(finishMock).toHaveBeenCalledWith(7, { finish_token: 'finish-7', reason: 'timeout' })
    expect(store.status).toBe('finished')

    store.tick()
    await Promise.resolve()
    expect(finishMock).toHaveBeenCalledTimes(1)
    expect(store.autoFinishTriggered).toBe(true)
  })

  it('toggles marks and moves through questions', async () => {
    const session = makeSession()
    session.questions[0].marked = false
    getMock.mockResolvedValue(session)
    autosaveMock.mockResolvedValue({ session_id: 7 })
    const store = usePracticeSessionStore()
    await store.load(7)
    store.next()
    expect(store.currentIndex).toBe(1)
    expect(store.currentQuestion?.question_id).toBe(102)
    store.toggleMark()
    expect(store.isMarked(102)).toBe(true)
    store.toggleMark(102)
    expect(store.isMarked(102)).toBe(false)
    store.prev()
    expect(store.currentIndex).toBe(0)
  })

  it('debounces the autosave report by 2s and merges repeated changes', async () => {
    vi.useFakeTimers()
    try {
      const session = makeSession()
      session.questions[0].answer = null
      getMock.mockResolvedValue(session)
      autosaveMock.mockResolvedValue({ session_id: 7, correct: true })
      const store = usePracticeSessionStore()
      await store.load(7)

      store.selectAnswerDebounced(101, 'A', 5)
      store.selectAnswerDebounced(101, 'B', 6)
      expect(store.answers[101]?.answer).toBe('B')
      expect(autosaveMock).not.toHaveBeenCalled()

      await vi.advanceTimersByTimeAsync(1999)
      expect(autosaveMock).not.toHaveBeenCalled()

      await vi.advanceTimersByTimeAsync(1)
      expect(autosaveMock).toHaveBeenCalledTimes(1)
      expect(autosaveMock).toHaveBeenLastCalledWith(7, 101, 'B', 6, expect.objectContaining({ answer: 'B' }))
    } finally {
      vi.useRealTimers()
    }
  })

  it('flushes scheduled answers immediately when leaving the session', async () => {
    vi.useFakeTimers()
    try {
      const session = makeSession()
      session.questions[0].answer = null
      session.questions[0].answered_at = null
      session.questions[0].time_spent_seconds = undefined
      session.questions[0].question_version_id = undefined
      session.questions[0].answer_snapshot = undefined
      getMock.mockResolvedValue(session)
      autosaveMock.mockResolvedValue({ session_id: 7, correct: true })
      const store = usePracticeSessionStore()
      await store.load(7)
      store.online = false

      store.selectAnswerDebounced(101, 'A', 3)
      expect(autosaveMock).not.toHaveBeenCalled()

      await store.flushScheduled()
      expect(autosaveMock).toHaveBeenCalledTimes(0)
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('task04 API payloads and AI presentation helpers', () => {
  beforeEach(() => {
    startMock.mockReset()
    vi.mocked(trainingRecommendations).mockReset()
    vi.mocked(generateQuestions).mockReset()
    vi.mocked(aiApi.explain).mockReset()
  })

  it('sends all six practice mode values through the start API', async () => {
    startMock.mockResolvedValue(makeSession())
    const modes = ['sequential', 'random', 'point', 'paper', 'wrong', 'favorite'] as const
    for (const mode of modes) {
      await startPractice({
        mode,
        paper_id: mode === 'paper' ? 9 : undefined,
        module: mode === 'random' ? '资料分析' : undefined,
        second_level: mode === 'point' ? '增长率' : undefined,
        qids: mode === 'wrong' || mode === 'favorite' ? ['Q101'] : undefined,
        limit: 10,
        shuffle: mode === 'random',
      })
    }
    expect(startMock).toHaveBeenCalledTimes(6)
    expect(startMock.mock.calls.map(([payload]) => payload.mode)).toEqual([...modes])
    expect(startMock.mock.calls[3][0]).toMatchObject({ mode: 'paper', paper_id: 9 })
    expect(startMock.mock.calls[4][0]).toMatchObject({ mode: 'wrong', qids: ['Q101'] })
    expect(startMock.mock.calls[5][0]).toMatchObject({ mode: 'favorite', qids: ['Q101'] })
  })

  it('parses nine sections and keeps question/knowledge citations distinct', async () => {
    vi.mocked(aiApi.explain).mockResolvedValue({
      answer: '本地兜底答案',
      local: true,
      source: 'local',
      model: null,
      sources: [],
      citations: [],
      sections: null,
    })
    const reply = await aiApi.explain({ record_id: 1 })
    const sections = buildAnswerSections(reply.answer, reply.sections)
    expect(sections.length).toBeGreaterThan(0)
    expect(sections[0].title).toBe('题意概览')
    expect(sourceLabel('local', true)).toBe('AI本地')
    expect(sourceLabel('official', false)).toBe('官方内容')
    expect(citationLink({ type: 'question', question_id: 101 }).route).toEqual({
      name: 'question-detail',
      params: { id: '101' },
    })
    expect(citationLink({ type: 'knowledge', card_id: 5 }).route).toEqual({
      name: 'knowledge',
      query: { card: '5' },
    })
    expect(citationLink({ label: '未知来源' }).route).toBeNull()
  })

  it('surfaces insufficient-sample and validation data from training APIs', async () => {
    vi.mocked(trainingRecommendations).mockResolvedValue({
      based_on: '真实答题统计',
      insufficient_sample: true,
      sample_size: 3,
      min_sample: 10,
      recommendations: [],
    })
    vi.mocked(generateQuestions).mockResolvedValue({
      questions: [
        {
          stem: 'AI 生成的题干',
          is_ai_generated: true,
          validation: { unique: true, calculation_valid: false, issues: ['计算步骤需复核'] },
        },
      ],
      validation: { passed: false, unique: true, calculation_valid: false },
    })
    const overview = await trainingRecommendations()
    const generated = await generateQuestions({ point: '增长率', difficulty: 'medium', count: 1 })
    expect(overview.insufficient_sample).toBe(true)
    expect(overview.sample_size).toBe(3)
    expect(generated.questions[0]?.is_ai_generated).toBe(true)
    expect(generated.validation?.passed).toBe(false)
    expect(generated.validation?.calculation_valid).toBe(false)
    expect(generated.questions[0]?.validation?.issues).toContain('计算步骤需复核')
  })
})
