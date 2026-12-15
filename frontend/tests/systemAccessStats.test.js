import { describe, it, expect } from 'vitest'
import { readFileSync } from 'fs'
import { fileURLToPath } from 'url'
import path from 'path'

const root = path.dirname(fileURLToPath(import.meta.url))
const systemVue = readFileSync(path.join(root, '../src/views/System.vue'), 'utf8')

describe('System.vue 访问统计设置页签', () => {
  it('包含访问统计设置页签并受 system.config 权限控制', () => {
    expect(systemVue).toContain('label="访问统计设置"')
    expect(systemVue).toContain('name="access_stats"')
    expect(systemVue).toContain("hasPermission('system.config')")
  })

  it('提供隐藏角色与隐藏用户名单', () => {
    expect(systemVue).toContain('访问统计隐藏名单')
    expect(systemVue).toContain('隐藏角色')
    expect(systemVue).toContain('隐藏用户')
    expect(systemVue).toContain('accessStatsForm.role_ids')
    expect(systemVue).toContain('accessStatsForm.user_ids')
  })

  it('通过 /visits/hide-list 加载和保存配置', () => {
    expect(systemVue).toContain("api.get('/visits/hide-list')")
    expect(systemVue).toContain("api.put('/visits/hide-list'")
    expect(systemVue).toContain('loadAccessStatsConfig')
    expect(systemVue).toContain('saveAccessStatsConfig')
  })
})
