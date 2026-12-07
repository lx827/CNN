/** 研究结果纯展示格式；无需加载请求客户端，空值不转换成0。 */
import { bearingMethodLabel, bearingReasonText } from './bearingDiagnosis.js'

const objectNames = { bearing: '轴承', gear: '齿轮', planetary: '行星齿轮', gear_anomaly: '齿轮异常', bearing_anomaly: '轴承异常', normal: '正常', warning: '预警', fault: '故障', unknown: '未知', complete: '完整', partial: '部分', none: '无有效证据' }
const profileNames = { cqu: '重庆大学试验台', cwru: '凯斯西储大学轴承', ottawa: '渥太华大学轴承', hust_bearing: '华中科技大学轴承', hust_gearbox: '华中科技大学齿轮箱', wt_planetary: '风机行星齿轮箱' }
const gearMethods = { standard: '齿轮标准分析', advanced: '齿轮高级指标', gear_standard: '齿轮标准分析', gear_advanced: '齿轮高级指标', neural: '神经网络识别', planetary_narrowband: '行星啮合带包络', planetary_fullband: '行星全带包络', planetary_tsa_residual: '行星非同步残差包络', planetary_highpass: '行星高通包络' }
const metricNames = {
  BPFO: '外圈特征频率', BPFI: '内圈特征频率', BSF: '滚动体特征频率', FTF: '保持架特征频率',
  car: '倒谱幅值比', ser: '边频带能量比', order_kurtosis: '阶次谱峭度', order_peak_concentration: '阶次峰值集中度',
  envelope_peak_snr_stat: '包络峰值信噪比', envelope_kurtosis_stat: '包络峭度', envelope_crest_factor_stat: '包络峰值因子',
  high_freq_ratio_stat: '高频能量占比', low_freq_ratio_stat: '低频能量占比', high_freq_ratio: '高频能量占比', low_freq_ratio: '低频能量占比',
  peak_concentration: '峰值集中度', spectral_power_proxy: '频谱能量指标', BPFO_env_ratio: '外圈包络能量占比',
  BPFI_env_ratio: '内圈包络能量占比', BSF_env_ratio: '滚动体包络能量占比', FTF_env_ratio: '保持架包络能量占比',
  rms: '均方根', peak: '峰值', kurtosis: '峭度', crest_factor: '峰值因子', calibrated_bearing: '轴承校准异常', calibrated_gear: '齿轮校准异常',
  fm0: '零阶指标（FM0）', fm4: '四阶矩指标（FM4）', m6a: '六阶矩指标（M6A）', m8a: '八阶矩指标（M8A）',
}
export const profileLabel = value => profileNames[value] || '设备自定义配置'
export const objectLabel = value => {
  const match = String(value || '').match(/^ch(\d+)\/(.+)$/)
  if (match) return `测点${match[1]} · ${objectNames[match[2]] || '机械对象'}`
  return objectNames[value] || '机械对象'
}
export const methodLabel = value => {
  const method = String(value || '').split(':').at(-1)
  if (gearMethods[method]) return gearMethods[method]
  const label = bearingMethodLabel(method)
  return label === method ? '诊断分析' : label
}
export const metricLabel = (metric, field) => `${metricNames[metric] || (/^[\u4e00-\u9fff]/.test(metric || '') ? metric : '诊断指标')}${field === 'snr' ? '（信噪比）' : ''}`
export const reasonLabel = value => {
  if (!value) return ''
  if (/[\u4e00-\u9fff]/.test(value) && !/[a-z]+_[a-z]+/.test(value)) return value
  return ({ maximum_iterations_reached: '达到迭代上限，尚未收敛', insufficient_evidence: '有效证据不足', missing_bearing_geometry: '轴承几何参数不完整', missing_gear_geometry: '齿轮参数不完整', missing_reference_speed: '请填写电机参考转频', missing_comparable_planetary_baseline: '缺少可比健康基线', calibration_mechanical_scope_mismatch: '机械参数超出校准范围，请核对参数或重新校准' })[value] || bearingReasonText(value)
}
export const evidenceGroupLabel = (group, objectId) => `${objectLabel(objectId)}分析（${group.evidence_ids?.length || 0}种方法，共享本测点信号）`
export const diagnosticText = value => {
  if (!value) return ''
  let text = String(value).replace(/ch(\d+)\/(bearing|gear)/g, (_, channel, object) => `测点${channel}${objectNames[object]}`).replace(/\.value\b/g, '')
  const replacements = { ...objectNames, ...gearMethods, ...metricNames, raw_signal: '原始信号', value: '数值', snr: '信噪比', above: '高于', below: '低于' }
  for (const [key, label] of Object.entries(replacements).sort(([a], [b]) => b.length - a.length)) text = text.replace(new RegExp(`\\b${key}\\b`, 'g'), label)
  text = text.replace(/\b(?:ceemdan_envelope|emd_envelope|vmd_envelope|filter_bank_sk|spectral_kurtosis|sc_scoh|envelope|teager|med|mckd|cpw|wp|dwt)\b/g, methodLabel)
  return text.replace(/\b[a-z]+(?:_[a-z0-9]+)+\b/g, '诊断指标')
}
export const fmt = value => {
  if (value == null) return '-'
  const number = Number(value)
  return Number.isFinite(number) ? number.toFixed(4) : '-'
}
export const percent = value => {
  if (value == null) return '-'
  const number = Number(value)
  return Number.isFinite(number) ? `${(number * 100).toFixed(1)}%` : '-'
}
export const evaluationStatusType = state => state === 'evaluated' ? 'success' : 'info'
export const evaluationStatusText = state => ({
  evaluated: '已评估', indeterminate: '不可判定', not_evaluable: '不可评估',
})[state] || '不可判定'

export const rawIndicatorView = indicator => {
  if (!indicator || indicator.evaluable === false || indicator.status === 'not_evaluable') return { type: 'info', text: '不可评估' }
  if (indicator.critical) return { type: 'warning', text: '严重超阈值' }
  if (indicator.warning || indicator.significant) return { type: 'warning', text: '显著' }
  if (indicator.significant === false || indicator.warning === false || indicator.critical === false) return { type: 'info', text: '未显著' }
  return { type: 'info', text: '原始读数' }
}
