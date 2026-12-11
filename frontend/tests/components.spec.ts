// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import naive from 'naive-ui'
import type { Question } from '@/types/api'
import AnswerOption from '@/components/question/AnswerOption.vue'
import QuestionCard from '@/components/question/QuestionCard.vue'
import AnswerSheet from '@/components/exam/AnswerSheet.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import { installDomStubs } from './helpers/dom'

installDomStubs()

function makeQuestion(): Question {
  return {
    id: 1,
    qid: 'Q2023_001',
    stem: '已知增长率求基期量',
    module: '资料分析',
    second_level: '增长率',
    difficulty: 'medium',
    options: { B: '选项乙', A: '选项甲', C: '选项丙', D: '选项丁' },
    answer: 'A',
    explanation: '基期量 = 现期量 / (1 + 增长率)',
  } as Question
}

describe('AnswerOption 答案选项', () => {
  it('渲染选项字母与内容', () => {
    const wrapper = mount(AnswerOption, {
      props: { optionKey: 'A', content: '选项甲' },
      global: { plugins: [naive] },
    })
    expect(wrapper.text()).toContain('A')
    expect(wrapper.text()).toContain('选项甲')
  })

  it('点击触发 click 事件', async () => {
    const wrapper = mount(AnswerOption, {
      props: { optionKey: 'A', content: '选项甲' },
      global: { plugins: [naive] },
    })
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('click')).toHaveLength(1)
  })

  it('disabled 状态不可点击', async () => {
    const wrapper = mount(AnswerOption, {
      props: { optionKey: 'A', content: '选项甲', disabled: true },
      global: { plugins: [naive] },
    })
    expect(wrapper.find('button').attributes('disabled')).toBeDefined()
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('click')).toBeUndefined()
  })

  it('state 决定样式类（选中/正确/错误）', () => {
    const selected = mount(AnswerOption, {
      props: { optionKey: 'A', content: 'x', state: 'selected' },
      global: { plugins: [naive] },
    })
    expect(selected.find('button').classes().join(' ')).toContain('border-brand')
    const correct = mount(AnswerOption, {
      props: { optionKey: 'A', content: 'x', state: 'correct' },
      global: { plugins: [naive] },
    })
    expect(correct.find('button').classes().join(' ')).toContain('border-success')
    const wrong = mount(AnswerOption, {
      props: { optionKey: 'A', content: 'x', state: 'wrong' },
      global: { plugins: [naive] },
    })
    expect(wrong.find('button').classes().join(' ')).toContain('border-error')
  })
})

describe('QuestionCard 题目展示组件', () => {
  it('渲染题干、模块标签与排序后的选项', () => {
    const wrapper = mount(QuestionCard, {
      props: { question: makeQuestion(), index: 0 },
      global: { plugins: [naive] },
    })
    const text = wrapper.text()
    expect(text).toContain('已知增长率求基期量')
    expect(text).toContain('资料分析')
    // 选项按字母排序：A 在 B 之前
    const optionTexts = wrapper.findAll('button').map((btn) => btn.text())
    expect(optionTexts.findIndex((t) => t.includes('选项甲'))).toBeLessThan(
      optionTexts.findIndex((t) => t.includes('选项乙')),
    )
  })

  it('选择选项向父组件冒泡 select 事件并携带选项 key', async () => {
    const wrapper = mount(QuestionCard, {
      props: { question: makeQuestion() },
      global: { plugins: [naive] },
    })
    const buttons = wrapper.findAll('button')
    await buttons[0].trigger('click')
    expect(wrapper.emitted('select')).toEqual([['A']])
  })

  it('showAnswer 展示正确答案与解析并禁用选项', () => {
    const wrapper = mount(QuestionCard, {
      props: { question: makeQuestion(), showAnswer: true, selected: 'C' },
      global: { plugins: [naive] },
    })
    const text = wrapper.text()
    expect(text).toContain('正确答案：A')
    expect(text).toContain('基期量 = 现期量 / (1 + 增长率)')
    for (const button of wrapper.findAll('button').filter((b) => b.text().includes('选项'))) {
      expect(button.attributes('disabled')).toBeDefined()
    }
  })

  it('渲染题图图片列表', () => {
    const question = { ...makeQuestion(), images: ['/img/1.png', '/img/2.png'] } as Question
    const wrapper = mount(QuestionCard, {
      props: { question },
      global: { plugins: [naive] },
    })
    const images = wrapper.findAll('img')
    expect(images).toHaveLength(2)
    expect(images[0].attributes('src')).toBe('/img/1.png')
  })
})

describe('AnswerSheet 答题卡', () => {
  it('按 total 渲染题号按钮并标注已答/标记/当前', () => {
    const wrapper = mount(AnswerSheet, {
      props: { total: 5, answered: [1, 2], marked: [3], current: 1 },
    })
    const buttons = wrapper.findAll('button')
    expect(buttons).toHaveLength(5)
    expect(wrapper.text()).toContain('已答 2 / 5')
    const ariaLabels = buttons.map((btn) => btn.attributes('aria-label'))
    expect(ariaLabels[1]).toContain('已作答')
    expect(ariaLabels[3]).toContain('已标记')
    expect(buttons[1].attributes('aria-current')).toBe('true')
  })

  it('点击题号触发 jump 事件（下标从 0 开始）', async () => {
    const wrapper = mount(AnswerSheet, {
      props: { total: 3, answered: [], marked: [], current: 0 },
    })
    await wrapper.findAll('button')[2].trigger('click')
    expect(wrapper.emitted('jump')).toEqual([[2]])
  })
})

describe('ErrorState 错误状态组件', () => {
  it('展示错误信息并支持重试', async () => {
    const wrapper = mount(ErrorState, {
      props: { message: '网络连接失败' },
      global: { plugins: [naive] },
    })
    expect(wrapper.text()).toContain('网络连接失败')
    const retry = wrapper.findAll('button').find((btn) => btn.text().includes('重试'))
    expect(retry).toBeDefined()
    await retry!.trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })
})
