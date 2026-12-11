<script setup lang="ts">
import { computed, h, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NIcon, NMenu, NTooltip, type MenuOption } from 'naive-ui'
import {
  GridOutline,
  BookOutline,
  CreateOutline,
  DocumentTextOutline,
  BulbOutline,
  AlertCircleOutline,
  StarOutline,
  ChatbubbleOutline,
  BarChartOutline,
  PersonOutline,
  ShieldOutline,
} from '@vicons/ionicons5'

const props = withDefaults(
  defineProps<{
    collapsed?: boolean
    /** Force-show the admin entry even if the stored token does not declare admin. */
    adminMode?: boolean
  }>(),
  { collapsed: false, adminMode: false },
)

const route = useRoute()
const router = useRouter()

function renderIcon(icon: Component) {
  return () => h(NIcon, null, { default: () => h(icon) })
}

const menuOptions: MenuOption[] = [
  { label: '学习首页', key: 'dashboard', icon: renderIcon(GridOutline) },
  { label: '题库中心', key: 'question-bank', icon: renderIcon(BookOutline) },
  { label: '模拟考试', key: 'exam-config', icon: renderIcon(CreateOutline) },
  { label: '训练计划', key: 'training-plan', icon: renderIcon(BulbOutline) },
  { label: 'AI 生成题', key: 'training-generate', icon: renderIcon(ChatbubbleOutline) },
  { label: '知识库', key: 'knowledge', icon: renderIcon(BulbOutline) },
  { label: '错题本', key: 'wrong-book', icon: renderIcon(AlertCircleOutline) },
  { label: '收藏夹', key: 'favorites', icon: renderIcon(StarOutline) },
  { label: 'AI 助手', key: 'ai-assistant', icon: renderIcon(ChatbubbleOutline) },
  { label: '学习统计', key: 'statistics', icon: renderIcon(BarChartOutline) },
  { label: '个人中心', key: 'profile', icon: renderIcon(PersonOutline) },
]

const activeKey = computed(() => (typeof route.name === 'string' ? route.name : ''))

function onMenuUpdate(key: string) {
  router.push({ name: key })
}

/**
 * TODO: backend auth currently stores only an opaque/JWT token in localStorage
 * under `xingce_token`; there is no dedicated user cache. Best-effort: if the
 * token looks like a JWT, decode its payload and read `role`. Callers can also
 * force the entry with the `admin-mode` prop.
 */
const storedAdmin = computed(() => {
  try {
    const token = localStorage.getItem('xingce_token')
    if (!token) return false
    const parts = token.split('.')
    if (parts.length !== 2 && parts.length !== 3) return false
    const payload = parts.length === 3 ? parts[1] : parts[0]
    const json = decodeURIComponent(
      atob(payload.replace(/-/g, '+').replace(/_/g, '/'))
        .split('')
        .map((c) => '%' + c.charCodeAt(0).toString(16).padStart(2, '0'))
        .join(''),
    )
    const parsed: unknown = JSON.parse(json)
    if (parsed && typeof parsed === 'object' && 'role' in parsed) {
      return (parsed as { role?: unknown }).role === 'admin'
    }
    return false
  } catch {
    return false
  }
})

const showAdminEntry = computed(() => props.adminMode || storedAdmin.value)

function goAdmin() {
  router.push({ name: 'admin-dashboard' })
}
</script>

<template>
  <aside
    class="flex h-full flex-col border-r border-border bg-card transition-[width] duration-200"
    :style="{ width: props.collapsed ? '64px' : '230px' }"
  >
    <div class="flex items-center gap-2 px-4 py-4">
      <span
        class="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm text-sm font-bold text-white"
        :style="{ background: 'var(--color-primary)' }"
      >行</span>
      <span v-if="!props.collapsed" class="truncate text-base font-bold text-ink">行测智学</span>
    </div>

    <div class="min-h-0 flex-1 overflow-y-auto px-2 pb-2">
      <n-menu
        :value="activeKey"
        :options="menuOptions"
        :collapsed="props.collapsed"
        :collapsed-width="64"
        :collapsed-icon-size="20"
        :indent="18"
        @update:value="onMenuUpdate"
      />
    </div>

    <div v-if="showAdminEntry" class="border-t border-border p-2">
      <button
        v-if="!props.collapsed"
        class="flex w-full items-center gap-2 rounded-sm px-3 py-2 text-sm font-medium text-muted transition-colors hover:bg-slate-50 hover:text-ink"
        @click="goAdmin"
      >
        <n-icon :component="ShieldOutline" size="18" />
        管理后台
      </button>
      <n-tooltip v-else trigger="hover" placement="right">
        <template #trigger>
          <button
            class="flex w-full items-center justify-center rounded-sm py-2 text-muted transition-colors hover:bg-slate-50 hover:text-ink"
            aria-label="管理后台"
            @click="goAdmin"
          >
            <n-icon :component="ShieldOutline" size="18" />
          </button>
        </template>
        管理后台
      </n-tooltip>
    </div>
  </aside>
</template>
