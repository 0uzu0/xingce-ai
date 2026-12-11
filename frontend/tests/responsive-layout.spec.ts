// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import naive from 'naive-ui'

import { installDomStubs, makeMemoryRouter, flushPromises, stubMatchMedia } from './helpers/dom'
import UserLayout from '@/layouts/UserLayout.vue'

installDomStubs()

const layoutRoutes = [
  { path: '/', name: 'dashboard', component: { template: '<div data-testid="page">首页</div>' } },
  { path: '/other', name: 'other', component: { template: '<div>其它页</div>' } },
]

async function mountLayout() {
  const router = makeMemoryRouter(layoutRoutes)
  await router.push('/')
  await router.isReady()
  const wrapper = mount(UserLayout, {
    global: { plugins: [router, naive, setActivePinia(createPinia())] },
    attachTo: document.body,
  })
  return wrapper
}

describe('UserLayout 手机响应式布局', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('桌面端（>=768px）渲染侧边栏，不渲染移动抽屉', async () => {
    stubMatchMedia(false)
    const wrapper = await mountLayout()
    // n-layout-sider 桌面侧栏
    expect(wrapper.find('.n-layout-sider').exists()).toBe(true)
    // 移动端菜单按钮存在，但祖先带 md:hidden（Tailwind 断点：桌面隐藏）
    const menuButton = wrapper.find('button[aria-label="打开菜单"]')
    expect(menuButton.exists()).toBe(true)
    let el = menuButton.element as HTMLElement | null
    let hasMdHidden = false
    while (el) {
      if (el.classList.contains('md:hidden')) hasMdHidden = true
      el = el.parentElement
    }
    expect(hasMdHidden).toBe(true)
    wrapper.unmount()
  })

  it('移动端（<768px）隐藏侧边栏，显示抽屉入口', async () => {
    stubMatchMedia(true)
    const wrapper = await mountLayout()
    expect(wrapper.find('.n-layout-sider').exists()).toBe(false)
    const menuButton = wrapper.find('button[aria-label="打开菜单"]')
    expect(menuButton.exists()).toBe(true)
    wrapper.unmount()
  })

  it('移动端点击菜单按钮打开抽屉导航', async () => {
    stubMatchMedia(true)
    const wrapper = await mountLayout()
    await wrapper.find('button[aria-label="打开菜单"]').trigger('click')
    await flushPromises()
    // n-drawer 通过 teleport 渲染到 document.body
    expect(document.querySelector('.n-drawer')).not.toBeNull()
    wrapper.unmount()
  })
})
