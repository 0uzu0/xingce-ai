import { defineStore } from 'pinia'
import { getToken, setToken, ApiError } from '@/api'
import * as authApi from '@/api/auth'
import type { User } from '@/types/api'

/** 兼容旧视图的当前用户类型：现在直接复用 types/api 的 User 契约。 */
export type CurrentUser = User

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback
}

export const useUserStore = defineStore('user', {
  state: () => ({
    /** 初始值读 getToken()（localStorage）。 */
    token: getToken(),
    user: null as User | null,
    loading: false,
    error: '' as string,
  }),
  getters: {
    isAuthenticated: (state) => Boolean(state.token),
    isAdmin: (state) => state.user?.role === 'admin',
    displayName: (state) => state.user?.full_name || state.user?.email || '未登录',
  },
  actions: {
    /** GET /auth/me；失败时清空 token 与 user。 */
    async fetchMe(): Promise<User | null> {
      this.loading = true
      this.error = ''
      try {
        this.user = await authApi.me()
        return this.user
      } catch (error) {
        this.error = errorMessage(error, '获取用户信息失败')
        this.user = null
        setToken(null)
        this.token = null
        return null
      } finally {
        this.loading = false
      }
    },
    /** POST /auth/login：存 token 后拉取用户信息。返回是否成功。 */
    async login(email: string, password: string): Promise<boolean> {
      this.loading = true
      this.error = ''
      try {
        const result = await authApi.login({ email, password })
        setToken(result.access_token)
        this.token = result.access_token
        await this.fetchMe()
        return true
      } catch (error) {
        this.error = errorMessage(error, '登录失败')
        return false
      } finally {
        this.loading = false
      }
    },
    /** POST /auth/register：注册新用户（不自动登录）。 */
    async register(payload: authApi.RegisterPayload): Promise<User> {
      this.loading = true
      this.error = ''
      try {
        return await authApi.register(payload)
      } catch (error) {
        this.error = errorMessage(error, '注册失败')
        throw error
      } finally {
        this.loading = false
      }
    },
    /** 清除本地 token 与用户信息（后端无 logout 端点）。 */
    logout(): void {
      authApi.logout()
      this.token = null
      this.user = null
      this.error = ''
    },
    /**
     * 路由守卫用：有 token 且无 user 则 fetchMe 补加载。
     * 无 token 或加载失败返回 false。
     */
    async ensureLoaded(): Promise<boolean> {
      if (!getToken()) return false
      if (this.user) return true
      const user = await this.fetchMe()
      return user !== null
    },
  },
})
