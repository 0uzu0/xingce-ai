<script setup lang="ts">
import { computed, onMounted, ref, type Component } from 'vue'
import { RouterLink } from 'vue-router'
import {
  NAlert,
  NButton,
  NDescriptions,
  NDescriptionsItem,
  NIcon,
  NTag,
  useMessage,
} from 'naive-ui'
import {
  BookOutline,
  FlaskOutline,
  ServerOutline,
  ShieldCheckmarkOutline,
  SyncOutline,
} from '@vicons/ionicons5'
import * as adminApi from '@/api/admin'
import * as dashboardApi from '@/api/dashboard'
import { ApiError } from '@/api'
import type { AdminStats, HealthInfo } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import DataCard from '@/components/common/DataCard.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import { formatNumber } from '@/utils/format'

type Tone = 'primary' | 'success' | 'warning' | 'error'

interface StatItem {
  label: string
  value: number
  hint: string
  tone: Tone
}

interface QuickEntry {
  routeName: string
  label: string
  description: string
  icon: Component
}

interface ResultEntry {
  key: string
  value: string
}

const message = useMessage()

const loading = ref(true)
const error = ref('')
const stats = ref<AdminStats | null>(null)

const health = ref<HealthInfo | null>(null)
const healthError = ref(false)

const rebuilding = ref(false)
const rebuildResult = ref<Record<string, unknown> | null>(null)

const processing = ref(false)
const processResult = ref<Record<string, unknown> | null>(null)

const quickEntries: QuickEntry[] = [
  { routeName: 'admin-sync', label: '题库同步', description: '拉取上游仓库并增量更新题库', icon: SyncOutline },
  { routeName: 'admin-distillation', label: '蒸馏任务', description: '查看并处理题目蒸馏队列', icon: FlaskOutline },
  { routeName: 'admin-cards', label: '知识卡审核', description: '审核蒸馏产出的知识卡片', icon: ShieldCheckmarkOutline },
  { routeName: 'admin-repositories', label: '仓库管理', description: '注册上游题库仓库并触发同步', icon: ServerOutline },
]

const statCards = computed<StatItem[]>(() => {
  const s = stats.value
  if (!s) return []
  return [
    { label: '题库总量', value: s.questions, hint: '已入库题目数', tone: 'primary' },
    { label: '试卷数', value: s.papers, hint: '可用试卷', tone: 'primary' },
    { label: '用户数', value: s.users, hint: '注册账号', tone: 'primary' },
    { label: '练习/考试场次', value: s.sessions, hint: '会话总数', tone: 'success' },
    { label: '作答记录', value: s.answers, hint: '累计作答', tone: 'success' },
    { label: '仓库数', value: s.repositories, hint: '已注册上游仓库', tone: 'primary' },
    { label: '蒸馏待处理', value: s.distill_pending, hint: '等待处理的蒸馏任务', tone: 'warning' },
    { label: '日志条数', value: s.logs, hint: '系统日志', tone: 'primary' },
  ]
})

function prettify(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

function toEntries(payload: Record<string, unknown> | null): ResultEntry[] {
  if (!payload) return []
  return Object.entries(payload).map(([key, value]) => ({ key, value: prettify(value) }))
}

const rebuildEntries = computed<ResultEntry[]>(() => toEntries(rebuildResult.value))
const processEntries = computed<ResultEntry[]>(() => toEntries(processResult.value))

const healthBadge = computed<{ label: string; type: 'success' | 'error' | 'warning' }>(() => {
  if (healthError.value) return { label: '服务状态未知', type: 'warning' }
  if (!health.value) return { label: '检测中…', type: 'warning' }
  return health.value.status === 'ok'
    ? { label: '服务正常', type: 'success' }
    : { label: `服务异常（${health.value.status}）`, type: 'error' }
})

async function loadStats() {
  loading.value = true
  error.value = ''
  try {
    stats.value = await adminApi.adminStats()
  } catch (e) {
    stats.value = null
    error.value = e instanceof ApiError ? e.message : '加载系统统计失败'
  } finally {
    loading.value = false
  }
}

async function loadHealth() {
  try {
    health.value = await dashboardApi.health()
    healthError.value = false
  } catch {
    health.value = null
    healthError.value = true
  }
}

async function rebuildSearch() {
  rebuilding.value = true
  rebuildResult.value = null
  try {
    const result = await adminApi.rebuildSearch()
    rebuildResult.value = result
    message.success(result.message || '检索索引重建完成')
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '重建检索索引失败')
  } finally {
    rebuilding.value = false
  }
}

async function distillProcess() {
  processing.value = true
  processResult.value = null
  try {
    const result = await adminApi.distillProcess()
    processResult.value = result
    message.success(`蒸馏队列处理完成，处理 ${formatNumber(result.processed ?? 0)} 条`)
    await loadStats()
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '处理蒸馏队列失败')
  } finally {
    processing.value = false
  }
}

function refreshAll() {
  void loadStats()
  void loadHealth()
}

onMounted(refreshAll)
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="系统仪表盘" subtitle="题库、用户、同步与蒸馏任务的运行概览">
      <template #extra>
        <n-tag :type="healthBadge.type" size="small" round :bordered="false">
          {{ healthBadge.label }}
        </n-tag>
        <n-button size="small" secondary type="primary" :loading="loading" @click="refreshAll">
          刷新
        </n-button>
      </template>
    </PageHeader>

    <loading-state v-if="loading && !stats" message="正在加载系统统计…" />
    <error-state v-else-if="error" :message="error" @retry="refreshAll" />
    <template v-else-if="stats">
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          v-for="item in statCards"
          :key="item.label"
          :label="item.label"
          :value="formatNumber(item.value)"
          :hint="item.hint"
          :tone="item.tone"
        />
      </div>

      <div class="mt-5 grid grid-cols-1 gap-4 xl:grid-cols-2">
        <DataCard>
          <div class="border-b border-border px-4 py-3">
            <h2 class="text-sm font-semibold text-ink">快捷入口</h2>
            <p class="mt-0.5 text-xs text-muted">常用数据管道操作</p>
          </div>
          <div class="grid grid-cols-1 gap-3 p-4 sm:grid-cols-2">
            <RouterLink
              v-for="entry in quickEntries"
              :key="entry.routeName"
              :to="{ name: entry.routeName }"
              class="group flex items-start gap-3 rounded border border-border bg-white p-3 transition hover:border-brand hover:shadow-card"
            >
              <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-sm bg-brand-light text-brand">
                <n-icon :component="entry.icon" size="18" />
              </span>
              <span class="min-w-0">
                <span class="block text-sm font-medium text-ink group-hover:text-brand">{{ entry.label }}</span>
                <span class="mt-0.5 block text-xs text-muted">{{ entry.description }}</span>
              </span>
            </RouterLink>
          </div>
        </DataCard>

        <DataCard>
          <div class="border-b border-border px-4 py-3">
            <h2 class="text-sm font-semibold text-ink">系统检查</h2>
            <p class="mt-0.5 text-xs text-muted">维护检索索引与蒸馏队列</p>
          </div>
          <div class="space-y-4 p-4">
            <div>
              <div class="flex flex-wrap items-center gap-2">
                <n-button size="small" type="primary" :loading="rebuilding" @click="rebuildSearch">
                  重建检索索引
                </n-button>
                <span class="text-xs text-muted">重建题目全文检索索引，完成后返回统计摘要。</span>
              </div>
              <n-descriptions
                v-if="rebuildEntries.length > 0"
                class="mt-3"
                :column="1"
                bordered
                size="small"
                label-placement="left"
              >
                <n-descriptions-item v-for="item in rebuildEntries" :key="item.key" :label="item.key">
                  <span class="break-all">{{ item.value }}</span>
                </n-descriptions-item>
              </n-descriptions>
              <template v-else>
                <EmptyState message="尚未重建检索索引，点击下方按钮生成索引摘要" />
                <div class="flex justify-center">
                  <n-button size="small" secondary type="primary" :loading="rebuilding" @click="rebuildSearch">
                    立即重建
                  </n-button>
                </div>
              </template>
            </div>

            <div>
              <div class="flex flex-wrap items-center gap-2">
                <n-button size="small" secondary type="primary" :loading="processing" @click="distillProcess">
                  处理蒸馏队列
                </n-button>
                <span class="text-xs text-muted">批量处理待蒸馏题目，返回处理统计。</span>
              </div>
              <n-descriptions
                v-if="processEntries.length > 0"
                class="mt-3"
                :column="1"
                bordered
                size="small"
                label-placement="left"
              >
                <n-descriptions-item v-for="item in processEntries" :key="item.key" :label="item.key">
                  <span class="break-all">{{ item.value }}</span>
                </n-descriptions-item>
              </n-descriptions>
              <template v-else>
                <EmptyState message="尚无蒸馏队列处理记录，点击下方按钮处理待蒸馏题目" />
                <div class="flex justify-center">
                  <n-button size="small" secondary type="primary" :loading="processing" @click="distillProcess">
                    立即处理
                  </n-button>
                </div>
              </template>
            </div>

            <n-alert v-if="healthError" type="warning" :bordered="false" size="small">
              服务健康检查失败，请确认后端服务是否已启动。
            </n-alert>
          </div>
        </DataCard>
      </div>
    </template>
  </div>
</template>
