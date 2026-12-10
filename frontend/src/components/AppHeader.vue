<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NIcon } from 'naive-ui'
import {
  BookOutline,
  StatsChartOutline,
  PeopleOutline,
  MenuOutline,
  CloseOutline,
} from '@vicons/ionicons5'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const mobileOpen = ref(false)

const admin = computed(() => route.path.startsWith('/admin'))
const isActive = (path: string) => route.path === path || path !== '/' && route.path.startsWith(path)

function toggleMobile() {
  mobileOpen.value = !mobileOpen.value
}

function go(path: string) {
  router.push(path)
  mobileOpen.value = false
}

function logout() {
  userStore.logout()
  router.push('/')
}
</script>

<template>
  <header class="sticky top-0 z-30 flex h-16 w-full items-center justify-between border-b border-slate-200 bg-white px-4 sm:px-6">
    <div class="flex min-w-0 items-center gap-3">
      <button
        class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-600 hover:bg-slate-100 lg:hidden"
        :aria-label="mobileOpen ? '关闭菜单' : '打开菜单'"
        @click="toggleMobile"
      >
        <n-icon size="20"><CloseOutline v-if="mobileOpen" /><MenuOutline v-else /></n-icon>
      </button>
      <button class="flex min-w-0 items-center gap-2" @click="go(admin ? '/admin' : '/')">
        <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-brand text-white">
          <n-icon size="20"><StatsChartOutline /></n-icon>
        </span>
        <span class="truncate text-base font-bold text-ink sm:text-lg">行测智学</span>
        <span v-if="admin" class="hidden rounded bg-blue-50 px-2 py-0.5 text-xs font-medium text-brand sm:inline">管理后台</span>
      </button>
    </div>

    <nav class="hidden items-center gap-1 md:flex">
      <template v-if="!admin">
        <n-button text type="primary" @click="go('/questions')">题库</n-button>
        <n-button text type="primary" @click="go('/practice')">练习</n-button>
        <n-button text type="primary" @click="go('/exams')">模考</n-button>
        <n-button text type="primary" @click="go('/statistics')">统计</n-button>
      </template>
      <template v-else>
        <n-button text type="primary" @click="go('/admin')">总览</n-button>
      </template>
    </nav>

    <div class="flex shrink-0 items-center gap-2">
      <template v-if="admin">
        <n-button size="small" secondary @click="go('/')">返回学习端</n-button>
      </template>
      <template v-else-if="userStore.isAuthenticated">
        <n-button size="small" secondary @click="go('/profile')">{{ userStore.displayName }}</n-button>
        <n-button size="small" quaternary @click="logout">退出</n-button>
      </template>
      <template v-else>
        <n-button size="small" type="primary" @click="go('/profile')">
          <template #icon><n-icon><PeopleOutline /></n-icon></template>
          登录
        </n-button>
      </template>
    </div>
  </header>

  <div v-if="mobileOpen" class="fixed inset-x-0 top-16 z-20 border-b border-slate-200 bg-white p-3 shadow-sm lg:hidden">
    <div class="grid grid-cols-2 gap-2 sm:grid-cols-3">
      <n-button v-for="item in (admin ? [{ label: '管理总览', path: '/admin' }] : [
        { label: '学习概览', path: '/' },
        { label: '题库', path: '/questions' },
        { label: '专项练习', path: '/practice' },
        { label: '模考中心', path: '/exams' },
        { label: '错题本', path: '/wrong' },
        { label: '知识中心', path: '/knowledge' },
        { label: 'AI 辅导', path: '/ai' },
        { label: '学习统计', path: '/statistics' },
        { label: '个人中心', path: '/profile' },
      ])" :key="item.path" :type="isActive(item.path) ? 'primary' : 'default'" tertiary @click="go(item.path)">
        {{ item.label }}
      </n-button>
    </div>
  </div>
</template>
