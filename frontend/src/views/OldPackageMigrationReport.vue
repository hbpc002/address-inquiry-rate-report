<template>
  <div class="old-package-migration-report">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>{{ ui.labels.old_package_migration_report }}</span>
          <el-button v-if="userStore.hasPermission('old_package_migration_report.export')" type="success" size="small" @click="handleExport">
            导出当前维度
          </el-button>
        </div>
      </template>

      <el-form inline>
        <el-form-item label="查询方式">
          <el-radio-group v-model="searchForm.type">
            <el-radio value="day">按天</el-radio>
            <el-radio value="month">按月</el-radio>
            <el-radio value="range">自定义</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="searchForm.type === 'day'" label="数据日期">
          <el-date-picker v-model="searchForm.date" type="date" value-format="YYYY-MM-DD" placeholder="选择日期" />
        </el-form-item>
        <el-form-item v-if="searchForm.type === 'month'" label="数据月份">
          <el-date-picker v-model="searchForm.month" type="month" value-format="YYYY-MM" placeholder="选择月份" />
        </el-form-item>
        <el-form-item v-if="searchForm.type === 'range'" label="开始日期">
          <el-date-picker v-model="searchForm.start_date" type="date" value-format="YYYY-MM-DD" />
        </el-form-item>
        <el-form-item v-if="searchForm.type === 'range'" label="结束日期">
          <el-date-picker v-model="searchForm.end_date" type="date" value-format="YYYY-MM-DD" />
        </el-form-item>
        <el-form-item label="部门组">
          <el-select v-model="searchForm.department_group" placeholder="全部部门组" clearable filterable style="width: 150px">
            <el-option v-for="item in options.department_groups" :key="item" :label="item" :value="item" />
          </el-select>
        </el-form-item>
        <el-form-item label="班组">
          <el-select v-model="searchForm.team" placeholder="全部班组" clearable filterable style="width: 160px">
            <el-option v-for="item in options.teams" :key="item" :label="item" :value="item" />
          </el-select>
        </el-form-item>
        <el-form-item label="班级">
          <el-select v-model="searchForm.class_name" placeholder="全部班级" clearable filterable style="width: 140px">
            <el-option v-for="item in options.classes" :key="item" :label="item" :value="item" />
          </el-select>
        </el-form-item>
        <el-form-item label="呼入呼出">
          <el-select v-model="searchForm.direction" placeholder="全部" clearable style="width: 120px">
            <el-option v-for="item in directions" :key="item" :label="item" :value="item" />
          </el-select>
        </el-form-item>
        <el-form-item label="旧产品">
          <el-input v-model="searchForm.old_product_name" placeholder="旧产品名称" clearable style="width: 130px" />
        </el-form-item>
        <el-form-item label="新产品">
          <el-input v-model="searchForm.new_product_name" placeholder="新产品名称" clearable style="width: 130px" />
        </el-form-item>
        <el-form-item label="姓名">
          <el-input v-model="searchForm.name" placeholder="姓名" clearable style="width: 100px" />
        </el-form-item>
        <el-form-item label="工号">
          <el-input v-model="searchForm.emp_no" placeholder="工号" clearable style="width: 110px" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="loadData">查询</el-button>
          <el-button @click="resetFilters">重置</el-button>
        </el-form-item>
      </el-form>

      <el-row class="stats-row">
        <div class="stat-item highlight">
          <el-statistic title="迁转量" :value="stats.migration_count" />
          <div class="stat-rate">迁转率 {{ formatRate(stats.migration_rate) }}</div>
        </div>
        <div class="stat-item">
          <el-statistic title="接触量" :value="stats.contact_count" />
        </div>
        <div class="stat-item">
          <el-statistic title="用户标签表命中量" :value="stats.hit_user_info_count" />
          <div class="stat-rate">命中率 {{ formatRate(stats.hit_user_info_rate) }}</div>
        </div>
        <div class="stat-item">
          <el-statistic title="旧产品命中量" :value="stats.hit_old_product_count" />
          <div class="stat-rate">命中率 {{ formatRate(stats.hit_old_product_rate) }}</div>
        </div>
        <div class="stat-item">
          <el-statistic title="直办命中量" :value="stats.hit_xs_count" />
          <div class="stat-rate">命中率 {{ formatRate(stats.hit_xs_rate) }}</div>
        </div>
        <div class="stat-item">
          <el-statistic title="涉及员工" :value="stats.people_count" />
          <div class="stat-rate">呼入 {{ stats.call_in_count || 0 }} / 呼出 {{ stats.call_out_count || 0 }}</div>
        </div>
      </el-row>

      <el-row v-if="result.teams.length" :gutter="16" class="chart-row">
        <el-col :xs="24" :lg="12">
          <el-card shadow="hover" class="chart-card">
            <Echart :options="teamChartOptions" height="320px" />
          </el-card>
        </el-col>
        <el-col :xs="24" :lg="12">
          <el-card shadow="hover" class="chart-card">
            <Echart :options="trendChartOptions" height="320px" />
          </el-card>
        </el-col>
      </el-row>

      <el-row v-if="migrationProductItems.length" :gutter="16" class="chart-row">
        <el-col :span="24">
          <el-card shadow="hover" class="chart-card">
            <Echart :options="migrationProductChartOptions" height="360px" />
          </el-card>
        </el-col>
      </el-row>

      <el-tabs v-model="activeTab" @tab-change="handleTabChange">
        <el-tab-pane label="员工" name="employee" />
        <el-tab-pane label="班组" name="team" />
        <el-tab-pane label="班级" name="class" />
        <el-tab-pane label="按日" name="day" />
        <el-tab-pane label="呼入呼出" name="direction" />
        <el-tab-pane label="旧套餐" name="old_product" />
        <el-tab-pane label="新套餐" name="new_product" />
      </el-tabs>

      <el-table
        :data="pagedRows"
        border
        stripe
        max-height="calc(100vh - 520px)"
        :default-sort="{ prop: 'migration_count', order: 'descending' }"
        show-summary
        :summary-method="summaryMethod"
        @sort-change="handleSortChange"
      >
          <template v-if="activeTab === 'employee'">
            <el-table-column prop="user_code" label="客服工号" width="120" />
            <el-table-column prop="name" label="姓名" width="90" />
            <el-table-column prop="team" label="班组" width="140" show-overflow-tooltip />
            <el-table-column prop="dept" label="部门" min-width="150" show-overflow-tooltip />
            <el-table-column prop="dept_group" label="部门组" width="120" show-overflow-tooltip />
            <el-table-column prop="class_name" label="班级" width="100" />
          </template>
          <template v-else-if="activeTab === 'team'">
            <el-table-column prop="dept_group" label="部门组" width="120" />
            <el-table-column prop="dept" label="部门" min-width="150" show-overflow-tooltip />
            <el-table-column prop="team" label="班组" min-width="130" />
            <el-table-column prop="leader" label="组长" width="100" show-overflow-tooltip />
            <el-table-column prop="people" label="人数" width="70" />
          </template>
          <template v-else-if="activeTab === 'class'">
            <el-table-column prop="dept_group" label="部门组" width="120" />
            <el-table-column prop="dept" label="部门" min-width="150" show-overflow-tooltip />
            <el-table-column prop="class_name" label="班级" min-width="120" />
            <el-table-column prop="people" label="人数" width="70" />
          </template>
          <template v-else-if="activeTab === 'day'">
            <el-table-column prop="date" label="数据日期" width="120" />
            <el-table-column prop="people" label="人数" width="70" />
          </template>
          <template v-else-if="activeTab === 'direction'">
            <el-table-column prop="direction" label="呼入呼出" width="120" />
            <el-table-column prop="people" label="人数" width="70" />
          </template>
          <template v-else-if="activeTab === 'old_product'">
            <el-table-column prop="old_product_id" label="旧产品ID" width="130" />
            <el-table-column prop="old_product_name" label="旧产品名称" min-width="160" show-overflow-tooltip />
            <el-table-column prop="people" label="人数" width="70" />
          </template>
          <template v-else>
            <el-table-column prop="new_product_id" label="新产品ID" width="130" />
            <el-table-column prop="new_product_name" label="新产品名称" min-width="160" show-overflow-tooltip />
            <el-table-column prop="people" label="人数" width="70" />
          </template>
          <el-table-column
            prop="migration_count"
            label="迁转量"
            width="100"
            sortable="custom"
            class-name="migration-col"
            label-class-name="migration-col-header"
          />
          <el-table-column
            prop="migration_rate"
            label="迁转率"
            width="110"
            sortable="custom"
            class-name="migration-col"
            label-class-name="migration-col-header"
          >
            <template #default="{ row }">{{ formatRate(row.migration_rate) }}</template>
          </el-table-column>
          <el-table-column prop="contact_count" label="接触量" width="90" sortable="custom" />
          <el-table-column prop="hit_user_info_count" label="用户标签表命中" width="120" sortable="custom" />
          <el-table-column prop="hit_user_info_rate" label="用户标签表命中率" width="140">
            <template #default="{ row }">{{ formatRate(row.hit_user_info_rate) }}</template>
          </el-table-column>
          <el-table-column prop="hit_old_product_count" label="旧产品命中" width="105" sortable="custom" />
          <el-table-column prop="hit_old_product_rate" label="旧产品命中率" width="120">
            <template #default="{ row }">{{ formatRate(row.hit_old_product_rate) }}</template>
          </el-table-column>
          <el-table-column prop="hit_xs_count" label="直办命中" width="95" sortable="custom" />
          <el-table-column prop="hit_xs_rate" label="直办命中率" width="110">
            <template #default="{ row }">{{ formatRate(row.hit_xs_rate) }}</template>
          </el-table-column>
          <el-table-column prop="call_in_count" label="呼入量" width="90" />
          <el-table-column prop="call_out_count" label="呼出量" width="90" />
        </el-table>
        <el-pagination
          v-if="sortedRows.length > 0"
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[10, 20, 50, 100]"
          :total="sortedRows.length"
          layout="total, sizes, prev, pager, next, jumper"
          style="margin-top: 15px; justify-content: flex-end"
        />
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive, computed, watch, onMounted } from 'vue'
import { api, useUserStore } from '../stores/user'
import { useUiConfigStore } from '../stores/uiConfig'
import { ElMessage } from 'element-plus'
import { downloadBlob } from '../utils/download'
import Echart from '../components/Echart.vue'

const userStore = useUserStore()
const ui = useUiConfigStore()
const now = new Date()
const defaultMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
const directions = ['呼入', '呼出', '呼出失败', '呼入失败']

const searchForm = reactive({
  type: 'month',
  date: '',
  month: defaultMonth,
  start_date: '',
  end_date: '',
  department_group: '',
  team: '',
  class_name: '',
  direction: '',
  old_product_name: '',
  new_product_name: '',
  name: '',
  emp_no: ''
})
const stats = reactive({
  contact_count: 0,
  hit_user_info_count: 0,
  hit_old_product_count: 0,
  hit_xs_count: 0,
  migration_count: 0,
  hit_user_info_rate: null,
  hit_old_product_rate: null,
  hit_xs_rate: null,
  migration_rate: null,
  call_in_count: 0,
  call_out_count: 0,
  people_count: 0
})
const options = reactive({
  teams: [],
  classes: [],
  department_groups: [],
  directions: [],
  old_products: [],
  new_products: []
})
const emptyResult = () => ({
  stats: {},
  employees: [],
  teams: [],
  classes: [],
  days: [],
  directions: [],
  old_products: [],
  new_products: [],
  options: {}
})
const result = ref(emptyResult())
const activeTab = ref('employee')
const currentPage = ref(1)
const pageSize = ref(20)
const sortProp = ref('migration_count')
const sortOrder = ref('descending')

const dimensionKey = computed(() => ({
  employee: 'employees',
  team: 'teams',
  class: 'classes',
  day: 'days',
  direction: 'directions',
  old_product: 'old_products',
  new_product: 'new_products'
}[activeTab.value]))

const dimensionRows = computed(() => {
  if (!dimensionKey.value) return []
  return result.value[dimensionKey.value] || []
})

const sortedRows = computed(() => {
  const rows = [...dimensionRows.value]
  const { value: prop } = sortProp
  const { value: order } = sortOrder
  if (!prop || !order) return rows
  const direction = order === 'ascending' ? 1 : -1
  return rows.sort((a, b) => {
    const av = a?.[prop]
    const bv = b?.[prop]
    const an = av == null ? null : Number(av)
    const bn = bv == null ? null : Number(bv)
    if (an != null && bn != null && Number.isFinite(an) && Number.isFinite(bn)) return (an - bn) * direction
    return String(av ?? '').localeCompare(String(bv ?? ''), 'zh-Hans-CN') * direction
  })
})

const pagedRows = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return sortedRows.value.slice(start, start + pageSize.value)
})

const teamChartOptions = computed(() => {
  const items = [...(result.value.teams || [])]
    .sort((a, b) => (Number(b.migration_count) || 0) - (Number(a.migration_count) || 0))
    .slice(0, 10)
  return {
    title: { text: '班组迁转排行', left: 8, top: 6, textStyle: { fontSize: 14 } },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: params => {
        const item = items[params[0]?.dataIndex]
        const lines = [item?.team || '-']
        if (item?.leader) lines.push(`组长：${item.leader}`)
        lines.push(`迁转量：${item?.migration_count ?? 0}`)
        lines.push(`迁转率：${formatRate(item?.migration_rate)}`)
        lines.push(`接触量：${item?.contact_count ?? 0}`)
        return lines.join('<br/>')
      }
    },
    legend: { top: 6, data: ['迁转量', '接触量'] },
    grid: { left: 55, right: 55, top: 52, bottom: 78 },
    xAxis: {
      type: 'category',
      data: items.map(item => item.team),
      axisLabel: { interval: 0, rotate: 30, width: 90, overflow: 'truncate' }
    },
    yAxis: [
      {
        type: 'value',
        name: '迁转量',
        minInterval: 1,
        axisLine: { show: true, lineStyle: { color: '#67C23A' } },
        axisLabel: { color: '#67C23A' },
        nameTextStyle: { color: '#67C23A' }
      },
      {
        type: 'value',
        name: '接触量',
        minInterval: 1,
        splitLine: { show: false },
        axisLine: { show: true, lineStyle: { color: '#A0CFFF' } },
        axisLabel: { color: '#A0CFFF' },
        nameTextStyle: { color: '#A0CFFF' }
      }
    ],
    series: [
      {
        name: '迁转量',
        type: 'bar',
        yAxisIndex: 0,
        barMaxWidth: 28,
        data: items.map(item => item.migration_count || 0),
        itemStyle: { color: '#67C23A', borderRadius: [4, 4, 0, 0] },
        label: { show: true, position: 'top', color: '#67C23A', fontWeight: 600 }
      },
      {
        name: '接触量',
        type: 'bar',
        yAxisIndex: 1,
        barMaxWidth: 28,
        data: items.map(item => item.contact_count || 0),
        itemStyle: { color: '#A0CFFF', opacity: 0.45, borderRadius: [4, 4, 0, 0] }
      }
    ]
  }
})

const trendChartOptions = computed(() => {
  const items = result.value.days || []
  return {
    title: { text: '每日迁转趋势', left: 8, top: 6, textStyle: { fontSize: 14 } },
    tooltip: {
      trigger: 'axis',
      formatter: params => {
        const item = items[params[0]?.dataIndex]
        const lines = [item?.date || '-']
        lines.push(`迁转量：${item?.migration_count ?? 0}`)
        lines.push(`迁转率：${formatRate(item?.migration_rate)}`)
        lines.push(`接触量：${item?.contact_count ?? 0}`)
        return lines.join('<br/>')
      }
    },
    legend: { top: 6, data: ['迁转量', '接触量'] },
    grid: { left: 55, right: 55, top: 52, bottom: 40 },
    xAxis: { type: 'category', data: items.map(item => item.date) },
    yAxis: [
      {
        type: 'value',
        name: '迁转量',
        minInterval: 1,
        axisLine: { show: true, lineStyle: { color: '#67C23A' } },
        axisLabel: { color: '#67C23A' },
        nameTextStyle: { color: '#67C23A' }
      },
      {
        type: 'value',
        name: '接触量',
        minInterval: 1,
        splitLine: { show: false },
        axisLine: { show: true, lineStyle: { color: '#A0CFFF' } },
        axisLabel: { color: '#A0CFFF' },
        nameTextStyle: { color: '#A0CFFF' }
      }
    ],
    series: [
      {
        name: '迁转量',
        type: 'line',
        yAxisIndex: 0,
        smooth: true,
        data: items.map(item => item.migration_count || 0),
        itemStyle: { color: '#67C23A' },
        lineStyle: { width: 3, color: '#67C23A' },
        areaStyle: { color: 'rgba(103, 194, 58, 0.12)' }
      },
      {
        name: '接触量',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        data: items.map(item => item.contact_count || 0),
        itemStyle: { color: '#A0CFFF' },
        lineStyle: { width: 2, type: 'dashed', color: '#A0CFFF' }
      }
    ]
  }
})

const migrationProductItems = computed(() => {
  return [...(result.value.new_products || [])]
    .map(item => ({
      ...item,
      productLabel: item.new_product_name || item.new_product_id || ''
    }))
    .filter(item => Number(item.migration_count) > 0 && item.productLabel)
    .sort((a, b) => (Number(b.migration_count) || 0) - (Number(a.migration_count) || 0))
    .slice(0, 10)
    .reverse()
})

const migrationProductChartOptions = computed(() => {
  const items = migrationProductItems.value
  return {
    title: { text: '迁转新产品排行 TOP10', left: 8, top: 6, textStyle: { fontSize: 14 } },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: params => {
        const item = items[params[0]?.dataIndex]
        const lines = [item?.productLabel || '-']
        if (item?.new_product_id) lines.push(`产品ID：${item.new_product_id}`)
        lines.push(`迁转量：${item?.migration_count ?? 0}`)
        lines.push(`迁转率：${formatRate(item?.migration_rate)}`)
        lines.push(`接触量：${item?.contact_count ?? 0}`)
        lines.push(`涉及人数：${item?.people ?? 0}`)
        return lines.join('<br/>')
      }
    },
    grid: { left: 140, right: 50, top: 48, bottom: 30 },
    xAxis: { type: 'value', name: '迁转量', minInterval: 1 },
    yAxis: {
      type: 'category',
      data: items.map(item => item.productLabel),
      axisLabel: { width: 120, overflow: 'truncate' }
    },
    series: [
      {
        name: '迁转量',
        type: 'bar',
        barMaxWidth: 24,
        data: items.map(item => item.migration_count || 0),
        itemStyle: { color: '#67C23A', borderRadius: [0, 4, 4, 0] },
        label: { show: true, position: 'right', color: '#67C23A', fontWeight: 600 }
      }
    ]
  }
})

function formatRate(value) {
  if (value == null) return '-'
  return `${(Number(value) * 100).toFixed(2)}%`
}

function buildParams() {
  const params = {}
  if (searchForm.type === 'day' && searchForm.date) {
    params.start_date = searchForm.date
    params.end_date = searchForm.date
  } else if (searchForm.type === 'month' && searchForm.month) {
    params.year_month = searchForm.month
  } else if (searchForm.type === 'range' && searchForm.start_date && searchForm.end_date) {
    params.start_date = searchForm.start_date
    params.end_date = searchForm.end_date
  }
  for (const key of [
    'department_group',
    'team',
    'class_name',
    'direction',
    'old_product_name',
    'new_product_name',
    'name',
    'emp_no'
  ]) {
    if (searchForm[key]) params[key] = searchForm[key]
  }
  return params
}

function handleSortChange({ prop, order }) {
  sortProp.value = prop || 'migration_count'
  sortOrder.value = order || 'descending'
  currentPage.value = 1
}

async function loadData() {
  currentPage.value = 1
  sortProp.value = 'migration_count'
  sortOrder.value = 'descending'
  try {
    const res = await api.get('/old-package-migrations/report', { params: buildParams() })
    Object.assign(stats, res.data.stats || {})
    result.value = res.data
    Object.assign(options, res.data.options || {})
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载失败')
  }
}

function handleTabChange() {
  currentPage.value = 1
}

function resetFilters() {
  Object.assign(searchForm, {
    type: 'month',
    date: '',
    month: defaultMonth,
    start_date: '',
    end_date: '',
    department_group: '',
    team: '',
    class_name: '',
    direction: '',
    old_product_name: '',
    new_product_name: '',
    name: '',
    emp_no: ''
  })
  activeTab.value = 'employee'
  loadData()
}

function summaryMethod({ columns }) {
  const rows = dimensionRows.value
  const sumOf = key => rows.reduce((sum, row) => sum + (Number(row[key]) || 0), 0)
  return columns.map((column, index) => {
    if (index === 0) return '合计'
    const key = column.property
    if (!key) return ''
    if (key === 'people') return '-'
    if (key.endsWith('_rate')) {
      const base = key.replace('_rate', '_count')
      const contact = sumOf('contact_count')
      return contact ? formatRate(sumOf(base) / contact) : '-'
    }
    if (
      key === 'contact_count' ||
      key.endsWith('_count') ||
      key === 'call_in_count' ||
      key === 'call_out_count'
    ) {
      return String(sumOf(key))
    }
    return ''
  })
}

function handleExport() {
  downloadBlob('/old-package-migrations/report/export', {
    ...buildParams(),
    dimension: activeTab.value
  }, '旧套餐迁转报表.csv')
}

watch(sortedRows, () => {
  const maxPage = Math.max(1, Math.ceil(sortedRows.value.length / pageSize.value))
  if (currentPage.value > maxPage) currentPage.value = maxPage
})

onMounted(loadData)
</script>

<style scoped>
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.stats-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}
.stat-item {
  flex: 1 1 140px;
  min-width: 130px;
  padding: 12px 14px;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  background: #fff;
}
.stat-item.highlight {
  flex: 1.3 1 170px;
  border: 2px solid #67C23A;
  background: #f0f9eb;
}
.stat-item.highlight :deep(.el-statistic__number) {
  color: #67C23A;
  font-weight: 700;
  font-size: 26px;
}
.stat-rate {
  margin-top: 4px;
  font-size: 12px;
  color: #909399;
}
:deep(.el-table .el-table__body td.migration-col),
:deep(.el-table--striped .el-table__body tr.el-table__row--striped td.migration-col) {
  color: #529b2e;
  font-weight: 600;
  background: #f0f9eb;
}
:deep(.el-table th.migration-col-header) {
  color: #529b2e;
  background: #e1f3d8;
}
.chart-row {
  margin-bottom: 16px;
}
.chart-card {
  margin-bottom: 12px;
}
</style>
