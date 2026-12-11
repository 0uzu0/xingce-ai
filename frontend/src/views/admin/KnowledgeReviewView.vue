<script setup lang="ts">
import { h, onMounted, ref } from 'vue'
import {
  NAlert,
  NButton,
  NDataTable,
  NDescriptions,
  NDescriptionsItem,
  NInput,
  NModal,
  NTag,
  useMessage,
  type DataTableColumns,
} from 'naive-ui'
import * as adminApi from '@/api/admin'
import { ApiError } from '@/api'
import type { PendingKnowledge } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import { formatDate } from '@/utils/format'

const message = useMessage()
const items = ref<PendingKnowledge[]>([])
const loading = ref(true)
const error = ref('')
const actionId = ref<number | string | null>(null)

const detailItem = ref<PendingKnowledge | null>(null)
const showDetail = ref(false)

const reviewTarget = ref<PendingKnowledge | null>(null)
const reviewAction = ref<'approve' | 'reject'>('approve')
const showReview = ref(false)
const reviewNote = ref('')
const reviewSubmitting = ref(false)

function label(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return JSON.stringify(value)
}

/** 契约字段：version_id 是审核操作的唯一标识。 */
function versionId(item: PendingKnowledge): number | string {
  return item.version_id
}

function preview(item: PendingKnowledge): string {
  const text = item.content_preview
  if (text) return text
  return '（后端未返回内容预览）'
}

const columns: DataTableColumns<PendingKnowledge> = [
  {
    title: '版本',
    key: 'version_id',
    width: 130,
    render: (row) => `#${label(row.version_id)}${row.version_no ? ` · v${row.version_no}` : ''}`,
  },
  {
    title: '知识卡',
    key: 'card_title',
    minWidth: 180,
    ellipsis: { tooltip: true },
    render: (row) => row.card_title || (row.card_id ? `卡片 #${row.card_id}` : '—'),
  },
  {
    title: '知识点',
    key: 'point_name',
    minWidth: 140,
    ellipsis: { tooltip: true },
    render: (row) => row.point_name || '—',
  },
  {
    title: '来源题',
    key: 'source_qid',
    width: 150,
    ellipsis: { tooltip: true },
    render: (row) => row.source_qid || '—',
  },
  {
    title: '模型 / 提示词',
    key: 'model',
    minWidth: 160,
    ellipsis: { tooltip: true },
    render: (row) => `${label(row.model)} / ${label(row.prompt_version)}`,
  },
  {
    title: '内容预览',
    key: 'content_preview',
    minWidth: 240,
    ellipsis: { tooltip: true },
    render: (row) => row.content_preview || '—',
  },
  {
    title: '状态',
    key: 'status',
    width: 110,
    render: (row) => h(NTag, { size: 'small', bordered: false, type: 'warning' }, { default: () => row.status || 'pending' }),
  },
  { title: '提交时间', key: 'created_at', width: 150, render: (row) => formatDate(row.created_at) || '—' },
  {
    title: '操作',
    key: 'actions',
    width: 200,
    fixed: 'right',
    render: (row) =>
      h('div', { class: 'flex flex-wrap items-center gap-1' }, [
        h(NButton, { size: 'tiny', quaternary: true, type: 'primary', onClick: () => openDetail(row) }, { default: () => '详情' }),
        h(
          NButton,
          {
            size: 'tiny',
            quaternary: true,
            type: 'success',
            disabled: actionId.value !== null,
            onClick: () => openReview(row, 'approve'),
          },
          { default: () => '通过' },
        ),
        h(
          NButton,
          {
            size: 'tiny',
            quaternary: true,
            type: 'error',
            disabled: actionId.value !== null,
            onClick: () => openReview(row, 'reject'),
          },
          { default: () => '驳回' },
        ),
      ]),
  },
]

async function load() {
  loading.value = true
  error.value = ''
  try {
    // 契约：GET /admin/knowledge/pending?limit=50 → 数组（unwrapList 兼容裸数组/包装体）
    items.value = await adminApi.pendingKnowledge(50)
  } catch (e) {
    items.value = []
    error.value = e instanceof ApiError ? e.message : '加载待审核知识版本失败'
  } finally {
    loading.value = false
  }
}

function openDetail(item: PendingKnowledge) {
  detailItem.value = item
  showDetail.value = true
}

function openReview(item: PendingKnowledge, action: 'approve' | 'reject') {
  reviewTarget.value = item
  reviewAction.value = action
  reviewNote.value = ''
  showReview.value = true
}

async function submitReview() {
  const target = reviewTarget.value
  if (!target) return
  const id = versionId(target)
  reviewSubmitting.value = true
  actionId.value = id
  try {
    // 契约：POST /admin/knowledge/{version_id}/review body {action, note}
    const updated = await adminApi.reviewKnowledge(id, reviewAction.value, reviewNote.value.trim() || undefined)
    message.success(
      reviewAction.value === 'approve'
        ? `已通过知识版本 #${label(updated?.version_id ?? id)}`
        : `已驳回知识版本 #${label(updated?.version_id ?? id)}`,
    )
    showReview.value = false
    showDetail.value = false
    reviewTarget.value = null
    reviewNote.value = ''
    await load()
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '审核操作失败')
  } finally {
    reviewSubmitting.value = false
    actionId.value = null
  }
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="知识审核" subtitle="审核蒸馏产出的知识版本，通过后进入可发布范围">
      <template #extra>
        <n-button size="small" secondary :loading="loading" @click="load">刷新</n-button>
      </template>
    </PageHeader>

    <n-alert type="info" :bordered="false" class="mb-4">
      待审核数据由蒸馏任务产生（GET /admin/knowledge/pending）。审核通过的知识版本才会被发布批次纳入；驳回请填写原因，便于回到任务管理重试或重新处理。
    </n-alert>

    <DataCard>
      <div class="flex items-center justify-between border-b border-border px-4 py-3">
        <h2 class="text-sm font-semibold text-ink">待审核列表</h2>
        <span class="text-xs text-muted">共 {{ items.length }} 条</span>
      </div>
      <div class="p-4">
        <loading-state v-if="loading" message="正在加载待审核知识版本…" />
        <error-state v-else-if="error" :message="error" @retry="load" />
        <empty-state v-else-if="items.length === 0" message="暂无待审核知识版本" />
        <n-data-table
          v-else
          :columns="columns"
          :data="items"
          :row-key="(row: PendingKnowledge) => versionId(row)"
          :bordered="false"
          size="small"
          :scroll-x="1400"
        />
      </div>
    </DataCard>

    <n-modal v-model:show="showDetail" preset="card" title="知识版本详情" class="w-[min(760px,94vw)]">
      <template v-if="detailItem">
        <n-descriptions :column="2" bordered size="small" label-placement="left">
          <n-descriptions-item label="版本 ID">{{ label(detailItem.version_id) }}</n-descriptions-item>
          <n-descriptions-item label="版本号">{{ label(detailItem.version_no) }}</n-descriptions-item>
          <n-descriptions-item label="知识卡">{{ detailItem.card_title || '—' }}</n-descriptions-item>
          <n-descriptions-item label="卡片 ID">{{ label(detailItem.card_id) }}</n-descriptions-item>
          <n-descriptions-item label="知识点">{{ detailItem.point_name || '—' }}</n-descriptions-item>
          <n-descriptions-item label="来源题 qid">{{ detailItem.source_qid || '—' }}</n-descriptions-item>
          <n-descriptions-item label="模型">{{ label(detailItem.model) }}</n-descriptions-item>
          <n-descriptions-item label="提示词版本">{{ label(detailItem.prompt_version) }}</n-descriptions-item>
          <n-descriptions-item label="状态">{{ label(detailItem.status) }}</n-descriptions-item>
          <n-descriptions-item label="提交时间">{{ formatDate(detailItem.created_at) || '—' }}</n-descriptions-item>
        </n-descriptions>
        <div class="mt-3">
          <h3 class="mb-1 text-xs font-semibold text-muted">内容预览</h3>
          <pre class="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded border border-border bg-slate-50 p-3 text-xs text-ink">{{ preview(detailItem) }}</pre>
        </div>
        <div class="mt-4 flex justify-end gap-2">
          <n-button secondary @click="showDetail = false">关闭</n-button>
          <n-button type="error" :disabled="actionId !== null" @click="openReview(detailItem, 'reject')">驳回</n-button>
          <n-button type="primary" :disabled="actionId !== null" @click="openReview(detailItem, 'approve')">通过</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal
      v-model:show="showReview"
      preset="card"
      :title="reviewAction === 'approve' ? '通过知识版本' : '驳回知识版本'"
      class="w-[min(520px,92vw)]"
    >
      <template v-if="reviewTarget">
        <p class="mb-3 text-sm text-ink">
          版本 #{{ label(reviewTarget.version_id) }} · {{ reviewTarget.card_title || '—' }}
          <span class="text-muted">（{{ reviewTarget.point_name || '未命名知识点' }}）</span>
        </p>
        <n-input
          v-model:value="reviewNote"
          type="textarea"
          :rows="3"
          :placeholder="reviewAction === 'approve' ? '审核备注（可选）' : '驳回原因（建议填写，便于追溯）'"
        />
        <div class="mt-4 flex justify-end gap-2">
          <n-button secondary :disabled="reviewSubmitting" @click="showReview = false">取消</n-button>
          <n-button
            :type="reviewAction === 'approve' ? 'primary' : 'error'"
            :loading="reviewSubmitting"
            @click="submitReview"
          >
            {{ reviewAction === 'approve' ? '确认通过' : '确认驳回' }}
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>
