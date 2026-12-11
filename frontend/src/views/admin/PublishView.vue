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
  NModal,
  NTag,
  useMessage,
  type DataTableColumns,
} from 'naive-ui'
import * as adminApi from '@/api/admin'
import { ApiError } from '@/api'
import type { PublishBatch, PublishValidation } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { formatDate, formatNumber } from '@/utils/format'

interface BuildForm {
  questionIds: string
  note: string
}

interface ValidationRow {
  label: string
  ok: boolean | null
  message: string
}

const message = useMessage()
const batches = ref<PublishBatch[]>([])
const total = ref(0)
const loading = ref(true)
const error = ref('')
const batchKey = ref<Record<string, boolean>>({})
const detail = ref<PublishBatch | null>(null)
const showDetail = ref(false)
const validation = ref<PublishValidation | null>(null)
const validationLoading = ref(false)
const validationError = ref('')
const publishing = ref(false)

const showBuild = ref(false)
const building = ref(false)
const buildError = ref('')
const form = reactive<BuildForm>({ questionIds: '', note: '' })

const publishTarget = ref<PublishBatch | null>(null)
const showPublish = ref(false)

function batchId(batch: PublishBatch): number | string {
  return batch.id
}

function label(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'string' || typeof value === 'number') return String(value)
  return JSON.stringify(value)
}

/** 校验结论：优先用 ok/valid/passed，其次看 errors 是否为空。 */
function validationOk(value: PublishValidation | null | undefined): boolean | null {
  if (!value) return null
  if (typeof value.ok === 'boolean') return value.ok
  if (typeof value.valid === 'boolean') return value.valid
  if (typeof value.passed === 'boolean') return value.passed
  if (Array.isArray(value.errors)) return value.errors.length === 0
  return null
}

function validationText(batch: PublishBatch): string {
  const value = batch.validation
  if (value === null || value === undefined || value === '') return '未校验'
  if (typeof value === 'string') return value
  const ok = validationOk(value)
  if (ok === true) return '通过'
  if (ok === false) return '未通过'
  return '已校验'
}

/** 把后端各种校验形状（checks 数组 / checks 映射 / items / errors+warnings）统一成逐项明细。 */
function validationRows(value: PublishValidation | null): ValidationRow[] {
  if (!value) return []
  const rows: ValidationRow[] = []
  const push = (rowLabel: string, ok: boolean | null, msg: string) => {
    rows.push({ label: rowLabel, ok, message: msg })
  }
  const fromCheck = (check: { label?: string | null; name?: string | null; key?: string | null; ok?: boolean | null; passed?: boolean | null; valid?: boolean | null; message?: string | null; detail?: string | null }, index: number) => {
    const ok = typeof check.ok === 'boolean' ? check.ok : typeof check.passed === 'boolean' ? check.passed : typeof check.valid === 'boolean' ? check.valid : null
    push(check.label || check.name || check.key || `检查项 ${index + 1}`, ok, check.message || check.detail || '')
  }
  if (Array.isArray(value.checks)) value.checks.forEach(fromCheck)
  else if (value.checks && typeof value.checks === 'object') {
    Object.entries(value.checks).forEach(([key, raw]) => {
      const ok = typeof raw === 'boolean' ? raw : raw === 'pass' || raw === 'ok' ? true : raw === 'fail' || raw === 'failed' ? false : null
      push(key, ok, typeof raw === 'string' && ok === null ? raw : '')
    })
  }
  if (Array.isArray(value.items)) value.items.forEach(fromCheck)
  ;(value.errors ?? []).forEach((msg) => push('错误', false, String(msg)))
  ;(value.warnings ?? []).forEach((msg) => push('警告', null, String(msg)))
  return rows
}

const detailRows = computed<ValidationRow[]>(() => validationRows(validation.value))

const detailOk = computed(() => validationOk(validation.value))

function statusTag(status: string | null | undefined) {
  const map: Record<string, { type: 'success' | 'error' | 'info' | 'warning' | 'default'; label: string }> = {
    draft: { type: 'default', label: '草稿' },
    pending: { type: 'warning', label: '待校验' },
    built: { type: 'info', label: '已构建' },
    validated: { type: 'success', label: '校验通过' },
    validation_failed: { type: 'error', label: '校验未通过' },
    published: { type: 'success', label: '已发布' },
    failed: { type: 'error', label: '失败' },
  }
  const item = status ? map[status] ?? { type: 'default' as const, label: status } : { type: 'default' as const, label: '未知' }
  return h(NTag, { size: 'small', type: item.type, bordered: false }, { default: () => item.label })
}

const columns = computed<DataTableColumns<PublishBatch>>(() => [
  { title: '批次 ID', key: 'id', width: 110, render: (row) => `#${label(row.batch_no ?? row.id)}` },
  {
    title: '备注',
    key: 'note',
    minWidth: 200,
    ellipsis: { tooltip: true },
    render: (row) => row.note || row.name || '—',
  },
  { title: '状态', key: 'status', width: 120, render: (row) => statusTag(row.status) },
  { title: '校验结果', key: 'validation', width: 120, render: (row) => validationText(row) },
  { title: '条目数', key: 'item_count', width: 90, render: (row) => row.item_count ?? row.question_count ?? 0 },
  { title: '创建时间', key: 'created_at', width: 150, render: (row) => formatDate(row.created_at) || '—' },
  {
    title: '操作',
    key: 'actions',
    width: 230,
    fixed: 'right',
    render: (row) => {
      const id = row.id
      const busy = batchBusy.value === id
      return h('div', { class: 'flex flex-wrap items-center gap-1' }, [
        h(NButton, { size: 'tiny', quaternary: true, type: 'primary', onClick: () => openDetail(row) }, { default: () => '详情' }),
        h(
          NButton,
          {
            size: 'tiny',
            quaternary: true,
            type: 'info',
            disabled: busy,
            loading: batchKey.value[`validate:${id}`] === true,
            onClick: () => validate(row),
          },
          { default: () => '校验' },
        ),
        h(
          NButton,
          {
            size: 'tiny',
            quaternary: true,
            type: 'success',
            disabled: busy || row.status === 'published',
            loading: batchKey.value[`publish:${id}`] === true,
            onClick: () => preparePublish(row),
          },
          { default: () => '发布' },
        ),
      ])
    },
  },
])

const batchBusy = computed(() => {
  const entry = Object.entries(batchKey.value).find(([, value]) => value)
  return entry ? entry[0].split(':')[1] : null
})

const stats = computed(() => {
  const published = batches.value.filter((batch) => batch.status === 'published').length
  const validated = batches.value.filter((batch) => validationText(batch) === '通过' || batch.status === 'validated').length
  return [
    { label: '发布批次', value: formatNumber(total.value), hint: '全部', tone: 'primary' as const },
    { label: '校验通过', value: formatNumber(validated), hint: 'validated', tone: 'info' as const },
    { label: '已发布', value: formatNumber(published), hint: 'published', tone: 'success' as const },
    { label: '待处理', value: formatNumber(Math.max(0, total.value - published)), hint: '未发布', tone: 'warning' as const },
  ]
})

function setBusy(key: string, value: boolean) {
  batchKey.value = { ...batchKey.value, [key]: value }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    // 契约：GET /admin/publish/batches → PageOut（不是数组），统一解包
    const page = await adminApi.publishBatches()
    batches.value = page.items
    total.value = page.total
  } catch (e) {
    batches.value = []
    total.value = 0
    error.value = e instanceof ApiError ? e.message : '加载发布批次失败'
  } finally {
    loading.value = false
  }
}

function openDetail(batch: PublishBatch) {
  detail.value = batch
  validation.value = null
  validationError.value = ''
  showDetail.value = true
  void validate(batch, true)
}

async function validate(batch: PublishBatch, quiet = false) {
  const id = batchId(batch)
  const key = `validate:${id}`
  setBusy(key, true)
  validationLoading.value = quiet ? validationLoading.value : true
  validationError.value = ''
  try {
    // 契约：GET /admin/publish/{batch_id}/validate
    const result = await adminApi.validatePublish(id)
    validation.value = result ?? null
    if (!quiet) message.success('校验完成')
    await load()
  } catch (e) {
    validation.value = null
    validationError.value = e instanceof ApiError ? e.message : '校验失败'
    if (!quiet) message.error(validationError.value)
  } finally {
    setBusy(key, false)
    validationLoading.value = false
  }
}

/** 发布前先确保拿到校验结果，再弹二次确认。 */
async function preparePublish(batch: PublishBatch) {
  publishTarget.value = batch
  if (!validation.value || batchId(batch) !== batchId(detail.value ?? batch)) {
    await validate(batch, true)
  }
  if (!validation.value) {
    await validate(batch, true)
  }
  showPublish.value = true
}

const publishConfirmText = computed(() => {
  const target = publishTarget.value
  if (!target) return ''
  const rows = validationRows(validation.value)
  const ok = validationOk(validation.value)
  const verdict =
    ok === true
      ? '校验通过'
      : ok === false
        ? `校验未通过（${rows.filter((row) => row.ok === false).length || (validation.value?.errors?.length ?? 0)} 项问题）`
        : '尚未获得校验结论'
  return `批次 #${label(target.batch_no ?? target.id)}：${verdict}。发布后将写入正式题库，旧版本保留历史记录。确认发布？`
})

async function publish() {
  const target = publishTarget.value
  if (!target) return
  const id = batchId(target)
  publishing.value = true
  setBusy(`publish:${id}`, true)
  try {
    // 契约：POST /admin/publish/{batch_id}/publish
    const result = await adminApi.publishBatch(id)
    if (result?.ok === false) {
      message.error(result.message || `发布失败：${(result.errors ?? []).join('；') || '后端拒绝发布'}`)
    } else {
      message.success(`批次 #${label(target.batch_no ?? id)} 已发布${result?.published_cards ? `（${result.published_cards} 张知识卡）` : ''}`)
      showPublish.value = false
      publishTarget.value = null
    }
    await load()
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '发布失败')
  } finally {
    publishing.value = false
    setBusy(`publish:${id}`, false)
  }
}

function openBuild() {
  buildError.value = ''
  showBuild.value = true
}

function parseQuestionIds(raw: string): number[] {
  return raw
    .split(/[\s,，;；]+/)
    .map((item) => item.trim())
    .filter(Boolean)
    .map((item) => Number(item))
    .filter((item) => Number.isFinite(item) && item > 0)
}

/** 三段式：POST build → GET validate → POST publish（构建后立即校验并展示明细）。 */
async function submitBuild() {
  building.value = true
  buildError.value = ''
  try {
    const questionIds = parseQuestionIds(form.questionIds)
    const batch = await adminApi.buildPublish({
      question_ids: questionIds.length > 0 ? questionIds : undefined,
      note: form.note.trim() || undefined,
    })
    message.success(`发布批次已构建（#${label(batch.batch_no ?? batch.id)}），正在校验…`)
    showBuild.value = false
    form.questionIds = ''
    form.note = ''
    detail.value = batch
    validation.value = null
    showDetail.value = true
    await validate(batch, true)
    await load()
  } catch (e) {
    buildError.value = e instanceof ApiError ? e.message : '构建发布批次失败'
  } finally {
    building.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="发布管理" subtitle="构建发布批次 → 校验 → 发布到正式题库（三段式，可逐步确认）">
      <template #extra>
        <n-button size="small" secondary :loading="loading" @click="load">刷新</n-button>
        <n-button size="small" type="primary" @click="openBuild">构建批次</n-button>
      </template>
    </PageHeader>

    <n-alert type="info" :bordered="false" class="mb-4">
      发布流程固定为 <strong>构建（POST /admin/publish/build）→ 校验（GET /admin/publish/{id}/validate）→ 发布（POST /admin/publish/{id}/publish）</strong>；
      校验未通过时后端会拒绝发布，前端在发布前也会二次确认。发布后旧版本仍保留历史记录，便于回滚追踪。
    </n-alert>

    <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <StatCard
        v-for="item in stats"
        :key="item.hint"
        :label="item.label"
        :value="item.value"
        :hint="item.hint"
        :tone="item.tone"
      />
    </div>

    <DataCard class="mt-4">
      <div class="flex items-center justify-between border-b border-border px-4 py-3">
        <h2 class="text-sm font-semibold text-ink">发布批次</h2>
        <span class="text-xs text-muted">共 {{ formatNumber(total) }} 个批次（当前页 {{ batches.length }} 条）</span>
      </div>
      <div class="p-4">
        <loading-state v-if="loading" message="正在加载发布批次…" />
        <error-state v-else-if="error" :message="error" @retry="load" />
        <empty-state v-else-if="batches.length === 0" message="暂无发布批次，可先「构建批次」（选择题目或由后端按已审核知识自动构建）" />
        <n-data-table
          v-else
          :columns="columns"
          :data="batches"
          :row-key="(row: PublishBatch) => batchId(row)"
          :bordered="false"
          size="small"
          :scroll-x="1000"
        />
      </div>
    </DataCard>

    <n-modal v-model:show="showDetail" preset="card" title="发布批次详情与校验明细" class="w-[min(820px,94vw)]">
      <template v-if="detail">
        <n-descriptions :column="2" bordered size="small" label-placement="left">
          <n-descriptions-item label="批次号">{{ label(detail.batch_no ?? detail.id) }}</n-descriptions-item>
          <n-descriptions-item label="状态">{{ statusTag(detail.status) }}</n-descriptions-item>
          <n-descriptions-item label="备注">{{ detail.note || detail.name || '—' }}</n-descriptions-item>
          <n-descriptions-item label="条目数">{{ detail.item_count ?? detail.question_count ?? 0 }}</n-descriptions-item>
          <n-descriptions-item label="创建时间">{{ formatDate(detail.created_at) || '—' }}</n-descriptions-item>
          <n-descriptions-item label="校验时间">{{ formatDate(validation?.checked_at) || '—' }}</n-descriptions-item>
        </n-descriptions>

        <div class="mt-4">
          <h3 class="mb-2 text-xs font-semibold text-muted">校验明细（逐项）</h3>
          <loading-state v-if="validationLoading" message="正在校验…" />
          <error-state v-else-if="validationError" :message="validationError" @retry="validate(detail)" />
          <empty-state v-else-if="!validation" message="尚未校验，点击下方「重新校验」" />
          <template v-else>
            <n-alert :type="detailOk === false ? 'error' : detailOk === true ? 'success' : 'warning'" :bordered="false" class="mb-3">
              {{
                detailOk === false
                  ? `校验未通过：${validationRows(validation).filter((row) => row.ok === false).length || validation?.errors?.length || 0} 项问题，请修复后重新构建/校验`
                  : detailOk === true
                    ? '校验通过，可以发布'
                    : '校验已完成，但后端未返回明确结论（见下方明细）'
              }}
            </n-alert>
            <div v-if="detailRows.length > 0" class="max-h-72 space-y-1 overflow-auto rounded border border-border p-2">
              <div
                v-for="(row, index) in detailRows"
                :key="`${row.label}-${index}`"
                class="flex items-start justify-between gap-2 rounded px-2 py-1 text-xs odd:bg-slate-50"
              >
                <div class="min-w-0">
                  <span class="text-ink">{{ row.label }}</span>
                  <span v-if="row.message" class="ml-2 break-all text-muted">{{ row.message }}</span>
                </div>
                <n-tag size="small" :type="row.ok === true ? 'success' : row.ok === false ? 'error' : 'warning'" :bordered="false">
                  {{ row.ok === true ? '通过' : row.ok === false ? '失败' : '提示' }}
                </n-tag>
              </div>
            </div>
            <empty-state v-else message="后端未返回逐项校验数据" />

            <details class="mt-3 rounded border border-border">
              <summary class="cursor-pointer px-3 py-2 text-xs font-medium text-muted">原始校验响应</summary>
              <pre class="max-h-56 overflow-auto whitespace-pre-wrap break-all border-t border-border bg-slate-50 p-3 text-[11px] text-ink">{{
                JSON.stringify(validation, null, 2)
              }}</pre>
            </details>
          </template>

          <div class="mt-3 flex justify-end gap-2">
            <n-button secondary :disabled="validationLoading" @click="validate(detail)">重新校验</n-button>
            <n-button type="primary" :disabled="detail.status === 'published'" @click="preparePublish(detail)">发布该批次</n-button>
          </div>
        </div>
      </template>
    </n-modal>

    <n-modal v-model:show="showBuild" preset="card" title="构建发布批次" class="w-[min(560px,92vw)]">
      <n-form label-placement="top">
        <n-form-item label="题目 ID 列表（可选，逗号/换行分隔）">
          <n-input
            v-model:value="form.questionIds"
            type="textarea"
            :rows="3"
            placeholder="留空则由后端按已审核知识版本自动选择范围"
          />
        </n-form-item>
        <n-form-item label="备注">
          <n-input v-model:value="form.note" type="textarea" :rows="2" placeholder="本次发布范围或说明（可选）" />
        </n-form-item>
        <n-alert v-if="buildError" type="error" :bordered="false" class="mb-3">{{ buildError }}</n-alert>
        <p class="mb-3 text-xs text-muted">构建成功后会自动执行一次校验，并展示逐项校验明细。</p>
        <div class="flex justify-end gap-2">
          <n-button secondary :disabled="building" @click="showBuild = false">取消</n-button>
          <n-button type="primary" :loading="building" @click="submitBuild">构建并校验</n-button>
        </div>
      </n-form>
    </n-modal>

    <ConfirmDialog
      v-model:show="showPublish"
      title="确认发布"
      :loading="publishing"
      :content="publishConfirmText"
      @confirm="publish"
    />
  </div>
</template>
