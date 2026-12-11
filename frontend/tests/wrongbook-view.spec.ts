// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import naive from 'naive-ui'

const { wrongQuestionsMock, reviewQueueMock, markReviewedMock } = vi.hoisted(() => ({
  wrongQuestionsMock: vi.fn(),
  reviewQueueMock: vi.fn(),
  markReviewedMock: vi.fn(),
}))

vi.mock('@/api/dashboard', () => ({
  wrongQuestions: (include?: boolean) => wrongQuestionsMock(include),
  reviewQueue: (limit?: number) => reviewQueueMock(limit),
  markReviewed: (id: number, payload?: unknown) => markReviewedMock(id, payload),
  stats: vi.fn(),
  trainingRecommendations: vi.fn(),
  generateQuestions: vi.fn(),
  favorites: vi.fn(),
  addFavorite: vi.fn(),
  removeFavorite: vi.fn(),
  health: vi.fn(),
}))

vi.mock('@/api/questions', () => ({
  list: vi.fn(() => Promise.resolve({ items: [], total: 0 })),
  search: vi.fn(),
  getFromList: vi.fn(() => Promise.resolve(null)),
}))

vi.mock('@/api/practice', () => ({
  start: vi.fn(),
  get: vi.fn(),
  autosave: vi.fn(),
  saveAnswer: vi.fn(),
  finish: vi.fn(),
}))

import { installDomStubs, makeMemoryRouter, mountWithProviders } from './helpers/dom'
import WrongBookView from '@/views/wrong-book/WrongBookView.vue'
import type { WrongQuestion } from '@/types/api'

installDomStubs()

function makeWrong(): WrongQuestion {
  return {
    id: 1,
    question_id: 101,
    qid: 'Q2023_010',
    stem: '同比增长率计算错误题',
    module: '资料分析',
    wrong_count: 2,
    last_wrong_at: '2026-12-10T10:00:00',
    resolved: false,
  } as WrongQuestion
}

async function mountWrongBook() {
  const router = makeMemoryRouter([
    { path: '/wrong-book', name: 'wrong-book', component: WrongBookView },
  ])
  await router.push('/wrong-book')
  await router.isReady()
  const wrapper = mountWithProviders(WrongBookView, {
    global: { plugins: [router, naive] },
  })
  await flushPromises()
  return wrapper
}

describe('错题本页面（错题记录）', () => {
  beforeEach(() => {
    wrongQuestionsMock.mockReset()
    reviewQueueMock.mockReset()
    markReviewedMock.mockReset()
    wrongQuestionsMock.mockResolvedValue([makeWrong()])
    reviewQueueMock.mockResolvedValue([])
    markReviewedMock.mockResolvedValue({ ...makeWrong(), resolved: true })
  })

  it('加载并渲染错题列表（含题干与错误次数）', async () => {
    const wrapper = await mountWrongBook()
    const text = wrapper.text()
    expect(text).toContain('同比增长率计算错误题')
    expect(text).toContain('Q2023_010')
    expect(wrongQuestionsMock).toHaveBeenCalledWith(false)
  })

  it('点击「标记已掌握」调用 markReviewed 接口', async () => {
    const wrapper = await mountWrongBook()
    const button = wrapper.findAll('button').find((btn) => btn.text().includes('标记已掌握'))
    expect(button).toBeDefined()
    await button!.trigger('click')
    await flushPromises()
    expect(markReviewedMock).toHaveBeenCalledTimes(1)
    expect(markReviewedMock).toHaveBeenCalledWith(1, { correct: true, note: '标记已掌握' })
  })

  it('点击「复习提交」打开复习弹窗', async () => {
    const wrapper = await mountWrongBook()
    const button = wrapper.findAll('button').find((btn) => btn.text().includes('复习提交'))
    await button!.trigger('click')
    await flushPromises()
    // NModal teleport 到 document.body
    expect(document.body.textContent).toContain('复习提交')
    const buttons = Array.from(document.querySelectorAll('button'))
    const submit = buttons.find((btn) => btn.textContent?.trim() === '提交')
    expect(submit).toBeDefined()
  })

  it('接口失败展示错误状态', async () => {
    wrongQuestionsMock.mockRejectedValueOnce(new Error('boom'))
    const wrapper = await mountWrongBook()
    expect(wrapper.text()).toContain('加载错题本失败')
  })
})
