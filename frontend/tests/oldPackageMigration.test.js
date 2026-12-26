import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

vi.mock('../src/stores/user', () => {
  const get = vi.fn()
  const post = vi.fn()
  const del = vi.fn()
  return {
    api: { get, post, delete: del },
    useUserStore: vi.fn(() => ({ hasPermission: vi.fn(() => true) }))
  }
})

vi.mock('../src/stores/uiConfig', () => ({
  useUiConfigStore: vi.fn(() => ({
    labels: {
      old_package_migration: '旧套餐迁转数据',
      old_package_migration_report: '旧套餐迁转报表'
    },
    loaded: true
  }))
}))

vi.mock('../src/utils/download', () => ({ downloadBlob: vi.fn() }))
vi.mock('../src/components/Echart.vue', () => ({ default: { template: '<div class="chart-stub" />' } }))

vi.mock('element-plus', () => ({
  ElMessage: { error: vi.fn(), warning: vi.fn(), success: vi.fn() },
  ElMessageBox: { confirm: vi.fn() }
}))

import { api } from '../src/stores/user'
import { downloadBlob } from '../src/utils/download'
import OldPackageMigrations from '../src/views/OldPackageMigrations.vue'
import OldPackageMigrationReport from '../src/views/OldPackageMigrationReport.vue'

const item = {
  id: 1,
  contact_id: 'C1',
  record_date: '2026-11-02',
  month_id: '202611',
  day_id: '02',
  code_contact_direction: '呼入',
  user_code: 'KF001',
  name: '张三',
  team: '热线1组',
  leader: '赵组长',
  service_no: '13800000001',
  hit_user_info: 1,
  hit_old_product: 1,
  hit_xs: 1,
  old_product_id: 'OLD1',
  old_product_name: '旧套餐A',
  new_product_id: 'NEW1',
  new_product_name: '新套餐B',
  import_batch: 'abc12345'
}

const stats = {
  contact_count: 4,
  hit_user_info_count: 3,
  hit_old_product_count: 2,
  hit_xs_count: 2,
  migration_count: 1,
  call_in_count: 2,
  call_out_count: 2,
  hit_user_info_rate: 0.75,
  hit_old_product_rate: 0.5,
  hit_xs_rate: 0.5,
  migration_rate: 0.25,
  people_count: 3
}

const report = {
  stats,
  employees: [{ user_code: 'KF001', name: '张三', team: '热线1组', contact_count: 2, migration_count: 1, migration_rate: 0.5 }],
  teams: [{ team: '热线1组', dept: '客服部', dept_group: '', leader: '赵组长', people: 2, contact_count: 3, migration_count: 1, migration_rate: 0.3333 }],
  classes: [{ class_name: '热线', contact_count: 4 }],
  days: [{ date: '2026-11-02', contact_count: 2 }, { date: '2026-11-03', contact_count: 2 }],
  directions: [{ direction: '呼入', contact_count: 2 }],
  old_products: [{ old_product_name: '旧套餐A', contact_count: 2 }],
  new_products: [{ new_product_name: '新套餐B', contact_count: 1 }],
  options: { teams: ['热线1组'], classes: ['热线'], department_groups: [], directions: ['呼入'], old_products: [], new_products: [] }
}

const stubs = {
  'el-card': { template: '<div><slot name="header" /><slot /></div>' },
  'el-button': { template: '<button><slot /></button>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-date-picker': { template: '<input />' },
  'el-select': { template: '<div><slot /></div>' },
  'el-option': { template: '<div />' },
  'el-input': { template: '<input />' },
  'el-space': { template: '<div><slot /></div>' },
  'el-alert': { template: '<div><slot /></div>' },
  'el-table': { template: '<table><slot /></table>' },
  'el-table-column': { template: '<col />' },
  'el-pagination': { template: '<div />' },
  'el-dialog': { template: '<div><slot /><slot name="footer" /></div>' },
  'el-upload': { template: '<div><slot /><slot name="tip" /></div>' },
  'el-icon': { template: '<i><slot /></i>' },
  'el-tag': { template: '<span><slot /></span>' },
  'el-row': { template: '<div><slot /></div>' },
  'el-col': { template: '<div><slot /></div>' },
  'el-tabs': { template: '<div><slot /></div>' },
  'el-tab-pane': { template: '<div />' },
  'el-radio-group': { template: '<div><slot /></div>' },
  'el-radio': { template: '<div><slot /></div>' },
  'el-statistic': { template: '<div><slot /></div>' }
}

async function mountUpload() {
  const wrapper = mount(OldPackageMigrations, { global: { stubs } })
  await flushPromises()
  return wrapper
}

async function mountReport() {
  const wrapper = mount(OldPackageMigrationReport, { global: { stubs } })
  await flushPromises()
  return wrapper
}

describe('旧套餐迁转数据上传页', () => {
  beforeEach(() => {
    api.get.mockReset()
    api.post.mockReset()
    api.delete.mockReset()
    downloadBlob.mockReset()
    api.get.mockResolvedValue({ data: { items: [item], total: 1 } })
  })

  it('加载明细并展示CSV上传入口', async () => {
    const wrapper = await mountUpload()
    const state = wrapper.vm.$.setupState
    expect(api.get).toHaveBeenCalledWith('/old-package-migrations', {
      params: expect.objectContaining({ page: 1, limit: 20 })
    })
    expect(state.tableData).toHaveLength(1)
    expect(wrapper.text()).toContain('旧套餐迁转数据')
    expect(wrapper.text()).toContain('按天上传更新')
  })

  it('上传CSV后调用导入接口并刷新', async () => {
    api.post.mockResolvedValue({
      data: { count: 2, skipped: 1, batch: 'abc12345', dates: ['2026-11-02'] }
    })
    const wrapper = await mountUpload()
    const state = wrapper.vm.$.setupState
    state.fileList = [{ name: 'old_package.csv', raw: new Blob(['x']) }]
    await state.handleUpload()
    expect(api.post).toHaveBeenCalledWith('/old-package-migrations/import', expect.any(FormData), {
      headers: { 'Content-Type': 'multipart/form-data' }
    })
    expect(state.uploadResults[0].count).toBe(2)
    expect(state.uploadResults[0].skipped).toBe(1)
    expect(api.get).toHaveBeenCalledTimes(2)
  })

  it('按筛选条件导出明细', async () => {
    const wrapper = await mountUpload()
    const state = wrapper.vm.$.setupState
    state.searchForm.user_code = 'KF001'
    state.range = ['2026-11-01', '2026-11-30']
    state.handleExport()
    expect(downloadBlob).toHaveBeenCalledWith(
      '/old-package-migrations/export',
      { user_code: 'KF001', start_date: '2026-11-01', end_date: '2026-11-30' },
      '旧套餐迁转明细.csv'
    )
  })
})

describe('旧套餐迁转报表页', () => {
  beforeEach(() => {
    api.get.mockReset()
    downloadBlob.mockReset()
    api.get.mockImplementation(url => {
      if (url === '/old-package-migrations/report') return Promise.resolve({ data: report })
      if (url === '/old-package-migrations/report/details') {
        return Promise.resolve({ data: { items: [item], total: 1 } })
      }
      return Promise.resolve({ data: {} })
    })
  })

  it('展示汇总指标和班组组长', async () => {
    const wrapper = await mountReport()
    const state = wrapper.vm.$.setupState
    expect(state.stats.contact_count).toBe(4)
    expect(state.stats.migration_count).toBe(1)
    state.activeTab = 'team'
    await wrapper.vm.$nextTick()
    expect(state.dimensionRows[0].leader).toBe('赵组长')
    expect(wrapper.text()).toContain('旧套餐迁转报表')
  })

  it('切换接触明细并加载分页数据', async () => {
    const wrapper = await mountReport()
    const state = wrapper.vm.$.setupState
    state.handleTabChange('details')
    await flushPromises()
    expect(api.get).toHaveBeenCalledWith('/old-package-migrations/report/details', {
      params: expect.objectContaining({ page: 1, limit: 20 })
    })
    expect(state.detailRows).toHaveLength(1)
  })

  it('导出当前维度与明细', async () => {
    const wrapper = await mountReport()
    const state = wrapper.vm.$.setupState
    state.activeTab = 'team'
    state.handleExport()
    expect(downloadBlob).toHaveBeenCalledWith(
      '/old-package-migrations/report/export',
      expect.objectContaining({ year_month: expect.any(String), dimension: 'team' }),
      '旧套餐迁转报表.csv'
    )
    state.activeTab = 'details'
    state.handleExport()
    expect(downloadBlob).toHaveBeenCalledWith(
      '/old-package-migrations/report/details/export',
      { year_month: expect.any(String) },
      '旧套餐迁转明细.csv'
    )
  })
})
