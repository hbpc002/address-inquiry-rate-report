import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

vi.mock('../src/stores/user', () => {
  const get = vi.fn()
  return {
    api: { get },
    useUserStore: vi.fn(() => ({
      hasPermission: vi.fn(() => true)
    }))
  }
})

vi.mock('../src/stores/uiConfig', () => ({
  useUiConfigStore: vi.fn(() => ({
    labels: { marketing_report: '营销统计' },
    loaded: true
  }))
}))

vi.mock('element-plus', () => ({
  ElMessage: { error: vi.fn() }
}))

import { api } from '../src/stores/user'
import MarketingReport from '../src/views/MarketingReport.vue'

const emptyStats = {
  total: 0,
  order_count: 0,
  inbound: 0,
  outbound: 0,
  overlay: 0,
  package_change: 0,
  people_count: 0
}

const paginationStub = {
  name: 'ElPagination',
  props: ['currentPage', 'pageSize', 'total', 'pageSizes', 'layout'],
  emits: ['update:current-page', 'update:page-size', 'current-change', 'size-change'],
  template: '<div class="el-pagination-stub" />'
}

const stubs = {
  'el-card': { template: '<div class="el-card-stub"><slot name="header" /><slot /></div>' },
  'el-button': {
    emits: ['click'],
    template: '<button class="el-button-stub" @click="$emit(\'click\')"><slot /></button>'
  },
  'el-form': { template: '<form class="el-form-stub"><slot /></form>' },
  'el-form-item': { template: '<div class="el-form-item-stub"><slot /></div>' },
  'el-radio-group': { template: '<div class="el-radio-group-stub"><slot /></div>' },
  'el-radio': { template: '<label class="el-radio-stub"><slot /></label>' },
  'el-date-picker': { template: '<input class="el-date-picker-stub" />' },
  'el-select': { template: '<div class="el-select-stub"><slot /></div>' },
  'el-option': { template: '<div class="el-option-stub" />' },
  'el-input': { template: '<input class="el-input-stub" />' },
  'el-row': { template: '<div class="el-row-stub"><slot /></div>' },
  'el-statistic': { template: '<div class="el-statistic-stub" />' },
  'el-tabs': {
    props: ['modelValue'],
    emits: ['update:modelValue', 'tab-change'],
    template: `<div class="el-tabs-stub">
      <button
        v-for="name in ['employee', 'team', 'group', 'product', 'day']"
        :key="name"
        class="tab-button"
        :data-name="name"
        @click="$emit('update:modelValue', name); $emit('tab-change', name)"
      >{{ name }}</button>
      <slot />
    </div>`
  },
  'el-tab-pane': { template: '<div class="el-tab-pane-stub" />' },
  'el-table': {
    props: ['data'],
    template: '<div class="el-table-stub" :data-count="data.length"><slot /></div>'
  },
  'el-table-column': { template: '<div class="el-table-column-stub" />' },
  'el-pagination': paginationStub
}

function employeeRows(count) {
  return Array.from({ length: count }, (_, i) => ({ kf_id: `KF${i + 1}`, total: 1 }))
}

async function mountPage() {
  const wrapper = mount(MarketingReport, { global: { stubs } })
  await flushPromises()
  await flushPromises()
  return wrapper
}

describe('营销统计性能相关行为', () => {
  beforeEach(() => {
    api.get.mockReset()
    api.get.mockResolvedValue({
      data: {
        stats: emptyStats,
        employees: employeeRows(25),
        teams: [],
        groups: [],
        products: [],
        days: [],
        options: { groups: [], teams: [], orgs: [], products: [], sources: [] }
      }
    })
  })

  it('表格数据分页，默认只渲染第一页 20 行', async () => {
    const wrapper = await mountPage()
    const table = wrapper.find('.el-table-stub')
    expect(table.attributes('data-count')).toBe('20')

    const pagination = wrapper.findComponent({ name: 'ElPagination' })
    expect(pagination.props('total')).toBe(25)
    expect(pagination.props('pageSize')).toBe(20)

    pagination.vm.$emit('update:current-page', 2)
    await flushPromises()
    expect(wrapper.find('.el-table-stub').attributes('data-count')).toBe('5')
  })

  it('切换维度 Tab 不重新请求报表接口', async () => {
    const wrapper = await mountPage()
    expect(api.get).toHaveBeenCalledTimes(1)

    await wrapper.find('.tab-button[data-name="team"]').trigger('click')
    await flushPromises()

    expect(api.get).toHaveBeenCalledTimes(1)
  })
})
