import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const { allowed } = vi.hoisted(() => ({ allowed: new Set() }))

vi.mock('../src/stores/user', () => ({
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
  useUserStore: () => ({
    isSystem: allowed.has('__admin__'),
    user: { role: allowed.has('__admin__') ? 'admin' : 'user' },
    hasPermission: (key) => allowed.has(key)
  })
}))

vi.mock('../src/stores/uiConfig', () => ({
  useUiConfigStore: () => ({ labels: {} })
}))

vi.mock('../src/utils/visitTracker', () => ({
  useTabVisit: vi.fn()
}))

vi.mock('../src/utils/download', () => ({
  downloadBlob: vi.fn()
}))

vi.mock('element-plus', () => ({
  ElMessage: { error: vi.fn(), success: vi.fn(), warning: vi.fn() }
}))

vi.mock('../src/components/Echart.vue', () => ({
  default: {
    name: 'Echart',
    props: ['options', 'height', 'trackKey', 'trackLabel'],
    emits: ['click'],
    template: '<div class="echart-stub" />'
  }
}))

import { api } from '../src/stores/user'
import AccessStats from '../src/views/AccessStats.vue'

const slotStub = { template: '<div><slot /><slot name="header" /></div>' }

const stubs = {
  'el-card': slotStub,
  'el-form': slotStub,
  'el-form-item': slotStub,
  'el-row': slotStub,
  'el-col': slotStub,
  'el-button-group': slotStub,
  'el-tabs': slotStub,
  'el-tab-pane': {
    props: ['label', 'name'],
    template: '<div class="tab-pane" :data-name="name"><slot /></div>'
  },
  'el-table': slotStub,
  'el-table-column': { template: '<div />' },
  'el-pagination': true,
  'el-select': slotStub,
  'el-option': true,
  'el-input': true,
  'el-date-picker': true,
  'el-button': {
    props: ['type'],
    emits: ['click'],
    template: '<button :data-type="type" @click="$emit(\'click\')"><slot /></button>'
  },
  'el-tag': { template: '<span class="el-tag"><slot /></span>' },
  'el-statistic': {
    props: ['title', 'value'],
    template: '<div>{{ title }}: {{ value }}</div>'
  },
  'el-radio-group': slotStub,
  'el-radio-button': slotStub,
  'el-alert': {
    props: ['title'],
    template: '<div class="el-alert">{{ title }}</div>'
  },
  'el-link': { template: '<a><slot /></a>' },
  'el-avatar': { template: '<span class="el-avatar"><slot /></span>' },
  'el-dialog': slotStub
}

function mockGet() {
  api.get.mockImplementation((url) => {
    if (url === '/visits/users') {
      return Promise.resolve({
        data: [{ id: 1, username: 'admin', display_name: '管理员', system_role: 'admin' }]
      })
    }
    if (url === '/visits/pages') {
      return Promise.resolve({
        data: [{ page_key: 'Reports', page_title: '考勤报表', tab_key: 'daily', tab_title: '日报表' }]
      })
    }
    if (url === '/visits/stats') {
      return Promise.resolve({
        data: {
          total_visits: 12,
          unique_users: 2,
          avg_visits_per_user: 6,
          avg_duration_seconds: 90,
          page_count: 3,
          previous: {
            total_visits: 10,
            unique_users: 2,
            avg_duration_seconds: 80,
            page_count: 2
          },
          trend_granularity: 'day',
          trend: [
            { bucket: '2026-12-06', visits: 5, unique_users: 1, duration_seconds: 60, page_count: 2 },
            { bucket: '2026-12-07', visits: 7, unique_users: 2, duration_seconds: 120, page_count: 3 }
          ],
          top_pages: [],
          top_users: [],
          top_duration_users: [],
          tab_distribution: [],
          role_distribution: [],
          daily_trend: []
        }
      })
    }
    if (url === '/visits/user-summary') {
      return Promise.resolve({
        data: {
          items: [
            {
              user_id: 1,
              username: 'admin',
              display_name: '管理员',
              system_role: 'admin',
              visits: 3,
              total_duration_seconds: 90,
              last_at: '2026-12-07T10:00:00',
              top_page: { page_key: 'Reports', page_title: '考勤报表', tab_key: 'daily', tab_title: '日报表' }
            }
          ],
          total: 1
        }
      })
    }
    if (url === '/visits/active') {
      return Promise.resolve({
        data: {
          items: [{
            id: 1,
            user_id: 1,
            username: 'admin',
            display_name: '管理员',
            system_role: 'admin',
            page_key: 'Reports',
            page_title: '考勤报表',
            tab_title: '日报表',
            enter_at: '2026-12-07T10:00:00',
            duration_seconds: 60,
            idle_seconds: 5
          }],
          total: 1
        }
      })
    }
    if (url === '/visits/activity') {
      return Promise.resolve({ data: { granularity: 'hour', rows: [] } })
    }
    if (url === '/visits/person-activity') {
      return Promise.resolve({ data: { items: [], total: 0 } })
    }
    if (url === '/visits/clicks/stats') return Promise.resolve({ data: {} })
    if (url === '/visits/clicks') return Promise.resolve({ data: { items: [], total: 0 } })
    if (url === '/visits/records') return Promise.resolve({ data: { items: [], total: 0 } })
    return Promise.resolve({ data: {} })
  })
}

async function mountStats() {
  const wrapper = mount(AccessStats, { global: { stubs } })
  await flushPromises()
  return wrapper
}

function chartByKey(wrapper, key) {
  return wrapper.findAllComponents({ name: 'Echart' }).find(c => c.props('trackKey') === key)
}

describe('AccessStats 权限细分显隐', () => {
  beforeEach(() => {
    allowed.clear()
    api.get.mockReset()
    mockGet()
  })

  it('仅有概览权限时隐藏明细表与点击分析 Tab', async () => {
    allowed.add('access_stats.view')
    const wrapper = await mountStats()

    expect(wrapper.text()).toContain('当前角色无访问明细查看权限')
    expect(wrapper.text()).not.toContain('访问记录')
    expect(wrapper.text()).not.toContain('人员访问明细')
    expect(wrapper.text()).not.toContain('页面访问明细')
    expect(wrapper.find('[data-name="click"]').exists()).toBe(false)
    expect(wrapper.find('[data-track-key="access_stats.export"]').exists()).toBe(false)
    const urls = api.get.mock.calls.map(([url]) => url)
    expect(urls).not.toContain('/visits/records')
    expect(urls).not.toContain('/visits/clicks/stats')
    expect(urls).toContain('/visits/stats')
    expect(urls).toContain('/visits/active')
    expect(wrapper.text()).toContain('实时在线（1）')
  })

  it('管理员拥有明细与点击权限时显示访问记录，且页面无操作按钮', async () => {
    allowed.add('__admin__')
    allowed.add('access_stats.view')
    allowed.add('access_stats.view_records')
    allowed.add('access_stats.view_clicks')
    allowed.add('access_stats.export')
    const wrapper = await mountStats()

    expect(wrapper.text()).toContain('访问记录')
    expect(wrapper.text()).toContain('人员访问明细')
    expect(wrapper.text()).toContain('页面访问明细')
    expect(wrapper.find('[data-name="click"]').exists()).toBe(true)
    expect(wrapper.find('[data-track-key="access_stats.export"]').exists()).toBe(false)
    expect(wrapper.find('[data-track-key="access_stats.query"]').exists()).toBe(false)
    expect(wrapper.find('[data-track-key="access_stats.reset"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('访问统计')

    wrapper.vm.handleTabChange('person')
    await flushPromises()
    expect(api.get.mock.calls.map(([url]) => url)).toContain('/visits/person-activity')

    wrapper.vm.handleTabChange('time')
    await flushPromises()
    expect(api.get.mock.calls.map(([url]) => url)).toContain('/visits/activity')
  })

  it('再次点击同一柱形筛选会清除该条件并重新查询', async () => {
    allowed.add('access_stats.view')
    allowed.add('access_stats.view_records')
    const wrapper = await mountStats()
    const chart = chartByKey(wrapper, 'access_stats.top_pages')

    chart.vm.$emit('click', { data: { page_key: 'Reports', tab_key: 'daily' } })
    await flushPromises()
    let recordCalls = api.get.mock.calls.filter(([url]) => url === '/visits/records')
    expect(recordCalls.at(-1)[1].params.page_key).toBe('Reports')

    chart.vm.$emit('click', { data: { page_key: 'Reports', tab_key: 'daily' } })
    await flushPromises()
    recordCalls = api.get.mock.calls.filter(([url]) => url === '/visits/records')
    expect(recordCalls.at(-1)[1].params.page_key).toBeUndefined()
  })

  it('筛选生效时显示当前筛选提示，切换页签后仍可见并支持清除', async () => {
    allowed.add('access_stats.view')
    allowed.add('access_stats.view_records')
    const wrapper = await mountStats()
    const chart = chartByKey(wrapper, 'access_stats.top_pages')

    chart.vm.$emit('click', { data: { page_key: 'Reports', tab_key: 'daily' } })
    await flushPromises()

    expect(wrapper.text()).toContain('当前筛选')
    expect(wrapper.text()).toContain('页面：')
    expect(wrapper.text()).toContain('Tab：')
    expect(wrapper.text()).toContain('筛选条件会作用于所有页签')

    wrapper.vm.handleTabChange('person')
    await flushPromises()
    expect(wrapper.text()).toContain('当前筛选')

    wrapper.vm.clearFilter('page')
    await flushPromises()
    expect(wrapper.text()).not.toContain('当前筛选')
    const recordCalls = api.get.mock.calls.filter(([url]) => url === '/visits/records')
    expect(recordCalls.at(-1)[1].params.page_key).toBeUndefined()
    expect(recordCalls.at(-1)[1].params.tab_key).toBeUndefined()
  })

  it('清除全部筛选会清空人员与功能条件并重新查询', async () => {
    allowed.add('access_stats.view')
    allowed.add('access_stats.view_records')
    allowed.add('access_stats.view_clicks')
    const wrapper = await mountStats()

    wrapper.vm.filters.user_id = 1
    wrapper.vm.filters.page_key = 'Reports'
    wrapper.vm.filters.tab_key = 'daily'
    wrapper.vm.filters.event_key = 'export'
    await flushPromises()
    expect(wrapper.text()).toContain('当前筛选')

    wrapper.vm.clearAllFilters()
    await flushPromises()
    expect(wrapper.text()).not.toContain('当前筛选')

    const recordCalls = api.get.mock.calls.filter(([url]) => url === '/visits/records')
    const recordParams = recordCalls.at(-1)[1].params
    expect(recordParams.user_id).toBeUndefined()
    expect(recordParams.page_key).toBeUndefined()
    expect(recordParams.tab_key).toBeUndefined()

    const clickCalls = api.get.mock.calls.filter(([url]) => url === '/visits/clicks/stats')
    expect(clickCalls.at(-1)[1].params.event_key).toBeUndefined()
  })

  it('渲染 KPI 与趋势，并按粒度重新统计', async () => {
    allowed.add('access_stats.view')
    allowed.add('access_stats.view_records')
    const wrapper = await mountStats()

    expect(wrapper.text()).toContain('总访问量')
    expect(wrapper.text()).toContain('访问页面数')
    expect(wrapper.text()).toContain('活跃用户数')
    expect(wrapper.text()).toContain('访问趋势')
    const urls = api.get.mock.calls.map(([url]) => url)
    expect(urls).toContain('/visits/user-summary')

    wrapper.vm.trendGranularity = 'hour'
    wrapper.vm.handleTrendGranularityChange()
    await flushPromises()
    const statsCalls = api.get.mock.calls.filter(([url]) => url === '/visits/stats')
    expect(statsCalls.at(-1)[1].params.trend_granularity).toBe('hour')

    wrapper.vm.pageViewMode = 'pie'
    await flushPromises()
    expect(
      wrapper.findAllComponents({ name: 'Echart' }).some(c => c.props('trackKey') === 'access_stats.top_pages_pie')
    ).toBe(true)
  })

  it('非管理员即使拥有明细权限也不显示访问记录', async () => {
    allowed.add('access_stats.view')
    allowed.add('access_stats.view_records')
    const wrapper = await mountStats()

    expect(wrapper.text()).not.toContain('访问记录')
    expect(wrapper.text()).toContain('近日人员访问情况')
  })

  it('快捷日期按钮展示数据周期并高亮当前周期', async () => {
    allowed.add('access_stats.view')
    const wrapper = await mountStats()
    const buttonByText = (text) => wrapper.findAll('button').find(button => button.text() === text)

    expect(wrapper.text()).toContain('数据周期：')
    expect(wrapper.vm.activeDatePreset).toBe('today')
    expect(wrapper.vm.dateRangeLabel).toBe(`今天（${wrapper.vm.filters.dateRange[0]}）`)
    expect(buttonByText('今天').attributes('data-type')).toBe('primary')
    expect(buttonByText('本月').attributes('data-type')).toBe('default')

    wrapper.vm.quickMonth()
    await flushPromises()

    expect(wrapper.vm.activeDatePreset).toBe('month')
    expect(wrapper.vm.dateRangeLabel).toContain('本月')
    expect(buttonByText('本月').attributes('data-type')).toBe('primary')
    expect(buttonByText('今天').attributes('data-type')).toBe('default')

    const statsCalls = api.get.mock.calls.filter(([url]) => url === '/visits/stats')
    const params = statsCalls.at(-1)[1].params
    expect(params.start_time.endsWith('-01 00:00:00')).toBe(true)

    wrapper.vm.quickYesterday()
    await flushPromises()
    expect(wrapper.vm.activeDatePreset).toBe('yesterday')
    expect(wrapper.vm.dateRangeLabel).toContain('昨天')
    expect(buttonByText('昨天').attributes('data-type')).toBe('primary')
  })

  it('具备点击权限时展示点击分布环形图并支持切换维度', async () => {
    allowed.add('access_stats.view')
    allowed.add('access_stats.view_clicks')
    const wrapper = await mountStats()

    expect(wrapper.text()).toContain('点击分布')
    expect(
      wrapper.findAllComponents({ name: 'Echart' }).some(c => c.props('trackKey') === 'access_stats.click_donut')
    ).toBe(true)

    wrapper.vm.clickDimension = 'event'
    await flushPromises()
    expect(wrapper.text()).toContain('按功能')
  })
})
