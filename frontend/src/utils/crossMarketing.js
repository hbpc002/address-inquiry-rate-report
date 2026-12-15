export const CROSS_MARKETING_DEFAULT_TARGETS = {
  daily_target: 3287,
  conversion_rate: 15.21
}

export const CROSS_MARKETING_METRIC_COLUMNS = [
  { key: 'online_direct', label: '线上直办' },
  { key: 'package_change', label: '套餐变更' },
  { key: 'broadband_new', label: '宽带新装' },
  { key: 'mobile_new', label: '移网新装' },
  { key: 'terminal', label: '终端' },
  { key: 'cloud_product', label: '云智产品' },
  { key: 'downgrade_retention', label: '降套维系' },
  { key: 'business_volume', label: '业务办理量' },
  { key: 'user_count', label: '用户数' }
]

export function calculateCompletion(value, target) {
  if (value === null || value === undefined || value === '') return null
  const numericValue = Number(value)
  const numericTarget = Number(target)
  if (!Number.isFinite(numericValue) || !Number.isFinite(numericTarget) || numericTarget <= 0) {
    return null
  }
  return Math.round((numericValue / numericTarget) * 10000) / 100
}

export function calculateTotalCompletion(value, userCount, conversionRate) {
  const target = Number(userCount) * Number(conversionRate) / 100
  return calculateCompletion(value, target)
}

export function formatCompletion(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '/'
  return `${Number(value).toFixed(2)}%`
}

export function formatMetric(value) {
  if (value === null || value === undefined || value === '') return '-'
  const numericValue = Number(value)
  return Number.isFinite(numericValue) ? numericValue.toLocaleString('zh-CN') : String(value)
}

export function buildCrossMarketingTable(report, targets = CROSS_MARKETING_DEFAULT_TARGETS) {
  const dailyTarget = targets?.daily_target ?? CROSS_MARKETING_DEFAULT_TARGETS.daily_target
  const conversionRate = targets?.conversion_rate ?? CROSS_MARKETING_DEFAULT_TARGETS.conversion_rate
  const days = (report?.days || []).map((row) => ({
    ...row,
    is_total: false,
    completion: calculateCompletion(row.business_volume, dailyTarget)
  }))
  const totalSource = report?.total || {}
  const total = {
    ...totalSource,
    date: '合计',
    is_total: true,
    completion: totalSource.imported === false
      ? null
      : calculateTotalCompletion(
        totalSource.business_volume,
        totalSource.user_count,
        conversionRate
      )
  }
  return [...days, total]
}

export function missingPreviousText(report) {
  const dates = report?.missing_previous_dates || []
  if (!dates.length) return ''
  return `以下日期缺少前一日累计数据，无法计算当日增量：${dates.join('、')}`
}
