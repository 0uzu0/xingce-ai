<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  NButton, NCard, NInput, NInputNumber, NSelect, NSpace, NTable, useMessage,
} from 'naive-ui'
import { api, ApiError } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import StatePanel from '@/components/StatePanel.vue'

interface Question {
  id: number | string
  stem?: string
  title?: string
  content?: string
  type?: string
  category?: string
  difficulty?: string | number
}

interface QuestionPage {
  items?: Question[]
  data?: Question[]
  total?: number
}

const router = useRouter()
const message = useMessage()
const loading = ref(true)
const error = ref('')
const questions = ref<Question[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const keyword = ref('')
const debouncedKeyword = ref('')
let debounceTimer: ReturnType<typeof setTimeout> | null = null

const typeOptions = [
  { label: '全部题型', value: '' },
  { label: '常识判断', value: 'common' },
  { label: '言语理解', value: 'verbal' },
  { label: '数量关系', value: 'quantitative' },
  { label: '判断推理', value: 'logic' },
  { label: '资料分析', value: 'data' },
]
const selectedType = ref('')

watch(keyword, (value) => {
  if (debounceTimer) clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => {
    debouncedKeyword.value = value.trim()
    page.value = 1
    load()
  }, 300)
})

watch([page, pageSize, selectedType], () => load())

const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

async function load() {
  loading.value = true
  error.value = ''
  try {
    const params: Record<string, unknown> = {
      page: page.value,
      page_size: pageSize.value,
    }
    if (debouncedKeyword.value) params.keyword = debouncedKeyword.value
    if (selectedType.value) params.type = selectedType.value
    const result = await api.get<QuestionPage | Question[]>('/questions', params)
    const list = Array.isArray(result) ? result : result.items || result.data || []
    questions.value = list
    total.value = Array.isArray(result) ? list.length : result.total ?? list.length
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载题库失败'
    questions.value = []
  } finally {
    loading.value = false
  }
}

function detail(q: Question) {
  router.push(`/questions/${q.id}`)
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader label="题库" description="浏览、检索并练习各类行测题目。" />
    <n-card class="mb-4 rounded-xl shadow-card">
      <n-space wrap :size="12" align="center">
        <n-input v-model:value="keyword" placeholder="搜索题干关键词" clearable class="!w-full sm:!w-64" />
        <n-select v-model:value="selectedType" :options="typeOptions" class="!w-full sm:!w-40" />
        <n-input-number v-model:value="pageSize" :min="5" :max="100" class="!w-32" />
        <span class="text-xs text-muted">共 {{ total }} 题</span>
      </n-space>
    </n-card>

    <n-card class="rounded-xl shadow-card">
      <StatePanel :loading="loading" :error="error" :empty="questions.length === 0" empty-description="没有找到匹配的题目">
        <n-table :bordered="false" :single-line="false" class="w-full table-fixed">
          <thead>
            <tr>
              <th class="w-16">#</th>
              <th>题干</th>
              <th class="w-28">类型</th>
              <th class="w-24">难度</th>
              <th class="w-20">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(q, index) in questions" :key="q.id">
              <td class="text-muted">{{ (page - 1) * pageSize + index + 1 }}</td>
              <td class="break-words">{{ q.stem || q.title || q.content || '（暂无题干）' }}</td>
              <td class="truncate">{{ q.type || q.category || '—' }}</td>
              <td>{{ q.difficulty ?? '—' }}</td>
              <td><n-button size="tiny" type="primary" @click="detail(q)">查看</n-button></td>
            </tr>
          </tbody>
        </n-table>
        <div class="mt-4 flex flex-wrap items-center justify-end gap-2">
          <n-button size="small" :disabled="page <= 1" @click="page--">上一页</n-button>
          <span class="text-xs text-muted">{{ page }} / {{ pageCount }}</span>
          <n-button size="small" :disabled="page >= pageCount" @click="page++">下一页</n-button>
        </div>
      </StatePanel>
    </n-card>
  </div>
</template>
