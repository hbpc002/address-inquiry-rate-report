import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { computed, h, inject, provide } from 'vue'

vi.mock('../src/stores/user', () => {
  const get = vi.fn()
  const post = vi.fn()
  const put = vi.fn()
  const del = vi.fn()
  return {
    api: { get, post, put, delete: del },
    useUserStore: vi.fn(() => ({
      hasPermission: vi.fn(() => true)
    }))
  }
})

vi.mock('../src/stores/uiConfig', () => ({
  useUiConfigStore: vi.fn(() => ({ labels: { roles: '角色管理' } }))
}))

vi.mock('../src/router', () => ({
  getTrackablePages: vi.fn(() => [])
}))

vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
  ElMessageBox: { confirm: vi.fn(() => Promise.resolve()) }
}))

import { api } from '../src/stores/user'
import Roles from '../src/views/Roles.vue'

const users = [
  { id: 11, username: 'zhangsan', display_name: '张三', department_group_name: '一组' },
  { id: 12, username: 'lisi', display_name: '李四', department_group_name: '二组' }
]

const role = {
  id: 7,
  name: '分析员',
  description: '测试角色',
  permissions: JSON.stringify({ 'dashboard.view': true, 'marketing.view': true }),
  data_scope: 'all',
  employee_write_scope: 'dept',
  data_scope_config: '{}',
  is_system: false
}

const tableStub = {
  name: 'ElTable',
  props: ['data'],
  setup(props, { slots }) {
    provide('tableRow', computed(() => (props.data && props.data[0]) || {}))
    return () => h('div', { class: 'el-table-stub' }, slots.default ? slots.default() : [])
  }
}

const tableColumnStub = {
  name: 'ElTableColumn',
  setup(_, { slots }) {
    const tableRow = inject('tableRow', computed(() => ({})))
    return () => h('div', { class: 'el-table-column-stub' }, slots.default
      ? slots.default({ row: tableRow.value })
      : [])
  }
}

const checkboxStub = {
  props: ['modelValue', 'indeterminate', 'disabled', 'label', 'size'],
  emits: ['update:modelValue', 'change'],
  template: `
    <label class="el-checkbox-stub">
      <input
        type="checkbox"
        :checked="Array.isArray(modelValue) ? modelValue.includes(label) : !!modelValue"
        :disabled="disabled"
        :data-label="label"
        @change="$emit('change', $event.target.checked)"
      />
      <slot />
    </label>
  `
}

const stubs = {
  'el-card': { template: '<div><slot name="header" /><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-input': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />'
  },
  'el-dialog': {
    props: ['modelValue', 'title'],
    template: '<div v-if="modelValue" class="el-dialog-stub"><slot /><slot name="footer" /></div>'
  },
  'el-tabs': { template: '<div class="el-tabs-stub"><slot /></div>' },
  'el-tab-pane': { template: '<div class="el-tab-pane-stub"><slot name="label" /><slot /></div>' },
  'el-tag': { template: '<span class="el-tag-stub"><slot /></span>' },
  'el-checkbox': checkboxStub,
  'el-checkbox-group': { template: '<div class="el-checkbox-group-stub"><slot /></div>' },
  'el-radio-group': { template: '<div><slot /></div>' },
  'el-radio': { template: '<label><slot /></label>' },
  'el-select': { template: '<div class="el-select-stub"><slot /></div>' },
  'el-option': { props: ['label'], template: '<div class="el-option-stub">{{ label }}</div>' },
  'el-empty': { props: ['description'], template: '<div class="el-empty-stub">{{ description }}</div>' },
  'el-icon': { template: '<span><slot /></span>' },
  Search: { template: '<span />' },
  'el-button': {
    props: ['disabled'],
    emits: ['click'],
    template: '<button class="el-button-stub" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>'
  },
  'el-table': tableStub,
  'el-table-column': tableColumnStub,
}

function findButton(wrapper, text) {
  return wrapper.findAll('button').find(button => button.text().trim() === text)
}

async function mountAndOpenEdit() {
  const wrapper = mount(Roles, {
    global: { stubs }
  })
  await flushPromises()
  await flushPromises()
  await findButton(wrapper, '编辑').trigger('click')
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.clearAllMocks()
  api.get.mockImplementation((url) => {
    if (url === '/roles/permissions') return Promise.resolve({ data: {} })
    if (url === '/roles/all') return Promise.resolve({ data: [role] })
    if (url === '/roles/all-users') return Promise.resolve({ data: users })
    if (url === '/roles/7/users') return Promise.resolve({ data: [users[0]] })
    return Promise.resolve({ data: [] })
  })
  api.put.mockResolvedValue({ data: { id: 7 } })
  api.post.mockResolvedValue({ data: { id: 7 } })
})

describe('Roles edit dialog permission panel', () => {
  it('renders grouped permission navigation and selected count', async () => {
    const wrapper = await mountAndOpenEdit()

    expect(wrapper.find('.permission-panel').exists()).toBe(true)
    expect(wrapper.find('.permission-selected-count').text()).toContain('已选 2 /')
    expect(wrapper.findAll('.permission-group-nav-item')).toHaveLength(7)
    expect(wrapper.text()).toContain('全部权限')
    expect(wrapper.text()).toContain('权限分组')
  })

  it('filters visible permission rows by search keyword', async () => {
    const wrapper = await mountAndOpenEdit()

    await wrapper.find('input.permission-search').setValue('查看接话绩效')
    await flushPromises()

    const rows = wrapper.findAll('.permission-page-row')
    expect(rows).toHaveLength(1)
    expect(rows[0].text()).toContain('团队管理')
    expect(rows[0].text()).toContain('查看接话绩效')
    expect(rows[0].text()).not.toContain('工作量详单')
  })

  it('filters permission rows by selected group', async () => {
    const wrapper = await mountAndOpenEdit()

    const agentGroup = wrapper.findAll('.permission-group-nav-item')
      .find(item => item.text().includes('智能助手'))
    await agentGroup.trigger('click')
    await flushPromises()

    const rows = wrapper.findAll('.permission-page-row')
    expect(rows).toHaveLength(1)
    expect(rows[0].text()).toContain('智能助手')
  })

  it('clears all selected permissions', async () => {
    const wrapper = await mountAndOpenEdit()

    await findButton(wrapper, '清空').trigger('click')
    await flushPromises()

    expect(wrapper.find('.permission-selected-count').text()).toContain('已选 0 /')
  })
})


describe('Roles edit dialog included users tab', () => {
  it('loads role members and all users in the included personnel tab', async () => {
    const wrapper = await mountAndOpenEdit()
    await flushPromises()

    expect(api.get).toHaveBeenCalledWith('/roles/7/users')
    expect(api.get).toHaveBeenCalledWith('/roles/all-users')
    expect(wrapper.text()).toContain('包含人员')
    expect(wrapper.text()).toContain('zhangsan (张三) - 一组')
    expect(wrapper.text()).toContain('lisi (李四) - 二组')
  })

  it('saves selected role members when submitting the edit dialog', async () => {
    const wrapper = await mountAndOpenEdit()
    await flushPromises()

    await findButton(wrapper, '确定').trigger('click')
    await flushPromises()

    expect(api.put).toHaveBeenCalledWith('/roles/7/users', { user_ids: [11] })
  })
})
