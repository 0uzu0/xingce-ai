<script setup lang="ts">
import { NLayout, NLayoutContent, NIcon } from 'naive-ui'
import { ShieldOutline } from '@vicons/ionicons5'
import AppHeader from '@/components/AppHeader.vue'

const navItems = [
  { label: '系统总览', path: '/admin', icon: 'grid' },
] as const
</script>

<template>
  <n-layout class="min-h-screen bg-canvas">
    <AppHeader />
    <div class="mx-auto flex w-full max-w-[1400px] min-w-0 px-0 sm:px-4 lg:px-6">
      <aside class="hidden w-52 shrink-0 border-r border-slate-200 py-6 pr-4 lg:block">
        <div class="mb-4 flex items-center gap-2 px-3 text-sm font-semibold text-ink">
          <n-icon size="18" class="text-brand"><ShieldOutline /></n-icon>
          管理导航
        </div>
        <router-link
          v-for="item in navItems"
          :key="item.path"
          :to="item.path"
          class="block truncate rounded-lg px-3 py-2 text-sm font-medium"
          :class="$route.path === item.path ? 'bg-blue-50 text-brand' : 'text-muted hover:bg-slate-100'"
        >
          {{ item.label }}
        </router-link>
      </aside>
      <n-layout-content class="min-w-0 flex-1 bg-transparent">
        <main class="min-w-0 p-4 pb-10 sm:p-6">
          <router-view />
        </main>
      </n-layout-content>
    </div>
  </n-layout>
</template>
