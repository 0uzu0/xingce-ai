/**
 * Admin configuration API — 模型 / Prompt / 日志 / 系统设置。
 *
 * 所有请求统一走 `api` 实例：自动带 `/api/v1` 前缀与 Bearer token，
 * 失败时抛出归一化后的 `ApiError`（见 `src/api/index.ts`）。
 *
 * 类型定义同时导出给页面使用，避免在页面里散落裸对象。
 */
import { api } from './index'

/* ------------------------------------------------------------------ *
 * 通用
 * ------------------------------------------------------------------ */

/** 删除类接口的统一返回体（后端返回 `{ok, id}`） */
export interface AdminDeleteResult {
  ok?: boolean
  id?: number
  message?: string
}

/* ------------------------------------------------------------------ *
 * A. 模型管理 `/admin/models`
 * ------------------------------------------------------------------ */

/** 模型接入配置（密钥字段永远只返回掩码或环境变量名，绝不返回明文） */
export interface AdminModel {
  id: number
  name: string
  provider: string
  model: string
  base_url?: string | null
  /** 密钥所在的服务端环境变量名，例如 `XINGCE_AI_API_KEY` */
  api_key_env?: string | null
  /** 已配置密钥的掩码文本，例如 `sk-****abcd` */
  api_key_masked?: string | null
  enabled: boolean
  /** 是否已经具备可用的密钥配置 */
  configured: boolean
  created_at?: string | null
}

export interface AdminModelCreatePayload {
  name: string
  provider: string
  model: string
  base_url?: string
  api_key_env?: string
  enabled?: boolean
}

export interface AdminModelUpdatePayload {
  provider?: string
  model?: string
  base_url?: string
  api_key_env?: string
  enabled?: boolean
}

/** 连通性测试结果 */
export interface AdminModelTestResult {
  ok: boolean
  latency_ms: number | null
  sample: string
  error?: string
}

/* ------------------------------------------------------------------ *
 * B. Prompt 管理 `/admin/prompts`
 * ------------------------------------------------------------------ */

/** 版本摘要（列表接口内嵌）；版本号是字符串，例如 `v1` */
export interface AdminPromptVersionSummary {
  id: number
  version: string
  created_at: string
  preview: string
}

/** Prompt 名称 + 版本概要 */
export interface AdminPromptSummary {
  name: string
  latest_version: string
  version_count: number
  updated_at?: string | null
  versions: AdminPromptVersionSummary[]
}

/** Prompt 完整版本 */
export interface AdminPromptVersion {
  id: number
  name: string
  version: string
  content: string
  created_at: string
}

export interface AdminPromptCreatePayload {
  name: string
  version: string
  content: string
}

/** 试运行结果 */
export interface AdminPromptPreviewResult {
  ok: boolean
  sample: string
  /** 后端是否真的调用了模型；false 表示没有可用密钥，仅返回拼接后的 Prompt */
  model_called: boolean
  latency_ms?: number | null
  error?: string | null
}

/* ------------------------------------------------------------------ *
 * C. 日志管理 `/admin/logs`
 * ------------------------------------------------------------------ */

export type AdminLogLevel = 'INFO' | 'WARNING' | 'ERROR'

export const ADMIN_LOG_LEVELS: AdminLogLevel[] = ['INFO', 'WARNING', 'ERROR']

export interface AdminLogItem {
  id: number
  level: string
  message: string
  /** 结构化上下文，序列化对象或字符串 */
  context?: Record<string, unknown> | string | null
  created_at: string
}

export interface AdminLogList {
  items: AdminLogItem[]
  total: number
}

export interface AdminLogSummary {
  levels: Record<string, number>
  daily: Array<{ date: string; count: number }>
  total?: number
}

export interface AdminLogQuery {
  /** 多个级别以逗号连接，例如 `INFO,ERROR` */
  level?: string
  /** 关键词搜索 */
  q?: string
  limit?: number
  offset?: number
}

/* ------------------------------------------------------------------ *
 * D. 系统设置 `/admin/settings`
 * ------------------------------------------------------------------ */

export interface AdminSettings {
  db_path: string
  db_size_bytes: number
  question_count: number
  paper_count: number
  knowledge_card_count: number
  user_count: number
  distill_pending: number
  ai_base_url_masked?: string | null
  ai_base_url?: string | null
  ai_model?: string | null
  ai_enabled: boolean
  /** 已存密钥的掩码（如 sk-…9f2a）；从未保存过则为 null */
  ai_api_key_masked?: string | null
  /** 生效中的密钥来源：env / database / none */
  ai_key_source?: string | null
  allow_admin_self_register: boolean
  github_staging_path?: string | null
  data_dir: string
  /** 后端附带的说明（修改仅在当前进程生效） */
  note?: string | null
}

export interface AdminSettingsPatchPayload {
  allow_admin_self_register?: boolean
  ai_base_url?: string
  ai_model?: string
  ai_api_key?: string
  clear_ai_api_key?: boolean
}

/* ------------------------------------------------------------------ *
 * 请求封装
 * ------------------------------------------------------------------ */

/** 模型管理 */
export const adminModelsApi = {
  list: (): Promise<AdminModel[]> => api.get<AdminModel[]>('/admin/models'),
  create: (payload: AdminModelCreatePayload): Promise<AdminModel> =>
    api.post<AdminModel>('/admin/models', payload),
  update: (id: number, payload: AdminModelUpdatePayload): Promise<AdminModel> =>
    api.patch<AdminModel>(`/admin/models/${id}`, payload),
  remove: (id: number): Promise<AdminDeleteResult> => api.delete<AdminDeleteResult>(`/admin/models/${id}`),
  test: (id: number): Promise<AdminModelTestResult> =>
    api.post<AdminModelTestResult>(`/admin/models/${id}/test`),
}

/** Prompt 管理 */
export const adminPromptsApi = {
  list: (): Promise<AdminPromptSummary[]> => api.get<AdminPromptSummary[]>('/admin/prompts'),
  versions: (name: string): Promise<AdminPromptVersion[]> =>
    api.get<AdminPromptVersion[]>(`/admin/prompts/${encodeURIComponent(name)}`),
  create: (payload: AdminPromptCreatePayload): Promise<AdminPromptVersion> =>
    api.post<AdminPromptVersion>('/admin/prompts', payload),
  remove: (id: number): Promise<AdminDeleteResult> => api.delete<AdminDeleteResult>(`/admin/prompts/${id}`),
  preview: (name: string, qid: string): Promise<AdminPromptPreviewResult> =>
    api.post<AdminPromptPreviewResult>(`/admin/prompts/${encodeURIComponent(name)}/preview`, { qid }),
}

/** 日志管理 */
export const adminLogsApi = {
  list: (query: AdminLogQuery = {}): Promise<AdminLogList> =>
    api.get<AdminLogList>('/admin/logs', {
      ...(query.level ? { level: query.level } : {}),
      ...(query.q ? { q: query.q } : {}),
      ...(query.limit !== undefined ? { limit: query.limit } : {}),
      ...(query.offset !== undefined ? { offset: query.offset } : {}),
    }),
  summary: (): Promise<AdminLogSummary> => api.get<AdminLogSummary>('/admin/logs/summary'),
}

/** 系统设置 */
export const adminSettingsApi = {
  get: (): Promise<AdminSettings> => api.get<AdminSettings>('/admin/settings'),
  patch: (payload: AdminSettingsPatchPayload): Promise<AdminSettings> =>
    api.patch<AdminSettings>('/admin/settings', payload),
}
