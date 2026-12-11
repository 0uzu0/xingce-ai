<script setup lang="ts">
import { NButton, NResult } from 'naive-ui'
import { useRouter } from 'vue-router'

const router = useRouter()

function goHome() {
  router.replace({ name: 'dashboard' })
}
</script>

<template>
  <div class="flex min-h-screen items-center justify-center bg-canvas px-4">
    <div class="w-full max-w-lg rounded-lg border border-border bg-card p-6 shadow-card sm:p-10">
      <NResult status="404" title="页面不存在" description="你访问的地址可能已被移动或删除，返回首页继续学习吧。">
        <template #footer>
          <NButton type="primary" @click="goHome">返回首页</NButton>
        </template>
      </NResult>
    </div>
  </div>
</template>
