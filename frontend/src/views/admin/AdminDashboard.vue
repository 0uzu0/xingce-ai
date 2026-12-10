<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { NButton, NCard, NSpace, NTag, useMessage } from 'naive-ui'
import { api, ApiError } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import StatePanel from '@/components/StatePanel.vue'

interface DistillTask {
  id: number | string
  status?: string
  title?: string
  name?: string
  model?: string
  created_at?: string
  progress?: number
}

interface SyncResult {
  success?: boolean
  message?: string
  synced?: number
}

const message = useMessage()
const loading = ref(true)
const error = ref('')
const tasks = ref<DistillTask[]>([])
const syncing = ref(false)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const result = await api.get<DistillTask[] | { items?: DistillTask[]; data?: DistillTask[] }>('/admin/distill-tasks')
    tasks.value = Array.isArray(result) ? result : result.items || result.data || []
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载蒸馏任务失败'
    tasks.value = []
  } finally {
    loading.value = false
  }
}

async function sync() {
  syncing.value = true
  try {
    const result = await api.post<SyncResult>('/admin/sync/check')
    message.success(result?.message || '同步触发成功')
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '触发同步失败')
  } finally {
    syncing.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader label="管理后台" description="查看蒸馏任务状态并触发数据同步检查。" />
    <div class="mb-4">
      <n-space wrap :size="12">
        <n-button type="primary" :loading="syncing" @click="sync">触发同步检查</n-button>
        <n-button secondary @click="load">刷新任务列表</n-button>
      </n-space>
    </div>
    <n-card class="rounded-xl shadow-card">
      <StatePanel :loading="loading" :error="error" :empty="tasks.length === 0" empty-description="暂无蒸馏任务">
        <div class="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          <div v-for="task in tasks" :key="task.id" class="rounded-xl border border-slate-100 bg-white p-4">
            <div class="mb-2 flex items-start justify-between gap-2">
              <h3 class="min-w-0 break-words text-sm font-semibold text-ink">{{ task.title || task.name || `任务 #${task.id}` }}</h3>
              <n-tag v-if="task.status" size="small" type="info">{{ task.status }}</n-tag>
            </div>
            <p v-if="task.model" class="text-xs text-muted">模型：{{ task.model }}</p>
            <p v-if="task.progress !== undefined" class="mt-1 text-xs text-muted">进度：{{ task.progress }}%</p>
            <p v-if="task.created_at" class="mt-1 text-xs text-slate-400">{{ task.created_at }}</p>
          </div>
        </div>
      </StatePanel>
    </n-card>
  </div>
</template>
