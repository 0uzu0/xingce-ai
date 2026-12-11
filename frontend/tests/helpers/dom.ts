import type { RouteRecordRaw } from 'vue-router'
import { createMemoryHistory, createRouter } from 'vue-router'
import { NDialogProvider, NMessageProvider } from 'naive-ui'
import { h, type Component } from 'vue'
import { mount } from '@vue/test-utils'

/**
 * jsdom 缺失的浏览器 API 桩。组件测试文件顶部调用 installDomStubs()。
 */
export function installDomStubs(): void {
  if (typeof window === 'undefined') return

  const w = window as unknown as Record<string, unknown>

  if (!w.ResizeObserver) {
    w.ResizeObserver = class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    }
  }

  if (!window.matchMedia) {
    window.matchMedia = ((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: (): void => {},
      removeListener: (): void => {},
      addEventListener: (): void => {},
      removeEventListener: (): void => {},
      dispatchEvent: (): boolean => false,
    })) as unknown as typeof window.matchMedia
  }

  if (!HTMLElement.prototype.scrollIntoView) {
    HTMLElement.prototype.scrollIntoView = (): void => {}
  }
  // jsdom 的 window.scrollTo 是"未实现"占位（会打错误日志），无条件覆盖。
  window.scrollTo = (): void => {}
}

/**
 * 可控的 matchMedia 桩：用于手机响应式测试。
 * UserLayout 以 (max-width: 767px) 判定移动端。
 */
export function stubMatchMedia(mobile: boolean): void {
  window.matchMedia = ((query: string) => ({
    matches: query.includes('max-width: 767px') ? mobile : false,
    media: query,
    onchange: null,
    addListener: (): void => {},
    removeListener: (): void => {},
    addEventListener: (): void => {},
    removeEventListener: (): void => {},
    dispatchEvent: (): boolean => false,
  })) as unknown as typeof window.matchMedia
}

/** 组件测试用内存路由（不写 URL）。 */
export function makeMemoryRouter(routes: RouteRecordRaw[]): ReturnType<typeof createRouter> {
  return createRouter({ history: createMemoryHistory(), routes })
}

/** 等待微任务队列清空（async onMounted / nextTick 之后的 API 调用）。 */
export async function flushPromises(): Promise<void> {
  await new Promise<void>((resolve) => setTimeout(resolve, 0))
}

/**
 * 包一层 NMessageProvider/NDialogProvider 再挂载视图组件，
 * 与 App.vue 的 Provider 结构一致（否则 useMessage() 在 setup 抛错）。
 */
export function mountWithProviders(component: Component, options: Record<string, unknown> = {}) {
  return mount(() => h(NMessageProvider, () => h(NDialogProvider, () => h(component))), options)
}
