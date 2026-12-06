<template>
  <div ref="chartRef" class="echart-container" :style="{ width, height }"></div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, watch, nextTick } from 'vue'
import echarts from '@/utils/echarts'

const props = defineProps({
  options: { type: Object, required: true },
  width: { type: String, default: '100%' },
  height: { type: String, default: '400px' },
  autoResize: { type: Boolean, default: true },
  clickable: { type: Boolean, default: true },
  trackKey: { type: String, default: '' },
  trackLabel: { type: String, default: '' }
})

const emit = defineEmits(['click', 'dblclick'])

const chartRef = ref(null)
let chartInstance = null
let resizeObserver = null

const CLICK_SLOP = 8
let lastZrClick = null
let downPos = null

function onZrClick(params) {
  lastZrClick = { time: Date.now(), params }
}

function onPointerDown(e) {
  lastZrClick = null
  if (e.button !== 0) return
  downPos = { x: e.clientX, y: e.clientY }
}

function chartFallbackLabel() {
  const card = chartRef.value?.closest('.el-card')
  const header = card?.querySelector('.el-card__header')
  const text = String(header?.textContent || '').replace(/\s+/g, ' ').trim()
  if (text) return text
  return String(props.options?.title?.text || '')
}

function dispatchTrack(params) {
  if (!params || !params.componentType) return
  const key = props.trackKey || props.options?.title?.text || chartFallbackLabel() || 'chart'
  const label = props.trackLabel || chartFallbackLabel() || String(props.options?.title?.text || '图表')
  const seriesName = params.seriesName || ''
  const pointName = params.name || ''
  const eventKey = `chart:${String(key)}${seriesName ? `:${seriesName}` : ''}`
  const eventLabel = String(label) + (pointName ? `-${pointName}` : '')
  const value = params.value
  const eventContext = {
    seriesName: seriesName || null,
    name: pointName || null,
    dataIndex: params.dataIndex ?? null,
    componentType: params.componentType || null,
    value: value && typeof value === 'object' ? value : value ?? null
  }
  try {
    window.dispatchEvent(new CustomEvent('app:track-click', {
      detail: { eventKey, eventLabel, eventContext, eventType: 'chart' }
    }))
  } catch {
    // ignore
  }
}

function onNativeClick(e) {
  if (!downPos) return
  const dist = Math.hypot(e.clientX - downPos.x, e.clientY - downPos.y)
  downPos = null
  if (dist > CLICK_SLOP) return
  if (lastZrClick && Date.now() - lastZrClick.time <= 150) {
    const params = lastZrClick.params
    emit('click', params)
    dispatchTrack(params)
    lastZrClick = null
  } else {
    emit('click', { componentType: null, offsetX: e.offsetX, offsetY: e.offsetY })
  }
}

function withTooltipLayer(options) {
  if (!options?.tooltip) return options
  const apply = tooltip => ({
    ...tooltip,
    confine: false,
    appendToBody: true,
    extraCssText: tooltip.extraCssText
      ? `${tooltip.extraCssText.replace(/;?\s*$/, ';')} z-index: 99999;`
      : 'z-index: 99999;'
  })
  return {
    ...options,
    tooltip: Array.isArray(options.tooltip) ? options.tooltip.map(apply) : apply(options.tooltip)
  }
}

function initChart() {
  if (!chartRef.value) return
  chartInstance = echarts.init(chartRef.value)
  chartInstance.setOption(withTooltipLayer(props.options), true)

  if (props.clickable) {
    chartInstance.on('click', onZrClick)
    chartInstance.on('dblclick', (params) => emit('dblclick', params))
    chartRef.value.addEventListener('pointerdown', onPointerDown)
    chartRef.value.addEventListener('click', onNativeClick)
  }
}

function resize() {
  if (chartInstance && chartRef.value) {
    const w = chartRef.value.offsetWidth
    if (w > 0) {
      chartInstance.resize()
    }
  }
}

function startResizeObserver() {
  if (typeof ResizeObserver === 'undefined' || !chartRef.value) return
  resizeObserver = new ResizeObserver(() => {
    if (chartRef.value && chartRef.value.offsetWidth > 0) {
      resize()
    }
  })
  resizeObserver.observe(chartRef.value)
}

onMounted(() => {
  nextTick(() => {
    initChart()
    if (props.autoResize) {
      window.addEventListener('resize', resize)
      startResizeObserver()
    }
  })
})

onUnmounted(() => {
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
  if (chartRef.value) {
    chartRef.value.removeEventListener('pointerdown', onPointerDown)
    chartRef.value.removeEventListener('click', onNativeClick)
  }
  chartInstance?.dispose()
  window.removeEventListener('resize', resize)
})

watch(() => props.options, (newOptions) => {
  chartInstance?.setOption(withTooltipLayer(newOptions), true)
}, { deep: true })

defineExpose({
  resize,
  getInstance: () => chartInstance
})
</script>

<style scoped>
.echart-container {
  min-height: 300px;
}
</style>