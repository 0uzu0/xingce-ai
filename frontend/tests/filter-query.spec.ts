// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import naive from 'naive-ui'

const { listMock } = vi.hoisted(() => ({ listMock: vi.fn() }))

vi.mock('@/api/questions', () => ({
  list: (params: unknown) => listMock(params),
  search: vi.fn(),
  getFromList: vi.fn(),
}))

import { installDomStubs, makeMemoryRouter, mountWithProviders } from './helpers/dom'
import QuestionBankView from '@/views/question-bank/QuestionBankView.vue'
import type { Question } from '@/types/api'

installDomStubs()

function makeItems(): Question[] {
  return [
    {
      id: 1,
      qid: 'Q2023_002',
      stem: '甲题',
      module: '资料分析',
      difficulty: 'easy',
      options: { A: '甲', B: '乙', C: '丙', D: '丁' },
      answer: 'A',
    } as Question,
    {
      id: 2,
      qid: 'Q2023_001',
      stem: '乙题',
      module: '判断推理',
      difficulty: 'hard',
      options: { A: '甲', B: '乙', C: '丙', D: '丁' },
      answer: 'B',
    } as Question,
  ]
}

async function mountBank(query: Record<string, string> = {}) {
  const router = makeMemoryRouter([
    { path: '/question-bank', name: 'question-bank', component: QuestionBankView },
  ])
  await router.push({ path: '/question-bank', query })
  await router.isReady()
  const wrapper = mountWithProviders(QuestionBankView, {
    global: { plugins: [router, naive] },
  })
  await flushPromises()
  return { wrapper, router }
}

describe('题库筛选查询逻辑', () => {
  beforeEach(() => {
    listMock.mockReset()
    listMock.mockResolvedValue({ items: makeItems(), total: 2 })
  })

  it('默认加载：limit 20 / offset 0，不带筛选参数', async () => {
    await mountBank()
    expect(listMock).toHaveBeenCalledTimes(1)
    expect(listMock).toHaveBeenCalledWith({
      q: undefined,
      module: undefined,
      second_level: undefined,
      limit: 20,
      offset: 0,
    })
  })

  it('从 URL query 恢复筛选条件并换算分页 offset', async () => {
    await mountBank({ module: '资料分析', page: '2', pageSize: '10' })
    expect(listMock).toHaveBeenCalledWith({
      q: undefined,
      module: '资料分析',
      second_level: undefined,
      limit: 10,
      offset: 10,
    })
  })

  it('关键词筛选透传给 list 接口', async () => {
    await mountBank({ q: '增长率' })
    expect(listMock).toHaveBeenCalledWith(
      expect.objectContaining({ q: '增长率', limit: 20, offset: 0 }),
    )
  })

  it('清除筛选按钮恢复默认参数并清空 URL query', async () => {
    const { wrapper, router } = await mountBank({ module: '资料分析', page: '2' })
    listMock.mockClear()
    const clear = wrapper.findAll('button').find((btn) => btn.text().includes('清除筛选'))
    expect(clear).toBeDefined()
    await clear!.trigger('click')
    await flushPromises()
    expect(listMock).toHaveBeenCalledWith(
      expect.objectContaining({ module: undefined, limit: 20, offset: 0 }),
    )
    expect(router.currentRoute.value.query.module).toBeUndefined()
    expect(router.currentRoute.value.query.page).toBeUndefined()
  })

  it('列表渲染返回的题目', async () => {
    const { wrapper } = await mountBank()
    const text = wrapper.text()
    expect(text).toContain('甲题')
    expect(text).toContain('乙题')
  })

  it('接口失败时展示错误并清空列表', async () => {
    listMock.mockRejectedValueOnce(new Error('boom'))
    const { wrapper } = await mountBank()
    expect(wrapper.text()).toContain('题库加载失败')
  })

  it('前端排序：sort=qid 时按题号重排展示顺序', async () => {
    // mock 数据 Q2023_002(甲题) 在前；按题号排序后 Q2023_001(乙题) 应排到最前
    const { wrapper } = await mountBank({ sort: 'qid' })
    const text = wrapper.text()
    expect(text.indexOf('乙题')).toBeLessThan(text.indexOf('甲题'))
  })
})
