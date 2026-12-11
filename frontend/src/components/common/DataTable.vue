<script lang="ts">
export interface DataTableColumn {
  key: string
  title: string
  width?: number | string
}
</script>

<script setup lang="ts">
import { computed } from 'vue'
import { NDataTable, type DataTableColumns } from 'naive-ui'
import EmptyState from '@/components/common/EmptyState.vue'

type Row = Record<string, unknown>

const props = withDefaults(
  defineProps<{
    columns: DataTableColumn[]
    rows: Row[]
    loading?: boolean
    rowKey?: string
  }>(),
  { loading: false, rowKey: 'id' },
)

const emit = defineEmits<{ (e: 'row-click', row: Row): void }>()

const columns = computed<DataTableColumns<Row>>(() =>
  props.columns.map((col) => ({
    title: col.title,
    key: col.key,
    width: col.width,
    ellipsis: { tooltip: true },
  })),
)

const rowKeyFn = (row: Row) => String(row[props.rowKey] ?? '')

const rowProps = (row: Row) => ({
  style: 'cursor: pointer',
  onClick: () => emit('row-click', row),
})
</script>

<template>
  <div class="min-w-0">
    <n-data-table
      v-if="rows.length > 0 || loading"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :row-key="rowKeyFn"
      :row-props="rowProps"
      :bordered="false"
      size="small"
    />
    <EmptyState v-else message="暂无数据" />
  </div>
</template>
