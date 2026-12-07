import { describe, it, expect } from 'vitest'
import { PERMISSION_REGISTRY, getAllPermissionKeys, getDefaultPermissions } from '@/permissions'

describe('访问统计权限注册', () => {
  it('包含访问统计页面及查看/全部/导出权限', () => {
    expect(PERMISSION_REGISTRY.access_stats).toBeDefined()
    expect(PERMISSION_REGISTRY.access_stats.label).toBe('访问统计')
    expect(PERMISSION_REGISTRY.access_stats.permissions.view).toBe('查看')
    expect(PERMISSION_REGISTRY.access_stats.permissions.view_records).toBe('查看访问明细')
    expect(PERMISSION_REGISTRY.access_stats.permissions.view_clicks).toBe('查看点击分析')
    expect(PERMISSION_REGISTRY.access_stats.permissions.view_all).toBe('查看全部人员')
    expect(PERMISSION_REGISTRY.access_stats.permissions.export).toBe('导出')
    const keys = getAllPermissionKeys()
    expect(keys).toContain('access_stats.view')
    expect(keys).toContain('access_stats.view_records')
    expect(keys).toContain('access_stats.view_clicks')
    expect(keys).toContain('access_stats.view_all')
    expect(keys).toContain('access_stats.export')
  })

  it('非 admin 默认不授予访问统计权限，不写死 manager', () => {
    const manager = getDefaultPermissions('manager')
    const user = getDefaultPermissions('user')
    const leader = getDefaultPermissions('leader')
    expect(manager['access_stats.view']).toBe(false)
    expect(manager['access_stats.view_records']).toBe(false)
    expect(manager['access_stats.view_clicks']).toBe(false)
    expect(manager['access_stats.view_all']).toBe(false)
    expect(manager['access_stats.export']).toBe(false)
    expect(user['access_stats.view']).toBe(false)
    expect(leader['access_stats.view']).toBe(false)
  })

  it('admin 默认拥有全部访问统计权限', () => {
    const admin = getDefaultPermissions('admin')
    expect(admin['access_stats.view']).toBe(true)
    expect(admin['access_stats.view_records']).toBe(true)
    expect(admin['access_stats.view_clicks']).toBe(true)
    expect(admin['access_stats.view_all']).toBe(true)
    expect(admin['access_stats.export']).toBe(true)
  })
})
