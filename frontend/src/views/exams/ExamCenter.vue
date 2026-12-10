<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NButton, NCard, NInput, NSpace, NTag, useMessage } from 'naive-ui'
import { api, ApiError } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import StatePanel from '@/components/StatePanel.vue'

interface Exam {
  id: number | string
  title?: string
  name?: string
  duration?: number
  total_score?: number
  status?: string
  created_at?: string
}

interface ExamPayload {
  title?: string
  name?: string
  duration?: number
  total_score?: number
}

const message = useMessage()
const loading = ref(true)
const error = ref('')
const exams = ref<Exam[]>([])
const creating = ref(false)
const showForm = ref(false)
const form = ref<ExamPayload>({ title: '', duration: 120, total_score: 100 })

const hasExams = computed(() => exams.value.length > 0)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const result = await api.get<Exam[] | { items?: Exam[]; data?: Exam[] }>('/exams')
    exams.value = Array.isArray(result) ? result : result.items || result.data || []
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载模考列表失败'
    exams.value = []
  } finally {
    loading.value = false
  }
}

async function createExam() {
  if (!form.value.title?.trim()) {
    message.warning('请输入模考名称')
    return
  }
  creating.value = true
  try {
    const created = await api.post<Exam>('/exams', {
      title: form.value.title.trim(),
      duration: form.value.duration,
      total_score: form.value.total_score,
    })
    if (created) exams.value = [created, ...exams.value]
    showForm.value = false
    form.value = { title: '', duration: 120, total_score: 100 }
    message.success('模考已创建')
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '创建模考失败')
  } finally {
    creating.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader label="模考中心" description="查看服务端模考安排，也可创建新的模拟考试。" />
    <div class="mb-4">
      <n-button type="primary" @click="showForm = !showForm">{{ showForm ? '收起表单' : '创建模考' }}</n-button>
    </div>
    <n-card v-if="showForm" class="mb-4 rounded-xl shadow-card">
      <n-space wrap :size="12" align="center">
        <n-input v-model:value="form.title" placeholder="模考名称" class="!w-full sm:!w-64" />
        <n-input-number v-model:value="form.duration" :min="1" placeholder="时长(分钟)" class="!w-36" />
        <n-input-number v-model:value="form.total_score" :min="1" placeholder="总分" class="!w-28" />
        <n-button type="primary" :loading="creating" @click="createExam">提交</n-button>
      </n-space>
    </n-card>

    <n-card class="rounded-xl shadow-card">
      <StatePanel :loading="loading" :error="error" :empty="!hasExams" empty-description="暂无模考安排">
        <div class="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          <div v-for="exam in exams" :key="exam.id" class="rounded-xl border border-slate-100 bg-white p-4">
            <div class="mb-2 flex items-start justify-between gap-2">
              <h3 class="min-w-0 break-words text-sm font-semibold text-ink">{{ exam.title || exam.name || '未命名模考' }}</h3>
              <n-tag v-if="exam.status" size="small" type="success">{{ exam.status }}</n-tag>
            </div>
            <p class="text-xs text-muted">时长：{{ exam.duration ?? '—' }} 分钟</p>
            <p class="mt-1 text-xs text-muted">总分：{{ exam.total_score ?? '—' }}</p>
            <p v-if="exam.created_at" class="mt-1 text-xs text-slate-400">创建于 {{ exam.created_at }}</p>
          </div>
        </div>
      </StatePanel>
    </n-card>
  </div>
</template>
