import { describe, it, expect } from 'vitest'
import {
  buildDonutOption,
  buildHeatmapOption,
  buildSparklineOption,
  buildTrendOption,
  eventPathLabel,
  formatBucketLabel,
  formatDelta,
  pageDisplayName,
  toggleFilterValue
} from '@/utils/accessStats'

describe('accessStats 展示辅助', () => {
  it('把历史英文页面名按路由映射为中文', () => {
    expect(pageDisplayName({ page_key: 'MarketingOpeningReport', page_title: 'MarketingOpeningReport' })).toBe('开口率报表')
    expect(pageDisplayName({ page_key: 'MarketingOpenings' })).toBe('开口率明细')
    expect(pageDisplayName({ page_key: 'DepartmentGroups' })).toBe('部门设置')
    expect(pageDisplayName({ page_key: 'reports', page_title: 'reports' })).toBe('考勤报表')
  })

  it('优先使用页面路径匹配标题', () => {
    expect(pageDisplayName({ page_key: 'legacy', page_path: '/marketing-opening-report', page_title: 'MarketingOpeningReport' })).toBe('开口率报表')
  })

  it('未知页面保留已有中文标题，无标题时显示键名', () => {
    expect(pageDisplayName({ page_key: 'unknown', page_title: '未知页面' })).toBe('未知页面')
    expect(pageDisplayName({ page_key: 'unknown' })).toBe('unknown')
    expect(pageDisplayName({})).toBe('-')
  })

  it('功能路径包含页面、Tab 和按钮', () => {
    expect(eventPathLabel({
      page_key: 'employees',
      page_title: '员工管理',
      tab_title: '在职员工',
      event_label: '编辑'
    })).toBe('员工管理 / 在职员工 / 编辑')
    expect(eventPathLabel({ page_key: 'reports', event_key: 'reports.export' }))
      .toBe('考勤报表 / reports.export')
  })

  it('toggle：相同值清空，不同值替换', () => {
    expect(toggleFilterValue('a', 'a')).toBe('')
    expect(toggleFilterValue('a', 'b')).toBe('b')
    expect(toggleFilterValue('', 'a')).toBe('a')
    expect(toggleFilterValue(1, 1)).toBe('')
    expect(toggleFilterValue(null, undefined)).toBe('')
    expect(toggleFilterValue(null, '')).toBe('')
  })
})

describe('accessStats 指标与图表', () => {
  it('计算环比方向与文案', () => {
    expect(formatDelta(12, 10)).toEqual({ pct: 20, direction: 'up', text: '+20.0%' })
    expect(formatDelta(8, 10)).toEqual({ pct: -20, direction: 'down', text: '-20.0%' })
    expect(formatDelta(10, 10)).toEqual({ pct: 0, direction: 'flat', text: '0.0%' })
    expect(formatDelta(5, 0)).toEqual({ pct: null, direction: 'up', text: '新增' })
    expect(formatDelta(0, 0)).toEqual({ pct: 0, direction: 'flat', text: '0%' })
    expect(formatDelta(5, null)).toBeNull()
  })

  it('按粒度截取趋势横轴标签', () => {
    expect(formatBucketLabel('2026-12-07', 'day')).toBe('12-07')
    expect(formatBucketLabel('2026-12-07 10:00', 'hour')).toBe('12-07 10:00')
    expect(formatBucketLabel('2026-12-07 10:23', 'minute')).toBe('12-07 10:23')
  })

  it('生成迷你折线配置', () => {
    const option = buildSparklineOption([1, 3, 2], '#3b82f6')
    expect(option.series[0].data).toEqual([1, 3, 2])
    expect(option.series[0].lineStyle.color).toBe('#3b82f6')
    expect(option.xAxis.show).toBe(false)
    expect(option.yAxis.show).toBe(false)
  })

  it('生成访问趋势折线配置', () => {
    const option = buildTrendOption([
      { bucket: '2026-12-07', visits: 5 },
      { bucket: '2026-12-08', visits: 7 }
    ], 'day')
    expect(option.xAxis.data).toEqual(['12-07', '12-08'])
    expect(option.series[0].data).toEqual([5, 7])
  })

  it('生成环形图配置并汇总中心数值', () => {
    const option = buildDonutOption(
      [{ name: '考勤报表', value: 6 }, { name: '员工管理', value: 4 }],
      { centerLabel: '总访问量' }
    )
    expect(option.series[0].data).toHaveLength(2)
    expect(option.title.text).toBe('10')
    expect(option.title.subtext).toBe('总访问量')
    expect(option.series[0].type).toBe('pie')
  })
})

describe('accessStats 热力图', () => {
  const rows = [
    { bucket: '2026-12-07 10:00', page_key: 'Reports', page_title: '考勤报表', tab_key: 'daily', tab_title: '日报表', visits: 2, unique_users: 1, duration_seconds: 60 },
    { bucket: '2026-12-07 11:00', page_key: 'Reports', page_title: '考勤报表', tab_key: 'daily', tab_title: '日报表', visits: 3, unique_users: 2, duration_seconds: 120 },
    { bucket: '2026-12-07 10:00', page_key: 'Employees', page_title: '员工管理', tab_key: 'active', tab_title: '在职员工', visits: 1, unique_users: 1, duration_seconds: 30 }
  ]

  it('按页面聚合访问次数，Y 轴按总量排序', () => {
    const option = buildHeatmapOption(rows, { dimension: 'page', metric: 'visits', granularity: 'hour' })
    expect(option.xAxis.data).toEqual(['12-07 10:00', '12-07 11:00'])
    expect(option.yAxis.data[0]).toBe('考勤报表 / 日报表')
    expect(option.series[0].data.some(item => item.value[2] === 3)).toBe(true)
    expect(option.visualMap.max).toBe(3)
  })

  it('按人员维度聚合停留时长', () => {
    const userRows = [
      { bucket: '2026-12-07', user_id: 1, username: 'admin', display_name: '管理员', visits: 2, unique_users: 1, duration_seconds: 90 },
      { bucket: '2026-12-07', user_id: 2, username: 'leader', display_name: '组长', visits: 1, unique_users: 1, duration_seconds: 30 }
    ]
    const option = buildHeatmapOption(userRows, { dimension: 'user', metric: 'duration', granularity: 'day' })
    expect(option.xAxis.data).toEqual(['12-07'])
    expect(option.yAxis.data).toEqual(['管理员', '组长'])
    expect(option.series[0].data[0].value[2]).toBe(90)
  })

  it('空数据也能生成可渲染配置', () => {
    const option = buildHeatmapOption([], {})
    expect(option.series[0].data).toEqual([])
    expect(option.visualMap.max).toBe(1)
  })
})
