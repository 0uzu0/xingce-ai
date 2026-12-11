<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  NAvatar,
  NButton,
  NDescriptions,
  NDescriptionsItem,
  NTabPane,
  NTabs,
  NTag,
  useMessage,
} from 'naive-ui'
import { ApiError } from '@/api'
import * as dashboardApi from '@/api/dashboard'
import { useUserStore } from '@/stores/user'
import type { Favorite, UserStats } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { formatDate, formatNumber, formatPercent } from '@/utils/format'

const router = useRouter()
const message = useMessage()
const userStore = useUserStore()

const activeTab = ref<'account' | 'favorites' | 'stats'>('account')
const showLogout = ref(false)

const favorites = ref<Favorite[]>([])
const favoritesLoading = ref(true)
const favoritesError = ref('')
const removingId = ref<number | null>(null)

const stats = ref<UserStats | null>(null)
const statsLoading = ref(true)
const statsError = ref('')

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback
}

/* ---------------- 资料卡派生 ---------------- */

const user = computed(() => userStore.user)

const displayName = computed(() => userStore.displayName)

const initials = computed(() => {
  const name = displayName.value.trim()
  return name ? name.slice(0, 1).toUpperCase() : '学'
})

const roleLabel = computed(() => (user.value?.role === 'admin' ? '管理员' : '学员'))

const roleTagType = computed<'warning' | 'default'>(() =>
  user.value?.role === 'admin' ? 'warning' : 'default',
)

const statusLabel = computed(() => (user.value?.is_active === false ? '已停用' : '正常'))

const createdAtLabel = computed(() => formatDate(user.value?.created_at, 'YYYY-MM-DD') || '--')

/* ---------------- 学习数据派生 ---------------- */

const answeredTotal = computed(() => stats.value?.total_answers ?? stats.value?.answered ?? 0)

const sessionTotal = computed(() => {
  const value = stats.value
  if (!value) return 0
  if (typeof value.total_sessions === 'number') return value.total_sessions
  const legacy = value.sessions
  return typeof legacy === 'number' ? legacy : 0
})

/* ---------------- 加载 ---------------- */

async function loadFavorites() {
  favoritesLoading.value = true
  favoritesError.value = ''
  try {
    favorites.value = await dashboardApi.favorites()
  } catch (error) {
    favoritesError.value = errorText(error, '收藏列表加载失败')
  } finally {
    favoritesLoading.value = false
  }
}

async function loadStats() {
  statsLoading.value = true
  statsError.value = ''
  try {
    stats.value = await dashboardApi.stats(30)
  } catch (error) {
    statsError.value = errorText(error, '学习数据加载失败')
  } finally {
    statsLoading.value = false
  }
}

onMounted(async () => {
  try {
    await userStore.ensureLoaded()
  } catch {
    // 路由守卫已处理未登录跳转；此处失败仅影响资料卡展示。
  }
  await Promise.allSettled([loadFavorites(), loadStats()])
})

/* ---------------- 交互 ---------------- */

/**
 * 后端 DELETE /favorites/{id} 实际按 question_id 匹配
 * （backend/app/services/review_service.py: remove_favorite(user_id, question_id)），
 * 而前端契约写的是「按收藏记录 id」。这里优先传 question_id 保证删除真实生效，
 * 缺失时退回收藏记录 id。
 */
async function removeFavorite(item: Favorite) {
  if (removingId.value !== null) return
  removingId.value = item.id
  const targetId = item.question_id ?? item.id
  try {
    const result = await dashboardApi.removeFavorite(targetId)
    favorites.value = favorites.value.filter((favorite) => favorite.id !== item.id)
    if (result.message === 'not found') {
      message.warning('收藏已不存在，已从列表移除')
    } else {
      message.success('已取消收藏')
    }
  } catch (error) {
    message.error(errorText(error, '取消收藏失败'))
  } finally {
    removingId.value = null
  }
}

function confirmLogout() {
  showLogout.value = false
  userStore.logout()
  message.success('已退出登录')
  void router.replace({ name: 'login' })
}

function goQuestionBank() {
  router.push({ name: 'question-bank' })
}

function goQuestion(qid: string | null | undefined) {
  if (!qid) {
    goQuestionBank()
    return
  }
  router.push({ name: 'question-detail', params: { qid } })
}

function onTabChange(value: string | number) {
  if (value === 'account' || value === 'favorites' || value === 'stats') activeTab.value = value
}
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="个人中心" subtitle="查看账号信息、收藏题目与学习数据" />

    <div class="grid grid-cols-1 gap-5 lg:grid-cols-[320px_minmax(0,1fr)]">
      <!-- 左侧资料卡 -->
      <DataCard class="h-fit min-w-0 p-6">
        <div class="flex flex-col items-center text-center">
          <NAvatar round :size="72" class="bg-brand text-2xl font-bold text-white">
            {{ initials }}
          </NAvatar>
          <p class="mt-3 break-all text-lg font-bold text-ink">{{ displayName }}</p>
          <p class="mt-1 break-all text-sm text-muted">{{ user?.email || '--' }}</p>
          <NTag class="mt-3" size="small" round :type="roleTagType">{{ roleLabel }}</NTag>
        </div>

        <dl class="mt-6 space-y-3 border-t border-border pt-4 text-sm">
          <div class="flex items-center justify-between gap-3">
            <dt class="text-muted">注册时间</dt>
            <dd class="text-ink">{{ createdAtLabel }}</dd>
          </div>
          <div class="flex items-center justify-between gap-3">
            <dt class="text-muted">账号状态</dt>
            <dd class="text-ink">{{ statusLabel }}</dd>
          </div>
          <div class="flex items-center justify-between gap-3">
            <dt class="text-muted">用户 ID</dt>
            <dd class="text-ink">{{ user?.id ?? '--' }}</dd>
          </div>
        </dl>
      </DataCard>

      <!-- 右侧页签 -->
      <DataCard class="min-w-0 p-5">
        <NTabs :value="activeTab" type="line" animated @update:value="onTabChange">
          <!-- 账号信息 -->
          <NTabPane name="account" tab="账号信息">
            <NDescriptions bordered :column="1" size="small" label-placement="left" class="mt-2">
              <NDescriptionsItem label="ID">{{ user?.id ?? '--' }}</NDescriptionsItem>
              <NDescriptionsItem label="邮箱">{{ user?.email || '--' }}</NDescriptionsItem>
              <NDescriptionsItem label="姓名">{{ user?.full_name || '未填写' }}</NDescriptionsItem>
              <NDescriptionsItem label="角色">{{ roleLabel }}</NDescriptionsItem>
              <NDescriptionsItem label="状态">{{ statusLabel }}</NDescriptionsItem>
              <NDescriptionsItem label="创建时间">{{ createdAtLabel }}</NDescriptionsItem>
            </NDescriptions>

            <div class="mt-5 flex flex-wrap items-center gap-3">
              <NButton secondary type="error" @click="showLogout = true">退出登录</NButton>
              <span class="text-xs text-muted">退出后需要重新登录才能查看学习数据</span>
            </div>
          </NTabPane>

          <!-- 我的收藏 -->
          <NTabPane name="favorites" tab="我的收藏">
            <LoadingState v-if="favoritesLoading" message="正在加载收藏…" />
            <ErrorState v-else-if="favoritesError" :message="favoritesError" @retry="loadFavorites" />
            <template v-else>
              <ul v-if="favorites.length > 0" class="mt-2 space-y-3">
                <li
                  v-for="item in favorites"
                  :key="item.id"
                  class="flex items-start justify-between gap-3 rounded border border-border p-3"
                >
                  <div class="min-w-0 flex-1">
                    <p
                      class="cursor-pointer text-sm leading-relaxed text-ink line-clamp-2 hover:text-brand"
                      @click="goQuestion(item.qid)"
                    >
                      {{ item.stem || '（题干缺失）' }}
                    </p>
                    <p class="mt-1 text-xs text-muted">
                      收藏于 {{ formatDate(item.created_at, 'YYYY-MM-DD HH:mm') || '--' }}
                    </p>
                  </div>
                  <NButton
                    size="tiny"
                    secondary
                    type="error"
                    :loading="removingId === item.id"
                    :disabled="removingId !== null"
                    @click="removeFavorite(item)"
                  >
                    取消收藏
                  </NButton>
                </li>
              </ul>
              <template v-else>
                <EmptyState message="还没有收藏题目" />
                <div class="flex justify-center">
                  <NButton size="small" type="primary" @click="goQuestionBank">去题库挑题</NButton>
                </div>
              </template>
            </template>
          </NTabPane>

          <!-- 学习数据 -->
          <NTabPane name="stats" tab="学习数据">
            <LoadingState v-if="statsLoading" message="正在加载学习数据…" />
            <ErrorState v-else-if="statsError" :message="statsError" @retry="loadStats" />
            <template v-else>
              <div class="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div class="rounded border border-border p-4">
                  <p class="text-xs text-muted">总答题</p>
                  <p class="mt-1 text-xl font-bold text-ink">{{ formatNumber(answeredTotal) }}</p>
                </div>
                <div class="rounded border border-border p-4">
                  <p class="text-xs text-muted">正确率</p>
                  <p class="mt-1 text-xl font-bold text-ink">{{ formatPercent(stats?.accuracy) }}</p>
                </div>
                <div class="rounded border border-border p-4">
                  <p class="text-xs text-muted">学习场次</p>
                  <p class="mt-1 text-xl font-bold text-ink">{{ formatNumber(sessionTotal) }}</p>
                </div>
              </div>
              <p class="mt-4 text-xs leading-relaxed text-muted">
                以上为近 30 天汇总，数据仅统计本人。
              </p>
            </template>
          </NTabPane>
        </NTabs>
      </DataCard>
    </div>

    <ConfirmDialog
      :show="showLogout"
      title="退出登录"
      content="退出后需要重新登录才能查看学习数据，确定退出吗？"
      @confirm="confirmLogout"
      @cancel="showLogout = false"
      @update:show="showLogout = $event"
    />
  </div>
</template>
