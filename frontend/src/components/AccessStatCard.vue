<template>
  <div class="access-stat-card" :style="{ '--accent': color }">
    <div class="kpi-icon">
      <slot name="icon" />
    </div>
    <div class="kpi-body">
      <div class="kpi-label">{{ label }}</div>
      <div class="kpi-value">
        {{ value }}<span v-if="suffix" class="kpi-suffix">{{ suffix }}</span>
      </div>
      <div v-if="delta" class="kpi-delta" :class="`is-${delta.direction}`">
        <span class="kpi-arrow">{{ arrow }}</span>
        <span class="kpi-delta-value">{{ delta.text }}</span>
        <span v-if="deltaLabel" class="kpi-delta-label">{{ deltaLabel }}</span>
      </div>
    </div>
    <svg v-if="sparkPoints" class="kpi-spark" viewBox="0 0 120 40" preserveAspectRatio="none" aria-hidden="true">
      <polyline
        :points="sparkPoints"
        fill="none"
        :stroke="color"
        stroke-width="2"
        stroke-linejoin="round"
        stroke-linecap="round"
      />
    </svg>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  label: { type: String, default: '' },
  value: { type: [String, Number], default: 0 },
  suffix: { type: String, default: '' },
  color: { type: String, default: '#409EFF' },
  delta: { type: Object, default: () => null },
  deltaLabel: { type: String, default: '较上一周期' },
  trend: { type: Array, default: () => [] }
})

const arrow = computed(() => {
  if (!props.delta) return ''
  if (props.delta.direction === 'up') return '↑'
  if (props.delta.direction === 'down') return '↓'
  return '—'
})

const sparkPoints = computed(() => {
  const values = (props.trend || []).map(value => Number(value) || 0)
  if (values.length < 2) return ''
  const max = Math.max(...values)
  const min = Math.min(...values)
  const span = max - min || 1
  return values
    .map((value, index) => {
      const x = (index / (values.length - 1)) * 120
      const y = 38 - ((value - min) / span) * 34
      return `${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(' ')
})
</script>

<style scoped>
.access-stat-card {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 14px;
  min-height: 104px;
  padding: 20px 22px;
  border-radius: 14px;
  background: #fff;
  box-shadow: 0 6px 20px rgba(31, 74, 138, 0.08);
  overflow: hidden;
}
.kpi-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  border-radius: 12px;
  font-size: 22px;
  color: var(--accent);
  background: color-mix(in srgb, var(--accent) 14%, #fff);
  flex-shrink: 0;
}
.kpi-body {
  flex: 1;
  min-width: 0;
  z-index: 1;
}
.kpi-label {
  font-size: 13px;
  color: #8492a6;
  margin-bottom: 6px;
}
.kpi-value {
  font-size: 26px;
  font-weight: 700;
  line-height: 1.15;
  color: #1f2d3d;
  white-space: nowrap;
}
.kpi-suffix {
  font-size: 13px;
  font-weight: 400;
  margin-left: 3px;
  color: #606266;
}
.kpi-delta {
  display: flex;
  align-items: center;
  gap: 3px;
  margin-top: 8px;
  font-size: 12px;
}
.kpi-delta.is-up {
  color: #67c23a;
}
.kpi-delta.is-down {
  color: #f56c6c;
}
.kpi-delta.is-flat {
  color: #909399;
}
.kpi-arrow {
  font-weight: 700;
}
.kpi-delta-label {
  color: #a8abb2;
  margin-left: 4px;
}
.kpi-spark {
  position: absolute;
  right: 16px;
  bottom: 12px;
  width: 110px;
  height: 38px;
  opacity: 0.7;
  pointer-events: none;
}
@media (max-width: 560px) {
  .kpi-spark {
    display: none;
  }
}
</style>
