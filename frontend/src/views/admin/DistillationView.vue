<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import {
  NAlert,
  NButton,
  NDataTable,
  NDescriptions,
  NDescriptionsItem,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NModal,
  NProgress,
  NSelect,
  NTag,
  useMessage,
  type DataTableColumns,
  type DataTableRowKey,
} from 'naive-ui'
import * as adminApi from '@/api/admin'
import type { DistillEnqueuePayload } from '@/api/admin'
import { ApiError } from '@/api'
import type { AdminTask, DistillTask } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import { formatDate, formatNumber } from '@/utils/format'

type TabKey = 'all' | 'pending' | 'running' | 'success' | 'failed' | 'cancelled' | 'review_required'
type TaskAction = 'retry' | 'pause' | 'resume' | 'cancel'

interface EnqueueForm {
  qid: string
  questionId: number | null
  priority: number
  prompt: string
}

const PAGE_LIMIT = 200

const message = useMessage()
const statusOptions = [
  { label: '全部', value: 'all' },
  { label: '待处理 pending', value: 'pending' },
  { label: '运行中 running', value: 'running' },
  { label: '成功 success', value: 'success' },
  { label: '失败 failed', value: 'failed' },
  { label: '已取消 cancelled', value: 'cancelled' },
  { label: '待审核 review_required', value: 'review_required' },
]

const ACTION_LABEL: Record<TaskAction, string> = {
  retry: '重试',
  pause: '暂停',
  resume: '恢复',
  cancel: '取消',
}

const tab = ref<TabKey>('all')
const qidFilter = ref('')
const concurrency = ref(1)
const statusCounts = reactive<Record<string, number>>({})
const countsLoading = ref(true)
const tasks = ref<AdminTask[]>([])
const total = ref(0)
const loading = ref(true)
const error = ref('')
const actionLoading = ref<Record<string, boolean>>({})
const actionError = ref('')

const checkedKeys = ref<DataTableRowKey[]>([])
const batchAction = ref<TaskAction | null>(null)
const batchRunning = ref(false)
const batchTotal = ref(0)
const batchDone = ref(0)
const batchFailures = ref<{ id: string; message: string }[]>([])
const batchSummary = ref('')

const showEnqueue = ref(false)
const enqueueing = ref(false)
const enqueueError = ref('')
const form = reactive<EnqueueForm>({ qid: '', questionId: null, priority: 5, prompt: '' })

const showDetail = ref(false)
const selectedTask = ref<AdminTask | null>(null)

const showReview = ref(false)
const reviewTarget = ref<AdminTask | null>(null)
const reviewAction = ref<'approve' | 'reject'>('approve')
const reviewNote = ref('')
const reviewSubmitting = ref(false)
const reviewError = ref('')

const showReprocess = ref(false)
const reprocessQid = ref('')
const reprocessVersionId = ref<number | null>(null)
const reprocessing = ref(false)
const reprocessError = ref('')

const statusMeta: Record<string, { type: 'success' | 'error' | 'info' | 'warning' | 'default'; label: string }> = {
  pending: { type: 'warning', label: '待处理' },
  running: { type: 'info', label: '处理中' },
  success: { type: 'success', label: '成功' },
  failed: { type: 'error', label: '失败' },
  cancelled: { type: 'default', label: '已取消' },
  review_required: { type: 'warning', label: '待审核' },
  reviewing: { type: 'info', label: '审核中（旧）' },
  paused: { type: 'warning', label: '已暂停' },
}

function statusTag(status: string) {
  const meta = statusMeta[status] ?? { type: 'default' as const, label: status || '未知' }
  return h(NTag, { size: 'small', type: meta.type, bordered: false }, { default: () => meta.label })
}

function shortCommit(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  return String(value)
}

function taskId(task: AdminTask): number | string {
  return task.task_id ?? task.id
}

function fullModel(task: AdminTask): string {
  return task.model_name || task.model || '—'
}

function currentStatus(task: AdminTask): string {
  return task.status || 'unknown'
}

function durationText(task: AdminTask): string {
  const explicit = task.duration_ms
  if (typeof explicit === 'number' && Number.isFinite(explicit)) return `${Math.round(explicit / 100) / 10}s`
  const started = task.started_at ? new Date(task.started_at).getTime() : NaN
  const finishedRaw = task.finished_at ?? task.completed_at ?? null
  const finished = finishedRaw ? new Date(finishedRaw).getTime() : NaN
  if (Number.isNaN(started) || Number.isNaN(finished) || finished < started) return '—'
  return `${Math.round((finished - started) / 100) / 10}s`
}

function canRetry(task: AdminTask): boolean {
  return ['success', 'failed', 'cancelled'].includes(currentStatus(task))
}

function canPause(task: AdminTask): boolean {
  return currentStatus(task) === 'running'
}

function canResume(task: AdminTask): boolean {
  return currentStatus(task) === 'paused' || currentStatus(task) === 'cancelled'
}

function canCancel(task: AdminTask): boolean {
  return ['pending', 'running', 'review_required', 'reviewing'].includes(currentStatus(task))
}

/** 只有 review_required 的任务需要人工裁决；裁决后进入聚合（通过）或失败（驳回）。 */
function canReview(task: AdminTask): boolean {
  return ['review_required', 'reviewing'].includes(currentStatus(task))
}

function openReview(task: AdminTask, action: 'approve' | 'reject') {
  reviewTarget.value = task
  reviewAction.value = action
  reviewNote.value = ''
  reviewError.value = ''
  showReview.value = true
}

async function submitReview() {
  const target = reviewTarget.value
  if (!target) return
  const id = taskId(target)
  reviewSubmitting.value = true
  reviewError.value = ''
  try {
    const result =
      reviewAction.value === 'approve'
        ? await adminApi.approveTask(id, reviewNote.value)
        : await adminApi.rejectTask(id, reviewNote.value)
    message.success(`任务 #${id} 已${reviewAction.value === 'approve' ? '通过' : '驳回'}`)
    showReview.value = false
    selectedTask.value = result
    await refresh()
  } catch (e) {
    reviewError.value = describeError(e, '审核操作失败')
  } finally {
    reviewSubmitting.value = false
  }
}

/** 失败原因要区分"接口不存在(404)"与普通业务失败，不能静默。 */
function describeError(e: unknown, fallback: string): string {
  if (e instanceof ApiError) {
    if (e.status === 404) return `接口不存在（404）：${e.message}`
    if (e.status) return `HTTP ${e.status}：${e.message}`
    return e.message
  }
  return fallback
}

const columns = computed<DataTableColumns<AdminTask>>(() => [
  { type: 'selection', fixed: 'left' },
  { title: '任务 ID', key: 'task_id', width: 110, render: (row) => `#${taskId(row)}` },
  {
    title: 'qid',
    key: 'qid',
    width: 150,
    ellipsis: { tooltip: true },
    render: (row) => row.qid || `题目 #${row.question_id ?? '—'}`,
  },
  {
    title: '类型',
    key: 'task_type',
    width: 110,
    render: (row) => row.task_type || 'distill',
  },
  { title: '版本', key: 'question_version_no', width: 90, render: (row) => row.question_version_no ?? '—' },
  { title: '状态', key: 'status', width: 120, render: (row) => statusTag(row.status) },
  { title: '模型', key: 'model_name', width: 150, ellipsis: { tooltip: true }, render: (row) => fullModel(row) },
  {
    title: 'Prompt',
    key: 'prompt_version_name',
    width: 150,
    ellipsis: { tooltip: true },
    render: (row) => row.prompt_version_name || row.prompt || '—',
  },
  {
    title: '重试',
    key: 'retry_count',
    width: 70,
    render: (row) => row.retry_count ?? row.retries ?? 0,
  },
  { title: '耗时', key: 'duration', width: 90, render: (row) => durationText(row) },
  {
    title: '错误',
    key: 'error_message',
    minWidth: 180,
    ellipsis: { tooltip: true },
    render: (row) => row.error_message || row.error || '—',
  },
  { title: '创建时间', key: 'created_at', width: 150, render: (row) => formatDate(row.created_at) || '—' },
  {
    title: '操作',
    key: 'actions',
    width: 230,
    fixed: 'right',
    render: (row) => {
      const id = taskId(row)
      const isBusy = actionLoading.value[String(id)] === true || batchRunning.value
      const buttons = [
        h(
          NButton,
          { size: 'tiny', quaternary: true, type: 'primary', disabled: isBusy, onClick: () => openDetail(row) },
          { default: () => '详情' },
        ),
      ]
      if (canRetry(row)) {
        buttons.push(
          h(
            NButton,
            { size: 'tiny', quaternary: true, type: 'success', disabled: isBusy, onClick: () => runAction('retry', id) },
            { default: () => '重试' },
          ),
        )
      }
      if (canPause(row)) {
        buttons.push(
          h(
            NButton,
            { size: 'tiny', quaternary: true, type: 'warning', disabled: isBusy, onClick: () => runAction('pause', id) },
            { default: () => '暂停' },
          ),
        )
      }
      if (canResume(row)) {
        buttons.push(
          h(
            NButton,
            { size: 'tiny', quaternary: true, type: 'primary', disabled: isBusy, onClick: () => runAction('resume', id) },
            { default: () => '恢复' },
          ),
        )
      }
      if (canReview(row)) {
        buttons.push(
          h(
            NButton,
            { size: 'tiny', quaternary: true, type: 'success', disabled: isBusy, onClick: () => openReview(row, 'approve') },
            { default: () => '通过' },
          ),
        )
        buttons.push(
          h(
            NButton,
            { size: 'tiny', quaternary: true, type: 'error', disabled: isBusy, onClick: () => openReview(row, 'reject') },
            { default: () => '驳回' },
          ),
        )
      }
      if (canCancel(row)) {
        buttons.push(
          h(
            NButton,
            { size: 'tiny', quaternary: true, type: 'error', disabled: isBusy, onClick: () => runAction('cancel', id) },
            { default: () => '取消' },
          ),
        )
      }
      return h('div', { class: 'flex flex-wrap items-center gap-1' }, buttons)
    },
  },
])

const countCards = computed(() => [
  { label: '待处理', value: statusCounts.pending ?? 0, tone: 'warning' as const, hint: 'pending' },
  { label: '处理中', value: statusCounts.running ?? 0, tone: 'primary' as const, hint: 'running' },
  { label: '成功', value: statusCounts.success ?? 0, tone: 'success' as const, hint: 'success' },
  { label: '失败', value: statusCounts.failed ?? 0, tone: 'error' as const, hint: 'failed' },
  { label: '待审核', value: statusCounts.review_required ?? 0, tone: 'warning' as const, hint: 'review_required' },
  { label: '已取消', value: statusCounts.cancelled ?? 0, tone: 'default' as const, hint: 'cancelled' },
])

const selectedTasks = computed(() =>
  tasks.value.filter((task) => checkedKeys.value.some((key) => String(key) === String(taskId(task)))),
)

const batchPercentage = computed(() => {
  if (batchTotal.value === 0) return 0
  return Math.round((batchDone.value / batchTotal.value) * 100)
})

/** 计数用一次全量拉取（limit=200）在本地分组，避免 6 次状态请求。 */
async function loadCounts() {
  countsLoading.value = true
  const keys = ['pending', 'running', 'success', 'failed', 'review_required', 'cancelled']
  try {
    const page = await adminApi.listTasks({ limit: PAGE_LIMIT })
    const counts: Record<string, number> = {}
    keys.forEach((key) => {
      counts[key] = 0
    })
    page.items.forEach((task) => {
      const status = currentStatus(task)
      counts[status] = (counts[status] ?? 0) + 1
    })
    keys.forEach((key) => {
      statusCounts[key] = counts[key] ?? 0
    })
  } catch {
    // 计数失败不阻塞主表；主表会展示真实错误
    keys.forEach((key) => {
      statusCounts[key] = 0
    })
  } finally {
    countsLoading.value = false
  }
}

async function loadTasks() {
  loading.value = true
  error.value = ''
  try {
    // 契约：GET /admin/distill/tasks?status=&qid=&limit= → PageOut（统一解包）
    const page = await adminApi.listTasks({
      status: tab.value === 'all' ? undefined : tab.value,
      qid: qidFilter.value.trim() || undefined,
      limit: PAGE_LIMIT,
    })
    tasks.value = page.items
    total.value = page.total
  } catch (e) {
    tasks.value = []
    total.value = 0
    error.value = describeError(e, '加载任务列表失败')
  } finally {
    loading.value = false
  }
}

async function refresh() {
  await Promise.all([loadTasks(), loadCounts()])
}

function callAction(action: TaskAction, id: number | string): Promise<DistillTask> {
  if (action === 'retry') return adminApi.retryTask(id)
  if (action === 'pause') return adminApi.pauseTask(id)
  if (action === 'resume') return adminApi.resumeTask(id)
  return adminApi.cancelTask(id)
}

async function runAction(action: TaskAction, id: number | string) {
  const key = String(id)
  actionLoading.value = { ...actionLoading.value, [key]: true }
  actionError.value = ''
  try {
    await callAction(action, id)
    message.success(`任务 #${id} ${ACTION_LABEL[action]}成功`)
    await refresh()
  } catch (e) {
    // 404 / 4xx / 5xx 一律显式报错，不再静默
    actionError.value = `任务 #${id} ${ACTION_LABEL[action]}失败：${describeError(e, `任务操作失败：${action}`)}`
    message.error(actionError.value)
  } finally {
    actionLoading.value = { ...actionLoading.value, [key]: false }
  }
}

/** 批量操作：后端没有批量端点，前端按选中项串行调用单任务端点，带进度与失败汇总。 */
async function runBatch(action: TaskAction) {
  if (batchRunning.value) return
  const targets = selectedTasks.value
  if (targets.length === 0) {
    message.warning('请先勾选要操作的任务')
    return
  }
  batchRunning.value = true
  batchAction.value = action
  batchTotal.value = targets.length
  batchDone.value = 0
  batchFailures.value = []
  batchSummary.value = ''
  actionError.value = ''
  let succeeded = 0
  for (const task of targets) {
    const id = taskId(task)
    try {
      await callAction(action, id)
      succeeded += 1
    } catch (e) {
      batchFailures.value = [
        ...batchFailures.value,
        { id: String(id), message: describeError(e, `批量${ACTION_LABEL[action]}失败`) },
      ]
    }
    batchDone.value += 1
  }
  batchSummary.value = `批量${ACTION_LABEL[action]}完成：成功 ${succeeded} 个，失败 ${batchFailures.value.length} 个`
  if (batchFailures.value.length > 0) message.warning(batchSummary.value)
  else message.success(batchSummary.value)
  checkedKeys.value = []
  batchRunning.value = false
  batchAction.value = null
  await refresh()
}

function onCheckedChange(keys: DataTableRowKey[]) {
  checkedKeys.value = keys
}

function openDetail(task: AdminTask) {
  selectedTask.value = task
  showDetail.value = true
}

function openEnqueue() {
  enqueueError.value = ''
  showEnqueue.value = true
}

async function submitEnqueue() {
  const qid = form.qid.trim()
  if (!qid && form.questionId === null) {
    enqueueError.value = '请填写 qid 或题目 ID（question_id）其中一项'
    return
  }
  enqueueing.value = true
  enqueueError.value = ''
  try {
    const payload: DistillEnqueuePayload & { prompt?: string } = { priority: form.priority }
    if (qid) payload.qid = qid
    if (form.questionId !== null) payload.question_id = form.questionId
    const prompt = form.prompt.trim()
    if (prompt) payload.prompt = prompt
    const task = await adminApi.distillEnqueue(payload)
    message.success(`蒸馏任务已入队（#${task.id}）`)
    showEnqueue.value = false
    form.qid = ''
    form.questionId = null
    form.priority = 5
    form.prompt = ''
    await refresh()
  } catch (e) {
    enqueueError.value = describeError(e, '入队失败')
  } finally {
    enqueueing.value = false
  }
}

function openReprocess() {
  reprocessQid.value = qidFilter.value.trim()
  reprocessVersionId.value = null
  reprocessError.value = ''
  showReprocess.value = true
}

async function submitReprocess() {
  const qid = reprocessQid.value.trim()
  if (!qid) {
    reprocessError.value = '请输入要重处理的 qid'
    return
  }
  reprocessing.value = true
  reprocessError.value = ''
  try {
    const payload: adminApi.ReprocessPayload = { qid }
    if (reprocessVersionId.value !== null) payload.question_version_id = reprocessVersionId.value
    await adminApi.reprocessByQid(payload)
    message.success(`已提交 qid=${qid} 的重新处理任务`)
    showReprocess.value = false
    await refresh()
  } catch (e) {
    reprocessError.value = describeError(e, '指定题重处理失败')
  } finally {
    reprocessing.value = false
  }
}

function applyQidFilter() {
  checkedKeys.value = []
  void loadTasks()
}

onMounted(() => {
  void refresh()
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="异步任务管理" subtitle="查看蒸馏任务状态、重试/暂停/恢复/取消，并按 qid 重处理">
      <template #extra>
        <n-button size="small" secondary :loading="countsLoading || loading" @click="refresh">刷新</n-button>
        <n-button size="small" secondary type="warning" @click="openReprocess">指定题重处理</n-button>
        <n-button size="small" type="primary" @click="openEnqueue">入队</n-button>
      </template>
    </PageHeader>

    <n-alert type="info" :bordered="false" class="mb-4">
      状态采用统一口径：pending / running / success / failed / cancelled / review_required；旧状态 reviewing 仅作兼容显示。
      并发选择为本地操作偏好，实际并发由后端队列控制。
    </n-alert>

    <div class="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
      <StatCard
        v-for="card in countCards"
        :key="card.hint"
        :label="card.label"
        :value="formatNumber(card.value)"
        :hint="card.hint"
        :tone="card.tone"
      />
    </div>

    <DataCard class="mt-4">
      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
        <div class="flex flex-wrap items-center gap-3">
          <label class="flex items-center gap-2 text-xs text-muted">
            qid 搜索
            <n-input v-model:value="qidFilter" size="small" placeholder="输入 qid" clearable class="w-48" @keyup.enter="applyQidFilter" />
            <n-button size="tiny" secondary @click="applyQidFilter">查询</n-button>
          </label>
          <label class="flex items-center gap-2 text-xs text-muted">
            并发
            <n-input-number v-model:value="concurrency" size="small" :min="1" :max="32" class="w-24" />
          </label>
        </div>
        <n-select v-model:value="tab" :options="statusOptions" size="small" class="w-56" @update:value="loadTasks" />
      </div>

      <div class="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-slate-50 px-4 py-2">
        <div class="flex flex-wrap items-center gap-2 text-xs text-muted">
          <span>已选 <strong class="text-ink">{{ checkedKeys.length }}</strong> / 共 {{ formatNumber(total) }} 个任务</span>
          <n-button
            size="tiny"
            secondary
            type="warning"
            :disabled="batchRunning || checkedKeys.length === 0"
            :loading="batchRunning && batchAction === 'pause'"
            @click="runBatch('pause')"
          >
            批量暂停
          </n-button>
          <n-button
            size="tiny"
            secondary
            type="primary"
            :disabled="batchRunning || checkedKeys.length === 0"
            :loading="batchRunning && batchAction === 'resume'"
            @click="runBatch('resume')"
          >
            批量恢复
          </n-button>
          <n-button
            size="tiny"
            secondary
            type="error"
            :disabled="batchRunning || checkedKeys.length === 0"
            :loading="batchRunning && batchAction === 'cancel'"
            @click="runBatch('cancel')"
          >
            批量取消
          </n-button>
        </div>
        <span class="text-[11px] text-muted">批量操作逐条串行调用单任务端点，避免打爆后端队列</span>
      </div>

      <div v-if="batchRunning" class="border-b border-border px-4 py-2">
        <n-progress type="line" :percentage="batchPercentage" :processing="true" />
        <p class="mt-1 text-xs text-muted">
          正在批量{{ batchAction ? ACTION_LABEL[batchAction] : '' }}：{{ batchDone }} / {{ batchTotal }}
        </p>
      </div>

      <div v-if="batchSummary" class="border-b border-border px-4 py-2">
        <n-alert :type="batchFailures.length > 0 ? 'warning' : 'success'" :bordered="false" closable @close="batchSummary = ''">
          <p>{{ batchSummary }}</p>
          <ul v-if="batchFailures.length > 0" class="mt-1 max-h-32 space-y-1 overflow-auto text-xs">
            <li v-for="item in batchFailures" :key="item.id" class="break-all">#{{ item.id }}：{{ item.message }}</li>
          </ul>
        </n-alert>
      </div>

      <div v-if="actionError" class="border-b border-border px-4 py-2">
        <n-alert type="error" :bordered="false" closable @close="actionError = ''">{{ actionError }}</n-alert>
      </div>

      <div class="p-4">
        <loading-state v-if="loading" message="正在加载任务…" />
        <error-state v-else-if="error" :message="error" @retry="loadTasks" />
        <empty-state v-else-if="tasks.length === 0" message="当前筛选条件下暂无任务" />
        <n-data-table
          v-else
          :columns="columns"
          :data="tasks"
          :loading="loading"
          :row-key="(row: AdminTask) => taskId(row)"
          :checked-row-keys="checkedKeys"
          :bordered="false"
          size="small"
          :scroll-x="1700"
          @update:checked-row-keys="onCheckedChange"
        />
      </div>
    </DataCard>

    <n-modal v-model:show="showEnqueue" preset="card" title="入队蒸馏任务" class="w-[min(560px,92vw)]">
      <n-form label-placement="top">
        <n-form-item label="qid（与题目 ID 二选一）">
          <n-input v-model:value="form.qid" placeholder="例如：2024-gk-001" clearable />
        </n-form-item>
        <n-form-item label="题目 ID（question_id）">
          <n-input-number v-model:value="form.questionId" :min="1" :show-button="false" placeholder="数字 ID" class="w-full" />
        </n-form-item>
        <n-form-item label="优先级">
          <n-input-number v-model:value="form.priority" :min="1" :max="10" class="w-full" />
        </n-form-item>
        <n-form-item label="自定义 prompt（可选，后端支持时生效）">
          <n-input v-model:value="form.prompt" type="textarea" :rows="3" placeholder="留空则使用默认蒸馏模板" />
        </n-form-item>
        <n-alert v-if="enqueueError" type="error" :bordered="false" class="mb-3">{{ enqueueError }}</n-alert>
        <div class="flex justify-end gap-2">
          <n-button secondary :disabled="enqueueing" @click="showEnqueue = false">取消</n-button>
          <n-button type="primary" :loading="enqueueing" @click="submitEnqueue">提交入队</n-button>
        </div>
      </n-form>
    </n-modal>

    <n-modal v-model:show="showReprocess" preset="card" title="指定题重新处理" class="w-[min(520px,92vw)]">
      <n-form label-placement="top">
        <n-form-item label="qid">
          <n-input v-model:value="reprocessQid" placeholder="要重新处理的题目 qid" clearable />
        </n-form-item>
        <n-form-item label="题目版本 ID（可选）">
          <n-input-number
            v-model:value="reprocessVersionId"
            :min="1"
            :show-button="false"
            placeholder="留空则由后端选择当前版本"
            class="w-full"
          />
        </n-form-item>
        <n-alert v-if="reprocessError" type="error" :bordered="false" class="mb-3">{{ reprocessError }}</n-alert>
        <div class="flex justify-end gap-2">
          <n-button secondary :disabled="reprocessing" @click="showReprocess = false">取消</n-button>
          <n-button type="primary" :loading="reprocessing" @click="submitReprocess">提交重处理</n-button>
        </div>
      </n-form>
    </n-modal>

    <n-modal
      v-model:show="showReview"
      preset="card"
      :title="reviewAction === 'approve' ? '人工通过蒸馏结果' : '人工驳回蒸馏结果'"
      class="w-[min(560px,92vw)]"
    >
      <p class="mb-3 text-sm text-muted">
        任务 <span class="font-medium text-ink">#{{ reviewTarget ? taskId(reviewTarget) : '—' }}</span>
        （qid {{ reviewTarget?.qid || '—' }}）。
        <template v-if="reviewAction === 'approve'">
          通过后任务转为 success，并立即聚合知识卡（新版本进入待发布审核）。
        </template>
        <template v-else>驳回后任务转为 failed，<strong>不会</strong>聚合知识卡。</template>
      </p>
      <n-alert v-if="reviewTarget?.error_message" type="warning" :bordered="false" class="mb-3">
        {{ reviewTarget.error_message }}
      </n-alert>
      <n-form label-placement="top">
        <n-form-item label="审核备注（可选）">
          <n-input
            v-model:value="reviewNote"
            type="textarea"
            :rows="3"
            placeholder="例如：人工核对官方答案与解析一致"
          />
        </n-form-item>
        <n-alert v-if="reviewError" type="error" :bordered="false" class="mb-3">{{ reviewError }}</n-alert>
        <div class="flex justify-end gap-2">
          <n-button secondary :disabled="reviewSubmitting" @click="showReview = false">取消</n-button>
          <n-button
            :type="reviewAction === 'approve' ? 'primary' : 'error'"
            :loading="reviewSubmitting"
            @click="submitReview"
          >
            {{ reviewAction === 'approve' ? '确认通过' : '确认驳回' }}
          </n-button>
        </div>
      </n-form>
    </n-modal>

    <n-modal v-model:show="showDetail" preset="card" title="任务详情" class="w-[min(720px,94vw)]">
      <template v-if="selectedTask">
        <n-descriptions :column="2" bordered size="small" label-placement="left">
          <n-descriptions-item label="任务 ID">{{ taskId(selectedTask) }}</n-descriptions-item>
          <n-descriptions-item label="qid">{{ selectedTask.qid || '—' }}</n-descriptions-item>
          <n-descriptions-item label="题目 ID">{{ selectedTask.question_id ?? '—' }}</n-descriptions-item>
          <n-descriptions-item label="题目版本 ID">{{ selectedTask.question_version_id ?? '—' }}</n-descriptions-item>
          <n-descriptions-item label="版本号">{{ shortCommit(selectedTask.question_version_no) }}</n-descriptions-item>
          <n-descriptions-item label="任务类型">{{ selectedTask.task_type || '—' }}</n-descriptions-item>
          <n-descriptions-item label="状态">{{ statusTag(currentStatus(selectedTask)) }}</n-descriptions-item>
          <n-descriptions-item label="模型">{{ fullModel(selectedTask) }}</n-descriptions-item>
          <n-descriptions-item label="Prompt 版本">{{ selectedTask.prompt_version_name || '—' }}</n-descriptions-item>
          <n-descriptions-item label="重试次数">{{ selectedTask.retry_count ?? selectedTask.retries ?? 0 }}</n-descriptions-item>
          <n-descriptions-item label="耗时">{{ durationText(selectedTask) }}</n-descriptions-item>
          <n-descriptions-item label="创建时间">{{ formatDate(selectedTask.created_at) || '—' }}</n-descriptions-item>
          <n-descriptions-item label="完成时间">{{ formatDate(selectedTask.completed_at ?? selectedTask.finished_at ?? selectedTask.updated_at) || '—' }}</n-descriptions-item>
          <n-descriptions-item label="错误信息" :span="2">{{ selectedTask.error_message || selectedTask.error || '—' }}</n-descriptions-item>
          <n-descriptions-item label="Prompt" :span="2">
            <pre class="max-h-56 overflow-auto whitespace-pre-wrap break-all text-xs">{{ selectedTask.prompt || '—' }}</pre>
          </n-descriptions-item>
        </n-descriptions>
      </template>
    </n-modal>
  </div>
</template>
