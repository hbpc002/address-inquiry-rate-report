import { describe, it, expect } from 'vitest'
import {
  PERMISSION_REGISTRY,
  getAllPermissionKeys,
  getPermissionGroups,
  filterPermissionGroups,
  setPermissionKeys,
} from '../src/permissions'

describe('Roles page - permission registry', () => {
  it('should have all permission groups including broadband and salary_config', () => {
    const groups = Object.keys(PERMISSION_REGISTRY)
    expect(groups).toContain('salary_config')
    expect(groups).toContain('agent')
    expect(groups).toContain('broadband')
    expect(groups).toContain('broadband_report')
    expect(groups).toContain('marketing')
    expect(groups).toContain('marketing_report')
    expect(groups).toContain('marketing_overall')
    expect(groups).toContain('marketing_settings')
    expect(groups).toContain('marketing_opening')
    expect(groups).toContain('marketing_opening_report')
    expect(groups).toContain('cross_marketing_report')
    expect(groups).toContain('access_stats')
    expect(groups).toContain('old_package_migration')
    expect(groups).toContain('old_package_migration_report')
    expect(groups.length).toBe(30)
    expect(groups).toContain('dashboard')
    expect(groups).toContain('department_groups')
  })

  it('getAllPermissionKeys should include salary_config.view', () => {
    const keys = getAllPermissionKeys()
    expect(keys).toContain('salary_config.view')
  })

  it('PERMISSION_REGISTRY should have correct labels for workload pages', () => {
    expect(PERMISSION_REGISTRY.workload.label).toBe('工作量详单')
    expect(PERMISSION_REGISTRY.workload_report.label).toBe('团队管理')
    expect(PERMISSION_REGISTRY.broadband.label).toBe('无缝订单')
    expect(PERMISSION_REGISTRY.broadband_report.label).toBe('宽带营销画像')
    expect(PERMISSION_REGISTRY.salary_config.label).toBe('绩效配置')
  })

  it('salary_config should only have view permission', () => {
    const perms = Object.keys(PERMISSION_REGISTRY.salary_config.permissions)
    expect(perms).toEqual(['view'])
  })
})


describe('Roles page - permission filtering helpers', () => {
  const groups = getPermissionGroups()

  it('groups permissions by group in registry order', () => {
    expect(groups.map(item => item.group)).toEqual([
      '概览',
      '营销管理',
      '考勤管理',
      '基础数据',
      '系统管理',
      '智能助手',
    ])
    expect(groups[0].pages.map(page => page.pageKey)).toEqual(['dashboard'])
    expect(groups.flatMap(item => item.pages)).toHaveLength(30)
  })

  it('filters pages by page label and keeps all page permissions', () => {
    const result = filterPermissionGroups(groups, { search: '团队管理' })
    expect(result).toHaveLength(1)
    expect(result[0].pages).toHaveLength(1)
    expect(result[0].pages[0].pageKey).toBe('workload_report')
    expect(Object.keys(result[0].pages[0].permissions)).toHaveLength(8)
  })

  it('filters actions when only an action label matches', () => {
    const result = filterPermissionGroups(groups, { search: '查看接话绩效' })
    expect(result).toHaveLength(1)
    expect(result[0].pages).toHaveLength(1)
    expect(result[0].pages[0].pageKey).toBe('workload_report')
    expect(Object.keys(result[0].pages[0].permissions)).toEqual(['view_call_salary'])
  })

  it('filters by group name', () => {
    const result = filterPermissionGroups(groups, { search: '考勤管理' })
    expect(result).toHaveLength(1)
    expect(result[0].group).toBe('考勤管理')
    expect(result[0].pages.map(page => page.pageKey)).toEqual([
      'checkins',
      'checkin_report',
      'reports',
      'schedules',
      'training_records',
    ])
  })

  it('filters to selected permissions only', () => {
    const selectedKeys = ['marketing.view', 'marketing_report.export']
    const result = filterPermissionGroups(groups, { onlySelected: true, selectedKeys })
    const pages = result.flatMap(item => item.pages)
    expect(pages.map(page => page.pageKey)).toEqual(['marketing', 'marketing_report'])
    expect(Object.keys(pages[0].permissions)).toEqual(['view'])
    expect(Object.keys(pages[1].permissions)).toEqual(['export'])
  })

  it('combines search and selected filter', () => {
    const result = filterPermissionGroups(groups, {
      search: '营销',
      onlySelected: true,
      selectedKeys: ['marketing.view'],
    })
    expect(result).toHaveLength(1)
    expect(result[0].group).toBe('营销管理')
    expect(result[0].pages).toHaveLength(1)
    expect(result[0].pages[0].pageKey).toBe('marketing')
  })

  it('returns empty groups when nothing matches', () => {
    expect(filterPermissionGroups(groups, { search: '不存在的权限' })).toEqual([])
  })

  it('sets permission keys without duplicates or losing unrelated keys', () => {
    expect(setPermissionKeys(['a', 'b'], ['b', 'c'], true)).toEqual(['a', 'b', 'c'])
    expect(setPermissionKeys(['a', 'b', 'c'], ['b', 'c'], false)).toEqual(['a'])
    expect(setPermissionKeys(['a'], [], true)).toEqual(['a'])
  })
})
