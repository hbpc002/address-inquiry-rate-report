import { describe, it, expect } from 'vitest'
import { PERMISSION_REGISTRY, getAllPermissionKeys, DATA_SCOPE_MODULES } from '@/permissions'

describe('PERMISSION_REGISTRY.agent', () => {
  it('包含智能体分组及使用/配置权限', () => {
    expect(PERMISSION_REGISTRY.agent).toBeDefined()
    expect(PERMISSION_REGISTRY.agent.label).toBe('智能助手')
    expect(PERMISSION_REGISTRY.agent.permissions.use).toBe('使用对话')
    expect(PERMISSION_REGISTRY.agent.permissions.config).toBe('模型与界面配置')
  })

  it('getAllPermissionKeys 包含 agent.use 与 agent.config', () => {
    const keys = getAllPermissionKeys()
    expect(keys).toContain('agent.use')
    expect(keys).toContain('agent.config')
  })
})

describe('界面名称配置权限', () => {
  it('system.config 存在于注册表', () => {
    expect(PERMISSION_REGISTRY.system.permissions.config).toBe('界面名称配置')
    expect(getAllPermissionKeys()).toContain('system.config')
  })
})

describe('菜单名称重命名', () => {
  it('checkin_report 标签为 排班调度', () => {
    expect(PERMISSION_REGISTRY.checkin_report.label).toBe('排班调度')
  })
  it('workload_report 标签为 团队管理', () => {
    expect(PERMISSION_REGISTRY.workload_report.label).toBe('团队管理')
  })
  it('agent 标签为 哟你通通', () => {
    expect(PERMISSION_REGISTRY.agent.label).toBe('智能助手')
  })
})


describe('营销统计权限', () => {
  it('包含营销明细、营销统计、总体营销与营销设置权限', () => {
    expect(PERMISSION_REGISTRY.marketing.permissions.view).toBe('查看')
    expect(PERMISSION_REGISTRY.marketing.permissions.upload).toBe('导入')
    expect(PERMISSION_REGISTRY.marketing.permissions.delete).toBe('删除')
    expect(PERMISSION_REGISTRY.marketing.permissions.export).toBe('导出')
    expect(PERMISSION_REGISTRY.marketing_report.permissions.export).toBe('导出')
    expect(PERMISSION_REGISTRY.marketing_overall.permissions.export).toBe('导出')
    expect(PERMISSION_REGISTRY.marketing_settings.permissions.edit).toBe('编辑')
    expect(PERMISSION_REGISTRY.marketing_opening.permissions.upload).toBe('导入')
    expect(PERMISSION_REGISTRY.marketing_opening.permissions.delete).toBe('删除')
    expect(PERMISSION_REGISTRY.marketing_opening_report.permissions.export).toBe('导出')
    expect(PERMISSION_REGISTRY.cross_marketing_report.permissions.view).toBe('查看')
    expect(PERMISSION_REGISTRY.cross_marketing_report.permissions.export).toBe('导出')
    const keys = getAllPermissionKeys()
    for (const key of ['marketing.view', 'marketing.upload', 'marketing.delete', 'marketing.export', 'marketing_report.view', 'marketing_report.export', 'marketing_overall.view', 'marketing_overall.export', 'marketing_settings.view', 'marketing_settings.edit', 'marketing_opening.view', 'marketing_opening.upload', 'marketing_opening.delete', 'marketing_opening.export', 'marketing_opening_report.view', 'marketing_opening_report.export', 'cross_marketing_report.view', 'cross_marketing_report.export']) {
      expect(keys).toContain(key)
    }
  })
})


describe('首页与数据范围权限', () => {
  it('包含首页查看权限', () => {
    expect(PERMISSION_REGISTRY.dashboard.permissions.view).toBe('查看')
    expect(getAllPermissionKeys()).toContain('dashboard.view')
  })
})


describe('部门设置与页面数据范围', () => {
  it('包含部门设置权限', () => {
    expect(PERMISSION_REGISTRY.department_groups.permissions.view).toBe('查看')
    expect(PERMISSION_REGISTRY.department_groups.permissions.manage).toBe('管理部门组')
    expect(getAllPermissionKeys()).toContain('department_groups.manage')
  })

  it('包含数据页面范围配置项', () => {
    expect(DATA_SCOPE_MODULES.employees).toBe('员工管理')
    expect(DATA_SCOPE_MODULES.marketing_report).toBe('营销统计')
    expect(DATA_SCOPE_MODULES.marketing_overall).toBe('总体营销')
    expect(DATA_SCOPE_MODULES.marketing_opening).toBe('开口率明细')
    expect(DATA_SCOPE_MODULES.marketing_opening_report).toBe('开口率报表')
  })
})
