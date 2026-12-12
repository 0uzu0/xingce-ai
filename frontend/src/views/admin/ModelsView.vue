<script setup lang="ts">
/**
 * 模型管理 —— 接入配置 / 连通性测试。
 * 后端契约见 `src/api/adminConfig.ts`。
 */
import { computed, h, onMounted, ref, type VNodeChild } from 'vue'
import {
  NAlert,
  NButton,
  NDataTable,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NSkeleton,
  NSwitch,
  NTag,
  useMessage,
  type DataTableColumns,
  type FormInst,
  type FormRules,
} from 'naive-ui'
import { ApiError } from '@/api'
import { adminModelsApi, type AdminModel, type AdminModelTestResult } from '@/api/adminConfig'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { formatDate } from '@/utils/format'

interface ModelForm {
  name: string
  provider: string
  model: string
  base_url: string
  api_key_env: string
  enabled: boolean
}

const message = useMessage()

const rows = ref<AdminModel[]>([])
const loading = ref(true)
const error = ref('')

const showFormModal = ref(false)
const editing = ref<AdminModel | null>(null)
const saving = ref(false)
const formError = ref('')
const formRef = ref<FormInst | null>(null)
const form = ref<ModelForm>(emptyForm())

const showDeleteModal = ref(false)
const deleting = ref<AdminModel | null>(null)
const deleteLoading = ref(false)

/** 正在做连通性测试的模型 id */
const testingId = ref<number | null>(null)
/** 正在切换 enabled 的模型 id */
const togglingId = ref<number | null>(null)
/** 每行的测试结果 */
const testResults = ref<Record<number, AdminModelTestResult | undefined>>({})

function emptyForm(): ModelForm {
  return { name: '', provider: '', model: '', base_url: '', api_key_env: '', enabled: true }
}

const rowKey = (row: AdminModel): number => row.id

const rules: FormRules = {
  name: { required: true, message: '请填写模型名称', trigger: ['input', 'blur'] },
  provider: { required: true, message: '请填写 provider', trigger: ['input', 'blur'] },
  model: { required: true, message: '请填写模型名', trigger: ['input', 'blur'] },
}

const isEditing = computed(() => editing.value !== null)

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    rows.value = await adminModelsApi.list()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载模型配置失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

onMounted(load)

function openCreate(): void {
  editing.value = null
  form.value = emptyForm()
  formError.value = ''
  showFormModal.value = true
}

function openEdit(row: AdminModel): void {
  editing.value = row
  form.value = {
    name: row.name,
    provider: row.provider ?? '',
    model: row.model ?? '',
    base_url: row.base_url ?? '',
    api_key_env: row.api_key_env ?? '',
    enabled: row.enabled,
  }
  formError.value = ''
  showFormModal.value = true
}

async function submitForm(): Promise<void> {
  formError.value = ''
  try {
    await formRef.value?.validate()
  } catch {
    return
  }
  saving.value = true
  try {
    if (editing.value) {
      await adminModelsApi.update(editing.value.id, {
        provider: form.value.provider.trim(),
        model: form.value.model.trim(),
        base_url: form.value.base_url.trim(),
        api_key_env: form.value.api_key_env.trim(),
        enabled: form.value.enabled,
      })
      message.success('模型配置已更新')
    } else {
      await adminModelsApi.create({
        name: form.value.name.trim(),
        provider: form.value.provider.trim(),
        model: form.value.model.trim(),
        base_url: form.value.base_url.trim(),
        api_key_env: form.value.api_key_env.trim(),
        enabled: form.value.enabled,
      })
      message.success('模型配置已创建')
    }
    showFormModal.value = false
    await load()
  } catch (e) {
    formError.value = e instanceof ApiError ? e.message : '保存失败，请稍后重试'
  } finally {
    saving.value = false
  }
}

async function toggleEnabled(row: AdminModel, value: boolean): Promise<void> {
  togglingId.value = row.id
  try {
    await adminModelsApi.update(row.id, { enabled: value })
    message.success(value ? '已启用该模型' : '已停用该模型')
    await load()
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '更新状态失败，请稍后重试')
  } finally {
    togglingId.value = null
  }
}

async function runTest(row: AdminModel): Promise<void> {
  testingId.value = row.id
  try {
    const result = await adminModelsApi.test(row.id)
    testResults.value = { ...testResults.value, [row.id]: result }
    if (result.ok) message.success('连通性测试通过')
    else message.warning('连通性测试失败')
  } catch (e) {
    testResults.value = {
      ...testResults.value,
      [row.id]: {
        ok: false,
        latency_ms: null,
        sample: '',
        error: e instanceof ApiError ? e.message : '连通性测试请求失败',
      },
    }
    message.error(e instanceof ApiError ? e.message : '连通性测试请求失败')
  } finally {
    testingId.value = null
  }
}

function askDelete(row: AdminModel): void {
  deleting.value = row
  showDeleteModal.value = true
}

async function confirmDelete(): Promise<void> {
  if (!deleting.value) return
  deleteLoading.value = true
  try {
    await adminModelsApi.remove(deleting.value.id)
    message.success('模型配置已删除')
    showDeleteModal.value = false
    deleting.value = null
    await load()
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '删除失败，请稍后重试')
  } finally {
    deleteLoading.value = false
  }
}

function renderSecret(row: AdminModel): VNodeChild {
  const masked = row.api_key_masked
  const env = row.api_key_env
  const nodes: VNodeChild[] = []
  if (masked) {
    nodes.push(
      h('code', { class: 'rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-ink' }, masked),
    )
  }
  if (env) {
    nodes.push(
      h(
        'div',
        { class: 'mt-1 font-mono text-xs text-muted' },
        `环境变量 ${env}`,
      ),
    )
  }
  if (!masked && !env) {
    nodes.push(h('span', { class: 'text-xs text-muted' }, '未配置'))
  }
  if (!row.configured) {
    nodes.push(h(NTag, { type: 'warning', size: 'small', class: 'mt-1' }, { default: () => '未配置密钥' }))
  }
  return h('div', { class: 'min-w-0' }, nodes)
}

function renderActions(row: AdminModel): VNodeChild {
  const result = testResults.value[row.id]
  const nodes: VNodeChild[] = [
    h('div', { class: 'flex flex-wrap items-center gap-1' }, [
      h(
        NButton,
        {
          size: 'tiny',
          tertiary: true,
          type: 'primary',
          loading: testingId.value === row.id,
          onClick: () => void runTest(row),
        },
        { default: () => '连通性测试' },
      ),
      h(NButton, { size: 'tiny', tertiary: true, onClick: () => openEdit(row) }, { default: () => '编辑' }),
      h(
        NButton,
        { size: 'tiny', tertiary: true, type: 'error', onClick: () => askDelete(row) },
        { default: () => '删除' },
      ),
    ]),
  ]
  if (result) {
    const head = result.ok
      ? `连通正常${result.latency_ms !== null && result.latency_ms !== undefined ? ` · 延迟 ${result.latency_ms} ms` : ''}`
      : `连通失败：${result.error || result.sample || '未知错误'}`
    nodes.push(
      h('div', { class: 'mt-2 max-w-[320px] rounded border border-border bg-slate-50 p-2 text-xs' }, [
        h('div', { class: result.ok ? 'font-medium text-success' : 'font-medium text-error' }, head),
        result.sample
          ? h(
              'pre',
              {
                class:
                  'mt-1 max-h-32 overflow-auto whitespace-pre-wrap break-all font-mono text-xs text-ink',
              },
              result.sample,
            )
          : null,
      ]),
    )
  }
  return h('div', { class: 'min-w-0' }, nodes)
}

const columns = computed<DataTableColumns<AdminModel>>(() => [
  { title: '名称', key: 'name', width: 150, ellipsis: { tooltip: true } },
  { title: 'provider', key: 'provider', width: 110, ellipsis: { tooltip: true } },
  { title: '模型名', key: 'model', width: 150, ellipsis: { tooltip: true } },
  {
    title: 'Base URL',
    key: 'base_url',
    width: 200,
    ellipsis: { tooltip: true },
    render: (row) =>
      row.base_url
        ? h('span', { class: 'font-mono text-xs break-all' }, row.base_url)
        : h('span', { class: 'text-xs text-muted' }, '默认'),
  },
  { title: '密钥', key: 'api_key', width: 200, render: (row) => renderSecret(row) },
  {
    title: '状态',
    key: 'enabled',
    width: 110,
    render: (row) =>
      h(NSwitch, {
        value: row.enabled,
        size: 'small',
        loading: togglingId.value === row.id,
        'onUpdate:value': (value: boolean) => void toggleEnabled(row, value),
      }),
  },
  { title: '创建时间', key: 'created_at', width: 150, render: (row) => formatDate(row.created_at) },
  { title: '操作', key: 'actions', width: 340, render: (row) => renderActions(row) },
])
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="模型管理" subtitle="管理 AI 接入配置、密钥环境变量与连通性测试">
      <template #extra>
        <n-button type="primary" @click="openCreate">新建模型</n-button>
      </template>
    </PageHeader>

    <n-alert type="info" :bordered="false" class="mb-4">
      密钥有两种来源：全局密钥可在「系统设置 → AI 接入」中填写（加密入库）；此处为单个模型登记环境变量名（如 <code class="font-mono">XINGCE_AI_API_KEY</code>），不会保存或显示明文密钥。
    </n-alert>

    <DataCard>
      <n-skeleton v-if="loading" text :repeat="5" class="px-1" />

      <ErrorState v-else-if="error" :message="error" @retry="load" />

      <div v-else-if="rows.length === 0" class="py-2">
        <EmptyState message="还没有配置模型" />
        <div class="flex justify-center">
          <n-button type="primary" @click="openCreate">新建模型</n-button>
        </div>
      </div>

      <n-data-table
        v-else
        :columns="columns"
        :data="rows"
        :row-key="rowKey"
        :bordered="false"
        size="small"
      />
    </DataCard>

    <n-modal
      v-model:show="showFormModal"
      preset="card"
      :title="isEditing ? '编辑模型' : '新建模型'"
      class="w-[min(560px,92vw)]"
    >
      <n-form ref="formRef" :model="form" :rules="rules" label-placement="top">
        <n-form-item v-if="!isEditing" label="名称" path="name">
          <n-input v-model:value="form.name" placeholder="如 xingce-default" />
        </n-form-item>
        <n-form-item label="provider" path="provider">
          <n-input v-model:value="form.provider" placeholder="如 openai / deepseek / moonshot" />
        </n-form-item>
        <n-form-item label="模型名" path="model">
          <n-input v-model:value="form.model" placeholder="如 deepseek-chat" />
        </n-form-item>
        <n-form-item label="Base URL" path="base_url">
          <n-input v-model:value="form.base_url" placeholder="留空则使用默认地址" />
        </n-form-item>
        <n-form-item label="密钥环境变量名" path="api_key_env">
          <n-input
            v-model:value="form.api_key_env"
            placeholder="XINGCE_AI_API_KEY"
          />
          <template #feedback>
            填环境变量名，不填明文密钥；全局密钥在「系统设置 → AI 接入」中配置。
          </template>
        </n-form-item>
        <n-form-item label="启用" path="enabled">
          <n-switch v-model:value="form.enabled" />
        </n-form-item>

        <n-alert v-if="formError" type="error" :bordered="false" class="mb-3">
          {{ formError }}
        </n-alert>
      </n-form>

      <template #footer>
        <div class="flex justify-end gap-2">
          <n-button :disabled="saving" @click="showFormModal = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="submitForm">保存</n-button>
        </div>
      </template>
    </n-modal>

    <ConfirmDialog
      :show="showDeleteModal"
      title="删除模型配置"
      :content="`确定删除模型「${deleting?.name ?? ''}」吗？删除后引用该配置的功能将不可用。`"
      :loading="deleteLoading"
      @cancel="showDeleteModal = false"
      @confirm="confirmDelete"
    />
  </div>
</template>
