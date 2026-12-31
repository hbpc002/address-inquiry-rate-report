<template>
  <div class="contract-reminders">
    <el-tabs v-model="activeTab" class="module-tabs" @tab-change="handleTabChange">
      <el-tab-pane label="合约台账" name="ledger">
        <el-card>
          <template #header>
            <div class="card-header">
              <div>
                <span>{{ ui.labels.contract_reminders }}</span>
                <el-tag size="small" type="info" style="margin-left: 8px">“无固定期限”按长期合约处理，不触发到期提醒</el-tag>
              </div>
              <el-space wrap>
                <el-button @click="loadEntries">刷新</el-button>
                <el-button v-if="canUpload" type="primary" plain @click="openImport">导入模板</el-button>
                <el-button v-if="canExport" type="success" plain @click="handleExport">导出</el-button>
                <el-button v-if="canMaintain" type="primary" @click="openEntry('add')">新增人员</el-button>
              </el-space>
            </div>
          </template>

          <el-form :model="filters" inline class="filter-form">
            <el-form-item label="关键字">
              <el-input v-model="filters.search" clearable placeholder="姓名/身份证/电话/岗位" style="width: 220px" @keyup.enter="handleSearch" />
            </el-form-item>
            <el-form-item label="地市">
              <el-select v-model="filters.city" clearable filterable placeholder="全部" style="width: 130px">
                <el-option v-for="item in options.cities" :key="item" :label="item" :value="item" />
              </el-select>
            </el-form-item>
            <el-form-item label="部门">
              <el-select v-model="filters.department" clearable filterable placeholder="全部" style="width: 150px">
                <el-option v-for="item in options.departments" :key="item" :label="item" :value="item" />
              </el-select>
            </el-form-item>
            <el-form-item label="到期状态">
              <el-select v-model="filters.status" clearable placeholder="全部" style="width: 140px">
                <el-option label="已到期" value="expired" />
                <el-option label="7天内到期" value="due7" />
                <el-option label="30天内到期" value="due30" />
                <el-option label="60天内到期" value="due60" />
                <el-option label="长期合约" value="long_term" />
                <el-option label="日期异常" value="invalid" />
                <el-option label="未填写日期" value="blank" />
              </el-select>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="handleSearch">查询</el-button>
              <el-button @click="resetFilters">重置</el-button>
            </el-form-item>
          </el-form>

          <div v-if="entries.total > 0" class="summary-bar">
            <el-tag type="info">共 {{ entries.total }} 人</el-tag>
            <el-tag v-if="thresholds.length" type="warning" style="margin-left: 8px">
              当前提醒档位：{{ thresholds.map(d => d === 0 ? '到期当天' : `提前${d}天`).join('、') }}
            </el-tag>
          </div>

          <el-table ref="entryTableRef" :data="entries.items" v-loading="entries.loading" border stripe max-height="calc(100vh - 350px)" @sort-change="handleEntrySort">
            <el-table-column prop="seq" label="序号" width="68" />
            <el-table-column prop="name" label="姓名" width="92" fixed />
            <el-table-column prop="city" label="地市" width="90" show-overflow-tooltip />
            <el-table-column prop="department" label="所属部门" width="120" show-overflow-tooltip />
            <el-table-column prop="position_level" label="岗位及岗级" width="140" show-overflow-tooltip />
            <el-table-column prop="contract_end_date" label="合同终止时间" width="150" sortable="custom">
              <template #default="{ row }">
                <span>{{ row.contract_end_raw || '-' }}</span>
                <el-tag v-if="row.contract_kind === 'open_ended'" size="small" type="success" style="margin-left: 4px">长期</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="到期情况" width="130">
              <template #default="{ row }">
                <el-tag v-if="row.contract_kind === 'open_ended'" type="success">长期合约</el-tag>
                <el-tag v-else-if="row.contract_kind === 'invalid'" type="danger">日期异常</el-tag>
                <el-tag v-else-if="row.contract_kind === 'blank'" type="info">未填写</el-tag>
                <el-tag v-else-if="row.days_remaining < 0" type="danger">已到期 {{ Math.abs(row.days_remaining) }} 天</el-tag>
                <el-tag v-else-if="row.days_remaining === 0" type="danger">今天到期</el-tag>
                <el-tag v-else :type="row.days_remaining <= maxThreshold ? 'warning' : 'info'">剩余 {{ row.days_remaining }} 天</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="提醒标记" width="150">
              <template #default="{ row }">
                <template v-if="row.reminder_mark">
                  <el-tag v-if="row.reminder_mark.status === 'sent'" size="small" type="success">已推送</el-tag>
                  <el-tag v-else-if="row.reminder_mark.status === 'cancelled'" size="small" type="info">已取消标记</el-tag>
                  <el-tag v-else-if="row.reminder_mark.status === 'pending'" size="small" type="warning">待发送</el-tag>
                  <el-tag v-else-if="row.reminder_mark.status === 'failed'" size="small" type="danger">推送失败</el-tag>
                  <el-tag v-else size="small" type="info">未推送</el-tag>
                  <div v-if="row.reminder_mark.sent_at" class="mark-time">{{ row.reminder_mark.sent_at }}</div>
                  <el-button
                    v-if="canMaintain && row.reminder_mark.status === 'sent'"
                    link
                    type="warning"
                    size="small"
                    @click="handleCancelMark(row)"
                  >取消标记</el-button>
                </template>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column prop="phone" label="联系电话" width="125" />
            <el-table-column label="身份证号码" width="180">
              <template #default="{ row }">{{ maskIdCard(row.id_card) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="130" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openEntry('view', row)">查看</el-button>
                <el-button v-if="canMaintain" link type="primary" @click="openEntry('edit', row)">编辑</el-button>
                <el-button v-if="canMaintain" link type="danger" @click="handleDelete(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>

          <el-pagination
            v-model:current-page="entries.page"
            v-model:page-size="entries.limit"
            :total="entries.total"
            :page-sizes="[20, 50, 100]"
            layout="total, sizes, prev, pager, next"
            style="margin-top: 14px"
            @current-change="loadEntries"
            @size-change="handleSizeChange"
          />
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="提醒设置" name="settings">
        <el-card v-loading="settingsLoading">
          <template #header>
            <div class="card-header">
              <span>企微提醒设置</span>
              <el-space>
                <el-button v-if="canTest" :disabled="!settings.has_webhook" @click="handleTest">发送测试消息</el-button>
                <el-button v-if="canTest" type="warning" plain :loading="runningNow" @click="handleRunNow">立即检查并推送</el-button>
                <el-button v-if="canSettings" type="primary" :loading="settingsSaving" @click="handleSaveSettings">保存设置</el-button>
              </el-space>
            </div>
          </template>

          <el-alert type="info" :closable="false" style="margin-bottom: 16px">
            <template #title>提醒规则</template>
            <div class="rule-tip">
              按“合同终止时间”计算：默认提前 60 天（2个月），可设置多个档位，每个档位到期前只推送一次；合同到期后仍未更新合同终止时间的，每天再次提醒，直到人事更新到期时间。
              “无固定期限”视为长期合约，不参与到期提醒。续签后更新合同终止时间，将按新日期重新计算提醒周期。
            </div>
          </el-alert>

          <el-form :model="settings" label-width="150px" class="settings-form">
            <el-form-item label="启用定时提醒">
              <el-switch v-model="settings.enabled" />
              <span class="form-tip">启用后由后台定时进程每天在指定时间检查</span>
            </el-form-item>
            <el-form-item label="提前提醒档位">
              <el-input v-model="advanceDaysText" placeholder="例如：60,30,15,7,0" style="width: 320px" />
              <div class="form-tip">多个档位用英文逗号分隔，单位为天；0 表示到期当天。默认 60 天（2个月）。</div>
            </el-form-item>
            <el-form-item label="每日推送时间">
              <el-time-picker v-model="settings.send_time" format="HH:mm" value-format="HH:mm" placeholder="09:00" style="width: 180px" />
              <span class="form-tip">按北京时间执行</span>
            </el-form-item>
            <el-form-item label="消息类型">
              <el-radio-group v-model="settings.message_type">
                <el-radio-button value="text">纯文本</el-radio-button>
                <el-radio-button value="markdown">Markdown</el-radio-button>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="企业微信 Webhook">
              <el-input
                v-model="webhookInput"
                clearable
                show-password
                placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."
                style="max-width: 620px"
              />
              <div class="form-tip">
                已保存：{{ settings.webhook_masked || '未配置' }}。留空保持不变；Webhook 地址加密存储。
                <el-checkbox v-if="settings.has_webhook" v-model="clearWebhook" style="margin-left: 12px">清除已保存的 Webhook</el-checkbox>
              </div>
            </el-form-item>
            <el-form-item label="消息标题">
              <el-input v-model="settings.title" maxlength="100" show-word-limit style="max-width: 520px" />
            </el-form-item>
            <el-form-item label="提醒内容模板">
              <div style="width: 100%; max-width: 760px">
                <div class="variable-bar">
                  <span class="form-tip">插入变量：</span>
                  <el-tag
                    v-for="name in settings.allowed_variables || []"
                    :key="name"
                    size="small"
                    class="variable-tag"
                    @click="insertVariable(name)"
                  >{{ '{' + name + '}' }}</el-tag>
                </div>
                <el-input ref="contentInputRef" v-model="settings.content_template" type="textarea" :rows="5" maxlength="1000" show-word-limit />
                <div class="form-tip">不开放身份证、银行卡、工资等敏感变量，避免名单信息被推送到群聊。</div>
              </div>
            </el-form-item>
            <el-form-item label="内容预览">
              <div class="message-preview">
                <div class="preview-title">{{ settings.title }}</div>
                <div>{{ previewLine }}</div>
              </div>
            </el-form-item>
            <el-form-item label="最近执行">
              <div v-if="settings.last_run_at" class="last-run">
                <el-tag :type="settings.last_run_status === 'success' ? 'success' : settings.last_run_status === 'failed' ? 'danger' : 'warning'">
                  {{ settings.last_run_status || '-' }}
                </el-tag>
                <span>{{ settings.last_run_at?.replace('T', ' ').slice(0, 19) }}</span>
                <span>{{ settings.last_run_message }}</span>
              </div>
              <span v-else class="form-tip">尚未执行</span>
            </el-form-item>
          </el-form>
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="统计分析" name="stats">
        <div v-loading="statsLoading">
          <div class="kpi-grid">
            <div v-for="card in statCards" :key="card.label" class="kpi-card">
              <div class="kpi-label">{{ card.label }}</div>
              <div class="kpi-value" :style="{ color: card.color }">{{ card.value }}</div>
            </div>
          </div>
          <div class="chart-grid">
            <el-card shadow="hover">
              <template #header><span>到期状态分布</span></template>
              <Echart :options="bucketOption" height="300px" />
            </el-card>
            <el-card shadow="hover">
              <template #header><span>未来 12 个月到期分布</span></template>
              <Echart :options="monthlyOption" height="300px" />
            </el-card>
            <el-card shadow="hover">
              <template #header><span>部门分布</span></template>
              <Echart :options="departmentOption" height="300px" />
            </el-card>
            <el-card shadow="hover">
              <template #header><span>地市分布</span></template>
              <Echart :options="cityOption" height="300px" />
            </el-card>
            <el-card shadow="hover">
              <template #header><span>近 30 天推送趋势</span></template>
              <Echart :options="deliveryTrendOption" height="300px" />
            </el-card>
            <el-card shadow="hover">
              <template #header><span>近 30 天操作日志趋势</span></template>
              <Echart :options="operationTrendOption" height="300px" />
            </el-card>
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane v-if="canLogs" label="推送与操作日志" name="logs">
        <el-card>
          <el-tabs v-model="logTab" @tab-change="loadCurrentLogs">
            <el-tab-pane label="推送记录" name="delivery">
              <el-form inline>
                <el-form-item label="姓名">
                  <el-input v-model="deliveryFilters.search" clearable placeholder="姓名" style="width: 140px" @keyup.enter="handleDeliverySearch" />
                </el-form-item>
                <el-form-item label="状态">
                  <el-select v-model="deliveryFilters.status" clearable placeholder="全部" style="width: 120px">
                    <el-option label="成功" value="sent" />
                    <el-option label="失败" value="failed" />
                    <el-option label="待发送" value="pending" />
                    <el-option label="已取消标记" value="cancelled" />
                  </el-select>
                </el-form-item>
                <el-form-item label="提醒日期">
                  <el-date-picker v-model="deliveryFilters.date_from" type="date" value-format="YYYY-MM-DD" placeholder="开始" style="width: 135px" />
                  <span style="margin: 0 6px">至</span>
                  <el-date-picker v-model="deliveryFilters.date_to" type="date" value-format="YYYY-MM-DD" placeholder="结束" style="width: 135px" />
                </el-form-item>
                <el-form-item>
                  <el-button type="primary" @click="handleDeliverySearch">查询</el-button>
                  <el-button @click="resetDeliveryFilters">重置</el-button>
                </el-form-item>
              </el-form>
              <el-table :data="deliveries.items" v-loading="deliveries.loading" border stripe>
                <el-table-column label="提醒日期" width="105">
                  <template #default="{ row }">{{ row.reminder_date }}</template>
                </el-table-column>
                <el-table-column label="推送时间" width="165">
                  <template #default="{ row }">{{ row.sent_at_display || '-' }}</template>
                </el-table-column>
                <el-table-column prop="name" label="姓名" width="90" />
                <el-table-column prop="department" label="部门" width="110" show-overflow-tooltip />
                <el-table-column prop="position_level" label="岗位及岗级" width="130" show-overflow-tooltip />
                <el-table-column label="合同终止时间" width="115">
                  <template #default="{ row }">{{ row.contract_end_date || '-' }}</template>
                </el-table-column>
                <el-table-column label="触发档位" width="110">
                  <template #default="{ row }">
                    {{ row.trigger_type === 'expired' ? '到期后每日提醒' : `提前${row.threshold_days}天` }}
                  </template>
                </el-table-column>
                <el-table-column label="结果" width="125">
                  <template #default="{ row }">
                    <el-tag :type="row.mark_status === 'sent' ? 'success' : row.mark_status === 'failed' ? 'danger' : row.mark_status === 'cancelled' ? 'info' : 'warning'">
                      {{ row.mark_status === 'sent' ? '成功' : row.mark_status === 'failed' ? '失败' : row.mark_status === 'cancelled' ? '已取消标记' : '待发送' }}
                    </el-tag>
                    <div v-if="row.cancelled_at_display" class="mark-time">取消于 {{ row.cancelled_at_display }}</div>
                  </template>
                </el-table-column>
                <el-table-column prop="attempts" label="尝试次数" width="85" />
                <el-table-column label="发送内容/错误" min-width="240" show-overflow-tooltip>
                  <template #default="{ row }">{{ row.error || row.content || '-' }}</template>
                </el-table-column>
              </el-table>
              <el-pagination
                v-model:current-page="deliveries.page"
                v-model:page-size="deliveries.limit"
                :total="deliveries.total"
                layout="total, prev, pager, next"
                style="margin-top: 12px"
                @current-change="loadDeliveries"
              />
            </el-tab-pane>

            <el-tab-pane label="操作审计" name="audit">
              <el-table :data="auditLogs.items" v-loading="auditLogs.loading" border stripe>
                <el-table-column label="时间" width="170">
                  <template #default="{ row }">{{ row.created_at?.replace('T', ' ').slice(0, 19) }}</template>
                </el-table-column>
                <el-table-column prop="user_name" label="操作人" width="120" />
                <el-table-column label="操作" width="180">
                  <template #default="{ row }">{{ operationLabel(row.operation_type) }}</template>
                </el-table-column>
                <el-table-column label="详情" min-width="360" show-overflow-tooltip>
                  <template #default="{ row }">{{ formatDetails(row.details) }}</template>
                </el-table-column>
              </el-table>
              <el-pagination
                v-model:current-page="auditLogs.page"
                v-model:page-size="auditLogs.limit"
                :total="auditLogs.total"
                layout="total, prev, pager, next"
                style="margin-top: 12px"
                @current-change="loadAuditLogs"
              />
            </el-tab-pane>
          </el-tabs>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="entryDialog.visible" :title="entryDialogTitle" width="1000px" top="5vh">
      <el-tabs v-model="entryDialog.group" v-loading="entryDialog.loading">
        <el-tab-pane v-for="group in fieldGroups" :key="group" :label="group" :name="group">
          <el-form label-width="130px" class="entry-form">
            <el-form-item
              v-for="field in fieldsByGroup(group)"
              :key="field.key"
              :label="field.label"
              :required="field.key === 'name'"
            >
              <el-input-number
                v-if="field.type === 'number'"
                v-model="entryDialog.form[field.key]"
                :controls="false"
                style="width: 220px"
                :disabled="entryDialog.mode === 'view'"
              />
              <el-date-picker
                v-else-if="field.type === 'date'"
                v-model="entryDialog.form[field.key]"
                type="date"
                value-format="YYYY-MM-DD"
                placeholder="YYYY-MM-DD"
                style="width: 220px"
                :disabled="entryDialog.mode === 'view'"
              />
              <div v-else-if="field.key === 'contract_end_time'" class="contract-end-editor">
                <el-date-picker
                  v-model="entryDialog.contractEndDate"
                  type="date"
                  value-format="YYYY-MM-DD"
                  placeholder="选择合同终止时间"
                  style="width: 220px"
                  :disabled="entryDialog.mode === 'view' || entryDialog.contractOpenEnded"
                  @change="handleContractEndDateChange"
                />
                <el-checkbox
                  v-model="entryDialog.contractOpenEnded"
                  :disabled="entryDialog.mode === 'view'"
                  @change="handleContractOpenEndedChange"
                >无固定期限</el-checkbox>
                <div v-if="field.hint" class="form-tip contract-end-tip">{{ field.hint }}</div>
              </div>
              <el-input
                v-else-if="field.type === 'textarea'"
                v-model="entryDialog.form[field.key]"
                type="textarea"
                :rows="2"
                :disabled="entryDialog.mode === 'view'"
              />
              <div v-else style="width: 100%; max-width: 620px">
                <el-input
                  v-model="entryDialog.form[field.key]"
                  :disabled="entryDialog.mode === 'view'"
                />
                <div v-if="field.hint" class="form-tip">{{ field.hint }}</div>
              </div>
            </el-form-item>
          </el-form>
        </el-tab-pane>
      </el-tabs>
      <template #footer>
        <el-button @click="entryDialog.visible = false">{{ entryDialog.mode === 'view' ? '关闭' : '取消' }}</el-button>
        <el-button v-if="entryDialog.mode !== 'view' && canMaintain" type="primary" :loading="entryDialog.saving" @click="saveEntry">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="importDialog.visible" title="导入花名册" width="760px">
      <el-upload
        drag
        :auto-upload="false"
        :on-change="handleImportFileChange"
        :file-list="importDialog.fileList"
        accept=".xlsx"
        :limit="1"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">拖拽文件到此处，或<em>点击选择</em></div>
        <template #tip>
          <div class="el-upload__tip">请上传与“客服在职花名册”模板列结构一致的 .xlsx 文件；导入会整批替换当前名单。</div>
        </template>
      </el-upload>
      <template v-if="importDialog.preview">
        <el-alert
          :type="importDialog.preview.skipped_rows || importDialog.preview.warning_rows ? 'warning' : 'success'"
          :closable="false"
          style="margin-top: 14px"
        >
          <template #title>
            共 {{ importDialog.preview.total_rows }} 行，可导入 {{ importDialog.preview.valid_rows }} 行，
            跳过 {{ importDialog.preview.skipped_rows }} 行，提醒异常/空日期 {{ importDialog.preview.warning_rows }} 行
          </template>
        </el-alert>
        <div v-if="importDialog.preview.errors?.length" class="import-messages">
          <div class="import-message-title">跳过明细</div>
          <div v-for="item in importDialog.preview.errors" :key="'e' + item.row" class="import-message error">
            第 {{ item.row }} 行：{{ item.message }}
          </div>
        </div>
        <div v-if="importDialog.preview.warnings?.length" class="import-messages">
          <div class="import-message-title">日期提示（仍会导入，但不会参与提醒）</div>
          <div v-for="item in importDialog.preview.warnings.slice(0, 10)" :key="'w' + item.row" class="import-message warning">
            第 {{ item.row }} 行 {{ item.name }}：{{ item.message }}
          </div>
        </div>
        <el-table v-if="importDialog.preview.preview?.length" :data="importDialog.preview.preview" size="small" border style="margin-top: 12px" max-height="240">
          <el-table-column prop="row" label="行号" width="65" />
          <el-table-column prop="name" label="姓名" width="85" />
          <el-table-column prop="department" label="部门" width="110" />
          <el-table-column prop="position_level" label="岗位及岗级" width="130" />
          <el-table-column prop="contract_end_time" label="合同终止时间" width="120" />
          <el-table-column label="识别结果" width="110">
            <template #default="{ row }">
              {{ row.contract_kind === 'open_ended' ? '长期合约' : row.contract_kind === 'fixed' ? `${row.days_remaining}天` : row.contract_kind === 'invalid' ? '日期异常' : '未填写' }}
            </template>
          </el-table-column>
        </el-table>
      </template>
      <template #footer>
        <el-button @click="importDialog.visible = false">取消</el-button>
        <el-button :loading="importDialog.previewing" :disabled="!importDialog.file" @click="previewImport">预览校验</el-button>
        <el-button type="primary" :loading="importDialog.importing" :disabled="!importDialog.preview?.valid_rows" @click="confirmImport">确认整批导入</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, nextTick } from 'vue'
import { api, useUserStore } from '../stores/user'
import { useUiConfigStore } from '../stores/uiConfig'
import { downloadBlob } from '../utils/download'
import { ElMessage, ElMessageBox } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import Echart from '../components/Echart.vue'

const userStore = useUserStore()
const ui = useUiConfigStore()

const canMaintain = computed(() => userStore.hasPermission('contract_reminders.maintain'))
const canUpload = computed(() => userStore.hasPermission('contract_reminders.upload'))
const canExport = computed(() => userStore.hasPermission('contract_reminders.export'))
const canSettings = computed(() => userStore.hasPermission('contract_reminders.settings'))
const canTest = computed(() => userStore.hasPermission('contract_reminders.test'))
const canLogs = computed(() => userStore.hasPermission('contract_reminders.logs'))

const activeTab = ref('ledger')
const meta = ref({ fields: [], groups: [] })
const thresholds = ref([60])
const maxThreshold = computed(() => Math.max(...(thresholds.value.length ? thresholds.value : [60]), 0))
const options = reactive({ cities: [], departments: [], positions: [] })

const filters = reactive({ search: '', city: '', department: '', position: '', status: '' })
const entries = reactive({ items: [], total: 0, page: 1, limit: 20, loading: false })
const entryTableRef = ref(null)
const entrySort = reactive({ prop: '', order: '' })

const fieldsByGroup = (group) => (meta.value.fields || []).filter(field => field.group === group)
const fieldGroups = computed(() => meta.value.groups || [])

const entryDialog = reactive({
  visible: false,
  mode: 'add',
  group: '基本信息',
  loading: false,
  saving: false,
  id: null,
  form: {},
  contractEndDate: '',
  contractOpenEnded: false
})
const entryDialogTitle = computed(() => entryDialog.mode === 'add' ? '新增花名册人员' : entryDialog.mode === 'edit' ? '编辑花名册人员' : '查看人员详情')

const importDialog = reactive({ visible: false, file: null, fileList: [], preview: null, previewing: false, importing: false })

const settings = reactive({
  enabled: false,
  advance_days: [60],
  send_time: '09:00',
  message_type: 'text',
  title: '',
  content_template: '',
  allowed_variables: [],
  has_webhook: false,
  webhook_masked: '',
  last_run_at: null,
  last_run_status: '',
  last_run_message: ''
})
const settingsLoading = ref(false)
const settingsSaving = ref(false)
const runningNow = ref(false)
const webhookInput = ref('')
const clearWebhook = ref(false)
const advanceDaysText = ref('60')
const contentInputRef = ref(null)

const previewLine = computed(() => {
  const sample = {
    '岗位及岗级': '客服代表', '姓名': '测试员工', '所属部门': '客服部', '地市': '南宁市',
    '区县': '青秀区', '合同终止时间': '2026-12-31', '剩余天数': '30', '到期状态': '剩余30天'
  }
  return String(settings.content_template || '').replace(/\{([^{}]+)\}/g, (m, key) => sample[key] ?? m)
})

const statCards = computed(() => {
  const c = stats.cards || {}
  return [
    { label: '名册总人数', value: c.total ?? 0, color: '#409eff' },
    { label: '固定期限', value: c.fixed ?? 0, color: '#606266' },
    { label: '长期合约（无固定期限）', value: c.long_term ?? 0, color: '#67c23a' },
    { label: '已到期未更新', value: c.expired ?? 0, color: '#f56c6c' },
    { label: '进入提醒范围', value: c.eligible ?? 0, color: '#e6a23c' },
    { label: '日期异常/未填写', value: (c.invalid ?? 0) + (c.blank ?? 0), color: '#909399' }
  ]
})
const stats = reactive({
  cards: {}, expiry_buckets: [], monthly_expiry: [], by_department: [], by_city: [],
  delivery_trend: [], operation_trend: [], delivery_summary: {}, last_run: null
})
const statsLoading = ref(false)

const logTab = ref('delivery')
const deliveryFilters = reactive({ search: '', status: '', date_from: '', date_to: '' })
const deliveries = reactive({ items: [], total: 0, page: 1, limit: 20, loading: false })
const auditLogs = reactive({ items: [], total: 0, page: 1, limit: 20, loading: false })

function maskIdCard(value) {
  const text = String(value || '')
  if (text.length <= 8) return text
  return `${text.slice(0, 6)}${'*'.repeat(Math.max(4, text.length - 10))}${text.slice(-4)}`
}

function currentFilters() {
  return {
    search: filters.search || undefined,
    city: filters.city || undefined,
    department: filters.department || undefined,
    position: filters.position || undefined,
    status: filters.status || undefined,
    sort_by: entrySort.prop || undefined,
    sort_order: entrySort.order || undefined
  }
}

function handleEntrySort({ prop, order }) {
  entrySort.prop = prop === 'contract_end_date' ? 'contract_end_time' : ''
  entrySort.order = order === 'descending' ? 'desc' : order === 'ascending' ? 'asc' : ''
  entries.page = 1
  loadEntries()
}

async function loadMeta() {
  const res = await api.get('/contract-reminders/meta')
  meta.value = res.data
  thresholds.value = res.data.thresholds || [60]
}

async function loadOptions() {
  const res = await api.get('/contract-reminders/options')
  Object.assign(options, res.data)
}

async function loadEntries() {
  entries.loading = true
  try {
    const res = await api.get('/contract-reminders/entries', {
      params: { page: entries.page, limit: entries.limit, ...currentFilters() }
    })
    entries.items = res.data.items
    entries.total = res.data.total
    thresholds.value = res.data.thresholds || thresholds.value
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载合约台账失败')
  } finally {
    entries.loading = false
  }
}

function handleSearch() {
  entries.page = 1
  loadEntries()
}

function resetFilters() {
  Object.assign(filters, { search: '', city: '', department: '', position: '', status: '' })
  entrySort.prop = ''
  entrySort.order = ''
  entryTableRef.value?.clearSort()
  handleSearch()
}

function handleSizeChange() {
  entries.page = 1
  loadEntries()
}

function maskEmptyData() {
  const data = {}
  for (const field of meta.value.fields || []) {
    data[field.key] = field.type === 'number' ? null : ''
  }
  return data
}

function padDatePart(value) {
  return String(value).padStart(2, '0')
}

function normalizeDateValue(value) {
  if (value === null || value === undefined || value === '') return ''
  if (value instanceof Date && !Number.isNaN(value.getTime())) {
    return `${value.getFullYear()}-${padDatePart(value.getMonth() + 1)}-${padDatePart(value.getDate())}`
  }
  if (typeof value === 'number' && Number.isFinite(value)) {
    if (value < 18264 || value > 109574) return ''
    const dt = new Date(Date.UTC(1899, 11, 30) + Math.round(value * 86400000))
    return `${dt.getUTCFullYear()}-${padDatePart(dt.getUTCMonth() + 1)}-${padDatePart(dt.getUTCDate())}`
  }
  const text = String(value).trim()
  if (!text) return ''
  let match = text.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T\s].*)?$/) || text.match(/^(\d{4})(\d{2})(\d{2})$/)
  if (!match) return ''
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  const dt = new Date(Date.UTC(year, month - 1, day))
  if (dt.getUTCFullYear() !== year || dt.getUTCMonth() !== month - 1 || dt.getUTCDate() !== day) return ''
  return `${year}-${padDatePart(month)}-${padDatePart(day)}`
}

function openEntry(mode, row = null) {
  entryDialog.mode = mode
  entryDialog.id = row?.id || null
  const form = row ? { ...maskEmptyData(), ...(row.data || {}) } : maskEmptyData()
  for (const field of meta.value.fields || []) {
    if (field.type === 'date') form[field.key] = normalizeDateValue(form[field.key])
  }
  entryDialog.form = form
  if (row && !entryDialog.form.contract_end_time) entryDialog.form.contract_end_time = row.contract_end_raw || ''
  const rawEnd = String(row?.contract_end_raw || entryDialog.form.contract_end_time || '').trim()
  const openEnded = row?.contract_kind === 'open_ended' || ['无固定期限', '长期', '长期合约', '长期合同', '无固定期'].includes(rawEnd)
  entryDialog.contractOpenEnded = openEnded
  entryDialog.contractEndDate = openEnded ? '' : (row?.contract_end_date || '')
  if (openEnded) entryDialog.form.contract_end_time = '无固定期限'
  entryDialog.group = '基本信息'
  entryDialog.visible = true
}

function handleContractEndDateChange(value) {
  if (entryDialog.contractOpenEnded) return
  entryDialog.form.contract_end_time = value || ''
}

function handleContractOpenEndedChange(checked) {
  if (checked) {
    entryDialog.contractEndDate = ''
    entryDialog.form.contract_end_time = '无固定期限'
  } else {
    entryDialog.form.contract_end_time = entryDialog.contractEndDate || ''
  }
}

async function saveEntry() {
  if (!String(entryDialog.form.name || '').trim()) {
    ElMessage.warning('请填写姓名')
    return
  }
  entryDialog.saving = true
  try {
    if (entryDialog.mode === 'add') {
      await api.post('/contract-reminders/entries', { data: entryDialog.form })
      ElMessage.success('新增成功')
    } else {
      await api.put(`/contract-reminders/entries/${entryDialog.id}`, { data: entryDialog.form })
      ElMessage.success('保存成功')
    }
    entryDialog.visible = false
    await Promise.all([loadEntries(), loadOptions()])
    if (activeTab.value === 'stats') loadStats()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    entryDialog.saving = false
  }
}

async function handleDelete(row) {
  try {
    await ElMessageBox.confirm(`确定删除“${row.name}”的合约记录吗？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await api.delete(`/contract-reminders/entries/${row.id}`)
    ElMessage.success('删除成功')
    await loadEntries()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

async function handleCancelMark(row) {
  try {
    await ElMessageBox.confirm(
      `确定取消“${row.name}”当前的已推送标记吗？取消后，下次检查或定时执行时会再次推送一次。`,
      '取消推送标记',
      { type: 'warning', confirmButtonText: '取消标记', cancelButtonText: '暂不' }
    )
  } catch {
    return
  }
  try {
    const res = await api.post(`/contract-reminders/entries/${row.id}/reminder-mark/cancel`)
    ElMessage.success(res.data?.message || '已取消推送标记')
    await loadEntries()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '取消标记失败')
  }
}

function handleExport() {
  downloadBlob('/contract-reminders/export', currentFilters(), '客服在职花名册.xlsx')
}

function openImport() {
  Object.assign(importDialog, { visible: true, file: null, fileList: [], preview: null })
}

function handleImportFileChange(file) {
  importDialog.file = file.raw
  importDialog.fileList = [file]
  importDialog.preview = null
}

async function previewImport() {
  if (!importDialog.file) return
  importDialog.previewing = true
  try {
    const fd = new FormData()
    fd.append('file', importDialog.file)
    const res = await api.post('/contract-reminders/import/preview', fd)
    importDialog.preview = res.data
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '文件校验失败')
  } finally {
    importDialog.previewing = false
  }
}

async function confirmImport() {
  if (!importDialog.file) return
  try {
    await ElMessageBox.confirm(
      `将整批替换当前 ${entries.total} 条名单记录，并导入 ${importDialog.preview?.valid_rows || 0} 条，是否继续？`,
      '确认导入',
      { type: 'warning' }
    )
  } catch {
    return
  }
  importDialog.importing = true
  try {
    const fd = new FormData()
    fd.append('file', importDialog.file)
    const res = await api.post('/contract-reminders/import', fd)
    ElMessage.success(`导入成功：${res.data.imported_rows} 条，跳过 ${res.data.skipped_rows} 条`)
    importDialog.visible = false
    entries.page = 1
    await Promise.all([loadEntries(), loadOptions()])
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '导入失败')
  } finally {
    importDialog.importing = false
  }
}

function applySettings(data) {
  Object.assign(settings, data)
  advanceDaysText.value = (data.advance_days || [60]).join(',')
  webhookInput.value = ''
  clearWebhook.value = false
}

async function loadSettings() {
  settingsLoading.value = true
  try {
    const res = await api.get('/contract-reminders/settings')
    applySettings(res.data)
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载提醒设置失败')
  } finally {
    settingsLoading.value = false
  }
}

function parseAdvanceDays() {
  const values = String(advanceDaysText.value || '').split(/[,，、\s]+/).filter(Boolean).map(Number)
  if (!values.length || values.some(v => !Number.isInteger(v) || v < 0 || v > 3650)) {
    throw new Error('提前提醒档位必须是 0-3650 之间的整数，多个档位用逗号分隔')
  }
  return [...new Set(values)].sort((a, b) => a - b)
}

async function handleSaveSettings() {
  let days
  try {
    days = parseAdvanceDays()
  } catch (e) {
    ElMessage.warning(e.message)
    return
  }
  settingsSaving.value = true
  try {
    const payload = {
      enabled: settings.enabled,
      advance_days: days,
      send_time: settings.send_time || '09:00',
      message_type: settings.message_type || 'text',
      title: settings.title || '',
      content_template: settings.content_template || '',
      webhook_url: webhookInput.value.trim() || null,
      clear_webhook: clearWebhook.value
    }
    const res = await api.put('/contract-reminders/settings', payload)
    applySettings(res.data)
    thresholds.value = res.data.advance_days || days
    ElMessage.success('设置已保存')
    await loadEntries()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存设置失败')
  } finally {
    settingsSaving.value = false
  }
}

async function handleTest() {
  try {
    const res = await api.post('/contract-reminders/settings/test')
    ElMessage.success(res.data.message || '测试消息已发送')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '测试发送失败')
  }
}

async function handleRunNow() {
  runningNow.value = true
  try {
    const res = await api.post('/contract-reminders/run-now')
    const type = res.data.status === 'success' ? 'success' : res.data.status === 'disabled' ? 'warning' : 'error'
    ElMessage({ type, message: res.data.message || `执行完成：成功 ${res.data.sent || 0}，失败 ${res.data.failed || 0}` })
    await loadSettings()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '执行失败')
  } finally {
    runningNow.value = false
  }
}

async function loadStats() {
  statsLoading.value = true
  try {
    const res = await api.get('/contract-reminders/stats')
    Object.assign(stats, res.data)
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载统计失败')
  } finally {
    statsLoading.value = false
  }
}

const bucketOption = computed(() => ({
  tooltip: { trigger: 'item' },
  legend: { bottom: 0, type: 'scroll' },
  series: [{
    type: 'pie', radius: ['42%', '68%'], center: ['50%', '45%'],
    data: (stats.expiry_buckets || []).map(item => ({ name: item.label, value: item.count })),
    label: { formatter: '{b}: {c}' }
  }]
}))

const monthlyOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 40, right: 20, top: 20, bottom: 50 },
  xAxis: { type: 'category', data: (stats.monthly_expiry || []).map(item => item.month), axisLabel: { rotate: 35 } },
  yAxis: { type: 'value', minInterval: 1 },
  series: [{ type: 'bar', data: (stats.monthly_expiry || []).map(item => item.count), itemStyle: { color: '#409eff' } }]
}))

const departmentOption = computed(() => ({
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
  grid: { left: 90, right: 20, top: 15, bottom: 25 },
  xAxis: { type: 'value', minInterval: 1 },
  yAxis: { type: 'category', data: (stats.by_department || []).map(item => item.name).reverse() },
  series: [{ type: 'bar', data: (stats.by_department || []).map(item => item.count).reverse(), itemStyle: { color: '#67c23a' } }]
}))

const cityOption = computed(() => ({
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
  grid: { left: 75, right: 20, top: 15, bottom: 25 },
  xAxis: { type: 'value', minInterval: 1 },
  yAxis: { type: 'category', data: (stats.by_city || []).map(item => item.name).reverse() },
  series: [{ type: 'bar', data: (stats.by_city || []).map(item => item.count).reverse(), itemStyle: { color: '#e6a23c' } }]
}))

const deliveryTrendOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { bottom: 0 },
  grid: { left: 40, right: 20, top: 20, bottom: 50 },
  xAxis: { type: 'category', data: (stats.delivery_trend || []).map(item => item.date.slice(5)) },
  yAxis: { type: 'value', minInterval: 1 },
  series: [
    { name: '成功', type: 'line', smooth: true, data: (stats.delivery_trend || []).map(item => item.sent), itemStyle: { color: '#67c23a' } },
    { name: '失败', type: 'line', smooth: true, data: (stats.delivery_trend || []).map(item => item.failed), itemStyle: { color: '#f56c6c' } }
  ]
}))

const operationTrendOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 40, right: 20, top: 20, bottom: 50 },
  xAxis: { type: 'category', data: (stats.operation_trend || []).map(item => item.date.slice(5)) },
  yAxis: { type: 'value', minInterval: 1 },
  series: [{ type: 'bar', data: (stats.operation_trend || []).map(item => item.count), itemStyle: { color: '#909399' } }]
}))

function insertVariable(name) {
  const token = `{${name}}`
  const textarea = contentInputRef.value?.textarea
  if (!textarea) {
    settings.content_template += token
    return
  }
  const start = textarea.selectionStart ?? settings.content_template.length
  const end = textarea.selectionEnd ?? settings.content_template.length
  settings.content_template = settings.content_template.slice(0, start) + token + settings.content_template.slice(end)
  nextTick(() => {
    textarea.focus()
    textarea.setSelectionRange(start + token.length, start + token.length)
  })
}

function loadDeliveries() {
  deliveries.loading = true
  api.get('/contract-reminders/deliveries', {
    params: {
      page: deliveries.page, limit: deliveries.limit,
      status: deliveryFilters.status || undefined,
      search: deliveryFilters.search || undefined,
      date_from: deliveryFilters.date_from || undefined,
      date_to: deliveryFilters.date_to || undefined
    }
  }).then(res => {
    deliveries.items = res.data.items
    deliveries.total = res.data.total
  }).catch(e => ElMessage.error(e.response?.data?.detail || '加载推送日志失败'))
    .finally(() => { deliveries.loading = false })
}

function handleDeliverySearch() {
  deliveries.page = 1
  loadDeliveries()
}

function resetDeliveryFilters() {
  Object.assign(deliveryFilters, { search: '', status: '', date_from: '', date_to: '' })
  handleDeliverySearch()
}

function loadAuditLogs() {
  auditLogs.loading = true
  api.get('/contract-reminders/audit-logs', {
    params: { page: auditLogs.page, limit: auditLogs.limit }
  }).then(res => {
    auditLogs.items = res.data.items
    auditLogs.total = res.data.total
  }).catch(e => ElMessage.error(e.response?.data?.detail || '加载操作日志失败'))
    .finally(() => { auditLogs.loading = false })
}

function loadCurrentLogs() {
  if (logTab.value === 'delivery') loadDeliveries()
  else loadAuditLogs()
}

function operationLabel(type) {
  const labels = {
    import_contract_roster: '导入花名册',
    export_contract_roster: '导出花名册',
    create_contract_roster: '新增人员',
    update_contract_roster: '更新人员',
    delete_contract_roster: '删除人员',
    update_contract_reminder_settings: '修改提醒设置',
    test_contract_reminder_webhook: '测试Webhook',
    run_contract_reminder_now: '立即检查推送',
    cancel_contract_reminder_mark: '取消推送标记'
  }
  return labels[type] || type
}

function formatDetails(details) {
  if (!details) return '-'
  try { return JSON.stringify(details) } catch { return String(details) }
}

function handleTabChange(name) {
  if (name === 'ledger') loadEntries()
  else if (name === 'settings') loadSettings()
  else if (name === 'stats') loadStats()
  else if (name === 'logs') {
    if (!canLogs.value) {
      ElMessage.warning('当前角色无日志查看权限')
      return
    }
    loadCurrentLogs()
  }
}

onMounted(async () => {
  try {
    await loadMeta()
    await Promise.all([loadEntries(), loadOptions()])
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '页面初始化失败')
  }
})
</script>

<style scoped>
.contract-reminders :deep(.el-tabs__header) {
  margin-bottom: 12px;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.filter-form {
  margin-bottom: 4px;
}
.summary-bar {
  margin-bottom: 12px;
}
.mark-time {
  margin-top: 2px;
  font-size: 12px;
  color: #909399;
  line-height: 1.4;
}
.form-tip {
  font-size: 12px;
  color: #909399;
  line-height: 1.5;
}
.contract-end-editor {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  width: 100%;
  max-width: 620px;
}
.contract-end-tip {
  flex-basis: 100%;
}
.rule-tip {
  font-size: 13px;
  line-height: 1.8;
  white-space: normal;
}
.settings-form {
  max-width: 980px;
}
.variable-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  margin-bottom: 8px;
}
.variable-tag {
  cursor: pointer;
}
.message-preview {
  width: 100%;
  max-width: 760px;
  min-height: 80px;
  padding: 12px 14px;
  border: 1px dashed #dcdfe6;
  border-radius: 4px;
  background: #fafafa;
  white-space: pre-wrap;
  line-height: 1.7;
}
.preview-title {
  font-weight: 600;
  margin-bottom: 4px;
}
.last-run {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
  color: #606266;
  font-size: 13px;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
.kpi-card {
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 16px 14px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
}
.kpi-label {
  color: #909399;
  font-size: 13px;
  margin-bottom: 8px;
}
.kpi-value {
  font-size: 28px;
  font-weight: 600;
  line-height: 1.2;
}
.chart-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.import-messages {
  margin-top: 12px;
  max-height: 140px;
  overflow: auto;
  padding: 8px 10px;
  background: #fafafa;
  border-radius: 4px;
}
.import-message-title {
  font-weight: 600;
  margin-bottom: 6px;
}
.import-message {
  font-size: 12px;
  line-height: 1.7;
}
.import-message.error {
  color: #f56c6c;
}
.import-message.warning {
  color: #e6a23c;
}
@media (max-width: 1200px) {
  .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .chart-grid { grid-template-columns: 1fr; }
}
</style>
