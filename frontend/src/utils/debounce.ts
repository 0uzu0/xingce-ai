export interface DebouncedFn<A extends unknown[]> {
  (...args: A): void
  /** 取消尚未执行的调用。 */
  cancel(): void
}

/**
 * 防抖：wait 毫秒内连续调用只执行最后一次。
 * 返回带 cancel() 的函数，保留原函数的参数类型。
 */
export function debounce<A extends unknown[]>(fn: (...args: A) => void, wait: number): DebouncedFn<A> {
  let timer: ReturnType<typeof setTimeout> | null = null

  const debounced = (...args: A): void => {
    if (timer !== null) clearTimeout(timer)
    timer = setTimeout(() => {
      timer = null
      fn(...args)
    }, wait)
  }

  debounced.cancel = (): void => {
    if (timer !== null) {
      clearTimeout(timer)
      timer = null
    }
  }

  return debounced
}
