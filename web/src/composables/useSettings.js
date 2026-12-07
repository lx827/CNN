/** 设备采集、来源 YAML、通道机械参数与告警阈值的设置状态。 */
import { ref, computed, onMounted, watch } from 'vue'
import { mechanicalGearForm, mechanicalGearPayload } from '../utils/planetaryDiagnosis'
import { ElMessage } from 'element-plus'
import { methodLabel, profileLabel } from '../utils/researchDisplay'
import {
  getDevices, getDeviceConfig, getDiagnosisProfiles, updateDeviceConfig, updateBatchDeviceConfig,
  getAlarmThresholds, updateAlarmThresholds,
} from '../api/devices'

export const unitOptions = [
  { label: '秒', value: 'second', factor: 1 },
  { label: '分钟', value: 'minute', factor: 60 },
  { label: '小时', value: 'hour', factor: 3600 },
]
export const thresholdItems = {
  rms: { label: '均方根', step: 0.001, precision: 3 },
  peak: { label: '峰值', step: 0.001, precision: 3 },
  kurtosis: { label: '峭度', step: 0.1, precision: 1 },
  crest_factor: { label: '峰值因子', step: 0.1, precision: 1 },
}
const parseInterval = seconds => {
  if (seconds >= 3600 && seconds % 3600 === 0) return { value: seconds / 3600, unit: 'hour' }
  if (seconds >= 60 && seconds % 60 === 0) return { value: seconds / 60, unit: 'minute' }
  return { value: seconds, unit: 'second' }
}
const clone = value => JSON.parse(JSON.stringify(value))
const emptyBearing = () => ({ n: null, d: null, D: null, alpha: null })
const channelIds = count => Array.isArray(count) ? count : Array.from({ length: count }, (_, idx) => idx + 1)
const channelParams = count => ({
  gear_teeth: Object.fromEntries(channelIds(count).map(channel => [String(channel), mechanicalGearForm({})])),
  bearing_params: { diagnosis_profile: '', ...Object.fromEntries(channelIds(count).map(channel => [String(channel), emptyBearing()])) },
})

const profileMechanicalForm = (profile, count) => {
  const mechanics = profile?.mechanics || {}
  const result = channelParams(count)
  result.bearing_params.diagnosis_profile = profile?.id || ''
  for (const i of channelIds(count)) {
    const ch = String(i)
    const channel = mechanics.channels?.[ch] || {}
    const ratio = channel.reference_speed_ratio ?? mechanics.reference_speed_ratio
    const reference = ratio == null ? {} : { reference_speed_ratio: ratio }
    result.bearing_params[ch] = { ...emptyBearing(), ...clone(mechanics.bearing_geometry || {}), ...clone(channel.bearing_params || {}), ...reference }
    result.gear_teeth[ch] = mechanicalGearForm({ ...clone(mechanics.gear || {}), ...clone(channel.gear_teeth || {}), ...reference })
  }
  return result
}
const nonempty = values => Object.fromEntries(Object.entries(values).filter(([, value]) => value != null))
// 显示继承字段，保留原配置元数据；保存时只写与来源不同的覆盖值。
const mechanicalForm = (config, count, profile, profiles) => {
  const bearing = config.bearing_params || {}
  const gear = config.gear_teeth || {}
  const oldBearing = ['n', 'd', 'D', 'alpha'].some(key => key in bearing)
  const oldGear = ['input', 'output', 'sun', 'ring'].some(key => key in gear)
  const result = profileMechanicalForm(profile, count)
  result.bearing_params = { ...result.bearing_params, ...clone(bearing), diagnosis_profile: bearing.diagnosis_profile || gear.diagnosis_profile || profile?.id || '' }
  result.gear_teeth = { ...result.gear_teeth, ...clone(gear) }
  const inherited = profileMechanicalForm(profile, count)
  for (const i of channelIds(count)) {
    const ch = String(i)
    const channelProfileId = bearing[ch]?.diagnosis_profile || gear[ch]?.diagnosis_profile
    const channelProfile = profiles.find(item => item.id === channelProfileId) || profile
    const localInherited = channelProfileId ? profileMechanicalForm(channelProfile, count) : inherited
    result.bearing_params[ch] = { ...localInherited.bearing_params[ch], ...nonempty(clone(oldBearing ? bearing : bearing[ch] || {})) }
    if (oldBearing) delete result.bearing_params[ch].diagnosis_profile
    result.gear_teeth[ch] = mechanicalGearForm({ ...localInherited.gear_teeth[ch], ...nonempty(clone(oldGear ? gear : gear[ch] || {})) })
  }
  if (oldBearing) for (const key of Object.keys(bearing)) if (!/^\d+$/.test(key) && key !== 'diagnosis_profile') delete result.bearing_params[key]
  if (oldGear) for (const key of Object.keys(gear)) if (!/^\d+$/.test(key)) delete result.gear_teeth[key]
  return result
}
const explicitMechanicalValues = (values, inherited) => Object.fromEntries(Object.entries(values).filter(([key, value]) => value != null && JSON.stringify(value) !== JSON.stringify(inherited?.[key])))

export function useSettings() {
  const deviceList = ref([])
  const diagnosisProfiles = ref([])
  const savedProfileId = ref('')
  const savingEdge = ref(false)
  const savingMechanical = ref(false)
  const savingThresholds = ref(false)
  let loadingConfig = false
  const form = ref({
    device_id: 'WTG-001', upload_interval: 10, task_poll_interval: 5,
    sample_rate: 25600, window_seconds: 10, channel_count: 3, channel_ids: [1, 2, 3],
    ...channelParams(3), compression_enabled: true, downsample_ratio: 8,
  })
  watch(() => form.value.channel_count, count => {
    if (loadingConfig) return
    form.value.channel_ids = channelIds(count)
    const inherited = profileMechanicalForm(selectedProfile.value, form.value.channel_ids)
    for (const i of form.value.channel_ids) {
      const ch = String(i)
      if (!form.value.gear_teeth[ch]) form.value.gear_teeth[ch] = inherited.gear_teeth[ch]
      if (!form.value.bearing_params[ch]) form.value.bearing_params[ch] = inherited.bearing_params[ch]
    }
    if (!form.value.channel_ids.includes(Number(activeMechanicalChannel.value))) activeMechanicalChannel.value = String(form.value.channel_ids[0])
  }, { flush: 'sync' })
  const selectedProfile = computed(() => diagnosisProfiles.value.find(profile => profile.id === form.value.bearing_params.diagnosis_profile) || null)
  const profileForChannel = channel => diagnosisProfiles.value.find(profile => profile.id === (form.value.bearing_params[channel]?.diagnosis_profile || form.value.gear_teeth[channel]?.diagnosis_profile)) || selectedProfile.value
  const channelAnalysis = computed(() => Object.fromEntries(channelIds(form.value.channel_ids).map(value => {
    const channel = String(value), source = profileForChannel(channel)
    const analysis = { ...source?.analysis, ...source?.mechanics?.channels?.[channel]?.analysis }
    return [channel, { profile: source?.label || profileLabel(source?.id), bearing_method: methodLabel(analysis.bearing_method), gear_method: methodLabel(analysis.gear_method) }]
  })))
  const savedProfileLabel = computed(() => diagnosisProfiles.value.find(profile => profile.id === savedProfileId.value)?.label || '共用 YAML + 设备手工参数')
  const activeMechanicalChannel = ref('1')
  const syncTargetChannels = ref([])
  const applyEdgeToAll = ref(false)
  const channelNames = ref({ 1: '轴承附近', 2: '驱动端', 3: '风扇端' })
  const intervalValue = ref(10)
  const intervalUnit = ref('second')
  const computedSeconds = computed(() => intervalValue.value * unitOptions.find(unit => unit.value === intervalUnit.value).factor)
  const thresholds = ref(Object.fromEntries(Object.keys(thresholdItems).map(key => [key, { warning: null, critical: null }])))
  const thresholdEnabled = ref(Object.fromEntries(Object.keys(thresholdItems).map(key => [key, false])))

  const loadDevices = async () => {
    const res = await getDevices()
    deviceList.value = (res.data || []).map(device => ({ device_id: device.device_id, name: device.name || device.device_id }))
    if (deviceList.value.length && !deviceList.value.some(device => device.device_id === form.value.device_id)) {
      form.value.device_id = deviceList.value[0].device_id
    }
  }
  const loadProfiles = async () => {
    try {
      const res = await getDiagnosisProfiles()
      diagnosisProfiles.value = res.data
    } catch (error) {
      console.error('加载诊断配置来源失败:', error)
      ElMessage.error('加载诊断配置来源失败')
    }
  }
  const loadConfig = async () => {
    try {
      const deviceId = form.value.device_id
      const res = await getDeviceConfig(deviceId)
      if (deviceId !== form.value.device_id) return
      const d = res.data
      const count = d.channel_count ?? 3
      const ids = d.channel_ids || channelIds(count)
      loadingConfig = true
      form.value = {
        device_id: deviceId,
        upload_interval: d.upload_interval ?? 10, task_poll_interval: d.task_poll_interval ?? 5,
        sample_rate: d.sample_rate ?? 25600, window_seconds: d.window_seconds ?? 10,
        channel_count: count, channel_ids: ids, compression_enabled: d.compression_enabled ?? true,
        downsample_ratio: d.downsample_ratio ?? 8, ...mechanicalForm(d, ids, d.resolved_diagnosis_profile, diagnosisProfiles.value),
      }
      loadingConfig = false
      savedProfileId.value = form.value.bearing_params.diagnosis_profile
      activeMechanicalChannel.value = String(ids[0])
      channelNames.value = Object.fromEntries(Array.from({ length: 8 }, (_, idx) => [String(idx + 1), d.channel_names?.[String(idx + 1)] || `通道${idx + 1}`]))
      const parsed = parseInterval(form.value.upload_interval)
      intervalValue.value = parsed.value
      intervalUnit.value = parsed.unit
    } catch (error) {
      console.error('加载配置失败:', error)
      ElMessage.error('加载配置失败')
    }
  }
  const onLoadProfileMechanical = () => {
    const params = profileMechanicalForm(selectedProfile.value, form.value.channel_ids)
    form.value.gear_teeth = params.gear_teeth
    form.value.bearing_params = params.bearing_params
  }
  const onProfileChange = () => {
    onLoadProfileMechanical()
    ElMessage.success('已加载所选来源机械参数；请保存后重新诊断批次')
  }
  const loadThresholds = async () => {
    try {
      const deviceId = form.value.device_id
      const res = await getAlarmThresholds(deviceId)
      if (deviceId !== form.value.device_id) return
      const user = res.data?.alarm_thresholds || {}
      const effective = res.data?.effective_thresholds || {}
      for (const key of Object.keys(thresholdItems)) {
        thresholds.value[key] = { warning: effective[key]?.warning ?? null, critical: effective[key]?.critical ?? null }
        thresholdEnabled.value[key] = user[key]?.warning != null || user[key]?.critical != null
      }
    } catch (error) {
      console.error('加载阈值失败:', error)
      ElMessage.error('加载阈值配置失败')
    }
  }
  const onDeviceChange = () => Promise.all([loadConfig(), loadThresholds()])
  const onSaveEdgeConfig = async () => {
    savingEdge.value = true
    try {
      const payload = {
        upload_interval: computedSeconds.value, task_poll_interval: form.value.task_poll_interval,
        sample_rate: form.value.sample_rate, window_seconds: form.value.window_seconds,
        channel_count: form.value.channel_count,
        channel_names: Object.fromEntries(form.value.channel_ids.map(channel => [String(channel), channelNames.value[channel] || `通道${channel}`])),
        compression_enabled: form.value.compression_enabled, downsample_ratio: form.value.downsample_ratio,
      }
      if (applyEdgeToAll.value) {
        await updateBatchDeviceConfig(payload)
        ElMessage.success('采集配置已批量应用到所有设备，约 30 秒内同步到边端')
      } else {
        await updateDeviceConfig(form.value.device_id, payload)
        ElMessage.success('采集配置已保存，约 30 秒内同步到边端')
      }
    } catch (error) {
      console.error('保存采集配置失败:', error)
      ElMessage.error('保存采集配置失败')
    } finally { savingEdge.value = false }
  }
  const onSaveMechanical = async () => {
    savingMechanical.value = true
    try {
      const inherited = Object.fromEntries(form.value.channel_ids.map(value => {
        const channel = String(value)
        return [channel, profileMechanicalForm(profileForChannel(channel), form.value.channel_ids)]
      }))
      const gear = Object.fromEntries(Object.entries(form.value.gear_teeth).map(([key, value]) => [key, /^\d+$/.test(key) ? explicitMechanicalValues(mechanicalGearPayload(value), inherited[key]?.gear_teeth[key]) : clone(value)]))
      const bearing = Object.fromEntries(Object.entries(form.value.bearing_params).map(([key, value]) => [key, /^\d+$/.test(key) ? explicitMechanicalValues(value, inherited[key]?.bearing_params[key]) : clone(value)]))
      await updateDeviceConfig(form.value.device_id, { gear_teeth: gear, bearing_params: bearing })
      savedProfileId.value = form.value.bearing_params.diagnosis_profile
      ElMessage.success('诊断来源与机械参数已保存；参数变更后请重新诊断批次')
    } catch (error) {
      console.error('保存机械参数失败:', error)
      ElMessage.error('保存机械参数失败')
    } finally { savingMechanical.value = false }
  }
  const onReset = () => loadConfig()
  const onSyncMechanical = () => {
    const source = activeMechanicalChannel.value
    for (const i of form.value.channel_ids) {
      const channel = String(i)
      if (channel === source) continue
      for (const key of ['n', 'd', 'D', 'alpha']) {
        form.value.bearing_params[channel][key] = form.value.bearing_params[source][key]
      }
    }
    ElMessage.success(`已同步 ${channelNames.value[source] || '通道' + source} 的轴承几何；各测点齿轮、轴速比和校准配置保持独立`)
  }
  const onSaveThresholds = async () => {
    for (const [key, item] of Object.entries(thresholdItems)) {
      const { warning, critical } = thresholds.value[key]
      if (thresholdEnabled.value[key] && warning != null && critical != null && warning >= critical) {
        ElMessage.error(`${item.label} 的预警阈值必须小于严重阈值`)
        return
      }
    }
    savingThresholds.value = true
    try {
      await updateAlarmThresholds(form.value.device_id, Object.fromEntries(Object.keys(thresholdItems).map(key => [key, thresholdEnabled.value[key] ? { ...thresholds.value[key] } : { warning: null, critical: null }])))
      ElMessage.success('告警阈值已保存')
    } catch (error) {
      console.error('保存阈值失败:', error)
      ElMessage.error('保存阈值失败')
    } finally { savingThresholds.value = false }
  }
  const onResetThresholds = () => loadThresholds()
  onMounted(async () => {
    await Promise.all([loadDevices(), loadProfiles()])
    await onDeviceChange()
  })
  return {
    deviceList, diagnosisProfiles, selectedProfile, savedProfileLabel, channelAnalysis, form, channelNames,
    activeMechanicalChannel, syncTargetChannels, applyEdgeToAll, intervalValue, intervalUnit,
    computedSeconds, thresholds, thresholdEnabled, savingEdge, savingMechanical, savingThresholds,
    onDeviceChange, onSaveEdgeConfig, onReset, onSaveMechanical, onProfileChange, onLoadProfileMechanical,
    onSyncMechanical, onSaveThresholds, onResetThresholds,
  }
}
