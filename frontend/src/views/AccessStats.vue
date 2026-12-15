<template>
  <div class="access-stats">
    <div class="page-head">
      <div class="page-title">
        <span class="page-title-icon"><el-icon><DataAnalysis /></el-icon></span>
        <span>{{ ui.labels.access_stats || '访问统计' }}</span>
      </div>
      <div class="head-actions">
        <el-button v-if="canExport" type="success" data-track-key="access_stats.export" data-track-label="导出" @click="handleExport">导出</el-button>
        <el-button type="primary" data-track-key="access_stats.query" data-track-label="查询" @click="handleQuery">查询</el-button>
        <el-button data-track-key="access_stats.reset" data-track-label="重置" @click="handleReset">重置</el-button>
      </div>
    </div>

    <el-card shadow="never" class="filter-card">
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
              :label="pageDisplayName(p)"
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
            <el-button size="small" @click="quickYesterday">昨天</el-button>
            <el-button size="small" @click="quickRange(7)">近7天</el-button>
            <el-button size="small" @click="quickRange(30)">近30天</el-button>
            <el-button size="small" @click="quickRange(90)">近90天</el-button>
            <el-button size="small" @click="quickMonth">本月</el-button>
          </el-button-group>
        </el-form-item>
        <el-form-item v-if="hasActiveFilters" class="active-filters">
          <el-tag v-if="filters.page_key" closable @close="clearFilter('page')">页面：{{ pageDisplayName({ page_key: filters.page_key }) }}</el-tag>
          <el-tag v-if="filters.tab_key" closable @close="clearFilter('tab')">Tab：{{ filters.tab_key }}</el-tag>
          <el-tag v-if="filters.user_id" closable @close="clearFilter('user')">人员：{{ userDisplayName(filters.user_id) }}</el-tag>
          <el-tag v-if="filters.system_role" closable @close="clearFilter('role')">角色：{{ filters.system_role }}</el-tag>
          <el-tag v-if="filters.event_key" closable @close="clearFilter('event')">功能：{{ filters.event_key }}</el-tag>
        </el-form-item>
      </el-form>
    </el-card>

    <el-tabs v-model="activeTab" class="stats-tabs" @tab-change="handleTabChange">
      <el-tab-pane label="访问概览" name="overview">
        <el-alert
          v-if="!canViewRecords"
          type="info"
          :closable="false"
          title="当前角色无访问明细查看权限，仅显示统计图表"
          style="margin-bottom: 16px"
        />

        <div class="kpi-grid">
          <AccessStatCard
            v-for="card in kpiCards"
            :key="card.key"
            :label="card.label"
            :value="card.value"
            :suffix="card.suffix"
            :color="card.color"
            :delta="card.delta"
            :trend="card.trend"
            :delta-label="card.deltaLabel"
          >
            <template #icon><el-icon><component :is="card.icon" /></el-icon></template>
          </AccessStatCard>
        </div>

        <div class="overview-grid overview-grid-main">
          <el-card shadow="hover" class="panel">
            <template #header>
              <div class="card-header">
                <span>访问趋势</span>
                <el-radio-group v-model="trendGranularity" size="small" @change="handleTrendGranularityChange">
                  <el-radio-button value="day">按天</el-radio-button>
                  <el-radio-button value="hour">按小时</el-radio-button>
                  <el-radio-button value="minute">按分钟</el-radio-button>
                </el-radio-group>
              </div>
            </template>
            <Echart
              :options="trendOption"
              height="300px"
              track-key="access_stats.trend"
              track-label="访问统计-访问趋势"
              @click="handleTrendClick"
            />
            <div class="form-tip">按分钟趋势仅支持单日范围，多日时自动按小时或按天聚合。</div>
          </el-card>

          <el-card shadow="hover" class="panel">
            <template #header>
              <div class="card-header">
                <span class="online-title"><i class="online-dot" />实时在线（{{ activeVisits.length }}）</span>
                <el-button size="small" :loading="activeLoading" data-track-key="access_stats.active_refresh" data-track-label="刷新在线" @click="loadActive">刷新</el-button>
              </div>
            </template>
            <el-alert
              v-if="!userStore.hasPermission('access_stats.view_all')"
              type="info"
              :closable="false"
              title="当前仅显示本人的在线访问"
              style="margin-bottom: 12px"
            />
            <el-table :data="activeVisits" size="small" border v-loading="activeLoading" max-height="300">
              <el-table-column label="人员" width="110">
                <template #default="{ row }">{{ row.display_name || row.username }}</template>
              </el-table-column>
              <el-table-column label="访问页面" min-width="140">
                <template #default="{ row }">{{ pageDisplayName(row) }}</template>
              </el-table-column>
              <el-table-column label="访问时长" width="100">
                <template #default="{ row }">{{ formatSeconds(row.duration_seconds) }}</template>
              </el-table-column>
              <el-table-column label="操作" width="70">
                <template #default="{ row }">
                  <el-link type="primary" @click="focusActiveUser(row)">查看</el-link>
                </template>
              </el-table-column>
            </el-table>
            <div v-if="!activeVisits.length" class="empty-tip">当前无在线访问</div>
          </el-card>
        </div>

        <div class="overview-grid">
          <el-card shadow="hover" class="panel">
            <template #header>
              <div class="card-header">
                <span>热门页面访问量</span>
                <el-radio-group v-model="pageViewMode" size="small">
                  <el-radio-button value="bar">柱状图</el-radio-button>
                  <el-radio-button value="pie">饼图</el-radio-button>
                  <el-radio-button value="table">表格</el-radio-button>
                </el-radio-group>
              </div>
            </template>
            <Echart
              v-if="pageViewMode === 'bar'"
              :options="topPagesOption"
              height="280px"
              track-key="access_stats.top_pages"
              track-label="访问统计-热门页面"
              @click="handlePageChartClick"
            />
            <Echart
              v-else-if="pageViewMode === 'pie'"
              :options="pageShareOption"
              height="280px"
              track-key="access_stats.top_pages_pie"
              track-label="访问统计-热门页面占比"
              @click="handlePageChartClick"
            />
            <el-table v-else :data="topPageRows" size="small" border max-height="280">
              <el-table-column label="页面" min-width="160">
                <template #default="{ row }">{{ pageRowLabel(row) }}</template>
              </el-table-column>
              <el-table-column prop="visits" label="访问次数" width="90" />
              <el-table-column prop="unique_users" label="人数" width="80" />
            </el-table>
          </el-card>

          <el-card v-if="canViewRecords" shadow="hover" class="panel">
            <template #header><span>近日人员访问情况</span></template>
            <el-table :data="userSummaryRows" size="small" border v-loading="userSummaryLoading" max-height="280">
              <el-table-column label="用户" width="110">
                <template #default="{ row }">{{ row.display_name || row.username }}</template>
              </el-table-column>
              <el-table-column label="访问页面" min-width="130">
                <template #default="{ row }">{{ row.top_page ? pageDisplayName(row.top_page) : '-' }}</template>
              </el-table-column>
              <el-table-column prop="visits" label="访问次数" width="90" />
              <el-table-column label="总时长" width="110">
                <template #default="{ row }">{{ formatSeconds(row.total_duration_seconds) }}</template>
              </el-table-column>
              <el-table-column label="最近访问" width="150">
                <template #default="{ row }">{{ formatTime(row.last_at) }}</template>
              </el-table-column>
            </el-table>
          </el-card>
        </div>

        <el-card v-if="canViewRecords" shadow="never" class="table-card">
          <template #header><span>访问记录</span></template>
          <el-table :data="records" border stripe v-loading="loading">
            <el-table-column label="访问人" width="130">
              <template #default="{ row }">{{ row.display_name || row.username }}</template>
            </el-table-column>
            <el-table-column prop="username" label="用户名" width="130" />
            <el-table-column prop="system_role" label="角色" width="100" />
            <el-table-column label="页面" min-width="150">
              <template #default="{ row }">{{ pageDisplayName(row) }}</template>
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

      <el-tab-pane label="时段分析" name="time">
        <el-card shadow="hover" class="chart-row">
          <template #header>
            <div class="card-header">
              <span>访问时间分布</span>
              <div class="heatmap-controls">
                <el-radio-group v-model="heatmapDimension" size="small">
                  <el-radio-button value="page">按页面</el-radio-button>
                  <el-radio-button value="user">按人员</el-radio-button>
                </el-radio-group>
                <el-radio-group v-model="heatmapMetric" size="small">
                  <el-radio-button value="visits">访问次数</el-radio-button>
                  <el-radio-button value="duration">停留时长</el-radio-button>
                  <el-radio-button value="users">访问人数</el-radio-button>
                </el-radio-group>
              </div>
            </div>
          </template>
          <Echart
            :options="heatmapOption"
            height="420px"
            track-key="access_stats.time_heatmap"
            track-label="访问统计-时间分布热力图"
            @click="handleHeatmapClick"
          />
          <div class="form-tip">单日按小时、多日按天聚合；点击单元格可按页面或人员筛选。</div>
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="按人员查看" name="person">
        <el-alert
          v-if="!canViewRecords"
          type="info"
          :closable="false"
          title="当前角色无访问明细查看权限，仅显示统计图表"
          style="margin-bottom: 16px"
        />
        <el-alert
          v-if="!filters.user_id"
          type="info"
          :closable="false"
          title="请选择人员后查看其访问和点击明细；不选人员时展示全部可见人员记录"
          style="margin-bottom: 16px"
        />
        <div class="overview-grid">
          <el-card shadow="hover" class="panel">
            <template #header><span>人员访问排行</span></template>
            <Echart
              :options="topUsersOption"
              height="300px"
              track-key="access_stats.person_top_users"
              track-label="访问统计-人员访问排行"
              @click="handleUserChartClick"
            />
          </el-card>
          <el-card shadow="hover" class="panel">
            <template #header><span>停留时长排行</span></template>
            <Echart
              :options="durationUsersOption"
              height="300px"
              track-key="access_stats.person_duration"
              track-label="访问统计-停留时长排行"
              @click="handleUserChartClick"
            />
          </el-card>
        </div>

        <el-card shadow="hover" class="panel person-detail">
          <template #header>
            <div class="card-header">
              <span>个人访问详情</span>
              <el-select
                v-model="filters.user_id"
                filterable
                clearable
                placeholder="选择人员"
                size="small"
                style="width: 200px"
                @change="handlePersonSelect"
              >
                <el-option
                  v-for="u in userOptions"
                  :key="u.id"
                  :label="u.display_name ? `${u.display_name} (${u.username})` : u.username"
                  :value="u.id"
                />
              </el-select>
            </div>
          </template>
          <div v-if="personSummary" class="person-head">
            <el-avatar :size="52" class="person-avatar">{{ personInitial }}</el-avatar>
            <div class="person-meta">
              <div class="person-name">
                {{ personSummary.display_name || personSummary.username }}
                <el-tag v-if="personSummary.system_role" size="small">{{ personSummary.system_role }}</el-tag>
              </div>
              <div class="person-sub">共访问 {{ personSummary.visits || 0 }} 次 · 总时长 {{ formatSeconds(personSummary.total_duration_seconds) }}</div>
            </div>
          </div>
          <div v-else class="empty-tip">选择人员后查看个人访问趋势与常访问页面</div>
          <div v-if="personSummary" class="person-body">
            <div class="person-trend">
              <div class="sub-title">个人访问趋势</div>
              <Echart
                :options="personTrendOption"
                height="220px"
                track-key="access_stats.person_trend"
                track-label="访问统计-个人访问趋势"
              />
            </div>
            <div class="person-top">
              <div class="sub-title">常访问页面 Top3</div>
              <div
                v-for="(page, index) in personTopPages"
                :key="`${page.page_key}-${page.tab_key || ''}`"
                class="top-page-row"
              >
                <span class="top-page-rank">{{ index + 1 }}</span>
                <span class="top-page-name">{{ pageRowLabel(page) }}</span>
                <span class="top-page-bar"><i :style="{ width: topPageWidth(page) }" /></span>
                <span class="top-page-count">{{ page.visits }} 次</span>
              </div>
              <div v-if="!personTopPages.length" class="empty-tip">暂无访问数据</div>
            </div>
          </div>
        </el-card>

        <el-card v-if="canViewRecords" shadow="never" class="table-card">
          <template #header><span>人员活动汇总</span></template>
          <el-table :data="personActivityRows" border stripe v-loading="personActivityLoading">
            <el-table-column label="日期" width="110">
              <template #default="{ row }">{{ String(row.day || '').slice(0, 10) }}</template>
            </el-table-column>
            <el-table-column label="人员" width="120">
              <template #default="{ row }">{{ row.display_name || row.username }}</template>
            </el-table-column>
            <el-table-column label="页面" min-width="160">
              <template #default="{ row }">{{ pageDisplayName(row) }}</template>
            </el-table-column>
            <el-table-column label="Tab" width="120">
              <template #default="{ row }">{{ row.tab_title || row.tab_key || '-' }}</template>
            </el-table-column>
            <el-table-column prop="visits" label="访问次数" width="90" />
            <el-table-column label="停留时长" width="110">
              <template #default="{ row }">{{ formatSeconds(row.total_duration_seconds) }}</template>
            </el-table-column>
            <el-table-column v-if="canViewClicks" prop="click_count" label="点击次数" width="90" />
            <el-table-column v-if="canViewClicks" label="操作摘要" min-width="200">
              <template #default="{ row }">
                <template v-if="row.events?.length">
                  <el-tag v-for="event in row.events.slice(0, 3)" :key="event.label" size="small" class="ops-tag">
                    {{ event.label }}×{{ event.count }}
                  </el-tag>
                  <el-link v-if="row.events.length > 3" type="primary" @click="showOps(row)">
                    +{{ row.events.length - 3 }}
                  </el-link>
                </template>
                <span v-else>-</span>
              </template>
            </el-table-column>
          </el-table>
          <el-pagination
            class="pager"
            v-model:current-page="personActivityPage"
            v-model:page-size="personActivityPageSize"
            :total="personActivityTotal"
            layout="total, prev, pager, next, sizes"
            @current-change="loadPersonActivity"
            @size-change="handlePersonActivitySizeChange"
          />
        </el-card>
        <el-card v-if="canViewRecords" shadow="never" class="table-card">
          <template #header><span>人员访问明细</span></template>
          <el-table :data="records" border stripe v-loading="loading">
            <el-table-column label="访问人" width="130">
              <template #default="{ row }">{{ row.display_name || row.username }}</template>
            </el-table-column>
            <el-table-column prop="system_role" label="角色" width="100" />
            <el-table-column label="页面" min-width="160">
              <template #default="{ row }">{{ pageDisplayName(row) }}</template>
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
        <el-alert
          v-if="!canViewRecords"
          type="info"
          :closable="false"
          title="当前角色无访问明细查看权限，仅显示统计图表"
          style="margin-bottom: 16px"
        />
        <div class="overview-grid">
          <el-card shadow="hover" class="panel">
            <template #header><span>热门页面 / Tab</span></template>
            <Echart
              :options="topPagesOption"
              height="300px"
              track-key="access_stats.page_top_pages"
              track-label="访问统计-页面访问排行"
              @click="handlePageChartClick"
            />
          </el-card>
          <el-card shadow="hover" class="panel">
            <template #header><span>Tab 分布</span></template>
            <Echart
              :options="tabDistributionOption"
              height="300px"
              track-key="access_stats.page_tab_distribution"
              track-label="访问统计-Tab分布"
              @click="handleTabChartClick"
            />
          </el-card>
        </div>
        <el-card v-if="canViewRecords" shadow="never" class="table-card">
          <template #header><span>页面访问明细</span></template>
          <el-table :data="records" border stripe v-loading="loading">
            <el-table-column label="访问人" width="130">
              <template #default="{ row }">{{ row.display_name || row.username }}</template>
            </el-table-column>
            <el-table-column prop="system_role" label="角色" width="100" />
            <el-table-column label="页面" min-width="160">
              <template #default="{ row }">{{ pageDisplayName(row) }}</template>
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

      <el-tab-pane v-if="canViewClicks" label="点击分析" name="click">
        <div class="kpi-grid">
          <AccessStatCard
            v-for="card in clickKpiCards"
            :key="card.key"
            :label="card.label"
            :value="card.value"
            :color="card.color"
          >
            <template #icon><el-icon><component :is="card.icon" /></el-icon></template>
          </AccessStatCard>
        </div>

        <div class="overview-grid">
          <el-card shadow="hover" class="panel">
            <template #header>
              <div class="card-header">
                <span>点击分布</span>
                <el-radio-group v-model="clickDimension" size="small">
                  <el-radio-button value="page">按页面</el-radio-button>
                  <el-radio-button value="event">按功能</el-radio-button>
                </el-radio-group>
              </div>
            </template>
            <Echart
              :options="clickDonutOption"
              height="300px"
              track-key="access_stats.click_donut"
              track-label="访问统计-点击分布"
            />
          </el-card>
          <el-card shadow="hover" class="panel">
            <template #header><span>功能点击排行</span></template>
            <Echart
              :options="topEventsOption"
              height="300px"
              track-key="access_stats.top_events"
              track-label="访问统计-功能点击排行"
              @click="handleEventChartClick"
            />
          </el-card>
        </div>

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
                <template #default="{ row }">{{ pageDisplayName(row) }}</template>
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
                <template #default="{ row }">{{ pageDisplayName(row) }}</template>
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

    <el-dialog v-model="opsDialogVisible" :title="opsTitle" width="480px">
      <el-table :data="opsDetail" size="small" border>
        <el-table-column prop="label" label="操作" />
        <el-table-column prop="count" label="次数" width="90" />
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { DataAnalysis, DataLine, Document, Pointer, Timer, User, View } from '@element-plus/icons-vue'
import { api, useUserStore } from '../stores/user'
import { useUiConfigStore } from '../stores/uiConfig'
import { downloadBlob } from '../utils/download'
import Echart from '../components/Echart.vue'
import AccessStatCard from '../components/AccessStatCard.vue'
import { useTabVisit } from '../utils/visitTracker'
import {
  buildDonutOption,
  buildHeatmapOption,
  buildTrendOption,
  eventPathLabel,
  formatDelta,
  pageDisplayName,
  toggleFilterValue
} from '../utils/accessStats'

const userStore = useUserStore()
const ui = useUiConfigStore()

const canViewRecords = computed(() => userStore.hasPermission('access_stats.view_records'))
const canViewClicks = computed(() => userStore.hasPermission('access_stats.view_clicks'))

const activeTab = ref('overview')
const canExport = computed(() =>
  userStore.hasPermission('access_stats.export') &&
  (activeTab.value === 'click' ? canViewClicks.value : canViewRecords.value)
)
useTabVisit(activeTab, { overview: '访问概览', time: '时段分析', person: '按人员查看', page: '按页面查看', click: '点击分析' })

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

const activeVisits = ref([])
const activeLoading = ref(false)
let activeTimer = null

const activityRows = ref([])
const activityGranularity = ref('hour')
const heatmapDimension = ref('page')
const heatmapMetric = ref('visits')

const personActivityRows = ref([])
const personActivityTotal = ref(0)
const personActivityPage = ref(1)
const personActivityPageSize = ref(20)
const personActivityLoading = ref(false)

const trendGranularity = ref('auto')
const trendRows = ref([])
const trendActualGranularity = ref('day')
const userSummaryRows = ref([])
const userSummaryLoading = ref(false)
const pageViewMode = ref('bar')
const clickDimension = ref('page')
const personDetailRows = ref([])
const personTopPages = ref([])
const personDetailLoading = ref(false)
const personGranularity = ref('day')

const opsDialogVisible = ref(false)
const opsTitle = ref('')
const opsDetail = ref([])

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

const topEventLabel = computed(() => {
  const top = clickStats.value.top_events?.[0]
  return top ? eventPathLabel(top) : '-'
})

const kpiCards = computed(() => {
  const value = stats.value || {}
  const previous = value.previous || {}
  const trend = trendRows.value || []
  return [
    {
      key: 'visits',
      label: '总访问量',
      value: value.total_visits || 0,
      color: '#3b82f6',
      icon: View,
      delta: formatDelta(value.total_visits, previous.total_visits),
      trend: trend.map(item => item.visits)
    },
    {
      key: 'duration',
      label: '平均停留时长',
      value: formatSeconds(value.avg_duration_seconds),
      color: '#8b5cf6',
      icon: Timer,
      delta: formatDelta(value.avg_duration_seconds, previous.avg_duration_seconds),
      trend: trend.map(item => item.duration_seconds)
    },
    {
      key: 'pages',
      label: '访问页面数',
      value: value.page_count || 0,
      color: '#10b981',
      icon: Document,
      delta: formatDelta(value.page_count, previous.page_count),
      trend: trend.map(item => item.page_count)
    },
    {
      key: 'users',
      label: '活跃用户数',
      value: value.unique_users || 0,
      color: '#f59e0b',
      icon: User,
      delta: formatDelta(value.unique_users, previous.unique_users),
      trend: trend.map(item => item.unique_users)
    }
  ]
})

const clickKpiCards = computed(() => {
  const value = clickStats.value || {}
  return [
    { key: 'clicks', label: '总点击次数', value: value.total_clicks || 0, color: '#3b82f6', icon: Pointer },
    { key: 'users', label: '点击人数', value: value.unique_users || 0, color: '#10b981', icon: User },
    { key: 'avg', label: '人均点击次数', value: value.avg_clicks_per_user || 0, color: '#8b5cf6', icon: DataLine },
    { key: 'top', label: '最常点击功能', value: topEventLabel.value, color: '#f59e0b', icon: DataAnalysis }
  ]
})

const trendOption = computed(() => buildTrendOption(trendRows.value, trendActualGranularity.value))

const topPageRows = computed(() => stats.value.top_pages || [])

const pageShareOption = computed(() => {
  const rows = (stats.value.top_pages || []).map(item => ({
    name: pageRowLabel(item),
    value: item.visits,
    page_key: item.page_key,
    tab_key: item.tab_key
  }))
  const option = buildDonutOption(rows, {
    centerLabel: '总访问量',
    centerValue: stats.value.total_visits || 0
  })
  option.series[0].data = rows
  return option
})

const personSummary = computed(() => {
  if (!filters.user_id) return null
  const row = userSummaryRows.value.find(item => item.user_id === filters.user_id)
  if (row) return row
  const user = userOptions.value.find(item => item.id === filters.user_id)
  return user ? { ...user, visits: 0, total_duration_seconds: 0 } : null
})

const personInitial = computed(() => {
  const name = personSummary.value?.display_name || personSummary.value?.username || ''
  return name ? name.slice(0, 1) : '?'
})

const personTrendOption = computed(() => buildTrendOption(personDetailRows.value, personGranularity.value))

const personTopPageMax = computed(() => {
  const values = personTopPages.value.map(item => Number(item.visits) || 0)
  return Math.max(1, ...values)
})

const clickDonutRows = computed(() => {
  const list = clickStats.value.top_events || []
  if (clickDimension.value === 'event') {
    return list.map(item => ({ name: item.event_label || item.event_key, value: item.clicks }))
  }
  const grouped = new Map()
  for (const item of list) {
    const name = pageDisplayName(item)
    grouped.set(name, (grouped.get(name) || 0) + (Number(item.clicks) || 0))
  }
  return Array.from(grouped, ([name, value]) => ({ name, value }))
})

const clickDonutOption = computed(() => buildDonutOption(clickDonutRows.value, {
  centerLabel: '点击总数',
  centerValue: clickStats.value.total_clicks || 0
}))

const hasActiveFilters = computed(() => Boolean(
  filters.page_key || filters.tab_key || filters.user_id || filters.system_role || filters.event_key
))

function userDisplayName(id) {
  const user = userOptions.value.find(item => item.id === id)
  return user ? (user.display_name || user.username) : String(id)
}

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

function quickYesterday() {
  const day = new Date()
  day.setDate(day.getDate() - 1)
  setDateRange(day, day)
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

function pageRowLabel(row) {
  const page = pageDisplayName(row)
  return row?.tab_title ? `${page} / ${row.tab_title}` : page
}

function topPageWidth(page) {
  const value = Number(page?.visits) || 0
  return `${Math.max(6, Math.round((value / personTopPageMax.value) * 100))}%`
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

async function loadActive() {
  if (!userStore.hasPermission('access_stats.view')) return
  activeLoading.value = true
  try {
    const res = await api.get('/visits/active')
    activeVisits.value = res.data.items || []
  } catch {
    // 采集数据加载失败不阻塞页面
  } finally {
    activeLoading.value = false
  }
}

async function loadActivity() {
  try {
    const res = await api.get('/visits/activity', {
      params: { ...baseParams(), dimension: heatmapDimension.value }
    })
    activityRows.value = res.data.rows || []
    activityGranularity.value = res.data.granularity || 'hour'
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '时间分布加载失败')
  }
}

async function loadPersonActivity() {
  if (!canViewRecords.value) return
  personActivityLoading.value = true
  try {
    const res = await api.get('/visits/person-activity', {
      params: {
        ...baseParams(),
        page: personActivityPage.value,
        page_size: personActivityPageSize.value
      }
    })
    personActivityRows.value = res.data.items || []
    personActivityTotal.value = res.data.total || 0
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '人员活动加载失败')
  } finally {
    personActivityLoading.value = false
  }
}

async function loadStats() {
  try {
    const res = await api.get('/visits/stats', {
      params: { ...baseParams(), trend_granularity: trendGranularity.value }
    })
    stats.value = res.data || {}
    trendRows.value = res.data.trend || []
    trendActualGranularity.value = res.data.trend_granularity || 'day'
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '访问统计加载失败')
  }
}

async function loadUserSummary() {
  if (!canViewRecords.value) {
    userSummaryRows.value = []
    return
  }
  userSummaryLoading.value = true
  try {
    const res = await api.get('/visits/user-summary', {
      params: { ...baseParams(), limit: 10 }
    })
    userSummaryRows.value = res.data.items || []
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '人员汇总加载失败')
  } finally {
    userSummaryLoading.value = false
  }
}

async function loadPersonDetail() {
  if (!filters.user_id) {
    personDetailRows.value = []
    personTopPages.value = []
    return
  }
  personDetailLoading.value = true
  try {
    const res = await api.get('/visits/activity', {
      params: { ...baseParams(), dimension: 'page' }
    })
    const rows = res.data.rows || []
    personGranularity.value = res.data.granularity || 'day'
    const bucketMap = new Map()
    const pageMap = new Map()
    for (const row of rows) {
      bucketMap.set(row.bucket, (bucketMap.get(row.bucket) || 0) + (Number(row.visits) || 0))
      const key = `${row.page_key}||${row.tab_key || ''}`
      if (!pageMap.has(key)) {
        pageMap.set(key, {
          page_key: row.page_key,
          page_title: row.page_title,
          tab_key: row.tab_key,
          tab_title: row.tab_title,
          visits: 0
        })
      }
      pageMap.get(key).visits += Number(row.visits) || 0
    }
    personDetailRows.value = Array.from(bucketMap.keys())
      .sort()
      .map(bucket => ({ bucket, visits: bucketMap.get(bucket) }))
    personTopPages.value = Array.from(pageMap.values())
      .sort((a, b) => b.visits - a.visits)
      .slice(0, 3)
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '个人访问详情加载失败')
  } finally {
    personDetailLoading.value = false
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
  const tasks = [loadStats()]
  if (canViewRecords.value) tasks.push(loadRecords(), loadUserSummary())
  if (canViewClicks.value) tasks.push(loadClickStats())
  if (activeTab.value === 'time') tasks.push(loadActivity())
  if (activeTab.value === 'person' && canViewRecords.value) {
    tasks.push(loadPersonActivity())
    if (filters.user_id) tasks.push(loadPersonDetail())
  }
  await Promise.all(tasks)
  if (activeTab.value === 'click' && canViewClicks.value) {
    await loadClicks()
  }
}

function handleQuery() {
  recordPage.value = 1
  clickPage.value = 1
  personActivityPage.value = 1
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
  if (name === 'click' && canViewClicks.value) {
    loadClickStats()
    loadClicks()
  } else if (name === 'time') {
    loadActivity()
  } else if (name === 'person' && canViewRecords.value) {
    loadUserSummary()
    loadPersonActivity()
    if (filters.user_id) loadPersonDetail()
  } else if (name === 'overview' && canViewRecords.value) {
    loadUserSummary()
  }
}

function handlePersonSelect() {
  personActivityPage.value = 1
  loadPersonActivity()
  loadUserSummary()
  loadPersonDetail()
}

function handleTrendGranularityChange() {
  loadStats()
}

function handleTrendClick(params) {
  const item = trendRows.value[params?.dataIndex]
  const day = item?.bucket ? String(item.bucket).slice(0, 10) : ''
  if (!day) return
  const same = filters.dateRange?.length === 2 && filters.dateRange[0] === day && filters.dateRange[1] === day
  if (same) {
    setDateRange(new Date(), new Date())
  } else {
    filters.dateRange = [day, day]
  }
  handleQuery()
}

function focusActiveUser(row) {
  if (!row?.user_id) return
  filters.user_id = row.user_id
  activeTab.value = 'person'
  handleQuery()
}

function handlePersonActivitySizeChange() {
  personActivityPage.value = 1
  loadPersonActivity()
}

function showOps(row) {
  opsTitle.value = `${pageDisplayName(row)} / ${row.tab_title || row.tab_key || '-'} / ${row.display_name || row.username}`
  opsDetail.value = row.events || []
  opsDialogVisible.value = true
}

function handleHeatmapClick(params) {
  const data = params?.data
  if (!data) return
  if (heatmapDimension.value === 'user' && data.user_id) {
    filters.user_id = filters.user_id === data.user_id ? null : data.user_id
  } else if (data.page_key) {
    const same = filters.page_key === data.page_key && (filters.tab_key || '') === (data.tab_key || '')
    if (same) {
      filters.page_key = ''
      filters.tab_key = ''
    } else {
      filters.page_key = data.page_key
      filters.tab_key = data.tab_key || ''
    }
  } else {
    return
  }
  handleQuery()
}

function handleExport() {
  const url = activeTab.value === 'click' ? '/visits/clicks/export' : '/visits/export'
  const params = activeTab.value === 'click' ? clickParams() : baseParams()
  downloadBlob(url, params, activeTab.value === 'click' ? 'access_clicks.csv' : 'access_visits.csv')
}

function handlePageChartClick(params) {
  const data = params?.data
  if (!data || !data.page_key) return
  const same = filters.page_key === data.page_key && (filters.tab_key || '') === (data.tab_key || '')
  if (same) {
    filters.page_key = ''
    filters.tab_key = ''
  } else {
    filters.page_key = data.page_key
    filters.tab_key = data.tab_key || ''
    activeTab.value = 'page'
  }
  handleQuery()
}

function handleTabChartClick(params) {
  const tabKey = params?.data?.tab_key
  if (!tabKey) return
  filters.tab_key = toggleFilterValue(filters.tab_key, tabKey)
  handleQuery()
}

function handleUserChartClick(params) {
  const userId = userIdFromChart(params?.data, params?.name)
  if (!userId) return
  const same = filters.user_id === userId
  filters.user_id = same ? null : userId
  if (!same) activeTab.value = 'person'
  handleQuery()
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
  const same = filters.event_key === eventKey &&
    (filters.page_key || '') === (data.page_key || '') &&
    (filters.tab_key || '') === (data.tab_key || '')
  if (same) {
    filters.event_key = ''
    filters.page_key = ''
    filters.tab_key = ''
  } else {
    filters.event_key = eventKey
    filters.page_key = data.page_key || filters.page_key
    filters.tab_key = data.tab_key || ''
    if (canViewClicks.value) {
      activeTab.value = 'click'
      clickGroupBy.value = 'user_event'
    }
  }
  handleQuery()
}

function clearFilter(kind) {
  if (kind === 'page') {
    filters.page_key = ''
    filters.tab_key = ''
  } else if (kind === 'tab') {
    filters.tab_key = ''
  } else if (kind === 'user') {
    filters.user_id = null
  } else if (kind === 'role') {
    filters.system_role = ''
  } else if (kind === 'event') {
    filters.event_key = ''
  }
  handleQuery()
}

const heatmapOption = computed(() => buildHeatmapOption(activityRows.value, {
  dimension: heatmapDimension.value,
  metric: heatmapMetric.value,
  granularity: activityGranularity.value
}))

const topPagesOption = computed(() => {
  const list = (stats.value.top_pages || []).slice().reverse()
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 10, right: 30, top: 10, bottom: 20, containLabel: true },
    xAxis: { type: 'value' },
    yAxis: {
      type: 'category',
      data: list.map(p => p.tab_title ? `${pageDisplayName(p)} / ${p.tab_title}` : pageDisplayName(p))
    },
    series: [{
      type: 'bar',
      data: list.map(p => ({
        value: p.visits,
        page_key: p.page_key,
        tab_key: p.tab_key,
        itemStyle: {
          color: filters.page_key === p.page_key && (filters.tab_key || '') === (p.tab_key || '') ? '#F56C6C' : '#409EFF'
        }
      }))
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
      data: list.map(u => ({
        value: u.visits,
        user_id: u.user_id,
        itemStyle: { color: filters.user_id === u.user_id ? '#F56C6C' : '#67C23A' }
      }))
    }]
  }
})

const durationUsersOption = computed(() => {
  const list = (stats.value.top_duration_users || []).slice().reverse()
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (items) => {
        const item = items?.[0]
        return item ? `${item.name}<br/>平均停留：${formatSeconds(item.value)}` : ''
      }
    },
    grid: { left: 10, right: 40, top: 10, bottom: 20, containLabel: true },
    xAxis: { type: 'value', axisLabel: { formatter: (value) => `${value}s` } },
    yAxis: { type: 'category', data: list.map(u => u.display_name || u.username) },
    series: [{
      type: 'bar',
      data: list.map(u => ({
        value: u.avg_duration_seconds,
        user_id: u.user_id,
        itemStyle: { color: filters.user_id === u.user_id ? '#F56C6C' : '#409EFF' }
      }))
    }]
  }
})

const topEventsOption = computed(() => {
  const list = (clickStats.value.top_events || []).slice().reverse()
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 10, right: 30, top: 10, bottom: 20, containLabel: true },
    xAxis: { type: 'value' },
    yAxis: { type: 'category', data: list.map(e => eventPathLabel(e)) },
    series: [{
      type: 'bar',
      data: list.map(e => ({
        value: e.clicks,
        event_key: e.event_key,
        page_key: e.page_key,
        tab_key: e.tab_key,
        itemStyle: { color: filters.event_key === e.event_key ? '#F56C6C' : '#E6A23C' }
      }))
    }]
  }
})

const tabDistributionOption = computed(() => {
  const list = (stats.value.tab_distribution || []).slice().reverse()
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (items) => {
        const item = items?.[0]
        if (!item) return ''
        const row = list.find(t => (t.tab_title || t.tab_key || '整页') === item.name)
        return `${item.name}<br/>访问：${item.value} 次<br/>平均停留：${formatSeconds(row?.avg_duration_seconds)}`
      }
    },
    grid: { left: 10, right: 30, top: 10, bottom: 20, containLabel: true },
    xAxis: { type: 'value' },
    yAxis: { type: 'category', data: list.map(t => t.tab_title || t.tab_key || '整页') },
    series: [{
      type: 'bar',
      data: list.map(t => ({
        value: t.visits,
        tab_key: t.tab_key,
        itemStyle: { color: filters.tab_key === t.tab_key ? '#F56C6C' : '#67C23A' }
      }))
    }]
  }
})

watch(() => filters.page_key, () => {
  if (filters.tab_key && !tabOptions.value.some(t => t.tab_key === filters.tab_key)) {
    filters.tab_key = ''
  }
})

watch(heatmapDimension, () => {
  if (activeTab.value === 'time') loadActivity()
})

onMounted(() => {
  setDateRange(new Date(), new Date())
  loadOptions()
  loadAll()
  loadActive()
  activeTimer = setInterval(loadActive, 30000)
})

onUnmounted(() => {
  if (activeTimer) clearInterval(activeTimer)
  activeTimer = null
})
</script>

<style scoped>
.access-stats {
  min-height: 100%;
  padding: 4px 4px 24px;
  background: linear-gradient(180deg, #eef4ff 0%, #f7f9fc 240px, #f7f9fc 100%);
  border-radius: 10px;
}
.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 6px 4px 14px;
}
.page-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 24px;
  font-weight: 700;
  color: #1f2d3d;
}
.page-title-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  color: #fff;
  font-size: 20px;
  background: linear-gradient(135deg, #3b82f6, #60a5fa);
  box-shadow: 0 6px 14px rgba(59, 130, 246, 0.28);
}
.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.filter-card {
  margin-bottom: 16px;
  border-radius: 14px;
  border: none;
  box-shadow: 0 6px 20px rgba(31, 74, 138, 0.08);
}
.filter-form {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 8px;
  align-items: center;
}
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.stats-tabs :deep(.el-tabs__header) {
  margin-bottom: 16px;
}
.stats-tabs :deep(.el-tabs__nav-wrap::after) {
  height: 1px;
  background: #e4ecf8;
}
.stats-tabs :deep(.el-tabs__item) {
  font-size: 15px;
  font-weight: 500;
}
.stats-tabs :deep(.el-tabs__item.is-active) {
  font-weight: 700;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 16px;
}
.overview-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 16px;
}
.overview-grid-main {
  grid-template-columns: minmax(0, 1.9fr) minmax(0, 1fr);
}
.panel {
  border-radius: 14px;
  border: none;
  box-shadow: 0 6px 20px rgba(31, 74, 138, 0.08);
}
.panel :deep(.el-card__header) {
  border-bottom: 1px solid #f0f4fa;
  font-weight: 600;
  color: #1f2d3d;
}
.chart-row {
  margin-bottom: 16px;
}
.table-card {
  margin-top: 8px;
  border-radius: 14px;
  border: none;
  box-shadow: 0 6px 20px rgba(31, 74, 138, 0.08);
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
.heatmap-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.form-tip {
  color: #909399;
  font-size: 12px;
  margin-top: 8px;
}
.online-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.online-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #67c23a;
  box-shadow: 0 0 0 3px rgba(103, 194, 58, 0.18);
}
.person-detail {
  margin-bottom: 16px;
}
.person-head {
  display: flex;
  align-items: center;
  gap: 14px;
  padding-bottom: 16px;
  border-bottom: 1px dashed #edf1f7;
}
.person-avatar {
  background: linear-gradient(135deg, #3b82f6, #93c5fd);
  color: #fff;
  font-size: 22px;
  font-weight: 600;
}
.person-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 17px;
  font-weight: 600;
  color: #1f2d3d;
}
.person-sub {
  margin-top: 6px;
  font-size: 13px;
  color: #8492a6;
}
.person-body {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr);
  gap: 20px;
  padding-top: 16px;
}
.sub-title {
  font-size: 14px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 10px;
}
.person-top {
  padding-left: 4px;
}
.top-page-row {
  display: grid;
  grid-template-columns: 22px minmax(0, 1.4fr) minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
}
.top-page-rank {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  font-size: 12px;
  color: #3b82f6;
  background: #e8f1ff;
}
.top-page-name {
  font-size: 13px;
  color: #303133;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.top-page-bar {
  height: 8px;
  border-radius: 999px;
  background: #eef2f7;
  overflow: hidden;
}
.top-page-bar i {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #60a5fa, #3b82f6);
}
.top-page-count {
  font-size: 12px;
  color: #8492a6;
  white-space: nowrap;
}
.ops-tag {
  margin-right: 4px;
}
.empty-tip {
  color: #909399;
  font-size: 13px;
  padding: 8px 0 0;
}
@media (max-width: 1100px) {
  .overview-grid-main {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 900px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .overview-grid {
    grid-template-columns: 1fr;
  }
  .person-body {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 560px) {
  .kpi-grid {
    grid-template-columns: 1fr;
  }
  .page-head {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
