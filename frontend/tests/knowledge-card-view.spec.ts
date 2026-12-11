// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import naive from 'naive-ui'

const { listPointsMock, listCardsMock, listRelationsMock } = vi.hoisted(() => ({
  listPointsMock: vi.fn(),
  listCardsMock: vi.fn(),
  listRelationsMock: vi.fn(),
}))

vi.mock('@/api/knowledge', () => ({
  listPoints: () => listPointsMock(),
  listCards: (pointId?: number) => listCardsMock(pointId),
  listRelations: (questionId?: number) => listRelationsMock(questionId),
  createPoint: vi.fn(),
  createCard: vi.fn(),
  createRelation: vi.fn(),
}))

vi.mock('@/api/questions', () => ({
  list: vi.fn(() => Promise.resolve({ items: [], total: 0 })),
  search: vi.fn(() => Promise.resolve({ items: [], total: 0 })),
  getFromList: vi.fn(() => Promise.resolve(null)),
}))

import { installDomStubs, makeMemoryRouter, mountWithProviders } from './helpers/dom'
import KnowledgeCardView from '@/views/knowledge/KnowledgeCardView.vue'
import type { KnowledgeCard, KnowledgePoint } from '@/types/api'

installDomStubs()

function makePoint(): KnowledgePoint {
  return { id: 5, name: '增长率', level: 2 } as KnowledgePoint
}

function makeCard(): KnowledgeCard {
  return {
    id: 3,
    point_id: 5,
    title: '增长类速算技巧',
    content: '**十字交叉法**\n适用增长率混合问题。',
    status: 'published',
    version: 2,
  } as KnowledgeCard
}

async function mountCard() {
  const router = makeMemoryRouter([
    { path: '/knowledge-card/:id', name: 'knowledge-card', component: KnowledgeCardView },
    { path: '/knowledge', name: 'knowledge', component: { template: '<div />' } },
    { path: '/question-bank/:qid', name: 'question-detail', component: { template: '<div />' } },
    { path: '/ai-assistant', name: 'ai-assistant', component: { template: '<div />' } },
  ])
  await router.push('/knowledge-card/3')
  await router.isReady()
  const wrapper = mountWithProviders(KnowledgeCardView, {
    global: { plugins: [router, naive] },
  })
  await flushPromises()
  return { wrapper, router }
}

describe('知识卡展示页面', () => {
  beforeEach(() => {
    listPointsMock.mockReset()
    listCardsMock.mockReset()
    listRelationsMock.mockReset()
    listPointsMock.mockResolvedValue([makePoint()])
    listCardsMock.mockResolvedValue([makeCard()])
    listRelationsMock.mockResolvedValue([])
  })

  it('按路由 id 展示知识卡标题、状态与正文', async () => {
    const { wrapper, router } = await mountCard()
    expect(listCardsMock).toHaveBeenCalled()
    const text = wrapper.text()
    expect(text).toContain('增长类速算技巧')
    expect(text).toContain('已发布')
    expect(text).toContain('十字交叉法')
  })

  it('展示所属考点名称', async () => {
    const { wrapper, router } = await mountCard()
    expect(wrapper.text()).toContain('增长率')
  })

  it('card 不存在时显示错误/空状态而不是崩溃', async () => {
    listCardsMock.mockResolvedValue([])
    const { wrapper, router } = await mountCard()
    expect(wrapper.text()).not.toContain('增长类速算技巧')
    expect(wrapper.exists()).toBe(true)
  })

  it('「向 AI 提问此考点」跳转到 ai-assistant 并携带 q 查询参数', async () => {
    const { wrapper, router } = await mountCard()
    const button = wrapper.findAll('button').find((btn) => btn.text().includes('向 AI 提问此考点'))
    expect(button).toBeDefined()
    await button!.trigger('click')
    await flushPromises()
      // 通过内存路由断言跳转结果
    expect(router.currentRoute.value.name).toBe('ai-assistant')
    expect(router.currentRoute.value.query.q).toBe('增长类速算技巧')
  })
})
