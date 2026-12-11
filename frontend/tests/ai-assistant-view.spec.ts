// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import naive from 'naive-ui'

const { chatMock } = vi.hoisted(() => ({ chatMock: vi.fn() }))

vi.mock('@/api/ai', () => ({
  aiApi: { ask: chatMock, chat: chatMock, explain: chatMock, explainQuestion: vi.fn(), chatWithAi: vi.fn() },
  ask: chatMock,
  chat: chatMock,
  explain: chatMock,
}))

import { installDomStubs, makeMemoryRouter, flushPromises as settle, mountWithProviders } from './helpers/dom'
import AiAssistantView from '@/views/ai-assistant/AiAssistantView.vue'

installDomStubs()

async function mountAi(query: Record<string, string> = {}) {
  const router = makeMemoryRouter([
    { path: '/ai-assistant', name: 'ai-assistant', component: AiAssistantView },
  ])
  await router.push({ path: '/ai-assistant', query })
  await router.isReady()
  const wrapper = mountWithProviders(AiAssistantView, {
    global: { plugins: [router, naive] },
    attachTo: document.body,
  })
  await settle()
  return { wrapper, router }
}

function findTextarea(wrapper: ReturnType<typeof mount>): ReturnType<typeof wrapper.find> {
  return wrapper.find('textarea')
}

describe('AI 助手页面（AI 对话调用）', () => {
  beforeEach(() => {
    chatMock.mockReset()
  })

  it('输入问题并点击发送：调用 /tutor/ask 并渲染回复', async () => {
    chatMock.mockResolvedValue({
      answer: '第一步：审题。第二步：列式。',
      source: 'official',
      local: false,
      model: 'test-model',
      citations: [],
      sections: [
        { index: 0, title: '审题', content: '先读题干', kind: 'analysis' },
        { index: 1, title: '列式', content: '增长率公式', kind: 'analysis' },
      ],
    })
    const { wrapper } = await mountAi()
    await findTextarea(wrapper).setValue('请讲解增长率')
    const send = wrapper.findAll('button').find((btn) => btn.text().includes('发送'))
    expect(send).toBeDefined()
    await send!.trigger('click')
    await flushPromises()
    expect(chatMock).toHaveBeenCalledTimes(1)
    const payload = chatMock.mock.calls[0]![0] as Record<string, unknown>
    expect(payload.question).toBe('请讲解增长率')
    const text = wrapper.text()
    expect(text).toContain('请讲解增长率')
    // 九段结构渲染：段标题 + 段内容
    expect(text).toContain('第 1 段 · 审题')
    expect(text).toContain('先读题干')
    expect(text).toContain('第 2 段 · 列式')
    expect(text).toContain('增长率公式')
    // 来源与模型标注
    expect(text).toContain('官方内容')
    expect(text).toContain('test-model')
  })

  it('回复失败时展示失败消息而不是崩溃', async () => {
    chatMock.mockRejectedValueOnce(new Error('模型暂时不可用'))
    const { wrapper } = await mountAi()
    await findTextarea(wrapper).setValue('你好')
    const send = wrapper.findAll('button').find((btn) => btn.text().includes('发送'))
    await send!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('模型暂时不可用')
  })

  it('消费来自练习页/知识卡页的 ?q= 与 ?qid= 跳转参数（预填提问并关联题目）', async () => {
    chatMock.mockResolvedValue({ answer: 'ok', source: '', local: false, citations: [] })
    const { wrapper } = await mountAi({ q: '请讲解这道题的解题思路', qid: '12' })
    // 预填输入框
    expect((findTextarea(wrapper).element as HTMLTextAreaElement).value).toBe(
      '请讲解这道题的解题思路',
    )
    const send = wrapper.findAll('button').find((btn) => btn.text().includes('发送'))
    await send!.trigger('click')
    await flushPromises()
    const payload = chatMock.mock.calls[0]![0] as Record<string, unknown>
    expect(payload.question_id).toBe(12)
    expect(payload.question).toBe('请讲解这道题的解题思路')
  })

  it('空输入时发送按钮禁用', async () => {
    const { wrapper } = await mountAi()
    const send = wrapper.findAll('button').find((btn) => btn.text().includes('发送'))
    expect(send!.attributes('disabled')).toBeDefined()
    expect(chatMock).not.toHaveBeenCalled()
  })

  it('清空对话按钮清空消息列表', async () => {
    chatMock.mockResolvedValue({ answer: '回答', source: '', local: false, citations: [] })
    const { wrapper } = await mountAi()
    await findTextarea(wrapper).setValue('问题')
    await wrapper.findAll('button').find((btn) => btn.text().includes('发送'))!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('回答')
    const clear = wrapper.findAll('button').find((btn) => btn.text().includes('清空对话'))
    await clear!.trigger('click')
    expect(wrapper.text()).not.toContain('回答')
  })
})
