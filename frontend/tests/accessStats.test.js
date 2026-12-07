import { describe, it, expect } from 'vitest'
import { eventPathLabel, pageDisplayName, toggleFilterValue } from '@/utils/accessStats'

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
