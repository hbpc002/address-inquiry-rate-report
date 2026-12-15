<template>
  <div class="cross-marketing-report">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>{{ ui.labels.cross_marketing_report }}</span>
          <el-button
            v-if="userStore.hasPermission('cross_marketing_report.export')"
            type="success"
            @click="handleExport"
          >导出</el-button>
        </div>
      </template>

      <el-form inline>
        <el-form-item label="统计月份">
          <el-date-picker
            v-model="searchForm.month"
            type="month"
            value-format="YYYY-MM"
            placeholder="选择月份"
            style="width: 180px"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="loading" @click="loadData">查询</el-button>
        </el-form-item>
      </el-form>

      <div class="target-bar">
        <div class="target-item">
          <span class="target-label">日目标</span>
          <el-slider
            v-model="targets.daily_target"
            :min="0"
            :max="20000"
            :step="1"
            show-input
            class="daily-target-slider"
          />
        </div>
        <div class="target-item">
          <span class="target-label">转化率</span>
          <el-input-number
            v-model="targets.conversion_rate"
            :min="0"
            :max="100"
            :step="0.01"
            :precision="2"
            controls-position="right"
            style="width: 160px"
          />
          <span class="target-unit">%</span>
        </div>
        <el-button @click="resetTargets">恢复默认</el-button>
        <span class="target-hint">
          默认：日 {{ defaultTargets.daily_target }} / 转化率 {{ defaultTargets.conversion_rate }}%
        </span>
      </div>

      <el-alert
        v-if="missingText"
        type="warning"
        :closable="false"
        show-icon
        :title="missingText"
        style="margin-bottom: 12px"
      />
      <el-alert
        v-if="loaded && !report.record_count"
        type="info"
        :closable="false"
        show-icon
        title="当前月份暂无交叉营销日报数据，请先在营销明细页导入。"
        style="margin-bottom: 12px"
      />

      <el-table
        v-loading="loading"
        :data="tableData"
        :row-class-name="tableRowClassName"
        border
        stripe
        max-height="calc(100vh - 390px)"
      >
        <el-table-column prop="date" label="日期" width="110" fixed />
        <el-table-column
          v-for="col in metricColumns"
          :key="col.key"
          :label="col.label"
          min-width="100"
          align="right"
        >
          <template #default="{ row }">{{ formatMetric(row[col.key]) }}</template>
        </el-table-column>
        <el-table-column label="完成时序" width="110" align="right">
          <template #default="{ row }">
            <span :class="{ 'completion-empty': row.completion === null }">
              {{ formatCompletion(row.completion) }}
            </span>
          </template>
        </el-table-column>
      </el-table>

      <div class="table-footer">
        <span>最新导入日期：{{ report.latest_import_date || '暂无' }}</span>
        <span>合计完成时序 = 累计业务办理量 ÷（累计用户数 × 转化率）</span>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api, useUserStore } from '../stores/user'
import { useUiConfigStore } from '../stores/uiConfig'
import { ElMessage } from 'element-plus'
import { downloadBlob } from '../utils/download'
import {
  CROSS_MARKETING_DEFAULT_TARGETS,
  CROSS_MARKETING_METRIC_COLUMNS,
  buildCrossMarketingTable,
  formatCompletion,
  formatMetric,
  missingPreviousText
} from '../utils/crossMarketing'

const userStore = useUserStore()
const ui = useUiConfigStore()
const now = new Date()
const defaultMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
const searchForm = reactive({ month: defaultMonth })
const report = ref({ days: [], total: {}, targets: {}, record_count: 0, latest_import_date: null })
const targets = reactive({ ...CROSS_MARKETING_DEFAULT_TARGETS })
const defaultTargets = reactive({ ...CROSS_MARKETING_DEFAULT_TARGETS })
const metricColumns = CROSS_MARKETING_METRIC_COLUMNS
const loading = ref(false)
const loaded = ref(false)
const targetsInitialized = ref(false)

const tableData = computed(() => buildCrossMarketingTable(report.value, targets))
const missingText = computed(() => missingPreviousText(report.value))

function tableRowClassName({ row }) {
  return row.is_total ? 'total-row' : ''
}

function applyTargets(values) {
  const merged = {
    daily_target: Number(values?.daily_target ?? CROSS_MARKETING_DEFAULT_TARGETS.daily_target),
    conversion_rate: Number(values?.conversion_rate ?? CROSS_MARKETING_DEFAULT_TARGETS.conversion_rate)
  }
  defaultTargets.daily_target = merged.daily_target
  defaultTargets.conversion_rate = merged.conversion_rate
  if (!targetsInitialized.value) {
    targets.daily_target = merged.daily_target
    targets.conversion_rate = merged.conversion_rate
    targetsInitialized.value = true
  }
}

function resetTargets() {
  targets.daily_target = defaultTargets.daily_target
  targets.conversion_rate = defaultTargets.conversion_rate
}

async function loadData() {
  loading.value = true
  try {
    const res = await api.get('/cross-marketing/report', {
      params: { year_month: searchForm.month }
    })
    report.value = res.data || {}
    applyTargets(report.value.targets)
    loaded.value = true
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载失败')
  } finally {
    loading.value = false
  }
}

function handleExport() {
  downloadBlob(
    '/cross-marketing/report/export',
    { year_month: searchForm.month },
    `交叉营销日报_${searchForm.month}.csv`
  )
}

onMounted(loadData)
</script>

<style scoped>
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.target-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px 20px;
  margin-bottom: 14px;
  padding: 12px;
  background: #f5f7fa;
  border-radius: 4px;
}
.target-item {
  display: flex;
  align-items: center;
  gap: 10px;
}
.target-label,
.target-unit {
  color: #606266;
  white-space: nowrap;
}
.daily-target-slider {
  width: 340px;
}
.target-hint {
  color: #909399;
  font-size: 12px;
}
.completion-empty {
  color: #c0c4cc;
}
.table-footer {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-top: 10px;
  color: #909399;
  font-size: 12px;
}
:deep(.el-table .total-row td.el-table__cell) {
  background: #f5f7fa;
  font-weight: 600;
}
</style>
