<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { NDrawer, NDrawerContent, NLayout, NLayoutSider, NButton, NIcon } from 'naive-ui'
import { MenuOutline } from '@vicons/ionicons5'
import AppSidebar from '@/components/common/AppSidebar.vue'
import AppHeader from '@/components/common/AppHeader.vue'
import PageContainer from '@/components/common/PageContainer.vue'

const collapsed = ref(false)
const mobileOpen = ref(false)
const isMobile = ref(false)

let mq: MediaQueryList | null = null

function onMqChange(event: MediaQueryList | MediaQueryListEvent) {
  isMobile.value = event.matches
  if (isMobile.value) mobileOpen.value = false
}

onMounted(() => {
  mq = window.matchMedia('(max-width: 767px)')
  isMobile.value = mq.matches
  mq.addEventListener('change', onMqChange)
})

onBeforeUnmount(() => {
  mq?.removeEventListener('change', onMqChange)
})

function closeMobileDrawer() {
  mobileOpen.value = false
}

function onLogout() {
  // token 已在 AppHeader 内清除；此处仅作为后续钩子（如跳转/提示）预留。
}
</script>

<template>
  <n-layout class="min-h-screen bg-canvas" has-sider>
    <!-- Desktop sidebar (>=768px): fixed 230px, collapsible -->
    <n-layout-sider
      v-if="!isMobile"
      class="user-sider"
      :collapsed="collapsed"
      :collapsed-width="64"
      :width="230"
      collapse-mode="width"
      show-trigger="bar"
      bordered
      :native-scrollbar="false"
      content-style="padding: 0; height: 100%;"
      position="static"
      style="height: 100vh; position: sticky; top: 0"
      @update:collapsed="collapsed = $event"
    >
      <AppSidebar :collapsed="collapsed" />
    </n-layout-sider>

    <!-- Right column: 64px header + page content -->
    <div class="flex min-w-0 flex-1 flex-col">
      <div class="sticky top-0 z-30">
        <div class="flex items-center gap-2 bg-card px-3 pt-2 md:hidden">
          <n-button size="small" quaternary aria-label="打开菜单" @click="mobileOpen = true">
            <template #icon>
              <n-icon :component="MenuOutline" />
            </template>
          </n-button>
        </div>
        <AppHeader @logout="onLogout" />
      </div>

      <main class="min-w-0 flex-1">
        <PageContainer>
          <router-view />
        </PageContainer>
      </main>
    </div>

    <!-- Mobile sidebar (<768px): drawer -->
    <n-drawer v-model:show="mobileOpen" placement="left" :width="230">
      <n-drawer-content :body-content-style="{ padding: '0' }" :header-style="{ display: 'none' }" :footer-style="{ display: 'none' }">
        <AppSidebar @click="closeMobileDrawer" />
      </n-drawer-content>
    </n-drawer>
  </n-layout>
</template>
