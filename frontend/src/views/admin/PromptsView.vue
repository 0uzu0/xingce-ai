<script setup lang="ts">
/**
 * Prompt 管理 —— 按名称（蒸馏 distill / AI 讲解 tutor / 考后分析 exam）归类，
 * 维护每个 Prompt 的版本，并支持试运行。
 */
import { computed, h, onMounted, ref } from 'vue'
import {
  NAlert,
  NButton,
  NDataTable,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NSkeleton,
  NTag,
  useMessage,
  type DataTableColumns,
} from 'naive-ui'
import { ApiError } from '@/api'
import {
  adminPromptsApi,
  type AdminPromptPreviewResult,
  type AdminPromptSummary,
  type AdminPromptVersion,
} from '@/api/adminConfig'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { formatDate } from '@/utils/format'

const message = useMessage()

const summaries = ref<AdminPromptSummary[]>([])
const loading = ref(true)
const error = ref('')

const selectedName = ref<string>('')
const versions = ref<AdminPromptVersion[]>([])
const versionsLoading = ref(false)
const versionsError = ref('')

/* 新增版本 */
const showCreateModal = ref(false)
const creating = ref(false)
const createError = ref('')
const createForm = ref<{ name: string; version: string; content: string }>({
  name: '',
  version: '',
  content: '',
})

/* 查看内容 */
const showContentModal = ref(false)
const viewing = ref<AdminPromptVersion | null>(null)

/* 删除版本 */
const showDeleteVersionModal = ref(false)
const deletingVersion = ref<AdminPromptVersion | null>(null)
const deleteVersionLoading = ref(false)

/* 试运行 */
const qid = ref('')
const previewing = ref(false)
const previewError = ref('')
const previewResult = ref<AdminPromptPreviewResult | null>(null)

/** 名称归类规则：蒸馏 / AI 讲解 / 考后分析（按名称关键字匹配，未命中归入「其他」） */
const GROUPS: Array<{ label: string; match: (name: string) => boolean }> = [
  { label: '蒸馏', match: (name) => /distill|蒸馏/.test(name) },
  { label: 'AI 讲解', match: (name) => /tutor|explain|lecture|讲解/.test(name) },
  { label: '考后分析', match: (name) => /exam|report|analysis|分析/.test(name) },
]
const OTHER_GROUP = '其他'

const grouped = computed(() => {
  const buckets = new Map<string, AdminPromptSummary[]>()
  for (const group of GROUPS) buckets.set(group.label, [])
  buckets.set(OTHER_GROUP, [])
  for (const item of summaries.value) {
    const hit = GROUPS.find((group) => group.match(item.name))
    const key = hit ? hit.label : OTHER_GROUP
    const bucket = buckets.get(key)
    if (bucket) bucket.push(item)
  }
  return Array.from(buckets.entries())
    .filter(([, items]) => items.length > 0)
    .map(([label, items]) => ({ label, items }))
})

const selectedSummary = computed(
  () => summaries.value.find((item) => item.name === selectedName.value) ?? null,
)

const versionRowKey = (row: AdminPromptVersion): number => row.id

async function loadSummaries(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    summaries.value = await adminPromptsApi.list()
    if (!selectedName.value && summaries.value.length > 0) {
      await selectPrompt(summaries.value[0].name)
    }
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载 Prompt 列表失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

onMounted(loadSummaries)

async function selectPrompt(name: string): Promise<void> {
  selectedName.value = name
  previewResult.value = null
  previewError.value = ''
  versionsLoading.value = true
  versionsError.value = ''
  try {
    versions.value = await adminPromptsApi.versions(name)
  } catch (e) {
    versionsError.value = e instanceof ApiError ? e.message : '加载版本列表失败，请稍后重试'
  } finally {
    versionsLoading.value = false
  }
}

/** 依据当前最新版本推导下一个版本号（`v2` → `v3`） */
function nextVersion(latest: string | undefined): string {
  const matched = /^(v?)(\d+)$/.exec((latest ?? '').trim())
  if (!matched) return 'v1'
  return `${matched[1]}v${Number(matched[2]) + 1}`
}

function openCreate(): void {
  createError.value = ''
  const name = selectedName.value
  const latest = summaries.value.find((item) => item.name === name)?.latest_version
  createForm.value = { name, version: nextVersion(latest), content: '' }
  showCreateModal.value = true
}

async function submitCreate(): Promise<void> {
  createError.value = ''
  const name = createForm.value.name.trim()
  const version = createForm.value.version.trim()
  const content = createForm.value.content
  if (!name) {
    createError.value = '请填写 Prompt 名称'
    return
  }
  if (!version) {
    createError.value = '请填写版本号'
    return
  }
  if (!content.trim()) {
    createError.value = '请填写 Prompt 内容'
    return
  }
  creating.value = true
  try {
    await adminPromptsApi.create({ name, version, content })
    message.success('Prompt 版本已保存')
    showCreateModal.value = false
    await loadSummaries()
    await selectPrompt(name)
  } catch (e) {
    // 同一 name + version 重复提交等情况，后端会返回具体错误
    createError.value = e instanceof ApiError ? e.message : '保存失败，请稍后重试'
  } finally {
    creating.value = false
  }
}

function viewContent(row: AdminPromptVersion): void {
  viewing.value = row
  showContentModal.value = true
}

function askRemoveVersion(row: AdminPromptVersion): void {
  deletingVersion.value = row
  showDeleteVersionModal.value = true
}

async function removeVersion(row: AdminPromptVersion): Promise<void> {
  deleteVersionLoading.value = true
  try {
    await adminPromptsApi.remove(row.id)
    message.success('Prompt 版本已删除')
    showDeleteVersionModal.value = false
    deletingVersion.value = null
    await loadSummaries()
    if (selectedName.value) await selectPrompt(selectedName.value)
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '删除失败，请稍后重试')
  } finally {
    deleteVersionLoading.value = false
  }
}

/** 试运行结果的提示色：未调用模型=info / 调用成功=success / 调用失败=error */
const previewAlertType = computed<'info' | 'success' | 'error'>(() => {
  const result = previewResult.value
  if (!result) return 'info'
  if (!result.model_called) return 'info'
  return result.ok ? 'success' : 'error'
})

async function runPreview(): Promise<void> {
  previewError.value = ''
  previewResult.value = null
  const name = selectedName.value
  const value = qid.value.trim()
  if (!name) {
    previewError.value = '请先选择左侧的 Prompt'
    return
  }
  if (!value) {
    previewError.value = '请填写题目 id（qid）'
    return
  }
  previewing.value = true
  try {
    previewResult.value = await adminPromptsApi.preview(name, value)
  } catch (e) {
    previewError.value = e instanceof ApiError ? e.message : '试运行失败，请稍后重试'
  } finally {
    previewing.value = false
  }
}

const versionColumns = computed<DataTableColumns<AdminPromptVersion>>(() => [
  { title: '版本', key: 'version', width: 90, render: (row) => row.version },
  { title: '创建时间', key: 'created_at', width: 160, render: (row) => formatDate(row.created_at) },
  {
    title: '内容预览',
    key: 'preview',
    ellipsis: { tooltip: true },
    render: (row) => row.content.slice(0, 80),
  },
  {
    title: '操作',
    key: 'actions',
    width: 170,
    render: (row) =>
      h('div', { class: 'flex items-center gap-1' }, [
        h(
          NButton,
          { size: 'tiny', tertiary: true, type: 'primary', onClick: () => viewContent(row) },
          { default: () => '查看内容' },
        ),
        h(
          NButton,
          { size: 'tiny', tertiary: true, type: 'error', onClick: () => askRemoveVersion(row) },
          { default: () => '删除' },
        ),
      ]),
  },
])
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="Prompt 管理" subtitle="按用途归类维护 Prompt 模板版本，支持试运行查看拼接结果">
      <template #extra>
        <n-button type="primary" :disabled="loading" @click="openCreate">
          新增版本
        </n-button>
      </template>
    </PageHeader>

    <ErrorState v-if="error" :message="error" @retry="loadSummaries" />

    <div v-else class="grid min-w-0 gap-4 lg:grid-cols-[280px_1fr]">
      <!-- 左侧：Prompt 名称 -->
      <DataCard>
        <div class="mb-3 px-1 text-sm font-medium text-ink">Prompt 列表</div>
        <n-skeleton v-if="loading" text :repeat="4" class="px-1" />
        <EmptyState v-else-if="summaries.length === 0" message="还没有 Prompt 模板" />
        <div v-else class="min-w-0">
          <div v-for="group in grouped" :key="group.label" class="mb-3 last:mb-0">
            <div class="mb-1 px-1 text-xs text-muted">{{ group.label }}</div>
            <ul class="space-y-1">
              <li v-for="item in group.items" :key="item.name">
                <button
                  type="button"
                  class="w-full rounded border px-2 py-1.5 text-left text-sm transition-colors"
                  :class="
                    item.name === selectedName
                      ? 'border-brand bg-brand-light text-brand'
                      : 'border-border bg-card text-ink hover:bg-slate-50'
                  "
                  @click="selectPrompt(item.name)"
                >
                  <div class="truncate font-medium">{{ item.name }}</div>
                  <div class="mt-0.5 text-xs text-muted">
                    最新 {{ item.latest_version }} · 共 {{ item.version_count }} 个版本 ·
                    {{ formatDate(item.updated_at) }}
                  </div>
                </button>
              </li>
            </ul>
          </div>
        </div>
      </DataCard>

      <!-- 右侧：版本列表 + 试运行 -->
      <div class="min-w-0 space-y-4">
        <DataCard>
          <div class="mb-3 flex items-center justify-between gap-2 px-1">
            <div class="min-w-0 text-sm font-medium text-ink">
              <template v-if="selectedSummary">{{ selectedSummary.name }}</template>
              <template v-else>版本列表</template>
              <n-tag v-if="selectedSummary" size="small" class="ml-2">
                {{ selectedSummary.version_count }} 个版本
              </n-tag>
            </div>
            <n-button size="small" :disabled="!selectedName" @click="openCreate">新增版本</n-button>
          </div>

          <n-skeleton v-if="versionsLoading" text :repeat="4" class="px-1" />
          <ErrorState v-else-if="versionsError" :message="versionsError" @retry="selectPrompt(selectedName)" />
          <EmptyState v-else-if="!selectedName" message="请先在左侧选择一个 Prompt" />
          <EmptyState v-else-if="versions.length === 0" message="该 Prompt 还没有版本，点击「新增版本」创建" />
          <n-data-table
            v-else
            :columns="versionColumns"
            :data="versions"
            :row-key="versionRowKey"
            :bordered="false"
            size="small"
          />
        </DataCard>

        <DataCard>
          <div class="mb-3 px-1 text-sm font-medium text-ink">试运行</div>
          <div class="flex flex-wrap items-end gap-2 px-1">
            <div class="min-w-[220px] flex-1">
              <div class="mb-1 text-xs text-muted">题目 id（qid）</div>
              <n-input v-model:value="qid" placeholder="如 qid-001" />
            </div>
            <n-button
              type="primary"
              :loading="previewing"
              :disabled="!selectedName"
              @click="runPreview"
            >
              试运行
            </n-button>
          </div>

          <n-alert v-if="previewError" type="error" :bordered="false" class="mt-3">
            {{ previewError }}
          </n-alert>

          <div v-if="previewResult" class="mt-3">
            <n-alert
              :type="previewAlertType"
              :bordered="false"
              class="mb-2"
            >
              <template v-if="!previewResult.model_called">
                未调用模型，仅展示拼接后的 Prompt
              </template>
              <template v-else-if="previewResult.ok">
                已调用模型{{ previewResult.latency_ms ? ` · 延迟 ${previewResult.latency_ms} ms` : '' }}
              </template>
              <template v-else>
                调用模型失败{{ previewResult.error ? `：${previewResult.error}` : '' }}
              </template>
            </n-alert>
            <pre
              class="max-h-[320px] overflow-auto whitespace-pre-wrap break-all rounded border border-border bg-slate-50 p-3 font-mono text-xs text-ink"
            >{{ previewResult.sample }}</pre>
          </div>
        </DataCard>
      </div>
    </div>

    <!-- 新增版本 -->
    <n-modal v-model:show="showCreateModal" preset="card" title="新增 Prompt 版本" class="w-[min(640px,92vw)]">
      <n-form :model="createForm" label-placement="top">
        <n-form-item label="Prompt 名称" path="name">
          <n-input v-model:value="createForm.name" placeholder="如 distill.explanation" />
          <template #feedback>可输入新名称，或直接点击下方已有的 Prompt。</template>
        </n-form-item>
        <div v-if="summaries.length > 0" class="mb-3 flex flex-wrap gap-2">
          <n-button
            v-for="item in summaries"
            :key="item.name"
            size="tiny"
            tertiary
            @click="createForm.name = item.name"
          >
            {{ item.name }}
          </n-button>
        </div>
        <n-form-item label="版本号" path="version">
          <n-input v-model:value="createForm.version" placeholder="如 v1" />
          <template #feedback>版本号为字符串；同一名称下版本号不可重复。</template>
        </n-form-item>
        <n-form-item label="内容" path="content">
          <n-input
            v-model:value="createForm.content"
            type="textarea"
            :rows="10"
            placeholder="Prompt 模板内容，支持 {{qid}} 之类的占位符"
          />
        </n-form-item>

        <n-alert v-if="createError" type="error" :bordered="false">
          {{ createError }}
        </n-alert>
      </n-form>

      <template #footer>
        <div class="flex justify-end gap-2">
          <n-button :disabled="creating" @click="showCreateModal = false">取消</n-button>
          <n-button type="primary" :loading="creating" @click="submitCreate">保存</n-button>
        </div>
      </template>
    </n-modal>

    <!-- 查看内容 -->
    <n-modal v-model:show="showContentModal" preset="card" title="Prompt 内容" class="w-[min(760px,94vw)]">
      <div v-if="viewing" class="mb-2 text-xs text-muted">
        {{ viewing.name }} · {{ viewing.version }} · {{ formatDate(viewing.created_at) }}
      </div>
      <pre
        class="max-h-[60vh] overflow-auto whitespace-pre-wrap break-all rounded border border-border bg-slate-50 p-3 font-mono text-xs text-ink"
      >{{ viewing?.content ?? '' }}</pre>
    </n-modal>

    <ConfirmDialog
      :show="showDeleteVersionModal"
      title="删除 Prompt 版本"
      :content="`确定删除 ${deletingVersion?.name ?? ''} 的 ${deletingVersion?.version ?? ''} 版本吗？`"
      :loading="deleteVersionLoading"
      @cancel="showDeleteVersionModal = false"
      @confirm="deletingVersion && removeVersion(deletingVersion)"
    />
  </div>
</template>
