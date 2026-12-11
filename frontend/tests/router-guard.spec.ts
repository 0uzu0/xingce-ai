// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { installDomStubs } from './helpers/dom'

installDomStubs()

const meMock = vi.fn()

vi.mock('@/api/auth', () => ({
  login: vi.fn(),
  register: vi.fn(),
  me: () => meMock(),
  logout: vi.fn(),
}))

import router from '@/router'
import { setToken } from '@/api'

const USER = { id: 1, email: 'u@example.com', role: 'user', nickname: '普通用户' }
const ADMIN = { id: 2, email: 'admin@example.com', role: 'admin', nickname: '管理员' }

function firstAdminRoutePath(): string {
  const route = router.getRoutes().find((item) => item.meta.admin === true)
  expect(route, '路由表中应存在 meta.admin 的管理端路由').toBeDefined()
  return route!.path
}

describe('router 守卫与登录状态', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    meMock.mockReset()
    localStorage.clear()
    vi.stubEnv('NODE_ENV', 'test')
  })

  it('未登录访问受限页跳转登录页并携带 redirect', async () => {
    await router.push('/dashboard')
    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query.redirect).toBe('/dashboard')
    // 未登录不应请求 /auth/me
    expect(meMock).not.toHaveBeenCalled()
  })

  it('已登录普通用户可进入受保护页面（ensureLoaded 拉取 /auth/me）', async () => {
    setToken('test-token')
    meMock.mockResolvedValue(USER)
    await router.push('/dashboard')
    expect(router.currentRoute.value.name).toBe('dashboard')
    expect(meMock).toHaveBeenCalledTimes(1)
  })

  it('已登录访问 /login 重定向到首页', async () => {
    setToken('test-token')
    meMock.mockResolvedValue(USER)
    await router.push('/login')
    expect(router.currentRoute.value.name).toBe('dashboard')
  })

  it('非管理员访问管理端路由被重定向到首页', async () => {
    setToken('test-token')
    meMock.mockResolvedValue(USER)
    await router.push(firstAdminRoutePath())
    expect(router.currentRoute.value.name).toBe('dashboard')
  })

  it('管理员可以进入管理端路由', async () => {
    setToken('admin-token')
    meMock.mockResolvedValue(ADMIN)
    const path = firstAdminRoutePath()
    await router.push(path)
    expect(router.currentRoute.value.path).toBe(path)
  })

  it('未知路径落到 404 not-found 页', async () => {
    setToken('test-token')
    meMock.mockResolvedValue(USER)
    await router.push('/no-such-page')
    expect(router.currentRoute.value.name).toBe('not-found')
  })

  it('ensureLoaded 失败（/auth/me 报错）时踢回登录页', async () => {
    setToken('bad-token')
    meMock.mockRejectedValue(new Error('session expired'))
    await router.push('/dashboard')
    expect(router.currentRoute.value.name).toBe('login')
  })
})
