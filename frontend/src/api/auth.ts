import { api, setToken } from './index'
import type { TokenResponse, User } from '@/types/api'

export interface LoginPayload {
  email: string
  password: string
}

export interface RegisterPayload {
  email: string
  password: string
  full_name?: string
  role?: string
}

/** POST /auth/login → TokenResponse */
export function login(payload: LoginPayload): Promise<TokenResponse> {
  return api.post<TokenResponse>('/auth/login', payload)
}

/** POST /auth/register → User */
export function register(payload: RegisterPayload): Promise<User> {
  return api.post<User>('/auth/register', payload)
}

/** GET /auth/me → 当前登录用户 */
export function me(): Promise<User> {
  return api.get<User>('/auth/me')
}

/** 后端没有 logout 端点：仅清除本地 token。 */
export function logout(): void {
  setToken(null)
}
