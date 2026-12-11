import { onBeforeUnmount, onMounted } from 'vue'

export interface AnswerKeyboardOptions {
  /** 当前题目的可选答案键名（如 ['A','B','C','D']）。 */
  optionKeys: () => string[]
  /** 选择答案。 */
  select: (key: string) => void
  /** 下一题。 */
  next: () => void
  /** 上一题。 */
  prev: () => void
  /** 标记 / 取消标记当前题。 */
  toggleMark: () => void
  /** 会话是否已结束（结束后不再响应快捷键）。 */
  disabled: () => boolean
}

/** 输入类元素获得焦点时不劫持按键。 */
function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  const tag = target.tagName.toLowerCase()
  return tag === 'input' || tag === 'textarea' || tag === 'select' || target.isContentEditable
}

/**
 * 答题页键盘快捷键（设计规范 §6）：
 * - `A`–`D` 选择答案；
 * - `←` / `→` 切换上一题 / 下一题；
 * - `M` 标记或取消标记当前题；
 * - `Enter` 进入下一题。
 *
 * 组件卸载时自动解绑监听。
 */
export function useAnswerKeyboard(options: AnswerKeyboardOptions): void {
  function onKeydown(event: KeyboardEvent): void {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return
    if (isTypingTarget(event.target)) return
    if (options.disabled()) return

    const key = event.key
    const upper = key.length === 1 ? key.toUpperCase() : key

    if (upper === 'ENTER') {
      event.preventDefault()
      options.next()
      return
    }
    if (upper === 'ARROWLEFT') {
      event.preventDefault()
      options.prev()
      return
    }
    if (upper === 'ARROWRIGHT') {
      event.preventDefault()
      options.next()
      return
    }
    if (upper === 'M') {
      event.preventDefault()
      options.toggleMark()
      return
    }
    if (key.length === 1 && /[A-Z]/i.test(key)) {
      const candidate = upper
      if (!options.optionKeys().includes(candidate)) return
      event.preventDefault()
      options.select(candidate)
    }
  }

  onMounted(() => {
    window.addEventListener('keydown', onKeydown)
  })

  onBeforeUnmount(() => {
    window.removeEventListener('keydown', onKeydown)
  })
}
