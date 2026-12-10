import { onBeforeUnmount, onMounted, ref, shallowRef, watch, type Ref } from 'vue'
import * as echarts from 'echarts/core'
import { BarChart, LineChart, PieChart } from 'echarts/charts'
import {
  GridComponent,
  LegendComponent,
  TitleComponent,
  TooltipComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([BarChart, LineChart, PieChart, GridComponent, LegendComponent, TitleComponent, TooltipComponent, CanvasRenderer])

/** Mounts an ECharts instance on a ref element and keeps it responsive. */
export function useChart(el: Ref<HTMLElement | null>, option: () => echarts.EChartsCoreOption) {
  const instance = shallowRef<echarts.ECharts | null>(null)
  const observer = ref<ResizeObserver | null>(null)

  const render = () => {
    if (el.value) {
      if (!instance.value) instance.value = echarts.init(el.value)
      instance.value.setOption(option(), true)
    }
  }

  onMounted(() => {
    render()
    if (el.value) {
      observer.value = new ResizeObserver(() => instance.value?.resize())
      observer.value.observe(el.value)
    }
  })

  watch(option, render, { deep: true })

  onBeforeUnmount(() => {
    observer.value?.disconnect()
    instance.value?.dispose()
  })

  return { instance, render }
}
