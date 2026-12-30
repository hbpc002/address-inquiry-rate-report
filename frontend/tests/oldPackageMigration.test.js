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
  hit_old_product_count: 2,
  migration_count: 1,
  call_in_count: 2,
  call_out_count: 2,
  hit_old_product_rate: 0.5,
  migration_rate: 0.25,
  people_count: 3
}

const report = {
  stats,
  teams: [
    { team: '热线1组', dept: '客服部', dept_group: '', leader: '赵组长', people: 2, contact_count: 3, migration_count: 1, migration_rate: 0.3333 },
    { team: '热线2组', dept: '客服部', dept_group: '', leader: '钱组长', people: 4, contact_count: 30, migration_count: 3, migration_rate: 0.1 }
  ],
  classes: [{ class_name: '热线', contact_count: 4 }],
  days: [
    { date: '2026-11-02', contact_count: 2, migration_count: 1, migration_rate: 0.5 },
    { date: '2026-11-03', contact_count: 2, migration_count: 0, migration_rate: 0 }
  ],
  directions: [{ direction: '呼入', contact_count: 2 }],
  old_products: [{ old_product_name: '旧套餐A', contact_count: 2 }],
  new_products: [
    { new_product_id: 'NEW1', new_product_name: '新套餐B', contact_count: 1, migration_count: 1, migration_rate: 1, people: 1 },
    { new_product_id: 'NEW2', new_product_name: '新套餐C', contact_count: 5, migration_count: 0, migration_rate: 0, people: 0 },
    { new_product_id: '', new_product_name: '', contact_count: 10, migration_count: 2, migration_rate: 0.2, people: 2 }
  ],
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

  it('默认展示班组，不请求明细且隐藏用户标签、直办和员工维度', async () => {
    const wrapper = await mountReport()
    const state = wrapper.vm.$.setupState
    expect(wrapper.text()).not.toContain('接触明细')
    expect(wrapper.text()).not.toContain('用户标签表命中')
    expect(wrapper.text()).not.toContain('直办命中')
    expect(state.activeTab).toBe('team')
    expect(state.stats.contact_count).toBe(4)
    expect(state.stats).not.toHaveProperty('hit_user_info_count')
    expect(state.stats).not.toHaveProperty('hit_xs_count')
    expect(state.dimensionRows[0].team).toBe('热线1组')
    expect(api.get).not.toHaveBeenCalledWith(
      '/old-package-migrations/report/details',
      expect.anything()
    )
    expect(api.get).toHaveBeenCalledWith('/old-package-migrations/report', {
      params: expect.objectContaining({ year_month: expect.any(String) })
    })
  })

  it('导出当前维度', async () => {
    const wrapper = await mountReport()
    const state = wrapper.vm.$.setupState
    state.activeTab = 'team'
    state.handleExport()
    expect(downloadBlob).toHaveBeenCalledWith(
      '/old-package-migrations/report/export',
      expect.objectContaining({ year_month: expect.any(String), dimension: 'team' }),
      '旧套餐迁转报表.csv'
    )
  })

  it('班组和每日趋势图以迁转量为主、接触量为副轴', async () => {
    const wrapper = await mountReport()
    const state = wrapper.vm.$.setupState
    const teamOptions = state.teamChartOptions
    expect(teamOptions.yAxis).toHaveLength(2)
    expect(teamOptions.series.map(s => s.name)).toEqual(['迁转量', '接触量'])
    expect(teamOptions.series.map(s => s.yAxisIndex)).toEqual([0, 1])
    expect(teamOptions.series[0].itemStyle.color).toBe('#67C23A')
    expect(teamOptions.series[1].itemStyle.opacity).toBe(0.45)
    expect(teamOptions.xAxis.data).toEqual(['热线2组', '热线1组'])
    expect(teamOptions.tooltip.formatter([{ dataIndex: 0 }])).toContain('迁转率：10.00%')
    expect(teamOptions.tooltip.formatter([{ dataIndex: 0 }])).toContain('接触量：30')

    const trendOptions = state.trendChartOptions
    expect(trendOptions.yAxis).toHaveLength(2)
    expect(trendOptions.series.map(s => s.name)).toEqual(['迁转量', '接触量'])
    expect(trendOptions.series.map(s => s.yAxisIndex)).toEqual([0, 1])
    expect(trendOptions.series[0].data).toEqual([1, 0])
    expect(trendOptions.series[1].data).toEqual([2, 2])
    expect(trendOptions.tooltip.formatter([{ dataIndex: 0 }])).toContain('迁转率：50.00%')
  })

  it('生成迁转新产品名称 TOP10 横向柱状图', async () => {
    const wrapper = await mountReport()
    const state = wrapper.vm.$.setupState
    state.result.new_products = [
      ...Array.from({ length: 12 }, (_, index) => ({
        new_product_id: `P${index + 1}`,
        new_product_name: `产品${index + 1}`,
        contact_count: 100,
        migration_count: index + 1,
        migration_rate: (index + 1) / 100,
        people: index + 1
      })),
      { new_product_id: 'ZERO', new_product_name: '零迁转产品', contact_count: 100, migration_count: 0, migration_rate: 0, people: 0 },
      { new_product_id: '', new_product_name: '', contact_count: 100, migration_count: 20, migration_rate: 0.2, people: 4 }
    ]
    await wrapper.vm.$nextTick()
    const items = state.migrationProductItems
    expect(items).toHaveLength(10)
    expect(items[0].new_product_name).toBe('产品3')
    expect(items[9].new_product_name).toBe('产品12')
    const chartOptions = state.migrationProductChartOptions
    expect(chartOptions.title.text).toBe('迁转新产品排行 TOP10')
    expect(chartOptions.yAxis.type).toBe('category')
    expect(chartOptions.xAxis.type).toBe('value')
    expect(chartOptions.series[0].type).toBe('bar')
    expect(chartOptions.series[0].data).toEqual([3, 4, 5, 6, 7, 8, 9, 10, 11, 12])
    expect(chartOptions.tooltip.formatter([{ dataIndex: 9 }])).toContain('产品12')
    expect(chartOptions.tooltip.formatter([{ dataIndex: 9 }])).toContain('迁转率：12.00%')
  })

  it('默认按迁转量降序排序并支持切换排序', async () => {
    const wrapper = await mountReport()
    const state = wrapper.vm.$.setupState
    state.activeTab = 'team'
    await wrapper.vm.$nextTick()
    expect(state.sortProp).toBe('migration_count')
    expect(state.sortOrder).toBe('descending')
    expect(state.sortedRows[0].team).toBe('热线2组')
    state.handleSortChange({ prop: 'contact_count', order: 'ascending' })
    expect(state.sortProp).toBe('contact_count')
    expect(state.sortOrder).toBe('ascending')
    expect(state.sortedRows[0].team).toBe('热线1组')
  })
})
