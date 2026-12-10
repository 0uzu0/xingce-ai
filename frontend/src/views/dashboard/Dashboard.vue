<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { NButton, NCard, NTag, useMessage } from 'naive-ui'
import { useRouter } from 'vue-router'
import { api, ApiError } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatCard from '@/components/StatCard.vue'

interface Overview {
  total_questions?: number
  practiced?: number
  accuracy?: number
  wrong_count?: number
  study_days?: number
  [key: string]: unknown
}

const router = useRouter()
const message = useMessage()
const loading = ref(true)
const error = ref('')
const overview = ref<Overview | null>(null)

async function load() {
  loading.value = true
  error.value = ''
  try {
    overview.value = await api.get<Overview>('/stats')
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载学习概览失败'
  } finally {
    loading.value = false
  }
}

function go(path: string) {
  router.push(path)
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader label="学习概览" description="你的备考进度一目了然，所有数据来自服务端。" />
    <div class="mb-6 flex flex-wrap gap-2">
      <n-button type="primary" @click="go('/practice')">开始练习</n-button>
      <n-button secondary @click="go('/exams')">进入模考</n-button>
      <n-button secondary @click="go('/wrong')">复习错题</n-button>
    </div>

    <StatePanel :loading="loading" :error="error" :empty="!overview" empty-description="暂无学习数据，先去做一组练习吧">
      <div class="mb-5 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="题目总数" :value="overview?.total_questions" suffix="题" tone="blue" />
        <StatCard label="已练习" :value="overview?.practiced" suffix="题" tone="green" />
        <StatCard label="正确率" :value="overview?.accuracy" suffix="%" tone="amber" />
        <StatCard label="错题数" :value="overview?.wrong_count" suffix="题" tone="slate" />
      </div>
      <n-card title="学习建议" class="rounded-xl shadow-card">
        <ul class="list-disc space-y-2 pl-5 text-sm text-muted">
          <li>完成每日专项练习，巩固薄弱知识点。</li>
          <li>定期复习错题本中的易错题目。</li>
          <li>参加全真模考，检验阶段性学习成果。</li>
        </ul>
        <template #footer>
          <n-tag v-if="overview?.study_days !== undefined" type="success" size="small">
            已连续学习 {{ overview.study_days }} 天
          </n-tag>
          <span v-else class="text-xs text-slate-400">学习天数需后端返回 study_days 字段</span>
        </template>
      </n-card>
    </StatePanel>
  </div>
</template>
