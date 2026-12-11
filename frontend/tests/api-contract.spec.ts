import { beforeEach, describe, expect, it, vi } from 'vitest'
import { http } from '@/api'
import * as adminApi from '@/api/admin'

/**
 * API 契约测试（Task 05）：断言 `@/api/admin` 每个函数真正发出的
 * method + url + params/body，与后端最终契约逐条对齐。
 *
 * 只 mock axios 实例的 `request`，因此测到的是真实的 URL 拼装、
 * query 参数与 body 序列化，而不是被 mock 掉的包装函数。
 */

interface CapturedRequest {
  method?: string
  url?: string
  params?: Record<string, unknown>
  data?: unknown
}

const requestSpy = vi.spyOn(http, 'request')

function mockResponse(data: unknown) {
  requestSpy.mockResolvedValue({ data } as never)
}

function lastRequest(): CapturedRequest {
  const calls = requestSpy.mock.calls
  expect(calls.length).toBeGreaterThan(0)
  return calls[calls.length - 1][0] as CapturedRequest
}

function lastUrl(): string {
  return String(lastRequest().url ?? '')
}

beforeEach(() => {
  requestSpy.mockReset()
  mockResponse({})
})

describe('admin API 契约：dashboard / repositories', () => {
  it('adminStats → GET /admin/stats', async () => {
    mockResponse({ questions: 1 })
    await adminApi.adminStats()
    expect(requestSpy).toHaveBeenCalledTimes(1)
    expect(lastRequest().method).toBe('GET')
    expect(lastUrl()).toBe('/admin/stats')
  })

  it('repos → GET /admin/repos', async () => {
    mockResponse([])
    await adminApi.repos()
    expect(lastRequest().method).toBe('GET')
    expect(lastUrl()).toBe('/admin/repos')
  })

  it('registerRepo → POST /admin/repos，body 原样透传', async () => {
    mockResponse({ id: 1 })
    await adminApi.registerRepo({ url: 'https://github.com/o/r.git', branch: 'main', role: 'official' })
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/repos')
    expect(lastRequest().data).toEqual({ url: 'https://github.com/o/r.git', branch: 'main', role: 'official' })
  })

  it('syncRepo → POST /admin/repos/{id}/sync?dry_run=', async () => {
    mockResponse({})
    await adminApi.syncRepo(7, true)
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/repos/7/sync?dry_run=true')
    await adminApi.syncRepo(7, false)
    expect(lastUrl()).toBe('/admin/repos/7/sync?dry_run=false')
  })
})

describe('admin API 契约：distill tasks', () => {
  it('listTasks → GET /admin/distill/tasks，status/qid/limit 走 query', async () => {
    mockResponse({ items: [], total: 0, page: 1, page_size: 20 })
    await adminApi.listTasks({ status: 'failed', qid: '2024-gk-001', limit: 50 })
    expect(lastRequest().method).toBe('GET')
    expect(lastUrl()).toBe('/admin/distill/tasks')
    expect(lastRequest().params).toEqual({ status: 'failed', qid: '2024-gk-001', limit: 50 })
  })

  it('listTasks 无参数时不发送 status=all / undefined 占位', async () => {
    mockResponse({ items: [] })
    await adminApi.listTasks()
    expect(lastRequest().params).toEqual({})
    await adminApi.listTasks({ status: 'all' })
    expect(lastRequest().params).toEqual({})
  })

  it('listTasks 解包 PageOut：items/total/page/page_size 保留', async () => {
    mockResponse({ items: [{ id: 1, status: 'pending' }], total: 9, page: 2, page_size: 5 })
    const page = await adminApi.listTasks()
    expect(page.items).toHaveLength(1)
    expect(page.total).toBe(9)
    expect(page.page).toBe(2)
    expect(page.page_size).toBe(5)
  })

  it('listTasks 兼容裸数组（不再伪装成"暂无数据"）', async () => {
    mockResponse([{ id: 1, status: 'running' }, { id: 2, status: 'failed' }])
    const page = await adminApi.listTasks()
    expect(page.items).toHaveLength(2)
    expect(page.total).toBe(2)
    expect(page.page).toBe(1)
    expect(page.page_size).toBe(2)
  })

  it('retryTask/pauseTask/resumeTask/cancelTask → POST /admin/distill/tasks/{id}/{action}', async () => {
    mockResponse({ id: 9, status: 'pending' })
    await adminApi.retryTask(9)
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/distill/tasks/9/retry')
    expect(lastRequest().data).toBeUndefined()

    await adminApi.pauseTask(9)
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/distill/tasks/9/pause')

    await adminApi.resumeTask('9')
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/distill/tasks/9/resume')

    await adminApi.cancelTask(9)
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/distill/tasks/9/cancel')
  })

  it('reprocessByQid → POST /admin/distill/reprocess，body 只带 qid', async () => {
    mockResponse([{ task_id: 3 }])
    await adminApi.reprocessByQid({ qid: 'q-1' })
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/distill/reprocess')
    expect(lastRequest().data).toEqual({ qid: 'q-1' })
  })

  it('reprocessByQid → 带 question_version_id 时 body 含该字段', async () => {
    mockResponse({ id: 4 })
    await adminApi.reprocessByQid({ qid: 'q-1', question_version_id: 12 })
    expect(lastRequest().data).toEqual({ qid: 'q-1', question_version_id: 12 })
  })

  it('distillEnqueue → POST /admin/distill/enqueue', async () => {
    mockResponse({ id: 5 })
    await adminApi.distillEnqueue({ qid: 'q-2', priority: 5 })
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/distill/enqueue')
    expect(lastRequest().data).toEqual({ qid: 'q-2', priority: 5 })
  })
})

describe('admin API 契约：knowledge review', () => {
  it('pendingKnowledge → GET /admin/knowledge/pending?limit=50（默认 50）', async () => {
    mockResponse([])
    await adminApi.pendingKnowledge()
    expect(lastRequest().method).toBe('GET')
    expect(lastUrl()).toBe('/admin/knowledge/pending')
    expect(lastRequest().params).toEqual({ limit: 50 })
  })

  it('pendingKnowledge 接受裸数组并按契约字段返回', async () => {
    mockResponse([
      {
        version_id: 11,
        card_id: 2,
        point_name: '资料分析-增长率',
        card_title: '增长率比较',
        version_no: 3,
        status: 'pending',
        source_qid: 'q-1',
        model: 'deepseek-chat',
        prompt_version: 'v2',
        created_at: '2026-12-01T00:00:00',
        content_preview: '预览…',
      },
    ])
    const rows = await adminApi.pendingKnowledge(100)
    expect(lastRequest().params).toEqual({ limit: 100 })
    expect(rows).toHaveLength(1)
    expect(rows[0].version_id).toBe(11)
    expect(rows[0].card_title).toBe('增长率比较')
    expect(rows[0].source_qid).toBe('q-1')
    expect(rows[0].content_preview).toBe('预览…')
  })

  it('pendingKnowledge 兼容 PageOut 形状（后端若改成信封也不空）', async () => {
    mockResponse({ items: [{ version_id: 1 }], total: 1, page: 1, page_size: 50 })
    const rows = await adminApi.pendingKnowledge()
    expect(rows).toHaveLength(1)
    expect(rows[0].version_id).toBe(1)
  })

  it('reviewKnowledge(approve) → POST /admin/knowledge/{version_id}/review，body {action, note:null}', async () => {
    mockResponse({ version_id: 11 })
    await adminApi.reviewKnowledge(11, 'approve')
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/knowledge/11/review')
    expect(lastRequest().data).toEqual({ action: 'approve', note: null })
  })

  it('reviewKnowledge(reject) → body 带 trim 后的 note', async () => {
    mockResponse({ version_id: 11 })
    await adminApi.reviewKnowledge('11', 'reject', '  内容与题干不符  ')
    expect(lastRequest().data).toEqual({ action: 'reject', note: '内容与题干不符' })
  })
})

describe('admin API 契约：publish', () => {
  it('publishBatches → GET /admin/publish/batches，PageOut 解包', async () => {
    mockResponse({ items: [{ id: 1, status: 'pending' }], total: 3, page: 1, page_size: 20 })
    const page = await adminApi.publishBatches()
    expect(lastRequest().method).toBe('GET')
    expect(lastUrl()).toBe('/admin/publish/batches')
    expect(page.items).toHaveLength(1)
    expect(page.total).toBe(3)
  })

  it('publishBatches 兼容裸数组（旧行为不再伪装空态）', async () => {
    mockResponse([{ id: 2 }])
    const page = await adminApi.publishBatches()
    expect(page.items).toHaveLength(1)
    expect(page.total).toBe(1)
  })

  it('buildPublish → POST /admin/publish/build，body {question_ids, note}', async () => {
    mockResponse({ id: 8 })
    await adminApi.buildPublish({ question_ids: [1, 2], note: '批次说明' })
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/publish/build')
    expect(lastRequest().data).toEqual({ question_ids: [1, 2], note: '批次说明' })
  })

  it('buildPublish 空参数 → body 为空对象（不发送 undefined 键）', async () => {
    mockResponse({ id: 8 })
    await adminApi.buildPublish()
    expect(lastRequest().data).toEqual({})
    await adminApi.buildPublish({ question_ids: [] })
    expect(lastRequest().data).toEqual({})
  })

  it('validatePublish → GET /admin/publish/{batch_id}/validate', async () => {
    mockResponse({ ok: true, errors: [], warnings: [] })
    const result = await adminApi.validatePublish(8)
    expect(lastRequest().method).toBe('GET')
    expect(lastUrl()).toBe('/admin/publish/8/validate')
    expect(result.ok).toBe(true)
  })

  it('publishBatch → POST /admin/publish/{batch_id}/publish', async () => {
    mockResponse({ ok: true, status: 'published', published_cards: 2 })
    const result = await adminApi.publishBatch('8')
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/publish/8/publish')
    expect(lastRequest().data).toBeUndefined()
    expect(result.status).toBe('published')
  })
})

describe('admin API 契约：sync', () => {
  it('syncHistory → GET /admin/sync/history，PageOut 解包', async () => {
    mockResponse({ items: [{ id: 1, repository_id: 2, status: 'success', started_at: '2026-12-01' }], total: 1, page: 1, page_size: 50 })
    const page = await adminApi.syncHistory()
    expect(lastRequest().method).toBe('GET')
    expect(lastUrl()).toBe('/admin/sync/history')
    expect(page.items).toHaveLength(1)
    expect(page.items[0].repository_id).toBe(2)
  })

  it('syncDiff → GET /admin/sync/diff，参数名必须是 repo_id（不是 source_id）', async () => {
    mockResponse({ questions: [] })
    await adminApi.syncDiff({ repo_id: 3, base_commit: 'aaa', head_commit: 'bbb' })
    expect(lastRequest().method).toBe('GET')
    expect(lastUrl()).toBe('/admin/sync/diff')
    expect(lastRequest().params).toEqual({ repo_id: 3, base_commit: 'aaa', head_commit: 'bbb' })
    expect(lastRequest().params).not.toHaveProperty('source_id')
  })

  it('syncDiff 只传 repo_id 时不带空 commit 参数', async () => {
    mockResponse({ questions: [] })
    await adminApi.syncDiff({ repo_id: 3, base_commit: '', head_commit: undefined })
    expect(lastRequest().params).toEqual({ repo_id: 3 })
  })

  it('syncApply → POST /admin/sync/apply，body {repo_id, enqueue, archive_missing}', async () => {
    mockResponse({ stats: { added: 1 }, batch_id: 4 })
    await adminApi.syncApply({ repo_id: 3, enqueue: true, archive_missing: false })
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/sync/apply')
    expect(lastRequest().data).toEqual({ repo_id: 3, enqueue: true, archive_missing: false })
  })

  it('updateReports → GET /admin/update-reports，PageOut 解包', async () => {
    mockResponse({ items: [{ id: 1 }], total: 1, page: 1, page_size: 50 })
    const page = await adminApi.updateReports()
    expect(lastRequest().method).toBe('GET')
    expect(lastUrl()).toBe('/admin/update-reports')
    expect(page.items).toHaveLength(1)
  })

  it('listSources → GET /admin/sources（后端缺失时由页面容忍 404）', async () => {
    mockResponse([])
    await adminApi.listSources()
    expect(lastRequest().method).toBe('GET')
    expect(lastUrl()).toBe('/admin/sources')
  })

  it('syncSource → POST /admin/sources/{id}/sync?dry_run=', async () => {
    mockResponse({})
    await adminApi.syncSource(3, false)
    expect(lastRequest().method).toBe('POST')
    expect(lastUrl()).toBe('/admin/sources/3/sync?dry_run=false')
  })
})

describe('admin API 契约：PageOut 统一解包工具', () => {
  it('unwrapPage 处理 PageOut / 裸数组 / data 包装 / null', () => {
    expect(adminApi.unwrapPage<{ id: number }>({ items: [{ id: 1 }], total: 10, page: 1, page_size: 20 })).toEqual({
      items: [{ id: 1 }],
      total: 10,
      page: 1,
      page_size: 20,
    })
    expect(adminApi.unwrapPage<{ id: number }>([{ id: 1 }, { id: 2 }])).toEqual({
      items: [{ id: 1 }, { id: 2 }],
      total: 2,
      page: 1,
      page_size: 2,
    })
    expect(adminApi.unwrapPage<{ id: number }>({ data: [{ id: 3 }] }).items).toEqual([{ id: 3 }])
    expect(adminApi.unwrapPage<{ id: number }>(null)).toEqual({ items: [], total: 0, page: 1, page_size: 0 })
  })

  it('unwrapPage 缺省 total/page 时回落到数组长度与第 1 页', () => {
    const page = adminApi.unwrapPage<{ id: number }>({ items: [{ id: 1 }, { id: 2 }] })
    expect(page.total).toBe(2)
    expect(page.page).toBe(1)
    expect(page.page_size).toBe(2)
  })

  it('unwrapList 只取行数据，兼容两种形状', () => {
    expect(adminApi.unwrapList<{ id: number }>({ items: [{ id: 1 }] })).toEqual([{ id: 1 }])
    expect(adminApi.unwrapList<{ id: number }>([{ id: 2 }])).toEqual([{ id: 2 }])
    expect(adminApi.unwrapList<{ id: number }>({ foo: 'bar' })).toEqual([])
  })
})
