import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { ApiError } from '@/api'
import * as authApi from '@/api/auth'
import { useUserStore } from '@/stores/user'
import type { User } from '@/types/api'

vi.mock('@/api/index', () => {
  return {
    ApiError: class MockApiError extends Error {
      code: string | number
      status?: number
      constructor(message: string, code: string | number, status?: number) {
        super(message)
        this.name = 'ApiError'
        this.code = code
        this.status = status
      }
    },
    getToken: (): string | null => localStorage.getItem('xingce_token'),
    setToken: (token: string | null): void => {
      if (token) localStorage.setItem('xingce_token', token)
      else localStorage.removeItem('xingce_token')
    },
    api: { get: vi.fn(), post: vi.fn(), delete: vi.fn() },
  }
})

vi.mock('@/api/auth', () => ({
  login: vi.fn(),
  register: vi.fn(),
  me: vi.fn(),
  logout: vi.fn(),
}))

const mockLogin = vi.mocked(authApi.login)
const mockMe = vi.mocked(authApi.me)
const mockRegister = vi.mocked(authApi.register)
const mockLogout = vi.mocked(authApi.logout)

function makeUser(overrides: Partial<User> = {}): User {
  return { id: 1, email: 'stu@test.dev', role: 'student', is_active: true, ...overrides }
}

beforeEach(() => {
  localStorage.clear()
  setActivePinia(createPinia())
  vi.clearAllMocks()
})

describe('user store — login', () => {
  it('登录成功：存 token、拉取用户、返回 true', async () => {
    const user = makeUser()
    mockLogin.mockResolvedValue({ access_token: 'tok-1', token_type: 'bearer', expires_in: 3600 })
    mockMe.mockResolvedValue(user)

    const store = useUserStore()
    const ok = await store.login('stu@test.dev', 'pw')

    expect(ok).toBe(true)
    expect(mockLogin).toHaveBeenCalledWith({ email: 'stu@test.dev', password: 'pw' })
    expect(localStorage.getItem('xingce_token')).toBe('tok-1')
    expect(store.token).toBe('tok-1')
    expect(store.user).toEqual(user)
    expect(store.isAuthenticated).toBe(true)
  })

  it('登录失败：清 token、error 提示、返回 false', async () => {
    mockLogin.mockRejectedValue(new ApiError('邮箱或密码错误', 401, 401))

    const store = useUserStore()
    const ok = await store.login('stu@test.dev', 'bad')

    expect(ok).toBe(false)
    expect(store.error).toBe('邮箱或密码错误')
    expect(store.token).toBeNull()
    expect(store.user).toBeNull()
    expect(localStorage.getItem('xingce_token')).toBeNull()
  })
})

describe('user store — fetchMe / ensureLoaded', () => {
  it('fetchMe 成功返回用户', async () => {
    const user = makeUser({ role: 'admin' })
    mockMe.mockResolvedValue(user)

    const store = useUserStore()
    store.token = 'tok-2'
    localStorage.setItem('xingce_token', 'tok-2')

    const result = await store.fetchMe()
    expect(result).toEqual(user)
    expect(store.user).toEqual(user)
    expect(store.isAdmin).toBe(true)
    expect(mockMe).toHaveBeenCalledTimes(1)
  })

  it('fetchMe 失败：清 token 与 user，返回 null', async () => {
    mockMe.mockRejectedValue(new ApiError('登录已失效', 401, 401))

    const store = useUserStore()
    store.token = 'tok-3'
    localStorage.setItem('xingce_token', 'tok-3')

    const result = await store.fetchMe()
    expect(result).toBeNull()
    expect(store.token).toBeNull()
    expect(store.user).toBeNull()
    expect(localStorage.getItem('xingce_token')).toBeNull()
  })

  it('ensureLoaded：无 token 返回 false，不调 /auth/me', async () => {
    const store = useUserStore()
    await expect(store.ensureLoaded()).resolves.toBe(false)
    expect(mockMe).not.toHaveBeenCalled()
  })

  it('ensureLoaded：有 token 且无 user 时补拉用户', async () => {
    const user = makeUser()
    mockMe.mockResolvedValue(user)
    localStorage.setItem('xingce_token', 'tok-4')

    const store = useUserStore()
    store.token = 'tok-4'
    await expect(store.ensureLoaded()).resolves.toBe(true)
    expect(store.user).toEqual(user)
  })

  it('ensureLoaded：已有 user 时直接 true，不再请求', async () => {
    const store = useUserStore()
    store.token = 'tok-5'
    localStorage.setItem('xingce_token', 'tok-5')
    store.user = makeUser()
    await expect(store.ensureLoaded()).resolves.toBe(true)
    expect(mockMe).not.toHaveBeenCalled()
  })
})

describe('user store — register / logout', () => {
  it('register 返回新用户', async () => {
    const user = makeUser({ id: 2, email: 'new@test.dev' })
    mockRegister.mockResolvedValue(user)

    const store = useUserStore()
    await expect(store.register({ email: 'new@test.dev', password: 'pw' })).resolves.toEqual(user)
    expect(mockRegister).toHaveBeenCalledWith({ email: 'new@test.dev', password: 'pw' })
  })

  it('register 失败抛出并记录 error', async () => {
    mockRegister.mockRejectedValue(new ApiError('邮箱已被注册', 400, 400))
    const store = useUserStore()
    await expect(store.register({ email: 'new@test.dev', password: 'pw' })).rejects.toBeInstanceOf(ApiError)
    expect(store.error).toBe('邮箱已被注册')
  })

  it('logout 清 token 与 user，并调用 authApi.logout', () => {
    const store = useUserStore()
    store.token = 'tok-6'
    store.user = makeUser()

    store.logout()

    expect(store.token).toBeNull()
    expect(store.user).toBeNull()
    expect(store.isAuthenticated).toBe(false)
    expect(mockLogout).toHaveBeenCalledTimes(1)
    expect(localStorage.getItem('xingce_token')).toBeNull()
  })
})
