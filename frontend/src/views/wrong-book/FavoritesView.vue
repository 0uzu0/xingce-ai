<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NInput, NSelect, NTag, useMessage } from 'naive-ui'
import * as dashboardApi from '@/api/dashboard'
import { ApiError } from '@/api'
import PageHeader from '@/components/common/PageHeader.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { formatDate } from '@/utils/format'
import type { Favorite } from '@/types/api'

type SortMode = 'time' | 'qid'

const router = useRouter()
const route = useRoute()
const message = useMessage()

/** 列表筛选状态，与 URL query 一一对应（本页无分页）。 */
interface Filters {
  keyword: string
  sortMode: SortMode
}

const DEFAULTS: Filters = {
  keyword: '',
  sortMode: 'time',
}

const loading = ref(true)
const error = ref('')
const favorites = ref<Favorite[]>([])
const keyword = ref(DEFAULTS.keyword)
const sortMode = ref<SortMode>(DEFAULTS.sortMode)

const confirmOpen = ref(false)
const removeTarget = ref<Favorite | null>(null)
const removing = ref(false)

const sortOptions: { label: string; value: SortMode }[] = [
  { label: '收藏时间倒序', value: 'time' },
  { label: '按题号排序', value: 'qid' },
]

function isSortMode(value: string): value is SortMode {
  return sortOptions.some((item) => item.value === value)
}

/** 把当前筛选状态写入 URL query（默认值不写入，保持地址干净）。 */
function syncQuery(): void {
  const next: Record<string, string> = {}
  if (keyword.value.trim()) next.keyword = keyword.value.trim()
  if (sortMode.value !== DEFAULTS.sortMode) next.sort = sortMode.value
  const current = JSON.stringify(
    Object.fromEntries(Object.entries(route.query).map(([key, value]) => [key, String(value)])),
  )
  if (JSON.stringify(next) !== current) void router.replace({ query: next })
}

/** 从 URL query 读回筛选状态，非法值回退到默认值。 */
function readQuery(): void {
  const source = route.query
  const text = (key: string): string => (typeof source[key] === 'string' ? String(source[key]) : '')
  const rawSort = text('sort')
  keyword.value = text('keyword')
  sortMode.value = isSortMode(rawSort) ? rawSort : DEFAULTS.sortMode
}

// 在挂载前完成恢复，保证返回列表时筛选条件与地址栏一致。
readQuery()

watch(
  () => [keyword.value, sortMode.value],
  () => {
    syncQuery()
  },
)

const visibleFavorites = computed<Favorite[]>(() => {
  const search = keyword.value.trim().toLowerCase()
  const filtered = favorites.value.filter((favorite) => {
    if (search === '') return true
    return (favorite.stem ?? '').toLowerCase().includes(search)
  })
  return [...filtered].sort((a, b) => {
    if (sortMode.value === 'qid') {
      return (a.qid ?? '').localeCompare(b.qid ?? '', 'zh-CN', { numeric: true })
    }
    return (b.created_at ?? '').localeCompare(a.created_at ?? '')
  })
})

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    favorites.value = await dashboardApi.favorites()
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : '加载收藏夹失败'
    favorites.value = []
  } finally {
    loading.value = false
  }
}

function viewQuestion(favorite: Favorite): void {
  const qid = favorite.qid ?? ''
  if (qid === '') {
    message.warning('该收藏缺少题号，无法跳转')
    return
  }
  void router.push({ name: 'question-detail', params: { qid } })
}

function askRemove(favorite: Favorite): void {
  removeTarget.value = favorite
  confirmOpen.value = true
}

async function confirmRemove(): Promise<void> {
  const target = removeTarget.value
  if (target === null) return
  const questionId = target.question_id
  if (questionId === undefined || questionId === null) {
    message.warning('该收藏记录缺少题目 ID，无法取消收藏')
    confirmOpen.value = false
    removeTarget.value = null
    return
  }
  removing.value = true
  try {
    const result = await dashboardApi.removeFavorite(questionId)
    favorites.value = favorites.value.filter((item) => item.id !== target.id)
    if (result?.message === 'not found') {
      message.warning('收藏已不存在，已从列表移除')
    } else {
      message.success('已取消收藏')
    }
    confirmOpen.value = false
    removeTarget.value = null
  } catch (err) {
    message.error(err instanceof ApiError ? err.message : '取消收藏失败，请稍后重试')
  } finally {
    removing.value = false
  }
}

function cancelRemove(): void {
  confirmOpen.value = false
  removeTarget.value = null
}

function goQuestionBank(): void {
  void router.push({ name: 'question-bank' })
}

onMounted(() => {
  void load()
  // 规范化地址：非法参数会被清掉，默认值不会写回。
  syncQuery()
})
</script>

<template>
  <div>
    <PageHeader title="收藏夹" subtitle="收藏的重点题目，随时回看与取消收藏">
      <template #extra>
        <span class="text-xs text-muted">共 {{ favorites.length }} 题</span>
      </template>
    </PageHeader>

    <div class="mb-4 flex flex-wrap items-center gap-2 rounded-lg border border-border bg-card px-4 py-3 shadow-card">
      <NInput v-model:value="keyword" size="small" clearable placeholder="搜索题干关键词" class="!w-full sm:!w-64" />
      <NSelect v-model:value="sortMode" size="small" :options="sortOptions" class="!w-40" />
      <span class="text-xs text-muted">当前显示 {{ visibleFavorites.length }} 题</span>
    </div>

    <LoadingState v-if="loading" />
    <ErrorState v-else-if="error" :message="error" @retry="load" />
    <div v-else-if="visibleFavorites.length === 0">
      <EmptyState :message="favorites.length === 0 ? '还没有收藏任何题目' : '没有匹配的收藏题目'" />
      <div class="-mt-6 pb-8 text-center">
        <NButton size="small" type="primary" secondary @click="goQuestionBank">去题库逛逛</NButton>
      </div>
    </div>

    <div v-else class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      <article
        v-for="favorite in visibleFavorites"
        :key="favorite.id"
        class="flex flex-col rounded-lg border border-border bg-card p-4 shadow-card transition-shadow hover:shadow-md"
      >
        <div class="flex items-center justify-between gap-2">
          <NTag size="small" :bordered="false">{{ favorite.qid ?? '未知题号' }}</NTag>
          <span class="text-xs text-muted">{{ formatDate(favorite.created_at, 'YYYY-MM-DD') || '—' }}</span>
        </div>
        <p class="mt-2 line-clamp-3 min-h-[3.75rem] break-words text-sm leading-relaxed text-ink">
          {{ favorite.stem ?? '（暂无题干）' }}
        </p>
        <div class="mt-3 flex items-center gap-2 border-t border-border pt-3">
          <NButton size="tiny" type="primary" secondary @click="viewQuestion(favorite)">查看</NButton>
          <NButton size="tiny" quaternary @click="askRemove(favorite)">取消收藏</NButton>
        </div>
      </article>
    </div>

    <ConfirmDialog
      v-model:show="confirmOpen"
      title="取消收藏"
      :content="`确定取消收藏「${removeTarget?.qid ?? ''}」吗？`"
      :loading="removing"
      @confirm="confirmRemove"
      @cancel="cancelRemove"
    />
  </div>
</template>
