<script setup lang="ts">
import { computed, h, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  NButton,
  NIcon,
  NLayout,
  NLayoutContent,
  NMenu,
  type MenuOption,
} from 'naive-ui'
import {
  BookOutline,
  BulbOutline,
  ChatboxOutline,
  DocumentTextOutline,
  FlaskOutline,
  GridOutline,
  HardwareChipOutline,
  ServerOutline,
  SettingsOutline,
  ShieldCheckmarkOutline,
  SyncOutline,
  TimeOutline,
} from '@vicons/ionicons5'

const route = useRoute()
const router = useRouter()

function renderIcon(icon: Component) {
  return () => h(NIcon, null, { default: () => h(icon) })
}

const menuOptions: MenuOption[] = [
  { label: '仪表盘', key: 'admin-dashboard', icon: renderIcon(GridOutline) },
  { label: '仓库管理', key: 'admin-repositories', icon: renderIcon(ServerOutline) },
  { label: '题库管理', key: 'admin-questions', icon: renderIcon(BookOutline) },
  { label: '题库同步', key: 'admin-sync', icon: renderIcon(SyncOutline) },
  { label: '更新历史', key: 'admin-history', icon: renderIcon(TimeOutline) },
  { label: '蒸馏任务', key: 'admin-distillation', icon: renderIcon(FlaskOutline) },
  { label: '考点管理', key: 'admin-knowledge', icon: renderIcon(BulbOutline) },
  { label: '知识卡审核', key: 'admin-cards', icon: renderIcon(ShieldCheckmarkOutline) },
  { label: '模型管理', key: 'admin-models', icon: renderIcon(HardwareChipOutline) },
  { label: 'Prompt 管理', key: 'admin-prompts', icon: renderIcon(ChatboxOutline) },
  { label: '日志', key: 'admin-logs', icon: renderIcon(DocumentTextOutline) },
  { label: '设置', key: 'admin-settings', icon: renderIcon(SettingsOutline) },
]

const activeKey = computed(() => (typeof route.name === 'string' ? route.name : ''))

function onMenuUpdate(key: string) {
  router.push({ name: key })
}

function backToUser() {
  router.push({ name: 'dashboard' })
}
</script>

<template>
  <div class="flex min-h-screen bg-canvas">
    <!-- Dark admin sidebar -->
    <aside
      class="sticky top-0 hidden h-screen w-[230px] shrink-0 flex-col border-r border-slate-700 md:flex"
      style="background: #1E293B"
    >
      <div class="flex items-center gap-2 px-4 py-4">
        <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm text-sm font-bold text-white" style="background: var(--color-primary)">
          <n-icon :component="GridOutline" size="16" />
        </span>
        <div class="min-w-0">
          <p class="truncate text-sm font-bold text-white">行测智学</p>
          <p class="text-xs text-slate-400">管理后台</p>
        </div>
      </div>
      <div class="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        <n-menu
          inverted
          :value="activeKey"
          :options="menuOptions"
          :indent="18"
          @update:value="onMenuUpdate"
        />
      </div>
    </aside>

    <!-- Right column -->
    <div class="flex min-w-0 flex-1 flex-col">
      <header class="sticky top-0 z-30 flex h-16 w-full shrink-0 items-center justify-between border-b border-border bg-card px-4 sm:px-6">
        <h1 class="truncate text-base font-semibold text-ink">管理后台</h1>
        <n-button size="small" secondary type="primary" @click="backToUser">
          <template #icon>
            <n-icon :component="GridOutline" />
          </template>
          返回学习端
        </n-button>
      </header>

      <!-- Mobile admin menu -->
      <nav class="flex flex-wrap gap-2 border-b border-border bg-card px-4 py-3 md:hidden">
        <button
          v-for="item in menuOptions"
          :key="item.key"
          class="rounded-sm px-3 py-1.5 text-xs font-medium"
          :class="activeKey === item.key ? 'text-white' : 'bg-slate-100 text-muted'"
          :style="activeKey === item.key ? { background: 'var(--color-primary)' } : undefined"
          @click="onMenuUpdate(String(item.key))"
        >
          {{ item.label }}
        </button>
      </nav>

      <n-layout-content class="min-w-0 flex-1 bg-transparent" :native-scrollbar="false">
        <main class="mx-auto w-full max-w-[1440px] px-4 py-6 sm:px-6">
          <router-view />
        </main>
      </n-layout-content>
    </div>
  </div>
</template>
