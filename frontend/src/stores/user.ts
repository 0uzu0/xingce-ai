import { defineStore } from 'pinia'
import { api, getToken, setToken, ApiError } from '@/api'

export interface CurrentUser {
  id: number | string
  username: string
  nickname?: string
  role?: string
  avatar?: string
}

interface AuthResponse {
  access_token?: string
  token?: string
  user?: CurrentUser
}

export const useUserStore = defineStore('user', {
  state: () => ({
    user: null as CurrentUser | null,
    token: getToken(),
    loading: false,
    error: '' as string,
  }),
  getters: {
    isAuthenticated: (state) => Boolean(state.token),
    isAdmin: (state) => state.user?.role === 'admin',
    displayName: (state) => state.user?.nickname || state.user?.username || '未登录',
  },
  actions: {
    async fetchCurrentUser() {
      if (!this.token) return null
      this.loading = true
      this.error = ''
      try {
        this.user = await api.get<CurrentUser>('/auth/me')
        return this.user
      } catch (error) {
        this.error = error instanceof ApiError ? error.message : '获取用户信息失败'
        if (error instanceof ApiError && error.status === 401) this.logout()
        return null
      } finally {
        this.loading = false
      }
    },
    async login(username: string, password: string) {
      this.loading = true
      this.error = ''
      try {
        const result = await api.post<AuthResponse>('/auth/login', { username, password })
        const token = result.access_token || result.token || null
        setToken(token)
        this.token = token
        this.user = result.user || null
        if (token && !this.user) await this.fetchCurrentUser()
        return true
      } catch (error) {
        this.error = error instanceof ApiError ? error.message : '登录失败'
        return false
      } finally {
        this.loading = false
      }
    },
    logout() {
      setToken(null)
      this.token = null
      this.user = null
    },
  },
})
