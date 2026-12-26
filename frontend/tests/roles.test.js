import { describe, it, expect } from 'vitest'
import { PERMISSION_REGISTRY, getAllPermissionKeys } from '../src/permissions'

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
