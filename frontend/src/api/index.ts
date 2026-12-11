import axios, { type AxiosInstance, type AxiosRequestConfig, type AxiosResponse } from 'axios'

/** Unified API error — every request failure is normalised to this shape. */
export class ApiError extends Error {
  code: string | number
  status?: number
  detail?: unknown

  constructor(message: string, code: string | number, status?: number, detail?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.detail = detail
  }
}

const TOKEN_KEY = 'xingce_token'

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

const BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api/v1'

export const http: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  timeout: 15000,
  headers: { 'Content-Type': 'application/json' },
})

http.interceptors.request.use((config) => {
  const token = getToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

/**
 * 401 处理器：登录态失效时清除本地 token 并跳转登录页。
 * 由 `main.ts` 在应用启动时注册，避免 api 层直接依赖 router（循环引用）。
 */
let unauthorizedHandler: (() => void) | null = null

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

http.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    if (axios.isAxiosError(error) && error.response?.status === 401) {
      setToken(null)
      unauthorizedHandler?.()
    }
    return Promise.reject(error)
  },
)

function normalise(error: unknown): ApiError {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status
    const data = error.response?.data as
      | { message?: string; detail?: string | unknown; code?: string | number }
      | undefined
    const message =
      data?.message ||
      (typeof data?.detail === 'string' ? data.detail : undefined) ||
      (status === 401
        ? '登录已失效，请重新登录'
        : status === 403
          ? '没有权限执行该操作'
          : status === 404
            ? '请求的资源不存在'
            : status === 422
              ? '提交的内容格式不正确，请检查输入（如邮箱格式）'
              : status && status >= 500
                ? '服务暂时不可用，请稍后重试'
                : '网络连接失败，请检查服务是否已启动')
    return new ApiError(message, data?.code ?? status ?? 'NETWORK_ERROR', status, data?.detail)
  }
  if (error instanceof ApiError) return error
  return new ApiError('发生未知错误', 'UNKNOWN_ERROR')
}

/** Unified request wrapper: returns `data` on success, throws ApiError on failure. */
export async function request<T>(config: AxiosRequestConfig): Promise<T> {
  try {
    const response: AxiosResponse<T> = await http.request<T>(config)
    return response.data
  } catch (error) {
    throw normalise(error)
  }
}

export const api = {
  get: <T>(url: string, params?: Record<string, unknown>) =>
    request<T>({ method: 'GET', url, params }),
  post: <T>(url: string, data?: unknown) => request<T>({ method: 'POST', url, data }),
  put: <T>(url: string, data?: unknown) => request<T>({ method: 'PUT', url, data }),
  patch: <T>(url: string, data?: unknown) => request<T>({ method: 'PATCH', url, data }),
  delete: <T>(url: string) => request<T>({ method: 'DELETE', url }),
}
