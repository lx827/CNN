<template>
  <div class="alarm">
    <!-- 统计卡片（语义色 + 令牌，沿用 SummaryCards 风格） -->
    <el-row :gutter="16" class="stats-row">
      <el-col :xs="24" :sm="8">
        <el-card class="stat-card" shadow="never">
          <div class="stat-content">
            <div class="icon-wrap danger">
              <el-icon :size="22"><CircleClose /></el-icon>
            </div>
            <div class="stat-info">
              <div class="stat-label">本页严重告警</div>
              <div class="stat-value danger-text">{{ dangerCount }}</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="8">
        <el-card class="stat-card" shadow="never">
          <div class="stat-content">
            <div class="icon-wrap warning">
              <el-icon :size="22"><Warning /></el-icon>
            </div>
            <div class="stat-info">
              <div class="stat-label">本页预警信息</div>
              <div class="stat-value warning-text">{{ warnCount }}</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="8">
        <el-card class="stat-card" shadow="never">
          <div class="stat-content">
            <div class="icon-wrap success">
              <el-icon :size="22"><CircleCheck /></el-icon>
            </div>
            <div class="stat-info">
              <div class="stat-label">本页已处理</div>
              <div class="stat-value success-text">{{ handledCount }}</div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 告警列表 -->
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span>告警记录列表</span>
          <div class="header-actions">
            <el-select v-model="filterDevice" placeholder="全部设备" size="small" clearable @change="onDeviceFilterChange" style="width: 140px">
              <el-option v-for="dev in deviceList" :key="dev.device_id" :label="dev.name" :value="dev.device_id" />
            </el-select>
            <el-radio-group v-model="filterLevel" size="small" @change="onFilterChange">
              <el-radio-button label="">全部</el-radio-button>
              <el-radio-button label="warning">预警</el-radio-button>
              <el-radio-button label="critical">严重</el-radio-button>
            </el-radio-group>
            <el-button type="primary" size="small" @click="handleRefresh">
              <el-icon><Refresh /></el-icon>
              刷新
            </el-button>
          </div>
        </div>
      </template>

      <el-table :data="alarmList" stripe v-loading="loading">
        <el-table-column prop="time" label="告警时间" width="170" />
        <el-table-column prop="device_id" label="设备" width="110" />
        <el-table-column label="通道" width="140">
          <template #default="{ row }">
            <el-tag v-if="row.channel" size="small" type="info">
              {{ row.channel_name || `通道${row.channel}` }}
            </el-tag>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column label="类别" width="110">
          <template #default="{ row }">
            <el-tag size="small">{{ row.category }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="title" label="告警标题" min-width="200" show-overflow-tooltip />
        <el-table-column label="批次" width="80">
          <template #default="{ row }">
            <el-tag v-if="row.batch_index" size="small" type="info">#{{ row.batch_index }}</el-tag>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column label="级别" width="90">
          <template #default="{ row }">
            <el-tag :type="getLevelType(row.level)">
              {{ getLevelText(row.level) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="getProcessingTagType(row.status)">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link size="small" @click="handleDetail(row)">
              详情
            </el-button>
            <el-button
              v-if="row.batch_index"
              type="info"
              link
              size="small"
              @click="handleViewData(row)"
            >
              查看数据
            </el-button>
            <el-button
              v-if="!row.is_resolved"
              type="success"
              link
              size="small"
              @click="handleResolve(row)"
            >
              标记处理
            </el-button>
            <el-button
              type="danger"
              link
              size="small"
              @click="handleDelete(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination
        v-model:current-page="currentPage"
        :page-size="pageSize"
        :total="total"
        layout="total, prev, pager, next"
        class="pagination"
        @current-change="handlePageChange"
      />
    </el-card>

    <!-- 详情对话框 -->
    <el-dialog v-model="dialogVisible" title="告警详情" width="min(860px, 94vw)" class="alarm-detail">
      <el-descriptions :column="1" border v-if="selectedAlarm" label-width="100px">
        <el-descriptions-item label="告警时间">{{ selectedAlarm.time }}</el-descriptions-item>
        <el-descriptions-item label="设备">{{ selectedAlarm.device_id }}</el-descriptions-item>
        <el-descriptions-item label="通道">
          <el-tag v-if="selectedAlarm.channel" size="small" type="info">
            {{ selectedAlarm.channel_name || `通道${selectedAlarm.channel}` }}
          </el-tag>
          <span v-else>-</span>
        </el-descriptions-item>
        <el-descriptions-item label="类别">{{ selectedAlarm.category }}</el-descriptions-item>
        <el-descriptions-item label="关联批次">
          <el-tag v-if="selectedAlarm.batch_index" size="small" type="info">#{{ selectedAlarm.batch_index }}</el-tag>
          <span v-else>-</span>
        </el-descriptions-item>
        <el-descriptions-item label="告警标题">{{ selectedAlarm.title }}</el-descriptions-item>
        <el-descriptions-item label="级别">
          <el-tag :type="getLevelType(selectedAlarm.level)">
            {{ getLevelText(selectedAlarm.level) }}
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="详细描述">
          <div style="white-space: pre-wrap; line-height: 1.6; overflow-wrap: anywhere;">{{ diagnosticText(selectedAlarm.description) }}</div>
        </el-descriptions-item>
        <el-descriptions-item label="处理建议">
          <div style="white-space: pre-wrap; line-height: 1.6; overflow-wrap: anywhere;">{{ diagnosticText(selectedAlarm.suggestion) }}</div>
        </el-descriptions-item>
        <el-descriptions-item label="处理状态">
          <el-tag :type="getProcessingTagType(selectedAlarm.status)">
            {{ selectedAlarm.status }}
          </el-tag>
        </el-descriptions-item>
      </el-descriptions>
      <template #footer>
        <el-button @click="dialogVisible = false">关闭</el-button>
        <el-button
          v-if="selectedAlarm && selectedAlarm.batch_index"
          type="primary"
          @click="handleViewData(selectedAlarm); dialogVisible = false"
        >
          查看关联数据
        </el-button>
        <el-button
          v-if="selectedAlarm && !selectedAlarm.is_resolved"
          type="success"
          @click="handleResolveFromDialog"
        >
          标记为已处理
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getHistoryAlarmList, updateAlarmStatus, deleteAlarm } from '../api/alarms'
import { getDevices } from '../api/devices'
import { diagnosticText } from '../utils/researchDisplay'

const router = useRouter()

const loading = ref(false)
const alarmList = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(10)
const filterLevel = ref('')
const filterDevice = ref('')
const deviceList = ref([])
const dialogVisible = ref(false)
const selectedAlarm = ref(null)

const dangerCount = computed(() => alarmList.value.filter(a => a.level === 'critical').length)
const warnCount = computed(() => alarmList.value.filter(a => a.level === 'warning').length)
const handledCount = computed(() => alarmList.value.filter(a => a.is_resolved).length)

const getLevelType = (level) => {
  const map = { info: 'info', warning: 'warning', critical: 'danger' }
  return map[level] || 'info'
}

const getLevelText = (level) => {
  const map = { info: '提示', warning: '预警', critical: '严重' }
  return map[level] || '未知'
}

const getProcessingTagType = (status) => {
  const map = { 待处理: 'warning', 已处理: 'success' }
  return map[status] || 'info'
}

const loadData = async () => {
  loading.value = true
  try {
    const filters = {}
    if (filterLevel.value) filters.level = filterLevel.value
    if (filterDevice.value) filters.device_id = filterDevice.value
    const res = await getHistoryAlarmList(currentPage.value, pageSize.value, filters)
    alarmList.value = res.data.list
    total.value = res.data.total
  } catch (e) {
    console.error('加载告警失败:', e)
    ElMessage.error('加载告警失败')
  } finally {
    loading.value = false
  }
}

const loadDeviceList = async () => {
  try {
    const res = await getDevices()
    deviceList.value = res.data || []
  } catch (e) {
    console.error('加载设备列表失败:', e)
  }
}

const onFilterChange = () => {
  currentPage.value = 1
  loadData()
}

const onDeviceFilterChange = () => {
  currentPage.value = 1
  loadData()
}

const handlePageChange = (page) => {
  currentPage.value = page
  loadData()
}

const handleRefresh = () => {
  loadData()
}

const handleDetail = (row) => {
  selectedAlarm.value = row
  dialogVisible.value = true
}

const handleResolve = async (row) => {
  try {
    await ElMessageBox.confirm('确认标记该告警为已处理？', '提示', { type: 'warning' })
    await updateAlarmStatus(row.id)
    ElMessage.success('已标记为处理')
    loadData()
  } catch (e) {
    if (e !== 'cancel') {
      console.error('处理告警失败:', e)
      ElMessage.error('处理失败')
    }
  }
}

const handleResolveFromDialog = async () => {
  if (!selectedAlarm.value) return
  await updateAlarmStatus(selectedAlarm.value.id)
  ElMessage.success('已标记为处理')
  dialogVisible.value = false
  loadData()
}

const handleViewData = (row) => {
  if (!row.batch_index) {
    ElMessage.warning('该告警未关联数据批次')
    return
  }
  router.push({
    path: '/data',
    query: { device_id: row.device_id, batch_index: row.batch_index }
  })
}

const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm('确认删除该告警记录？删除后不可恢复。', '提示', { type: 'warning' })
    await deleteAlarm(row.id)
    ElMessage.success('已删除')
    loadData()
  } catch (e) {
    if (e !== 'cancel') {
      console.error('删除告警失败:', e)
      ElMessage.error('删除失败')
    }
  }
}

onMounted(() => {
  loadDeviceList()
  loadData()
})
</script>

<style scoped>
.alarm {
  padding: 0;
}

.stats-row {
  margin-bottom: 20px;
}

.stat-card {
  margin-bottom: 16px;
  transition: transform var(--transition-base), box-shadow var(--transition-base);
}

.stat-card:hover {
  transform: translateY(-3px);
  box-shadow: var(--shadow-md);
}

.stat-card :deep(.el-card__body) {
  padding: 18px 20px;
}

.stat-content {
  display: flex;
  align-items: center;
  gap: 14px;
}

.stat-info {
  flex: 1;
  min-width: 0;
}

/* 图标软底色块：语义色走设计令牌 */
.icon-wrap {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  flex-shrink: 0;
  border-radius: var(--radius-md);
}

.icon-wrap.danger {
  background: var(--color-danger-soft);
  color: var(--color-danger);
}

.icon-wrap.warning {
  background: var(--color-warning-soft);
  color: var(--color-warning);
}

.icon-wrap.success {
  background: var(--color-success-soft);
  color: var(--color-success);
}

/* 数值着色（stat-value/stat-label 基础样式来自全局 global.css） */
.stat-value.danger-text {
  color: var(--color-danger);
}

.stat-value.warning-text {
  color: var(--color-warning);
}

.stat-value.success-text {
  color: var(--color-success);
}

/* 卡片头部使用全局 .card-header 工具类 */
.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.pagination {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}
</style>
