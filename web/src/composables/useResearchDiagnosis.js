/**
 * ResearchDiagnosis 高级诊断页数据与运行逻辑
 *
 * 职责:设备/批次/通道选择、方法元信息加载、单方法/全方法/集成三种模式
 *       的请求分发、方法元数据与路由联动。
 */
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import { getAllDeviceData } from '../api/data'
import { getDeviceConfig } from '../api/devices'
import { getMethodInfo, getChannelMethodAnalysis, getChannelResearchAnalysis, runCompositeResearch } from '../api/diagnosis'
import { buildCompositeRequest } from '../utils/compositeResearch'
import { formatErrorMessage } from '../utils/errorMessage'

export const runModeOptions = [
  { label: '单方法', value: 'single' },
  { label: '全部方法', value: 'all' },
  { label: '集成诊断', value: 'ensemble' },
]

export function useResearchDiagnosis() {
  const route = useRoute()
  const router = useRouter()
  const devices = ref([])
  const selectedDeviceId = ref('')
  const selectedBatchIndex = ref(null)
  const selectedChannel = ref(1)
  const runMode = ref('single')
  const selectedMethod = ref('envelope')
  const targetFault = ref('')
  const combFrequencies = ref('')
  const combIsStable = ref(false)
  const rotFrequency = ref(null)
  const compositeAlignment = ref('')
  const denoise = ref('none')
  const profile = ref('balanced')
  const loading = ref(false)
  const result = ref(null)
  const methodInfoData = ref({})
  const deviceConfig = ref(null)

  const currentDevice = computed(() => devices.value.find(d => d.device_id === selectedDeviceId.value))
  const currentBatches = computed(() => currentDevice.value?.batches || [])
  const currentBatch = computed(() => currentBatches.value.find(batch => batch.batch_index === selectedBatchIndex.value))
  const currentChannels = computed(() => {
    const names = currentDevice.value?.channel_names || {}
    const channels = currentBatch.value?.channels
      ?? Array.from({ length: currentBatch.value?.channel_count ?? currentDevice.value?.channel_count ?? 0 }, (_, i) => i + 1)
    return channels.map(channel => ({
      value: channel,
      label: names[String(channel)] || `通道 ${channel}`,
    }))
  })
  const currentMechanics = computed(() => deviceConfig.value?.resolved_channels?.[String(selectedChannel.value)] || null)
  const currentSpeedRatio = computed(() => currentMechanics.value?.bearing_params?.reference_speed_ratio ?? currentMechanics.value?.gear_teeth?.reference_speed_ratio ?? null)
  const canRun = computed(() => !loading.value && selectedDeviceId.value && selectedBatchIndex.value != null && currentChannels.value.some(channel => channel.value === selectedChannel.value))

  // 方法分组
  const bearingMethodGroup = computed(() =>
    Object.entries(methodInfoData.value).filter(([_, m]) => m.category === 'bearing').map(([k, m]) => ({ key: k, label: m.label }))
  )
  const gearMethodGroup = computed(() =>
    Object.entries(methodInfoData.value).filter(([_, m]) => m.category === 'gear').map(([k, m]) => ({ key: k, label: m.label }))
  )
  const planetaryMethodGroup = computed(() =>
    Object.entries(methodInfoData.value).filter(([_, m]) => m.category === 'planetary').map(([k, m]) => ({ key: k, label: m.label }))
  )
  const compositeMethodGroup = computed(() =>
    Object.entries(methodInfoData.value).filter(([, method]) => method.category === 'composite')
      .map(([key, method]) => ({ key, label: method.label }))
  )

  const selectedMethodInfo = computed(() => methodInfoData.value[selectedMethod.value] || null)
  const neuralMethodGroup = computed(() => Object.entries(methodInfoData.value)
    .filter(([, method]) => method.category === 'neural').map(([key, method]) => ({ key, label: method.label })))
  const methodCategoryTag = computed(() => {
    const cat = selectedMethodInfo.value?.category
    if (cat === 'bearing') return 'primary'
    if (cat === 'gear') return 'warning'
    if (cat === 'planetary') return 'danger'
    return 'info'
  })

  const loadDeviceConfig = async () => {
    const deviceId = selectedDeviceId.value
    deviceConfig.value = null
    if (!deviceId) return
    try {
      const response = await getDeviceConfig(deviceId)
      if (deviceId === selectedDeviceId.value) deviceConfig.value = response.data
    } catch (error) {
      if (deviceId === selectedDeviceId.value) ElMessage.error(formatErrorMessage(error, '机械参数加载失败'))
    }
  }
  watch(selectedDeviceId, () => {
    selectedBatchIndex.value = currentBatches.value[0]?.batch_index ?? null
    selectedChannel.value = currentChannels.value[0]?.value ?? null
    rotFrequency.value = currentBatch.value?.motor_rpm > 0 ? currentBatch.value.motor_rpm / 60 : null
    result.value = null
    loadDeviceConfig()
  }, { flush: 'sync' })

  watch(selectedBatchIndex, () => {
    if (!currentChannels.value.some(channel => channel.value === selectedChannel.value)) {
      selectedChannel.value = currentChannels.value[0]?.value ?? null
    }
    rotFrequency.value = currentBatch.value?.motor_rpm > 0 ? currentBatch.value.motor_rpm / 60 : null
    result.value = null
  }, { flush: 'sync' })
  watch([selectedChannel, selectedMethod, denoise, profile, rotFrequency, targetFault, combFrequencies, combIsStable, compositeAlignment], () => { result.value = null })

  watch(runMode, () => { result.value = null })

  const loadDevices = async () => {
    const res = await getAllDeviceData()
    devices.value = res.data || []
    // 从路由 query 参数预选设备/批次/通道（联动跳转）
    const qDevice = route.query.device_id
    const qBatch = route.query.batch_index
    const qChannel = route.query.channel
    if (qDevice && devices.value.some(device => device.device_id === qDevice)) {
      selectedDeviceId.value = qDevice
      const dev = devices.value.find(d => d.device_id === qDevice)
      if (dev) {
        const batch = dev.batches?.find(b => String(b.batch_index) === String(qBatch))
        if (batch) {
          selectedBatchIndex.value = batch.batch_index
        }
        if (qChannel) {
          const ch = parseInt(qChannel)
          if (currentChannels.value.some(channel => channel.value === ch)) {
            selectedChannel.value = ch
          }
        }
      }
    } else if (devices.value.length > 0 && !selectedDeviceId.value) {
      selectedDeviceId.value = devices.value[0].device_id
    }
  }

  const loadMethodInfo = async () => {
    try {
      const res = await getMethodInfo()
      methodInfoData.value = res.data || {}
    } catch (e) {
      methodInfoData.value = {}
    }
  }

  const runAnalysis = async () => {
    if (!canRun.value) return
    const comb = combFrequencies.value.trim()
      ? combFrequencies.value.split(/[,，\s]+/).filter(Boolean).map(Number) : []
    if (!(runMode.value === 'single' && selectedMethod.value === 'neural') && comb.some(value => !Number.isFinite(value) || value <= 0)) {
      ElMessage.warning('梳状频率必须是正数，单位 Hz；多个频率用逗号分隔')
      return
    }
    const methodOptions = {
      denoise: denoise.value, target_fault: targetFault.value || undefined,
      comb_frequencies_hz: comb, comb_is_stable: combIsStable.value,
      reference_rot_freq_hz: rotFrequency.value || undefined,
    }
    loading.value = true
    result.value = null
    const requestContext = () => [selectedDeviceId.value, selectedBatchIndex.value, selectedChannel.value, runMode.value, selectedMethod.value, denoise.value, profile.value, rotFrequency.value, targetFault.value, combFrequencies.value, combIsStable.value, compositeAlignment.value]
    const context = requestContext()
    const acceptResult = value => {
      const current = requestContext()
      if (context.every((entry, index) => entry === current[index])) result.value = value
    }
    try {
      if (runMode.value === 'single' && selectedMethodInfo.value?.category === 'composite') {
        const shaftFrequency = rotFrequency.value > 0 && currentSpeedRatio.value > 0
          ? rotFrequency.value * currentSpeedRatio.value : null
        const body = buildCompositeRequest(selectedMethod.value, shaftFrequency, compositeAlignment.value)
        const res = await runCompositeResearch(selectedDeviceId.value, selectedBatchIndex.value, selectedChannel.value, body)
        acceptResult(res.data)
      } else if (runMode.value === 'single') {
        const res = await getChannelMethodAnalysis(
          selectedDeviceId.value,
          selectedBatchIndex.value,
          selectedChannel.value,
          selectedMethod.value,
          selectedMethod.value === 'neural' ? {} : methodOptions,
        )
        acceptResult(res.data)
      } else if (runMode.value === 'all') {
        const res = await getChannelMethodAnalysis(
          selectedDeviceId.value,
          selectedBatchIndex.value,
          selectedChannel.value,
          'all',
          methodOptions,
        )
        acceptResult(res.data)
      } else if (runMode.value === 'ensemble') {
        const res = await getChannelResearchAnalysis(
          selectedDeviceId.value,
          selectedBatchIndex.value,
          selectedChannel.value,
          { ...methodOptions, profile: profile.value },
        )
        acceptResult(res.data)
      }
    } catch (error) {
      ElMessage.error(formatErrorMessage(error, '诊断失败'))
    } finally {
      loading.value = false
    }
  }

  onMounted(() => {
    loadDevices()
    loadMethodInfo()
  })

  // 跳转到数据查看页面，携带当前设备/批次参数
  const gotoDataView = () => {
    if (!selectedDeviceId.value || selectedBatchIndex.value == null) return
    router.push({
      path: '/data',
      query: {
        device_id: selectedDeviceId.value,
        batch_index: selectedBatchIndex.value,
      }
    })
  }

  return {
    devices,
    selectedDeviceId,
    selectedBatchIndex,
    selectedChannel,
    runMode,
    selectedMethod,
    targetFault, combFrequencies, combIsStable, rotFrequency, compositeAlignment,
    denoise,
    profile,
    loading,
    result,
    currentBatches,
    currentBatch, currentMechanics, currentSpeedRatio,
    currentChannels,
    canRun,
    bearingMethodGroup,
    gearMethodGroup,
    planetaryMethodGroup,
    compositeMethodGroup,
    neuralMethodGroup,
    selectedMethodInfo,
    methodCategoryTag,
    runAnalysis,
    gotoDataView,
  }
}
