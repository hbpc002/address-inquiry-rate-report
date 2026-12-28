<template>
  <div class="old-package-migrations">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>{{ ui.labels.old_package_migration }}</span>
          <div>
            <el-button v-if="userStore.hasPermission('old_package_migration.export')" type="success" @click="handleExport">导出迁转明细</el-button>
            <el-button v-if="userStore.hasPermission('old_package_migration.upload')" type="primary" @click="dialogVisible = true">上传CSV数据</el-button>
          </div>
        </div>
      </template>

      <el-alert
        type="info"
        :closable="false"
        show-icon
        style="margin-bottom: 12px"
        title="按天上传更新：根据 CSV 的 MONTH_ID + DAY_ID 生成数据日期，同日再次上传会覆盖更新；同一日期内按 CONTACT_ID 去重。"
      />

      <el-form inline>
        <el-form-item label="数据日期">
          <el-date-picker v-model="range" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" style="width: 240px" />
        </el-form-item>
        <el-form-item label="工号">
          <el-input v-model="searchForm.user_code" placeholder="客服工号" clearable style="width: 130px" />
        </el-form-item>
        <el-form-item label="姓名">
          <el-input v-model="searchForm.name" placeholder="员工姓名" clearable style="width: 120px" />
        </el-form-item>
        <el-form-item label="呼入呼出">
          <el-select v-model="searchForm.direction" placeholder="全部" clearable style="width: 120px">
            <el-option v-for="item in directions" :key="item" :label="item" :value="item" />
          </el-select>
        </el-form-item>
        <el-form-item label="旧产品">
          <el-input v-model="searchForm.old_product_name" placeholder="旧产品名称" clearable style="width: 140px" />
        </el-form-item>
        <el-form-item label="新产品">
          <el-input v-model="searchForm.new_product_name" placeholder="新产品名称" clearable style="width: 140px" />
        </el-form-item>
        <el-form-item label="命中">
          <el-select v-model="searchForm.hit" placeholder="全部" clearable style="width: 120px">
            <el-option label="用户标签表命中" value="hit_user_info" />
            <el-option label="旧产品命中" value="hit_old_product" />
            <el-option label="直办命中" value="hit_xs" />
            <el-option label="迁转成功" value="migration" />
          </el-select>
        </el-form-item>
        <el-form-item label="批次">
          <el-input v-model="searchForm.batch" placeholder="批次号" clearable style="width: 110px" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleSearch">查询</el-button>
          <el-button @click="resetSearch">重置</el-button>
        </el-form-item>
      </el-form>

      <el-space style="margin-bottom: 12px">
        <el-button v-if="userStore.hasPermission('old_package_migration.delete')" type="danger" @click="deleteByDateVisible = true">按数据日期删除</el-button>
        <el-button v-if="userStore.hasPermission('old_package_migration.delete')" type="danger" :disabled="!searchForm.batch" @click="handleDeleteBatch">按批次删除</el-button>
      </el-space>

      <el-table :data="tableData" border stripe max-height="calc(100vh - 400px)">
        <el-table-column prop="record_date" label="数据日期" width="110" />
        <el-table-column prop="contact_id" label="接触ID" min-width="170" show-overflow-tooltip />
        <el-table-column prop="code_contact_direction" label="呼入呼出" width="100" />
        <el-table-column prop="user_code" label="客服工号" width="110" />
        <el-table-column prop="name" label="姓名" width="90" />
        <el-table-column prop="team" label="班组" min-width="120" show-overflow-tooltip />
        <el-table-column prop="leader" label="组长" width="90" show-overflow-tooltip />
        <el-table-column prop="service_no" label="业务号码" min-width="130" show-overflow-tooltip />
        <el-table-column label="用户标签表命中" width="120">
          <template #default="{ row }">{{ row.hit_user_info ? '是' : '否' }}</template>
        </el-table-column>
        <el-table-column label="旧产品命中" width="100">
          <template #default="{ row }">{{ row.hit_old_product ? '是' : '否' }}</template>
        </el-table-column>
        <el-table-column label="直办命中" width="90">
          <template #default="{ row }">{{ row.hit_xs ? '是' : '否' }}</template>
        </el-table-column>
        <el-table-column prop="old_product_name" label="旧产品" min-width="130" show-overflow-tooltip />
        <el-table-column prop="new_product_name" label="新产品" min-width="130" show-overflow-tooltip />
        <el-table-column prop="import_batch" label="批次" width="90" />
        <el-table-column label="操作" width="80" fixed="right">
          <template #default="{ row }">
            <el-button v-if="userStore.hasPermission('old_package_migration.delete')" type="danger" link @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination
        v-model:current-page="pagination.page"
        v-model:page-size="pagination.limit"
        :total="pagination.total"
        layout="total, prev, pager, next"
        @current-change="loadData"
      />
    </el-card>

    <el-dialog v-if="userStore.hasPermission('old_package_migration.upload')" v-model="dialogVisible" title="上传旧套餐迁转CSV" width="580px" @closed="closeDialog">
      <el-upload
        drag
        :auto-upload="false"
        multiple
        accept=".csv,.CSV"
        :on-change="handleFileChange"
        :on-remove="handleFileRemove"
        :file-list="fileList"
      >
        <el-icon class="el-icon--upload"><upload-filled /></el-icon>
        <div class="el-upload__text">拖拽 CSV 文件到此处，或<em>点击选择</em></div>
        <template #tip>
          <div class="el-upload__tip">
            仅支持 CSV；表头需包含 CONTACT_ID、MONTH_ID、DAY_ID 等源查询字段（兼容中文字段名）。<br />
            按天上传更新：同日数据覆盖旧数据并按接触ID去重，若本次条数少于已有数据会二次确认。
          </div>
        </template>
      </el-upload>
      <div v-if="uploadResults.length" style="margin-top: 12px">
        <el-tag v-for="r in uploadResults" :key="r.file" :type="r.success ? 'success' : 'danger'" style="margin: 2px; white-space: normal; height: auto; line-height: 1.4; padding: 4px 8px">
          {{ r.file }} → {{ r.success ? `日期 ${r.dates}，批次 ${r.batch}，导入${r.count}条，去重跳过${r.skipped}条` : r.error }}
        </el-tag>
      </div>
      <template #footer>
        <el-button @click="closeDialog">取消</el-button>
        <el-button type="primary" :loading="uploading" @click="handleUpload">上传</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="deleteByDateVisible" title="按数据日期删除" width="360px">
      <el-date-picker v-model="deleteDate" type="date" value-format="YYYY-MM-DD" placeholder="选择数据日期" style="width: 100%" />
      <template #footer>
        <el-button @click="deleteByDateVisible = false">取消</el-button>
        <el-button type="danger" :loading="deletingByDate" @click="handleDeleteByDate">确认删除</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { api, useUserStore } from '../stores/user'
import { useUiConfigStore } from '../stores/uiConfig'
import { ElMessage, ElMessageBox } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import { downloadBlob } from '../utils/download'

const userStore = useUserStore()
const ui = useUiConfigStore()
const tableData = ref([])
const dialogVisible = ref(false)
const uploading = ref(false)
const deleteByDateVisible = ref(false)
const deleteDate = ref('')
const deletingByDate = ref(false)
const directions = ['呼入', '呼出', '呼出失败', '呼入失败']
const searchForm = reactive({
  batch: '',
  user_code: '',
  name: '',
  direction: '',
  old_product_name: '',
  new_product_name: '',
  hit: ''
})
const range = ref('')
const pagination = reactive({ page: 1, limit: 20, total: 0 })
const fileList = ref([])
const uploadResults = ref([])

function buildSearchParams() {
  const params = {
    user_code: searchForm.user_code || undefined,
    name: searchForm.name || undefined,
    direction: searchForm.direction || undefined,
    old_product_name: searchForm.old_product_name || undefined,
    new_product_name: searchForm.new_product_name || undefined
  }
  if (searchForm.batch) params.batch = searchForm.batch
  if (searchForm.hit) {
    params.hit_user_info = searchForm.hit === 'hit_user_info' ? '1' : ''
    params.hit_old_product = searchForm.hit === 'hit_old_product' ? '1' : ''
    params.hit_xs = searchForm.hit === 'hit_xs' ? '1' : ''
    if (searchForm.hit === 'migration') {
      params.hit_old_product = '1'
      params.hit_xs = '1'
    }
  }
  if (range.value && range.value.length === 2) {
    params.start_date = range.value[0]
    params.end_date = range.value[1]
  }
  return params
}

async function loadData() {
  try {
    const res = await api.get('/old-package-migrations', {
      params: { ...buildSearchParams(), page: pagination.page, limit: pagination.limit }
    })
    tableData.value = res.data.items
    pagination.total = res.data.total
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载失败')
  }
}

function handleExport() {
  downloadBlob('/old-package-migrations/export', buildSearchParams(), '旧套餐迁转明细.csv')
}

function handleSearch() {
  pagination.page = 1
  loadData()
}

function resetSearch() {
  Object.assign(searchForm, {
    batch: '',
    user_code: '',
    name: '',
    direction: '',
    old_product_name: '',
    new_product_name: '',
    hit: ''
  })
  range.value = ''
  pagination.page = 1
  loadData()
}

function handleFileChange(file, files) {
  fileList.value = files.map(f => ({ name: f.name, raw: f.raw }))
}

function handleFileRemove(file, files) {
  fileList.value = files.map(f => ({ name: f.name, raw: f.raw }))
}

async function uploadFile(f, force = false) {
  const formData = new FormData()
  formData.append('file', f.raw)
  if (force) formData.append('force', 'true')
  return api.post('/old-package-migrations/import', formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

function overwriteConflictText(conflicts) {
  return conflicts
    .map(c => `${c.date}：已有 ${c.existing} 条 → 本次 ${c.incoming} 条`)
    .join('\n')
}

async function handleUpload() {
  if (!fileList.value.length) {
    ElMessage.warning('请选择文件')
    return
  }
  uploading.value = true
  uploadResults.value = []
  let successCount = 0
  let failCount = 0
  for (const f of fileList.value) {
    try {
      let res
      try {
        res = await uploadFile(f)
      } catch (e) {
        const detail = e.response?.data?.detail
        if (e.response?.status !== 409 || !detail?.conflicts) throw e
        try {
          await ElMessageBox.confirm(
            `以下日期已有数据多于本次文件，继续上传会覆盖旧数据：\n${overwriteConflictText(detail.conflicts)}\n\n确定强制更新吗？`,
            '数据可能不全',
            { type: 'warning', confirmButtonText: '强制更新', cancelButtonText: '取消' }
          )
        } catch {
          uploadResults.value.push({ file: f.name, success: false, error: '已取消上传（未覆盖旧数据）' })
          failCount++
          continue
        }
        res = await uploadFile(f, true)
      }
      uploadResults.value.push({
        file: f.name,
        success: true,
        batch: res.data.batch,
        dates: (res.data.dates || []).join('、'),
        count: res.data.count,
        skipped: res.data.skipped
      })
      successCount++
    } catch (e) {
      const detail = e.response?.data?.detail
      uploadResults.value.push({
        file: f.name,
        success: false,
        error: detail?.message || detail || '上传失败'
      })
      failCount++
    }
  }
  uploading.value = false
  if (failCount === 0) {
    ElMessage.success(`全部上传成功，共${successCount}个文件`)
  } else {
    ElMessage.warning(`${successCount}个文件成功，${failCount}个文件失败`)
  }
  pagination.page = 1
  loadData()
}

function closeDialog() {
  dialogVisible.value = false
  fileList.value = []
  uploadResults.value = []
}

async function handleDelete(row) {
  try {
    await ElMessageBox.confirm('确定要删除该迁转记录吗?', '提示', { type: 'warning' })
    await api.delete(`/old-package-migrations/${row.id}`)
    ElMessage.success('删除成功')
    loadData()
  } catch (e) {
    if (e !== 'cancel') ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

async function handleDeleteBatch() {
  if (!searchForm.batch) return
  try {
    await ElMessageBox.confirm(`确定要删除批次 "${searchForm.batch}" 的迁转记录吗？`, '提示', { type: 'warning' })
    const res = await api.delete(`/old-package-migrations/import/${searchForm.batch}`)
    ElMessage.success(`已删除${res.data.count}条记录`)
    loadData()
  } catch (e) {
    if (e !== 'cancel') ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

async function handleDeleteByDate() {
  if (!deleteDate.value) {
    ElMessage.warning('请选择日期')
    return
  }
  try {
    await ElMessageBox.confirm(`确定要删除 ${deleteDate.value} 的所有迁转记录吗？`, '提示', { type: 'warning' })
    deletingByDate.value = true
    const res = await api.delete('/old-package-migrations/by-date', { params: { date: deleteDate.value } })
    ElMessage.success(`已删除${res.data.count}条记录`)
    deleteByDateVisible.value = false
    deleteDate.value = ''
    loadData()
  } catch (e) {
    if (e !== 'cancel') ElMessage.error(e.response?.data?.detail || '删除失败')
  } finally {
    deletingByDate.value = false
  }
}

onMounted(loadData)
</script>

<style scoped>
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
</style>
