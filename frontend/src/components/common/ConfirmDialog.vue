<script setup lang="ts">
import { computed } from 'vue'
import { NModal } from 'naive-ui'

const props = withDefaults(
  defineProps<{
    show: boolean
    title: string
    content: string
    loading?: boolean
  }>(),
  { loading: false },
)

const emit = defineEmits<{
  (e: 'confirm'): void
  (e: 'cancel'): void
  (e: 'update:show', value: boolean): void
}>()

const shown = computed({
  get: () => props.show,
  set: (value: boolean) => {
    emit('update:show', value)
    if (!value) emit('cancel')
  },
})

function onConfirm() {
  emit('confirm')
}

function onCancel() {
  emit('cancel')
  emit('update:show', false)
}
</script>

<template>
  <n-modal
    v-model:show="shown"
    preset="dialog"
    type="warning"
    :title="title"
    :content="content"
    :positive-text="'确认'"
    :negative-text="'取消'"
    :loading="loading"
    :mask-closable="!loading"
    :closable="!loading"
    @positive-click="onConfirm"
    @negative-click="onCancel"
  />
</template>
