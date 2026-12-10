<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NIcon, NTooltip } from 'naive-ui'
import {
  GridOutline,
  BookOutline,
  CreateOutline,
  DocumentTextOutline,
  AlertCircleOutline,
  BulbOutline,
  ChatbubbleOutline,
  BarChartOutline,
  PersonOutline,
} from '@vicons/ionicons5'

interface NavItem {
  label: string
  path: string
  icon: string
}

const props = defineProps<{ items: readonly NavItem[] }>()

const route = useRoute()
const router = useRouter()
const collapsed = ref(false)

const iconMap: Record<string, typeof GridOutline> = {
  grid: GridOutline,
  book: BookOutline,
  create: CreateOutline,
  document: DocumentTextOutline,
  alert: AlertCircleOutline,
  bulb: BulbOutline,
  chat: ChatbubbleOutline,
  bar: BarChartOutline,
  person: PersonOutline,
}

const widthClass = computed(() => (collapsed.value ? 'w-16' : 'w-52'))

function isActive(path: string) {
  return path === '/' ? route.path === '/' : route.path === path || route.path.startsWith(`${path}/`)
}

function go(path: string) {
  router.push(path)
}
</script>

<template>
  <aside
    class="sticky top-16 hidden h-[calc(100vh-4rem)] shrink-0 border-r border-slate-200 bg-white py-5 transition-all duration-200 lg:block"
    :class="widthClass"
  >
    <button
      class="mb-4 flex w-full items-center justify-center text-xs text-slate-400 hover:text-brand"
      :aria-label="collapsed ? '展开侧栏' : '收起侧栏'"
      @click="collapsed = !collapsed"
    >
      {{ collapsed ? '»' : '« 收起' }}
    </button>
    <nav class="flex flex-col gap-1 px-2">
      <n-tooltip v-for="item in props.items" :key="item.path" :show="collapsed ? undefined : false" trigger="hover" placement="right">
        <template #trigger>
          <button
            class="flex min-w-0 items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm font-medium transition-colors"
            :class="[
              isActive(item.path) ? 'bg-blue-50 text-brand' : 'text-muted hover:bg-slate-50 hover:text-ink',
              collapsed ? 'justify-center px-0' : '',
            ]"
            @click="go(item.path)"
          >
            <n-icon class="shrink-0" size="19"><component :is="iconMap[item.icon] || GridOutline" /></n-icon>
            <span v-if="!collapsed" class="truncate">{{ item.label }}</span>
          </button>
        </template>
        {{ item.label }}
      </n-tooltip>
    </nav>
  </aside>
</template>
