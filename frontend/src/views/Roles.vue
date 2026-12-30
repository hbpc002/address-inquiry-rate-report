<template>
  <div class="roles">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>{{ ui.labels.roles }}</span>
          <el-button v-if="userStore.hasPermission('roles.manage')" type="primary" data-track-key="roles.create" data-track-label="新增角色" @click="handleAdd">新增角色</el-button>
        </div>
      </template>

      <el-table :data="tableData" border stripe>
        <el-table-column prop="name" label="角色名称" width="120">
          <template #default="{ row }">
            <el-tag :type="row.is_system ? 'danger' : 'warning'">{{ row.name }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="description" label="描述" width="180" />
        <el-table-column label="数据范围" width="130">
          <template #default="{ row }">
            <el-tag :type="row.data_scope === 'dept' ? 'warning' : 'success'">
              {{ row.data_scope === 'dept' ? '本部门数据' : '全部数据' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="员工编辑" width="120">
          <template #default="{ row }">
            <el-tag :type="row.employee_write_scope === 'all' ? 'success' : 'warning'">
              {{ row.employee_write_scope === 'all' ? '全部员工' : '本部门' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="权限" min-width="300">
          <template #default="{ row }">
            <el-tag v-if="row.is_system" type="danger">全部权限</el-tag>
            <template v-else>
              <el-tag
                v-for="item in getPermissionSummary(row.permissions)"
                :key="item.pageKey"
                size="small"
                style="margin: 2px; cursor: default"
                :type="item.enabled === 0 ? 'info' : item.enabled === item.total ? 'success' : 'warning'"
              >
                {{ item.label }} ({{ item.enabled }}/{{ item.total }})
              </el-tag>
              <span v-if="!row.permissions">无</span>
            </template>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="280">
          <template #default="{ row }">
            <el-button v-if="userStore.hasPermission('roles.manage') && !row.is_system" type="primary" link @click="handleAssign(row)">分配人员</el-button>
            <el-button v-if="userStore.hasPermission('roles.manage') && !row.is_system" type="primary" link data-track-key="roles.edit" data-track-label="编辑" :data-track-context="row.emp_no || row.id || row.name || ''" @click="handleEdit(row)">编辑</el-button>
            <el-button v-if="userStore.hasPermission('roles.manage') && !row.is_system" type="danger" link data-track-key="roles.delete" data-track-label="删除" :data-track-context="row.emp_no || row.id || row.name || ''" @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="isEdit ? '编辑角色' : '新增角色'" width="960px" class="role-dialog">
      <el-form :model="form" label-width="96px" class="role-form">
        <el-tabs v-model="activeTab" class="role-tabs">
          <el-tab-pane label="基本信息" name="basic">
            <el-form-item label="角色名称">
              <el-input v-model="form.name" :disabled="isEdit" maxlength="50" show-word-limit />
            </el-form-item>
            <el-form-item label="描述">
              <el-input v-model="form.description" />
            </el-form-item>
          </el-tab-pane>

          <el-tab-pane label="数据范围" name="scope">
            <el-form-item label="数据范围">
              <el-radio-group v-model="form.data_scope">
                <el-radio value="all">全部数据</el-radio>
                <el-radio value="dept">仅本部门数据</el-radio>
              </el-radio-group>
              <div class="form-tip">
                “仅本部门数据”需要同时在用户管理中给用户填写所属部门，按部门路径前缀匹配。
              </div>
            </el-form-item>
            <el-form-item label="员工编辑范围">
              <el-radio-group v-model="form.employee_write_scope">
                <el-radio value="dept">仅本部门员工</el-radio>
                <el-radio value="all">全部员工</el-radio>
              </el-radio-group>
              <div class="form-tip">
                该配置只影响新增、编辑、删除、导入员工；查看范围由上面的页面数据范围控制。
              </div>
            </el-form-item>
            <el-form-item label="页面数据范围">
              <el-table :data="scopeModuleRows" border size="small" style="width: 100%">
                <el-table-column prop="label" label="页面" width="150" />
                <el-table-column label="数据范围">
                  <template #default="{ row }">
                    <el-radio-group v-model="form.data_scope_config[row.key]" size="small">
                      <el-radio value="">跟随默认</el-radio>
                      <el-radio value="all">全部数据</el-radio>
                      <el-radio value="dept">本部门数据</el-radio>
                    </el-radio-group>
                  </template>
                </el-table-column>
              </el-table>
              <div class="form-tip">
                例如全局设为“本部门数据”，再把“总体营销”单独设为“全部数据”。
              </div>
            </el-form-item>
            <el-form-item label="访问统计页面">
              <el-select
                v-model="form.data_scope_config.access_stats_pages"
                multiple
                filterable
                clearable
                placeholder="不选择表示全部页面"
                style="width: 100%"
              >
                <el-option
                  v-for="page in accessStatsPageOptions"
                  :key="page.value"
                  :label="page.label"
                  :value="page.value"
                />
              </el-select>
              <div class="form-tip">
                限制该角色在“访问统计”中能查看哪些页面的数据；留空表示全部页面。
              </div>
            </el-form-item>
          </el-tab-pane>

          <el-tab-pane name="permissions">
            <template #label>
              <span class="permission-tab-label">
                <span>权限配置</span>
                <el-tag
                  size="small"
                  effect="plain"
                  :type="allKeys.length > 0 && selectedPermissionCount === allKeys.length ? 'success' : 'info'"
                >
                  {{ selectedPermissionCount }}/{{ allKeys.length }}
                </el-tag>
              </span>
            </template>

            <div class="permission-panel">
              <div class="permission-toolbar">
                <div class="permission-toolbar-left">
                  <el-input
                    v-model="permissionSearch"
                    placeholder="搜索页面或权限名称"
                    clearable
                    class="permission-search"
                  >
                    <template #prefix>
                      <el-icon><Search /></el-icon>
                    </template>
                  </el-input>
                  <el-checkbox v-model="onlySelected">仅看已选</el-checkbox>
                </div>
                <div class="permission-toolbar-right">
                  <span class="permission-selected-count">
                    已选 {{ selectedPermissionCount }} / {{ allKeys.length }} 项
                  </span>
                  <el-checkbox
                    :indeterminate="isIndeterminate"
                    :model-value="checkAll"
                    :disabled="allKeys.length === 0"
                    @change="handleCheckAll"
                  >全选所有权限</el-checkbox>
                  <el-button
                    link
                    type="danger"
                    :disabled="selectedPermissionCount === 0"
                    @click="handleClearAll"
                  >清空</el-button>
                </div>
              </div>

              <div class="permission-workspace">
                <aside class="permission-sidebar">
                  <div class="permission-sidebar-title">权限分组</div>
                  <button
                    v-for="item in permissionGroupNav"
                    :key="item.key"
                    type="button"
                    class="permission-group-nav-item"
                    :class="{ active: permissionGroupFilter === item.key }"
                    @click="permissionGroupFilter = item.key"
                  >
                    <span class="permission-group-nav-label">{{ item.label }}</span>
                    <span class="permission-group-nav-count">{{ item.selected }}/{{ item.total }}</span>
                  </button>
                </aside>

                <div class="permission-main">
                  <div class="permission-list">
                    <el-empty
                      v-if="!visiblePermissionGroups.length"
                      description="没有匹配的权限"
                      :image-size="72"
                    />
                    <div
                      v-for="group in visiblePermissionGroups"
                      :key="group.group"
                      class="permission-group-block"
                    >
                      <div class="permission-group-header">
                        <div class="permission-group-heading">
                          <span class="permission-group-title">{{ group.group }}</span>
                          <span class="permission-group-count">
                            {{ getPermissionGroupSelectedCount(group) }}/{{ getPermissionGroupKeys(group).length }}
                          </span>
                        </div>
                        <el-checkbox
                          :indeterminate="isPermissionGroupIndeterminate(group)"
                          :model-value="isPermissionGroupAllChecked(group)"
                          @change="val => handlePermissionGroupCheckAll(group, val)"
                          size="small"
                        >全选本组</el-checkbox>
                      </div>

                      <div class="permission-page-list">
                        <div
                          v-for="page in group.pages"
                          :key="page.pageKey"
                          class="permission-page-row"
                        >
                          <div class="permission-page-info">
                            <el-checkbox
                              :indeterminate="isGroupIndeterminate(page.pageKey)"
                              :model-value="isGroupAllChecked(page.pageKey)"
                              @change="val => handleGroupCheckAll(page.pageKey, val)"
                              size="small"
                            >
                              <span class="permission-page-title">{{ page.label }}</span>
                            </el-checkbox>
                            <span class="permission-page-count">
                              {{ getPageSelectedCount(page.pageKey) }}/{{ getGroupKeys(page.pageKey).length }}
                            </span>
                          </div>
                          <el-checkbox-group
                            v-model="form.permissions"
                            class="permission-action-group"
                          >
                            <el-checkbox
                              v-for="(label, action) in page.permissions"
                              :key="`${page.pageKey}.${action}`"
                              :label="`${page.pageKey}.${action}`"
                              size="small"
                            >
                              {{ label }}
                            </el-checkbox>
                          </el-checkbox-group>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </el-tab-pane>

          <el-tab-pane name="users">
            <template #label>
              <span class="permission-tab-label">
                <span>包含人员</span>
                <el-tag
                  size="small"
                  effect="plain"
                  :type="form.user_ids.length ? 'success' : 'info'"
                >
                  {{ form.user_ids.length }}
                </el-tag>
              </span>
            </template>

            <el-form-item label="包含人员">
              <el-select
                v-model="form.user_ids"
                multiple
                filterable
                collapse-tags
                collapse-tags-tooltip
                placeholder="搜索并选择人员"
                style="width: 100%"
              >
                <el-option
                  v-for="u in allUsers"
                  :key="u.id"
                  :label="formatUserLabel(u)"
                  :value="u.id"
                />
              </el-select>
              <div class="form-tip">
                选择属于该角色的人员，保存角色后会同步更新角色成员。
              </div>
            </el-form-item>
          </el-tab-pane>
        </el-tabs>
      </el-form>
      <template #footer>
        <el-button data-track-key="roles.cancel" data-track-label="取消" @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="assignDialogVisible" :title="'分配人员 - ' + (assignRole?.name || '')" width="500px">
      <el-form label-width="80px">
        <el-form-item label="选择用户">
          <el-select
            v-model="assignUserIds"
            multiple
            filterable
            collapse-tags
            collapse-tags-tooltip
            placeholder="搜索并选择用户"
            style="width: 100%"
          >
            <el-option
              v-for="u in allUsers"
              :key="u.id"
              :label="formatUserLabel(u)"
              :value="u.id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-track-key="roles.cancel" data-track-label="取消" @click="assignDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="assignLoading" @click="handleAssignSubmit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, watch, onMounted } from 'vue'
import { api } from '../stores/user'
import { useUserStore } from '../stores/user'
import { useUiConfigStore } from '../stores/uiConfig'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search } from '@element-plus/icons-vue'
import {
  PERMISSION_REGISTRY,
  getAllPermissionKeys,
  DATA_SCOPE_MODULES,
  getPermissionGroups,
  filterPermissionGroups,
  setPermissionKeys,
} from '../permissions'
import { getTrackablePages } from '../router'

const userStore = useUserStore()
const ui = useUiConfigStore()

const registry = ref(PERMISSION_REGISTRY)
const tableData = ref([])
const dialogVisible = ref(false)
const isEdit = ref(false)
const activeTab = ref('basic')
const permissionSearch = ref('')
const permissionGroupFilter = ref('all')
const onlySelected = ref(false)
const userAssignmentLoaded = ref(true)
const form = reactive({ id: null, name: '', description: '', data_scope: 'all', employee_write_scope: 'dept', data_scope_config: {}, permissions: [], user_ids: [] })
const scopeModuleRows = Object.entries(DATA_SCOPE_MODULES).map(([key, label]) => ({ key, label }))
const accessStatsPageOptions = getTrackablePages()

const assignDialogVisible = ref(false)
const assignRole = ref(null)
const assignUserIds = ref([])
const allUsers = ref([])
const assignLoading = ref(false)

const allKeys = computed(() => {
  const keys = []
  for (const [page, info] of Object.entries(registry.value)) {
    for (const action of Object.keys(info.permissions)) {
      keys.push(`${page}.${action}`)
    }
  }
  return keys.length ? keys : getAllPermissionKeys()
})

const permissionGroups = computed(() => getPermissionGroups(registry.value))

const selectedKeySet = computed(() => new Set(form.permissions))
const selectedPermissionCount = computed(() =>
  allKeys.value.filter(key => selectedKeySet.value.has(key)).length
)

const permissionGroupNav = computed(() => {
  const nav = [{
    key: 'all',
    label: '全部权限',
    selected: selectedPermissionCount.value,
    total: allKeys.value.length,
  }]
  for (const group of permissionGroups.value) {
    const keys = getPermissionGroupKeys(group)
    nav.push({
      key: group.group,
      label: group.group,
      selected: keys.filter(key => selectedKeySet.value.has(key)).length,
      total: keys.length,
    })
  }
  return nav
})

const filteredPermissionGroups = computed(() => filterPermissionGroups(permissionGroups.value, {
  search: permissionSearch.value,
  onlySelected: onlySelected.value,
  selectedKeys: form.permissions,
}))

const visiblePermissionGroups = computed(() => {
  if (permissionGroupFilter.value === 'all') return filteredPermissionGroups.value
  return filteredPermissionGroups.value.filter(group => group.group === permissionGroupFilter.value)
})

watch(permissionSearch, (value) => {
  if (String(value || '').trim()) permissionGroupFilter.value = 'all'
})

const checkAll = computed(() =>
  allKeys.value.length > 0 && selectedPermissionCount.value === allKeys.value.length
)
const isIndeterminate = computed(() =>
  selectedPermissionCount.value > 0 && selectedPermissionCount.value < allKeys.value.length
)

function handleCheckAll(val) {
  form.permissions = val ? [...allKeys.value] : []
}

function handleClearAll() {
  form.permissions = []
}

function parsePermissions(permissions) {
  try {
    const obj = JSON.parse(permissions || '{}')
    const sorted = {}
    for (const key of allKeys.value) {
      if (obj[key] === true) {
        sorted[key] = true
      }
    }
    return sorted
  } catch {
    return {}
  }
}

function getPermissionSummary(permissionsStr) {
  try {
    const obj = JSON.parse(permissionsStr || '{}')
    return Object.entries(registry.value).map(([pageKey, pageInfo]) => {
      const actions = Object.keys(pageInfo.permissions)
      const enabledCount = actions.filter(a => obj[`${pageKey}.${a}`] === true).length
      return { pageKey, label: pageInfo.label, enabled: enabledCount, total: actions.length }
    })
  } catch {
    return []
  }
}

function getGroupKeys(pageKey) {
  const pageInfo = registry.value[pageKey]
  if (!pageInfo) return []
  return Object.keys(pageInfo.permissions).map(a => `${pageKey}.${a}`)
}

function getPageSelectedCount(pageKey) {
  return getGroupKeys(pageKey).filter(key => selectedKeySet.value.has(key)).length
}

function isGroupAllChecked(pageKey) {
  const groupKeys = getGroupKeys(pageKey)
  return groupKeys.length > 0 && groupKeys.every(k => selectedKeySet.value.has(k))
}

function isGroupIndeterminate(pageKey) {
  const groupKeys = getGroupKeys(pageKey)
  const checkedCount = groupKeys.filter(k => selectedKeySet.value.has(k)).length
  return checkedCount > 0 && checkedCount < groupKeys.length
}

function handleGroupCheckAll(pageKey, checked) {
  form.permissions = setPermissionKeys(form.permissions, getGroupKeys(pageKey), checked)
}

function getPermissionGroupKeys(group) {
  return group.pages.flatMap(page => getGroupKeys(page.pageKey))
}

function getPermissionGroupSelectedCount(group) {
  return getPermissionGroupKeys(group).filter(key => selectedKeySet.value.has(key)).length
}

function isPermissionGroupAllChecked(group) {
  const keys = getPermissionGroupKeys(group)
  return keys.length > 0 && keys.every(k => selectedKeySet.value.has(k))
}

function isPermissionGroupIndeterminate(group) {
  const keys = getPermissionGroupKeys(group)
  const checkedCount = keys.filter(k => selectedKeySet.value.has(k)).length
  return checkedCount > 0 && checkedCount < keys.length
}

function handlePermissionGroupCheckAll(group, checked) {
  form.permissions = setPermissionKeys(form.permissions, getPermissionGroupKeys(group), checked)
}

function resetPermissionView() {
  activeTab.value = 'basic'
  permissionSearch.value = ''
  permissionGroupFilter.value = 'all'
  onlySelected.value = false
}

function formatUserLabel(user) {
  const base = user.display_name ? `${user.username} (${user.display_name})` : user.username
  const group = user.department_group_name || user.dept
  return group ? `${base} - ${group}` : base
}

async function loadRegistry() {
  try {
    const res = await api.get('/roles/permissions')
    if (res.data && Object.keys(res.data).length) {
      registry.value = res.data
    }
  } catch (e) {
    registry.value = PERMISSION_REGISTRY
  }
}

async function loadData() {
  try {
    const res = await api.get('/roles/all')
    tableData.value = res.data
  } catch (e) {
    ElMessage.error('加载失败')
  }
}

function handleAdd() {
  Object.assign(form, {
    id: null,
    name: '',
    description: '',
    data_scope: 'all',
    employee_write_scope: 'dept',
    data_scope_config: {},
    permissions: [...allKeys.value],
    user_ids: [],
  })
  isEdit.value = false
  userAssignmentLoaded.value = true
  resetPermissionView()
  dialogVisible.value = true
  if (userStore.hasPermission('roles.manage')) {
    loadAllUsers()
  }
}

async function handleEdit(row) {
  const perms = parsePermissions(row.permissions)
  Object.assign(form, {
    id: row.id,
    name: row.name,
    description: row.description,
    data_scope: row.data_scope || 'all',
    employee_write_scope: row.employee_write_scope || 'dept',
    data_scope_config: parseScopeConfig(row.data_scope_config),
    permissions: Object.keys(perms),
    user_ids: [],
  })
  isEdit.value = true
  resetPermissionView()
  userAssignmentLoaded.value = false
  if (userStore.hasPermission('roles.manage')) {
    loadAllUsers()
    try {
      const users = await fetchRoleUsers(row.id)
      if (form.id !== row.id) return
      form.user_ids = users.map(u => u.id)
      userAssignmentLoaded.value = true
    } catch (e) {
      if (form.id !== row.id) return
      ElMessage.error('加载角色人员失败')
    }
  }
  dialogVisible.value = true
}

function parseScopeConfig(value) {
  try {
    const obj = typeof value === 'string' ? JSON.parse(value || '{}') : (value || {})
    return obj && typeof obj === 'object' ? obj : {}
  } catch {
    return {}
  }
}

async function handleSubmit() {
  try {
    const permObj = {}
    form.permissions.forEach(p => { permObj[p] = true })
    const scopeConfig = {}
    for (const [key, value] of Object.entries(form.data_scope_config || {})) {
      if (value === 'all' || value === 'dept') scopeConfig[key] = value
    }
    const accessPages = form.data_scope_config?.access_stats_pages
    if (Array.isArray(accessPages) && accessPages.length) {
      scopeConfig.access_stats_pages = accessPages
    }
    for (const key of allKeys.value) {
      if (!permObj[key]) permObj[key] = false
    }
    let roleId = form.id
    if (isEdit.value) {
      await api.put(`/roles/${form.id}`, {
        permissions: permObj,
        description: form.description,
        data_scope: form.data_scope,
        employee_write_scope: form.employee_write_scope,
        data_scope_config: scopeConfig,
      })
      ElMessage.success('更新成功')
    } else {
      const res = await api.post('/roles', {
        name: form.name,
        description: form.description,
        data_scope: form.data_scope,
        employee_write_scope: form.employee_write_scope,
        data_scope_config: scopeConfig,
        permissions: permObj,
      })
      roleId = res.data?.id
      ElMessage.success('创建成功')
    }
    if (roleId && userStore.hasPermission('roles.manage') && userAssignmentLoaded.value) {
      await api.put(`/roles/${roleId}/users`, { user_ids: form.user_ids })
    }
    dialogVisible.value = false
    loadData()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '操作失败')
  }
}

async function handleDelete(row) {
  try {
    await ElMessageBox.confirm(`确定要删除角色"${row.name}"吗？`, '提示', { type: 'warning' })
    await api.delete(`/roles/${row.id}`)
    ElMessage.success('删除成功')
    loadData()
  } catch (e) {
    if (e !== 'cancel') {
      ElMessage.error(e.response?.data?.detail || '删除失败')
    }
  }
}

async function loadAllUsers() {
  try {
    const res = await api.get('/roles/all-users')
    allUsers.value = res.data
  } catch (e) {
    ElMessage.error('加载用户列表失败')
  }
}

async function fetchRoleUsers(roleId) {
  const res = await api.get(`/roles/${roleId}/users`)
  return res.data || []
}

async function loadRoleUsers(roleId) {
  try {
    const users = await fetchRoleUsers(roleId)
    assignUserIds.value = users.map(u => u.id)
  } catch (e) {
    ElMessage.error('加载已分配用户失败')
  }
}

async function handleAssign(row) {
  assignRole.value = row
  assignUserIds.value = []
  assignDialogVisible.value = true
  await Promise.all([loadAllUsers(), loadRoleUsers(row.id)])
}

async function handleAssignSubmit() {
  assignLoading.value = true
  try {
    await api.put(`/roles/${assignRole.value.id}/users`, { user_ids: assignUserIds.value })
    ElMessage.success('分配成功')
    assignDialogVisible.value = false
    loadData()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '分配失败')
  } finally {
    assignLoading.value = false
  }
}

onMounted(async () => {
  await loadRegistry()
  loadData()
})
</script>

<style scoped>
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.form-tip {
  width: 100%;
  color: #909399;
  font-size: 12px;
  line-height: 1.6;
}

.permission-tab-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.permission-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.permission-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.permission-toolbar-left,
.permission-toolbar-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.permission-search {
  width: 240px;
}

.permission-selected-count {
  color: #606266;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.permission-toolbar :deep(.el-checkbox) {
  margin-right: 0;
}

.permission-workspace {
  display: flex;
  height: 460px;
  max-height: calc(100vh - 270px);
  min-height: 320px;
  overflow: hidden;
  background: #fff;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
}

.permission-sidebar {
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
  gap: 4px;
  width: 176px;
  padding: 10px 8px;
  overflow-y: auto;
  background: #fafafa;
  border-right: 1px solid #ebeef5;
}

.permission-sidebar-title {
  padding: 2px 10px 8px;
  color: #909399;
  font-size: 12px;
  font-weight: 600;
}

.permission-group-nav-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  border: none;
  border-radius: 4px;
  background: transparent;
  color: #606266;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.15s, color 0.15s;
}

.permission-group-nav-item:hover {
  background: #f0f2f5;
}

.permission-group-nav-item.active {
  background: #ecf5ff;
  color: #409eff;
  font-weight: 500;
}

.permission-group-nav-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.permission-group-nav-count {
  flex-shrink: 0;
  color: #909399;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.permission-group-nav-item.active .permission-group-nav-count {
  color: #409eff;
}

.permission-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  background: #fff;
}

.permission-list {
  flex: 1;
  min-height: 0;
  padding: 12px 16px;
  overflow-y: auto;
}

.permission-group-block + .permission-group-block {
  margin-top: 16px;
}

.permission-group-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 10px;
  margin-bottom: 8px;
  background: #f5f7fa;
  border-radius: 4px;
}

.permission-group-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.permission-group-title {
  color: #303133;
  font-size: 13px;
  font-weight: 600;
}

.permission-group-count {
  color: #909399;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.permission-group-header :deep(.el-checkbox) {
  margin-right: 0;
}

.permission-page-list {
  display: flex;
  flex-direction: column;
}

.permission-page-row {
  display: flex;
  align-items: flex-start;
  gap: 16px;
  padding: 8px 10px;
  border-bottom: 1px solid #f0f2f5;
}

.permission-page-row:last-child {
  border-bottom: none;
}

.permission-page-row:hover {
  background: #fafcff;
}

.permission-page-info {
  display: flex;
  align-items: center;
  flex-shrink: 0;
  gap: 4px;
  width: 158px;
  min-height: 28px;
}

.permission-page-info :deep(.el-checkbox) {
  height: auto;
  margin-right: 0;
}

.permission-page-info :deep(.el-checkbox__label) {
  padding-left: 6px;
}

.permission-page-title {
  color: #303133;
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
}

.permission-page-count {
  flex-shrink: 0;
  color: #909399;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.permission-action-group {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  gap: 2px 0;
  min-width: 0;
}

.permission-action-group :deep(.el-checkbox) {
  height: 28px;
  margin-right: 16px;
}

.permission-action-group :deep(.el-checkbox__label) {
  font-size: 13px;
}

.permission-list :deep(.el-empty) {
  padding: 24px 0;
}

@media (max-width: 768px) {
  .permission-toolbar-left,
  .permission-toolbar-right {
    width: 100%;
  }

  .permission-search {
    flex: 1;
    min-width: 180px;
  }

  .permission-workspace {
    flex-direction: column;
    height: auto;
    max-height: none;
  }

  .permission-sidebar {
    flex-direction: row;
    flex-wrap: wrap;
    width: 100%;
    padding: 8px;
    border-right: none;
    border-bottom: 1px solid #ebeef5;
  }

  .permission-sidebar-title {
    display: none;
  }

  .permission-group-nav-item {
    width: auto;
  }

  .permission-list {
    max-height: 50vh;
  }

  .permission-page-row {
    flex-direction: column;
    gap: 4px;
  }

  .permission-page-info {
    width: 100%;
  }
}
</style>
