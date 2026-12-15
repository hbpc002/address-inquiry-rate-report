import { resolvePageTitle } from '../router'

export function pageDisplayName(row = {}) {
  return (
    resolvePageTitle({ pageKey: row.page_key, pagePath: row.page_path }) ||
    row.page_title ||
    row.page_key ||
    '-'
  )
}

export function eventPathLabel(item = {}) {
  return [
    pageDisplayName(item),
    item.tab_title || item.tab_key,
    item.event_label || item.event_key
  ]
    .filter(Boolean)
    .join(' / ')
}

export function toggleFilterValue(current, next) {
  if (next === undefined || next === null || next === '') return ''
  return String(current ?? '') === String(next) ? '' : next
}

export function formatDelta(current, previous) {
  if (previous === undefined || previous === null) return null
  const cur = Number(current) || 0
  const prev = Number(previous) || 0
  if (prev === 0) {
    if (cur === 0) return { pct: 0, direction: 'flat', text: '0%' }
    return { pct: null, direction: 'up', text: '新增' }
  }
  const pct = ((cur - prev) / prev) * 100
  const direction = pct > 0 ? 'up' : pct < 0 ? 'down' : 'flat'
  const sign = pct > 0 ? '+' : ''
  return { pct, direction, text: `${sign}${pct.toFixed(1)}%` }
}

export function formatBucketLabel(bucket, granularity = 'day') {
  const text = String(bucket || '')
  if (granularity === 'day') return text.slice(5, 10)
  return text.slice(5, 16)
}

export function buildSparklineOption(values = [], color = '#409EFF') {
  const data = values.map(value => Number(value) || 0)
  return {
    grid: { left: 0, right: 0, top: 2, bottom: 2 },
    xAxis: { type: 'category', show: false, boundaryGap: false, data: data.map((_, index) => index) },
    yAxis: { type: 'value', show: false },
    series: [{
      type: 'line',
      smooth: true,
      showSymbol: false,
      data,
      lineStyle: { width: 2, color },
      areaStyle: { color, opacity: 0.12 }
    }]
  }
}

export function buildTrendOption(trend = [], granularity = 'day') {
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 40, right: 24, top: 24, bottom: 32 },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: trend.map(item => formatBucketLabel(item.bucket, granularity))
    },
    yAxis: { type: 'value' },
    series: [{
      type: 'line',
      smooth: true,
      showSymbol: true,
      symbolSize: 5,
      data: trend.map(item => item.visits),
      lineStyle: { width: 2, color: '#409EFF' },
      itemStyle: { color: '#409EFF' },
      areaStyle: { opacity: 0.15 }
    }]
  }
}

export function buildDonutOption(rows = [], {
  nameKey = 'name',
  valueKey = 'value',
  centerLabel = '',
  centerValue = 0
} = {}) {
  const data = rows.map(row => ({
    name: row[nameKey],
    value: Number(row[valueKey]) || 0
  }))
  const total = centerValue || data.reduce((sum, item) => sum + item.value, 0)
  return {
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: { orient: 'vertical', right: 0, top: 'middle' },
    title: {
      text: String(total),
      subtext: centerLabel,
      left: '34%',
      top: '40%',
      textAlign: 'center',
      textStyle: { fontSize: 22, fontWeight: 600 },
      subtextStyle: { fontSize: 12, color: '#909399' }
    },
    series: [{
      type: 'pie',
      radius: ['55%', '78%'],
      center: ['35%', '50%'],
      avoidLabelOverlap: true,
      label: { show: false },
      data
    }]
  }
}

const HEATMAP_METRICS = {
  visits: { field: 'visits', label: '访问次数', unit: '次' },
  duration: { field: 'duration_seconds', label: '停留时长', unit: '' },
  users: { field: 'unique_users', label: '访问人数', unit: '人' }
}

function formatHeatmapValue(value, metric) {
  const number = Number(value) || 0
  if (metric === 'duration') {
    const total = Math.max(0, Math.round(number))
    if (total < 60) return `${total} 秒`
    const minutes = Math.floor(total / 60)
    if (minutes < 60) return `${minutes} 分 ${total % 60} 秒`
    return `${Math.floor(minutes / 60)} 小时 ${minutes % 60} 分`
  }
  return `${number} ${HEATMAP_METRICS[metric]?.unit || ''}`.trim()
}

function heatmapBucketLabel(bucket, granularity) {
  const text = String(bucket || '')
  if (granularity === 'day') return text.slice(5, 10)
  return text.slice(5, 16).replace('T', ' ')
}

export function buildHeatmapOption(rows = [], { dimension = 'page', metric = 'visits', granularity = 'hour' } = {}) {
  const conf = HEATMAP_METRICS[metric] || HEATMAP_METRICS.visits
  const entryKey = row => (dimension === 'user' ? `u:${row.user_id}` : `p:${row.page_key}||${row.tab_key || ''}`)
  const entryLabel = row => {
    if (dimension === 'user') return row.display_name || row.username || '未知人员'
    const page = pageDisplayName(row)
    return row.tab_title ? `${page} / ${row.tab_title}` : page
  }

  const buckets = Array.from(new Set(rows.map(row => row.bucket))).sort()
  const entries = new Map()
  const totals = new Map()
  for (const row of rows) {
    const key = entryKey(row)
    const value = Number(row[conf.field]) || 0
    totals.set(key, (totals.get(key) || 0) + value)
    if (!entries.has(key)) {
      entries.set(key, {
        key,
        label: entryLabel(row),
        page_key: row.page_key,
        tab_key: row.tab_key,
        user_id: row.user_id
      })
    }
  }

  const topEntries = Array.from(entries.values())
    .sort((a, b) => (totals.get(b.key) || 0) - (totals.get(a.key) || 0))
    .slice(0, 12)
  const yIndex = new Map(topEntries.map((entry, index) => [entry.key, index]))
  const xIndex = new Map(buckets.map((bucket, index) => [bucket, index]))

  const cells = []
  let maxValue = 0
  for (const row of rows) {
    const x = xIndex.get(row.bucket)
    const y = yIndex.get(entryKey(row))
    if (x === undefined || y === undefined) continue
    const value = Number(row[conf.field]) || 0
    maxValue = Math.max(maxValue, value)
    const entry = entries.get(entryKey(row))
    cells.push({
      value: [x, y, value],
      label: entry.label,
      bucket: row.bucket,
      page_key: row.page_key,
      tab_key: row.tab_key,
      user_id: row.user_id
    })
  }

  return {
    tooltip: {
      formatter: params => {
        const data = params?.data
        if (!data) return ''
        const value = Array.isArray(data.value) ? data.value[2] : data.value
        return `${data.label}<br/>${data.bucket}<br/>${conf.label}：${formatHeatmapValue(value, metric)}`
      }
    },
    grid: { left: 10, right: 30, top: 10, bottom: 60, containLabel: true },
    xAxis: {
      type: 'category',
      data: buckets.map(bucket => heatmapBucketLabel(bucket, granularity)),
      splitArea: { show: true },
      axisLabel: { interval: 'auto' }
    },
    yAxis: {
      type: 'category',
      data: topEntries.map(entry => entry.label),
      splitArea: { show: true }
    },
    visualMap: {
      min: 0,
      max: maxValue || 1,
      calculable: true,
      orient: 'horizontal',
      left: 'center',
      bottom: 0,
      inRange: { color: ['#e8f4ff', '#409EFF', '#F56C6C'] },
      formatter: value => formatHeatmapValue(value, metric)
    },
    series: [{
      type: 'heatmap',
      data: cells,
      label: { show: false },
      emphasis: {
        itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0, 0, 0, 0.35)' }
      }
    }]
  }
}
