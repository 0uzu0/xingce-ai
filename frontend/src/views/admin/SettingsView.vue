<script setup lang="ts">
/**
 * 系统设置 —— 运行时配置总览；AI 接入（Base URL / 模型 / API Key）与
 * 「允许管理员自助注册」可在线保存。API Key 加密入库，环境变量优先。
 */
import { computed, onMounted, reactive, ref } from 'vue'
import {
  NAlert,
  NButton,
  NInput,
  NSkeleton,
  NSwitch,
  NTag,
  useMessage,
} from 'naive-ui'
import { ApiError } from '@/api'
import { adminSettingsApi, type AdminSettings } from '@/api/adminConfig'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import { formatNumber } from '@/utils/format'

const message = useMessage()

const settings = ref<AdminSettings | null>(null)
const loading = ref(true)
const error = ref('')
const saving = ref(false)
/** PATCH 返回的说明（修改仅在当前进程生效） */
const note = ref('')
const updateError = ref('')

/** AI 接入表单：key 输入框只用于「写入新 key」，不会回显已存值 */
const aiForm = reactive({ base_url: '', model: '', api_key: '' })
const aiSaving = ref(false)
const showKeyInput = ref(false)

function syncAiForm(data: AdminSettings): void {
  aiForm.base_url = data.ai_base_url ?? ''
  aiForm.model = data.ai_model ?? ''
  aiForm.api_key = ''
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    settings.value = await adminSettingsApi.get()
    syncAiForm(settings.value)
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载系统设置失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

onMounted(load)

const aiKeySourceLabel = computed(() => {
  const source = settings.value?.ai_key_source
  if (source === 'env') return '环境变量'
  if (source === 'database') return '网页端保存'
  return '未配置'
})

async function saveAiSettings(): Promise<void> {
  aiSaving.value = true
  updateError.value = ''
  try {
    const payload: Record<string, string> = {
      ai_base_url: aiForm.base_url.trim(),
      ai_model: aiForm.model.trim(),
    }
    if (aiForm.api_key.trim()) payload.ai_api_key = aiForm.api_key.trim()
    const updated = await adminSettingsApi.patch(payload)
    settings.value = { ...settings.value, ...updated } as AdminSettings
    syncAiForm(settings.value)
    showKeyInput.value = false
    message.success('AI 配置已保存')
  } catch (e) {
    updateError.value = e instanceof ApiError ? e.message : '保存 AI 配置失败'
    message.error(updateError.value)
  } finally {
    aiSaving.value = false
  }
}

async function clearAiKey(): Promise<void> {
  aiSaving.value = true
  updateError.value = ''
  try {
    const updated = await adminSettingsApi.patch({ clear_ai_api_key: true })
    settings.value = { ...settings.value, ...updated } as AdminSettings
    syncAiForm(settings.value)
    message.success('已清除网页端保存的密钥')
  } catch (e) {
    updateError.value = e instanceof ApiError ? e.message : '清除密钥失败'
    message.error(updateError.value)
  } finally {
    aiSaving.value = false
  }
}

async function onToggleSelfRegister(value: boolean): Promise<void> {
  if (!settings.value) return
  saving.value = true
  updateError.value = ''
  note.value = ''
  try {
    const updated = await adminSettingsApi.patch({ allow_admin_self_register: value })
    settings.value = { ...settings.value, ...updated }
    note.value = updated.note ?? '修改已在当前进程生效。'
    message.success('设置已更新')
  } catch (e) {
    updateError.value = e instanceof ApiError ? e.message : '更新设置失败，请稍后重试'
    message.error(updateError.value)
    // 失败时回滚开关状态
    settings.value = await adminSettingsApi.get().catch(() => settings.value)
  } finally {
    saving.value = false
  }
}

function formatBytes(bytes: number | undefined | null): string {
  if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) return '--'
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let value = bytes / 1024
  let index = 0
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024
    index += 1
  }
  return `${value.toFixed(value >= 100 ? 0 : 2)} ${units[index]}`
}

interface FieldRow {
  label: string
  value: string
  mono?: boolean
}

const databaseFields = computed<FieldRow[]>(() => {
  const data = settings.value
  if (!data) return []
  return [
    { label: '数据库路径', value: data.db_path || '--', mono: true },
    { label: '数据库大小', value: formatBytes(data.db_size_bytes) },
    { label: '题目数', value: formatNumber(data.question_count) },
    { label: '试卷数', value: formatNumber(data.paper_count) },
    { label: '知识卡数', value: formatNumber(data.knowledge_card_count) },
    { label: '用户数', value: formatNumber(data.user_count) },
    { label: '待蒸馏数', value: formatNumber(data.distill_pending) },
  ]
})


const repoFields = computed<FieldRow[]>(() => {
  const data = settings.value
  if (!data) return []
  return [{ label: 'GitHub staging 路径', value: data.github_staging_path || '--', mono: true }]
})

const dataDirFields = computed<FieldRow[]>(() => {
  const data = settings.value
  if (!data) return []
  return [{ label: '数据目录', value: data.data_dir || '--', mono: true }]
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="系统设置" subtitle="查看运行时配置与数据概况">
      <template #extra>
        <n-button :loading="loading" @click="load">刷新</n-button>
      </template>
    </PageHeader>

    <n-alert type="info" :bordered="false" class="mb-4">
      上方数据概况为只读；AI 接入与管理员注册开关可在线保存，保存后立即生效。
    </n-alert>

    <n-skeleton v-if="loading" text :repeat="8" class="mb-4" />

    <ErrorState v-else-if="error" :message="error" @retry="load" />

    <EmptyState v-else-if="!settings" message="暂无系统设置" />

    <template v-else>
      <!-- 数据库 -->
      <DataCard class="mb-4">
        <div class="mb-3 px-1 text-sm font-medium text-ink">数据库</div>
        <dl class="grid gap-x-6 gap-y-3 px-1 sm:grid-cols-2 lg:grid-cols-3">
          <div v-for="field in databaseFields" :key="field.label" class="min-w-0">
            <dt class="text-xs text-muted">{{ field.label }}</dt>
            <dd
              class="mt-0.5 break-all text-sm text-ink"
              :class="field.mono ? 'font-mono text-xs' : ''"
            >
              {{ field.value }}
            </dd>
          </div>
        </dl>
      </DataCard>

      <!-- AI -->
      <DataCard class="mb-4">
        <div class="mb-3 flex items-center justify-between px-1">
          <div class="text-sm font-medium text-ink">AI 接入</div>
          <n-tag :type="settings.ai_enabled ? 'success' : 'default'" size="small">
            {{ settings.ai_enabled ? '已启用' : '未启用' }}
          </n-tag>
        </div>
        <n-alert
          v-if="settings.ai_key_source === 'env'"
          type="info"
          :bordered="false"
          class="mb-3"
        >
          当前密钥来自环境变量（XINGCE_AI_API_KEY），环境变量优先于网页端配置。
        </n-alert>
        <div class="grid gap-3 px-1 sm:grid-cols-2">
          <div>
            <div class="mb-1 text-xs text-muted">Base URL</div>
            <n-input
              v-model:value="aiForm.base_url"
              placeholder="https://api.example.com/v1"
              :disabled="aiSaving"
            />
          </div>
          <div>
            <div class="mb-1 text-xs text-muted">模型名</div>
            <n-input v-model:value="aiForm.model" placeholder="deepseek-chat" :disabled="aiSaving" />
          </div>
          <div class="sm:col-span-2">
            <div class="mb-1 flex flex-wrap items-center justify-between gap-2">
              <span class="text-xs text-muted">API Key</span>
              <span class="text-xs text-muted">
                来源：{{ aiKeySourceLabel }}
                <template v-if="settings.ai_api_key_masked">
                  （当前 {{ settings.ai_api_key_masked }}）
                </template>
              </span>
            </div>
            <n-input
              v-if="showKeyInput"
              v-model:value="aiForm.api_key"
              type="password"
              show-password-on="click"
              placeholder="粘贴新的 API Key（保存后不再回显）"
              :disabled="aiSaving"
            />
            <n-button v-else size="small" @click="showKeyInput = true">
              {{ settings.ai_api_key_masked ? '更换密钥' : '填写密钥' }}
            </n-button>
          </div>
        </div>
        <div class="mt-3 flex flex-wrap gap-2 px-1">
          <n-button type="primary" :loading="aiSaving" @click="saveAiSettings">
            保存 AI 配置
          </n-button>
          <n-button v-if="settings.ai_api_key_masked" :disabled="aiSaving" @click="clearAiKey">
            清除已存密钥
          </n-button>
        </div>
        <div class="mt-2 px-1 text-xs text-muted">
          密钥加密存于数据库；环境变量 XINGCE_AI_API_KEY 优先。保存后立即生效，无需重启。
        </div>
      </DataCard>

      <!-- 注册开关 -->
      <DataCard class="mb-4">
        <div class="mb-3 px-1 text-sm font-medium text-ink">管理员注册</div>
        <div class="flex flex-wrap items-center gap-3 px-1">
          <n-switch
            :value="settings.allow_admin_self_register"
            :loading="saving"
            :disabled="saving"
            @update:value="onToggleSelfRegister"
          />
          <span class="text-sm text-ink">
            允许管理员自助注册
            <span class="ml-1 text-xs text-muted">
              （当前：{{ settings.allow_admin_self_register ? '已开启' : '已关闭' }}）
            </span>
          </span>
        </div>
        <n-alert v-if="updateError" type="error" :bordered="false" class="mt-3">
          {{ updateError }}
        </n-alert>
        <n-alert v-else-if="note" type="success" :bordered="false" class="mt-3">
          {{ note }}
        </n-alert>
      </DataCard>

      <!-- 仓库 -->
      <DataCard class="mb-4">
        <div class="mb-3 px-1 text-sm font-medium text-ink">仓库</div>
        <dl class="grid gap-x-6 gap-y-3 px-1 sm:grid-cols-2 lg:grid-cols-3">
          <div v-for="field in repoFields" :key="field.label" class="min-w-0">
            <dt class="text-xs text-muted">{{ field.label }}</dt>
            <dd class="mt-0.5 break-all font-mono text-xs text-ink">{{ field.value }}</dd>
          </div>
        </dl>
      </DataCard>

      <!-- 数据目录 -->
      <DataCard>
        <div class="mb-3 px-1 text-sm font-medium text-ink">数据目录</div>
        <dl class="grid gap-x-6 gap-y-3 px-1 sm:grid-cols-2 lg:grid-cols-3">
          <div v-for="field in dataDirFields" :key="field.label" class="min-w-0">
            <dt class="text-xs text-muted">{{ field.label }}</dt>
            <dd class="mt-0.5 break-all font-mono text-xs text-ink">{{ field.value }}</dd>
          </div>
        </dl>
      </DataCard>
    </template>
  </div>
</template>
