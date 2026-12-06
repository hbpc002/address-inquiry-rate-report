<template>
  <div class="access-stats">
    <el-card shadow="never" class="filter-card">
      <template #header>
        <div class="card-header">
          <span>{{ ui.labels.access_stats || '访问统计' }}</span>
          <div>
            <el-button v-if="userStore.hasPermission('access_stats.export')" type="success" data-track-key="access_stats.export" data-track-label="导出" @click="handleExport">导出</el-button>
            <el-button type="primary" data-track-key="access_stats.query" data-track-label="查询" @click="handleQuery">查询</el-button>
            <el-button data-track-key="access_stats.reset" data-track-label="重置" @click="handleReset">重置</el-button>
          </div>
        </div>
      </template>

      <el-form :inline="true" class="filter-form">
        <el-form-item label="时间">
          <el-date-picker
            v-model="filters.dateRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            :clearable="true"
            style="width: 260px"
          />
        </el-form-item>
        <el-form-item label="人员">
          <el-select v-model="filters.user_id" filterable clearable placeholder="全部人员" style="width: 150px">
            <el-option
              v-for="u in userOptions"
              :key="u.id"
              :label="u.display_name ? `${u.display_name} (${u.username})` : u.username"
              :value="u.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="角色">
          <el-select v-model="filters.system_role" clearable placeholder="全部角色" style="width: 140px">
            <el-option v-for="r in roleOptions" :key="r" :label="r" :value="r" />
          </el-select>
        </el-form-item>
        <el-form-item label="页面">
          <el-select v-model="filters.page_key" clearable placeholder="全部页面" style="width: 170px" @change="handlePageChange">
            <el-option
              v-for="p in pageOptions"
              :key="p.page_key"
              :label="p.page_title || p.page_key"
              :value="p.page_key"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="Tab">
          <el-select v-model="filters.tab_key" clearable placeholder="全部Tab" style="width: 150px">
            <el-option v-for="t in tabOptions" :key="t.tab_key" :label="t.tab_title || t.tab_key" :value="t.tab_key" />
          </el-select>
        </el-form-item>
        <el-form-item label="关键词">
          <el-input v-model="filters.keyword" clearable placeholder="姓名/页面/功能" style="width: 150px" />
        </el-form-item>
        <el-form-item>
          <el-button-group>
            <el-button size="small" @click="quickRange(0)">今天</el-button>
            <el-button size="small" @click="quickRange(7)">近7天</el-button>
            <el-button size="small" @click="quickRange(30)">近30天</el-button>
            <el-button size="small" @click="quickMonth">本月</el-button>
          </el-button-group>
        </el-form-item>
        <el-form-item v-if="filters.event_key">
          <el-tag closable @close="filters.event_key = ''">功能：{{ filters.event_key }}</el-tag>
        </el-form-item>
      </el-form>
    </el-card>

    <el-tabs v-model="activeTab" class="stats-tabs" @tab-change="handleTabChange">
      <el-tab-pane label="访问概览" name="overview">
        <div class="stat-cards">
          <el-card shadow="hover"><el-statistic title="总访问人次" :value="stats.total_visits || 0" /></el-card>
          <el-card shadow="hover"><el-statistic title="访问人数" :value="stats.unique_users || 0" /></el-card>
          <el-card shadow="hover"><el-statistic title="人均访问次数" :value="stats.avg_visits_per_user || 0" :precision="2" /></el-card>
          <el-card shadow="hover"><el-statistic title="平均停留时长" :value="formatSeconds(stats.avg_duration_seconds)" /></el-card>
        </div>

        <el-row :gutter="16" class="chart-row">
          <el-col :span="12">
            <el-card shadow="hover">
              <template #header><span>热门页面 / Tab Top N</span></template>
              <Echart
                :options="topPagesOption"
                height="320px"
                track-key="access_stats.top_pages"
                track-label="访问统计-热门页面"
                @click="handlePageChartClick"
              />
            </el-card>
          </el-col>
          <el-col :span="12">
            <el-card shadow="hover">
              <template #header><span>每日访问趋势</span></template>
              <Echart
                :options="dailyVisitsOption"
                height="320px"
                track-key="access_stats.daily_visits"
                track-label="访问统计-每日访问趋势"
                @click="handleDayChartClick"
              />
            </el-card>
          </el-col>
        </el-row>

        <el-row :gutter="16" class="chart-row">
          <el-col :span="12">
            <el-card shadow="hover">
              <template #header><span>角色访问分布</span></template>
              <Echart
                :options="roleVisitsOption"
                height="300px"
                track-key="access_stats.role_visits"
                track-label="访问统计-角色访问分布"
                @click="handleRoleChartClick"
              />
            </el-card>
          </el-col>
          <el-col :span="12">
            <el-card shadow="hover">
              <template #header><span>访问人次 Top 人员</span></template>
              <Echart
                :options="topUsersOption"
                height="300px"
                track-key="access_stats.top_users"
                track-label="访问统计-访问人次排行"
                @click="handleUserChartClick"
              />
            </el-card>
          </el-col>
        </el-row>

        <el-card shadow="never" class="table-card">
          <template #header><span>访问记录</span></template>
          <el-table :data="records" border stripe v-loading="loading">
            <el-table-column label="访问人" width="130">
              <template #default="{ row }">{{ row.display_name || row.username }}</template>
            </el-table-column>
            <el-table-column prop="username" label="用户名" width="130" />
            <el-table-column prop="system_role" label="角色" width="100" />
            <el-table-column label="页面" min-width="150">
              <template #default="{ row }">{{ row.page_title || row.page_key }}</template>
            </el-table-column>
            <el-table-column label="Tab" width="130">
              <template #default="{ row }">{{ row.tab_title || row.tab_key || '-' }}</template>
            </el-table-column>
            <el-table-column label="访问时间" width="170">
              <template #default="{ row }">{{ formatTime(row.enter_at) }}</template>
            </el-table-column>
            <el-table-column label="离开时间" width="170">
              <template #default="{ row }">{{ formatTime(row.leave_at) || (row.is_open ? '访问中' : '-') }}</template>
            </el-table-column>
            <el-table-column label="停留时长" width="110">
              <template #default="{ row }">{{ formatSeconds(row.duration_seconds) }}</template>
            </el-table-column>
          </el-table>
          <el-pagination
            class="pager"
            v-model:current-page="recordPage"
            v-model:page-size="recordPageSize"
            :total="recordTotal"
            layout="total, prev, pager, next, sizes"
            @current-change="loadRecords"
            @size-change="handleRecordSizeChange"
          />
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="按人员查看" name="person">
        <el-alert
          v-if="!filters.user_id"
          type="info"
          :closable="false"
          title="请选择人员后查看其访问和点击明细；不选人员时展示全部可见人员记录"
          style="margin-bottom: 16px"
        />
        <el-card shadow="never" class="table-card">
          <template #header><span>人员访问明细</span></template>
          <el-table :data="records" border stripe v-loading="loading">
            <el-table-column label="访问人" width="130">
              <template #default="{ row }">{{ row.display_name || row.username }}</template>
            </el-table-column>
            <el-table-column prop="system_role" label="角色" width="100" />
            <el-table-column label="页面" min-width="160">
              <template #default="{ row }">{{ row.page_title || row.page_key }}</template>
            </el-table-column>
            <el-table-column label="Tab" width="130">
              <template #default="{ row }">{{ row.tab_title || row.tab_key || '-' }}</template>
            </el-table-column>
            <el-table-column label="访问时间" width="170">
              <template #default="{ row }">{{ formatTime(row.enter_at) }}</template>
            </el-table-column>
            <el-table-column label="停留时长" width="110">
              <template #default="{ row }">{{ formatSeconds(row.duration_seconds) }}</template>
            </el-table-column>
          </el-table>
          <el-pagination
            class="pager"
            v-model:current-page="recordPage"
            v-model:page-size="recordPageSize"
            :total="recordTotal"
            layout="total, prev, pager, next, sizes"
            @current-change="loadRecords"
            @size-change="handleRecordSizeChange"
          />
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="按页面查看" name="page">
        <el-card shadow="never" class="table-card">
          <template #header><span>页面访问明细</span></template>
          <el-table :data="records" border stripe v-loading="loading">
            <el-table-column label="访问人" width="130">
              <template #default="{ row }">{{ row.display_name || row.username }}</template>
            </el-table-column>
            <el-table-column prop="system_role" label="角色" width="100" />
            <el-table-column label="页面" min-width="160">
              <template #default="{ row }">{{ row.page_title || row.page_key }}</template>
            </el-table-column>
            <el-table-column label="Tab" width="130">
              <template #default="{ row }">{{ row.tab_title || row.tab_key || '-' }}</template>
            </el-table-column>
            <el-table-column label="访问时间" width="170">
              <template #default="{ row }">{{ formatTime(row.enter_at) }}</template>
            </el-table-column>
            <el-table-column label="离开时间" width="170">
              <template #default="{ row }">{{ formatTime(row.leave_at) || (row.is_open ? '访问中' : '-') }}</template>
            </el-table-column>
            <el-table-column label="停留时长" width="110">
              <template #default="{ row }">{{ formatSeconds(row.duration_seconds) }}</template>
            </el-table-column>
          </el-table>
          <el-pagination
            class="pager"
            v-model:current-page="recordPage"
            v-model:page-size="recordPageSize"
            :total="recordTotal"
            layout="total, prev, pager, next, sizes"
            @current-change="loadRecords"
            @size-change="handleRecordSizeChange"
          />
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="点击分析" name="click">
        <div class="stat-cards">
          <el-card shadow="hover"><el-statistic title="总点击次数" :value="clickStats.total_clicks || 0" /></el-card>
          <el-card shadow="hover"><el-statistic title="点击人数" :value="clickStats.unique_users || 0" /></el-card>
          <el-card shadow="hover"><el-statistic title="人均点击次数" :value="clickStats.avg_clicks_per_user || 0" :precision="2" /></el-card>
          <el-card shadow="hover">
            <el-statistic title="最常点击功能" :value="topEventLabel" />
          </el-card>
        </div>

        <el-row :gutter="16" class="chart-row">
          <el-col :span="12">
            <el-card shadow="hover">
              <template #header><span>功能点击排行</span></template>
              <Echart
                :options="topEventsOption"
                height="320px"
                track-key="access_stats.top_events"
                track-label="访问统计-功能点击排行"
                @click="handleEventChartClick"
              />
            </el-card>
          </el-col>
          <el-col :span="12">
            <el-card shadow="hover">
              <template #header><span>图表点击排行</span></template>
              <Echart
                :options="topChartsOption"
                height="320px"
                track-key="access_stats.top_charts"
                track-label="访问统计-图表点击排行"
                @click="handleEventChartClick"
              />
            </el-card>
          </el-col>
        </el-row>

        <el-row :gutter="16" class="chart-row">
          <el-col :span="12">
            <el-card shadow="hover">
              <template #header><span>每日点击趋势</span></template>
              <Echart
                :options="dailyClicksOption"
                height="300px"
                track-key="access_stats.daily_clicks"
                track-label="访问统计-每日点击趋势"
                @click="handleDayChartClick"
              />
            </el-card>
          </el-col>
          <el-col :span="12">
            <el-card shadow="hover">
              <template #header><span>点击人员 Top N</span></template>
              <Echart
                :options="clickTopUsersOption"
                height="300px"
                track-key="access_stats.click_top_users"
                track-label="访问统计-点击人员排行"
                @click="handleUserChartClick"
              />
            </el-card>
          </el-col>
        </el-row>

        <el-card shadow="never" class="table-card">
          <template #header>
            <div class="card-header">
              <span>点击明细</span>
              <el-radio-group v-model="clickGroupBy" size="small" @change="handleClickGroupChange">
                <el-radio-button value="user_event">按人+功能</el-radio-button>
                <el-radio-button value="event">按功能</el-radio-button>
                <el-radio-button value="detail">原始明细</el-radio-button>
              </el-radio-group>
            </div>
          </template>
          <el-table :data="clickRows" border stripe v-loading="clickLoading">
            <template v-if="clickGroupBy === 'detail'">
              <el-table-column label="访问人" width="130">
                <template #default="{ row }">{{ row.display_name || row.username }}</template>
              </el-table-column>
              <el-table-column prop="system_role" label="角色" width="100" />
              <el-table-column label="页面" min-width="150">
                <template #default="{ row }">{{ row.page_title || row.page_key }}</template>
              </el-table-column>
              <el-table-column label="Tab" width="120">
                <template #default="{ row }">{{ row.tab_title || row.tab_key || '-' }}</template>
              </el-table-column>
              <el-table-column label="点击功能" min-width="150">
                <template #default="{ row }">{{ row.event_label || row.event_key }}</template>
              </el-table-column>
              <el-table-column label="上下文" min-width="160">
                <template #default="{ row }">{{ contextText(row.event_context) }}</template>
              </el-table-column>
              <el-table-column label="点击时间" width="170">
                <template #default="{ row }">{{ formatTime(row.event_time) }}</template>
              </el-table-column>
            </template>
            <template v-else>
              <el-table-column v-if="clickGroupBy === 'user_event'" label="访问人" width="130">
                <template #default="{ row }">{{ row.display_name || row.username }}</template>
              </el-table-column>
              <el-table-column v-if="clickGroupBy === 'user_event'" prop="system_role" label="角色" width="100" />
              <el-table-column label="页面" min-width="150">
                <template #default="{ row }">{{ row.page_title || row.page_key }}</template>
              </el-table-column>
              <el-table-column label="Tab" width="120">
                <template #default="{ row }">{{ row.tab_title || row.tab_key || '-' }}</template>
              </el-table-column>
              <el-table-column label="点击功能" min-width="170">
                <template #default="{ row }">{{ row.event_label || row.event_key }}</template>
              </el-table-column>
              <el-table-column prop="click_count" label="点击次数" width="100" />
              <el-table-column prop="unique_users" label="人数" width="80" />
              <el-table-column label="首次点击" width="170">
                <template #default="{ row }">{{ formatTime(row.first_at) }}</template>
              </el-table-column>
              <el-table-column label="最后点击" width="170">
                <template #default="{ row }">{{ formatTime(row.last_at) }}</template>
              </el-table-column>
            </template>
          </el-table>
          <el-pagination
            class="pager"
            v-model:current-page="clickPage"
            v-model:page-size="clickPageSize"
            :total="clickTotal"
            layout="total, prev, pager, next, sizes"
            @current-change="loadClicks"
            @size-change="handleClickSizeChange"
          />
        </el-card>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, useUserStore } from '../stores/user'
import { useUiConfigStore } from '../stores/uiConfig'
import { downloadBlob } from '../utils/download'
import Echart from '../components/Echart.vue'
import { useTabVisit } from '../utils/visitTracker'

const userStore = useUserStore()
const ui = useUiConfigStore()

const activeTab = ref('overview')
useTabVisit(activeTab, { overview: '访问概览', person: '按人员查看', page: '按页面查看', click: '点击分析' })

const filters = reactive({
  dateRange: [],
  user_id: null,
  system_role: '',
  page_key: '',
  tab_key: '',
  keyword: '',
  event_key: ''
})

const stats = ref({})
const clickStats = ref({})
const records = ref([])
const recordTotal = ref(0)
const recordPage = ref(1)
const recordPageSize = ref(20)
const loading = ref(false)

const clickRows = ref([])
const clickTotal = ref(0)
const clickPage = ref(1)
const clickPageSize = ref(20)
const clickGroupBy = ref('user_event')
const clickLoading = ref(false)

const userOptions = ref([])
const pageOptions = ref([])

const roleOptions = computed(() => {
  const roles = new Set()
  userOptions.value.forEach(u => { if (u.system_role) roles.add(u.system_role) })
  if (stats.value.role_distribution) {
    stats.value.role_distribution.forEach(r => { if (r.system_role) roles.add(r.system_role) })
  }
  return Array.from(roles).sort()
})

const tabOptions = computed(() => {
  const list = pageOptions.value.filter(p => !filters.page_key || p.page_key === filters.page_key)
  const seen = new Set()
  return list.filter(p => {
    if (!p.tab_key) return false
    const key = `${p.page_key}:${p.tab_key}`
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
})

const topEventLabel = computed(() => clickStats.value.top_events?.[0]?.event_label || '-')

function formatDate(d) {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

function setDateRange(start, end) {
  filters.dateRange = [formatDate(start), formatDate(end)]
}

function quickRange(days) {
  const end = new Date()
  const start = new Date()
  start.setDate(start.getDate() - days)
  setDateRange(start, end)
  handleQuery()
}

function quickMonth() {
  const now = new Date()
  setDateRange(new Date(now.getFullYear(), now.getMonth(), 1), now)
  handleQuery()
}

function formatTime(value) {
  if (!value) return ''
  return String(value).replace('T', ' ').slice(0, 19)
}

function formatSeconds(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0))
  if (total < 60) return `${total} 秒`
  const minutes = Math.floor(total / 60)
  const sec = total % 60
  if (minutes < 60) return `${minutes} 分 ${sec} 秒`
  const hours = Math.floor(minutes / 60)
  return `${hours} 小时 ${minutes % 60} 分`
}

function contextText(value) {
  if (value == null || value === '') return '-'
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

function baseParams() {
  const [start, end] = filters.dateRange || []
  return {
    start_time: start ? `${start} 00:00:00` : undefined,
    end_time: end ? `${end} 23:59:59` : undefined,
    user_id: filters.user_id || undefined,
    system_role: filters.system_role || undefined,
    page_key: filters.page_key || undefined,
    tab_key: filters.tab_key || undefined,
    keyword: filters.keyword || undefined
  }
}

function clickParams() {
  return {
    ...baseParams(),
    event_key: filters.event_key || undefined
  }
}

async function loadOptions() {
  try {
    const [uRes, pRes] = await Promise.all([
      api.get('/visits/users'),
      api.get('/visits/pages')
    ])
    userOptions.value = uRes.data || []
    pageOptions.value = pRes.data || []
  } catch {
    // 权限不足时由路由守卫拦截
  }
}

async function loadStats() {
  try {
    const res = await api.get('/visits/stats', { params: baseParams() })
    stats.value = res.data || {}
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '访问统计加载失败')
  }
}

async function loadRecords() {
  loading.value = true
  try {
    const res = await api.get('/visits/records', {
      params: { ...baseParams(), page: recordPage.value, page_size: recordPageSize.value }
    })
    records.value = res.data.items || []
    recordTotal.value = res.data.total || 0
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '访问记录加载失败')
  } finally {
    loading.value = false
  }
}

async function loadClickStats() {
  try {
    const res = await api.get('/visits/clicks/stats', { params: clickParams() })
    clickStats.value = res.data || {}
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '点击统计加载失败')
  }
}

async function loadClicks() {
  clickLoading.value = true
  try {
    const res = await api.get('/visits/clicks', {
      params: {
        ...clickParams(),
        group_by: clickGroupBy.value,
        page: clickPage.value,
        page_size: clickPageSize.value
      }
    })
    clickRows.value = res.data.items || []
    clickTotal.value = res.data.total || 0
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '点击明细加载失败')
  } finally {
    clickLoading.value = false
  }
}

async function loadAll() {
  await Promise.all([loadStats(), loadRecords(), loadClickStats()])
  if (activeTab.value === 'click') {
    await loadClicks()
  }
}

function handleQuery() {
  recordPage.value = 1
  clickPage.value = 1
  loadAll()
}

function handleReset() {
  filters.dateRange = [formatDate(new Date()), formatDate(new Date())]
  filters.user_id = null
  filters.system_role = ''
  filters.page_key = ''
  filters.tab_key = ''
  filters.keyword = ''
  filters.event_key = ''
  handleQuery()
}

function handlePageChange() {
  filters.tab_key = ''
}

function handleRecordSizeChange() {
  recordPage.value = 1
  loadRecords()
}

function handleClickSizeChange() {
  clickPage.value = 1
  loadClicks()
}

function handleClickGroupChange() {
  clickPage.value = 1
  loadClicks()
}

function handleTabChange(name) {
  if (name === 'click') {
    loadClickStats()
    loadClicks()
  }
}

function handleExport() {
  const url = activeTab.value === 'click' ? '/visits/clicks/export' : '/visits/export'
  const params = activeTab.value === 'click' ? clickParams() : baseParams()
  downloadBlob(url, params, activeTab.value === 'click' ? 'access_clicks.csv' : 'access_visits.csv')
}

function handlePageChartClick(params) {
  const data = params?.data
  if (!data || !data.page_key) return
  filters.page_key = data.page_key
  filters.tab_key = data.tab_key || ''
  activeTab.value = 'page'
  handleQuery()
}

function handleDayChartClick(params) {
  const name = params?.name
  if (!name) return
  filters.dateRange = [name, name]
  handleQuery()
}

function handleRoleChartClick(params) {
  const name = params?.name
  if (!name) return
  filters.system_role = name
  handleQuery()
}

function handleUserChartClick(params) {
  const data = params?.data
  const name = params?.name
  const user = userOptions.value.find(u => (u.display_name || u.username) === name)
  if (!user && !data) return
  if (userIdFromChart(data, name)) {
    filters.user_id = userIdFromChart(data, name)
    activeTab.value = 'person'
    handleQuery()
  }
}

function userIdFromChart(data, name) {
  if (data && data.user_id) return data.user_id
  const user = userOptions.value.find(u => (u.display_name || u.username) === name)
  return user?.id || null
}

function handleEventChartClick(params) {
  const data = params?.data
  const eventKey = data?.event_key
  if (!eventKey) return
  filters.event_key = eventKey
  activeTab.value = 'click'
  clickGroupBy.value = 'user_event'
  handleQuery()
}

const topPagesOption = computed(() => {
  const list = (stats.value.top_pages || []).slice().reverse()
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 10, right: 30, top: 10, bottom: 20, containLabel: true },
    xAxis: { type: 'value' },
    yAxis: {
      type: 'category',
      data: list.map(p => p.tab_title ? `${p.page_title || p.page_key} / ${p.tab_title}` : (p.page_title || p.page_key))
    },
    series: [{
      type: 'bar',
      data: list.map(p => ({ value: p.visits, page_key: p.page_key, tab_key: p.tab_key })),
      itemStyle: { color: '#409EFF' }
    }]
  }
})

const dailyVisitsOption = computed(() => {
  const trend = stats.value.daily_trend || []
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 40, right: 20, top: 20, bottom: 40 },
    xAxis: { type: 'category', data: trend.map(d => d.date) },
    yAxis: { type: 'value' },
    series: [{ type: 'line', smooth: true, data: trend.map(d => d.visits), areaStyle: { opacity: 0.15 } }]
  }
})

const roleVisitsOption = computed(() => {
  const list = stats.value.role_distribution || []
  return {
    tooltip: { trigger: 'item' },
    legend: { bottom: 0 },
    series: [{
      type: 'pie',
      radius: ['35%', '65%'],
      data: list.map(r => ({ name: r.system_role || '未知', value: r.visits }))
    }]
  }
})

const topUsersOption = computed(() => {
  const list = (stats.value.top_users || []).slice().reverse()
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 10, right: 30, top: 10, bottom: 20, containLabel: true },
    xAxis: { type: 'value' },
    yAxis: { type: 'category', data: list.map(u => u.display_name || u.username) },
    series: [{
      type: 'bar',
      data: list.map(u => ({ value: u.visits, user_id: u.user_id })),
      itemStyle: { color: '#67C23A' }
    }]
  }
})

const topEventsOption = computed(() => {
  const list = (clickStats.value.top_events || []).slice().reverse()
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 10, right: 30, top: 10, bottom: 20, containLabel: true },
    xAxis: { type: 'value' },
    yAxis: { type: 'category', data: list.map(e => e.event_label || e.event_key) },
    series: [{
      type: 'bar',
      data: list.map(e => ({ value: e.clicks, event_key: e.event_key })),
      itemStyle: { color: '#E6A23C' }
    }]
  }
})

const topChartsOption = computed(() => {
  const list = (clickStats.value.top_charts || []).slice().reverse()
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 10, right: 30, top: 10, bottom: 20, containLabel: true },
    xAxis: { type: 'value' },
    yAxis: { type: 'category', data: list.map(e => e.event_label || e.event_key) },
    series: [{
      type: 'bar',
      data: list.map(e => ({ value: e.clicks, event_key: e.event_key })),
      itemStyle: { color: '#909399' }
    }]
  }
})

const dailyClicksOption = computed(() => {
  const trend = clickStats.value.daily_trend || []
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 40, right: 20, top: 20, bottom: 40 },
    xAxis: { type: 'category', data: trend.map(d => d.date) },
    yAxis: { type: 'value' },
    series: [{ type: 'line', smooth: true, data: trend.map(d => d.clicks), areaStyle: { opacity: 0.15 } }]
  }
})

const clickTopUsersOption = computed(() => {
  const list = (clickStats.value.top_users || []).slice().reverse()
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 10, right: 30, top: 10, bottom: 20, containLabel: true },
    xAxis: { type: 'value' },
    yAxis: { type: 'category', data: list.map(u => u.display_name || u.username) },
    series: [{
      type: 'bar',
      data: list.map(u => ({ value: u.clicks, user_id: u.user_id })),
      itemStyle: { color: '#F56C6C' }
    }]
  }
})

watch(() => filters.page_key, () => {
  if (filters.tab_key && !tabOptions.value.some(t => t.tab_key === filters.tab_key)) {
    filters.tab_key = ''
  }
})

onMounted(() => {
  setDateRange(new Date(), new Date())
  loadOptions()
  loadAll()
})
</script>

<style scoped>
.access-stats {
  padding-bottom: 24px;
}
.filter-card {
  margin-bottom: 16px;
}
.filter-form {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 8px;
}
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.stat-cards {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 16px;
}
.chart-row {
  margin-bottom: 16px;
}
.table-card {
  margin-top: 8px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
@media (max-width: 900px) {
  .stat-cards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 560px) {
  .stat-cards {
    grid-template-columns: 1fr;
  }
}
</style>
