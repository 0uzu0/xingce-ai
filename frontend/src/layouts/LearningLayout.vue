<script setup lang="ts">
import { computed } from 'vue'
import { NLayout, NLayoutContent } from 'naive-ui'
import AppHeader from '@/components/AppHeader.vue'
import SideNav from '@/components/SideNav.vue'

const navItems = [
  { label: '学习概览', path: '/', icon: 'grid' },
  { label: '题库', path: '/questions', icon: 'book' },
  { label: '专项练习', path: '/practice', icon: 'create' },
  { label: '模考中心', path: '/exams', icon: 'document' },
  { label: '错题本', path: '/wrong', icon: 'alert' },
  { label: '知识中心', path: '/knowledge', icon: 'bulb' },
  { label: 'AI 辅导', path: '/ai', icon: 'chat' },
  { label: '学习统计', path: '/statistics', icon: 'bar' },
  { label: '个人中心', path: '/profile', icon: 'person' },
] as const

const currentYear = computed(() => new Date().getFullYear())
</script>

<template>
  <n-layout class="min-h-screen bg-canvas">
    <AppHeader />
    <div class="mx-auto flex w-full max-w-[1600px] min-w-0 gap-0 px-0 sm:px-4 lg:px-6">
      <SideNav :items="navItems" />
      <n-layout-content class="min-w-0 flex-1 bg-transparent">
        <main class="min-w-0 p-4 pb-10 sm:p-6">
          <router-view />
        </main>
        <footer class="px-4 pb-6 text-center text-xs text-slate-400 sm:px-6">
          © {{ currentYear }} 行测智学 · 数据均来自服务端
        </footer>
      </n-layout-content>
    </div>
  </n-layout>
</template>
