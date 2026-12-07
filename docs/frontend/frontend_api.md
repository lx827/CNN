# 前端接口文档

> **文档用途**：汇总 `web` 前端项目中的所有 API 封装、Vue 页面组件及通用组件的接口定义，便于前后端联调与后续维护。  
> **维护提醒**：每当新增/修改 API 或组件 Props/Emits 时，请同步更新本文档。文档应与代码保持一致，避免口头约定。

---

## 目录

1. [Axios 基础配置](#1-axios-基础配置)
2. [API 层](#2-api-层)
   - 2.1 [api/index.js — 按域模块汇总出口](#21-apiindexjs--按域模块汇总出口)
   - 2.2 [api/auth.js — 认证](#22-apiauthjs--认证)
   - 2.3 [api/dashboard.js — 设备总览](#23-apidashboardjs--设备总览)
   - 2.4 [api/monitor.js — 实时监测](#24-apimonitorjs--实时监测)
   - 2.5 [api/data.js — 数据查看](#25-apidatajs--数据查看)
   - 2.6 [api/diagnosis.js — 诊断](#26-apidagnosisjs--诊断)
   - 2.7 [api/devices.js — 设备配置](#27-apidevicesjs--设备配置)
   - 2.8 [api/alarms.js — 告警管理](#28-apialarmsjs--告警管理)
   - 2.9 [api/system.js — 系统与采集](#29-apisystemjs--系统与采集)
   - 2.10 [api/acquisition.js — DC24 采集与实时示波](#210-apiacquisitionjs--dc24-采集与实时示波)
   - 2.11 [api/ingest.js — 边端数据接入（预留）](#211-apiingestjs--边端数据接入预留)
3. [Views 页面组件](#3-views-页面组件)
   - 3.1 [Dashboard.vue](#31-dashboardvue)
   - 3.2 [DataView.vue](#32-dataviewvue)
   - 3.3 [Monitor.vue](#33-monitorvue)
   - 3.4 [ResearchDiagnosis.vue](#34-researchdiagnosisvue)
   - 3.5 [Alarm.vue](#35-alarmvue)
   - 3.6 [Settings.vue](#36-settingsvue)
   - 3.7 [Login.vue](#37-loginvue)
   - 3.8 [Logs.vue](#38-logsvue)
4. [Components 通用组件](#4-components-通用组件)
   - 4.1 [Layout.vue](#41-layoutvue)
   - 4.2 [VibrationChart.vue](#42-vibrationchartvue)
   - 4.3 [DiagnosisDetail.vue](#43-diagnosisdetailvue)
   - 4.4 [DetailHeader.vue](#44-detailheadervue)
   - 4.5 [DeviceTable.vue](#45-devicetablevue)
5. [WebSocket 事件汇总](#5-websocket-事件汇总)
6. [Composables 组合式函数（2026-11 拆分）](#6-composables-组合式函数2026-11-拆分)

---

## 1. Axios 基础配置

**文件路径**：`src/utils/request.js`

| 配置项 | 说明 |
|--------|------|
| `baseURL` | 动态获取当前 host（开发环境通过 Vite 代理转发到后端） |
| 请求拦截器 | 云端从 `localStorage` 读取 `token` 并自动注入 Bearer；本地部署不携带 Token |
| 响应拦截器 | 若响应体中 `code !== 200`，抛出错误提示；云端返回 `401` 时跳转登录页，本地部署不跳转 |

```javascript
// 典型调用方式
import request from '@/utils/request';

request.get('/api/dashboard/').then(res => { ... });
```

部署状态由后端在 `/dc24/` 页面注入 `window.__DEPLOYMENT_MODE__`，`utils/backend.js::isLocalDeployment()` 是路由、HTTP 和 WebSocket 的统一判断入口。同一份 `dist` 在云端未注入时保持登录认证，不增加本地专用构建目标。

---

## 2. API 层

> 所有 API 函数均位于 `src/api/` 目录下，统一通过 `request` 实例发起 HTTP 请求。参数中的 `deviceId`、`batchIndex`、`channel` 等在后端路径中以模板变量形式填充。
>
> **2026-11-08（issue #49）重组**：api 层按后端路由域拆分为独立模块，`api/index.js` 仅作汇总出口（re-export）。视图优先从具体域模块导入（如 `import { getChannelFFT } from '../api/data'`），跨域批量导入可用 `from '../api'`。旧 `api/device.js`、`api/alarm.js` 已分别更名为 `api/devices.js`、`api/alarms.js`。

### 2.1 api/index.js — 按域模块汇总出口

**文件路径**：`src/api/index.js`

汇总 re-export 以下全部域模块，不定义任何函数：`auth` / `dashboard` / `monitor` / `data` / `diagnosis` / `devices` / `alarms` / `system` / `acquisition` / `ingest`。

### 2.2 api/auth.js — 认证

**文件路径**：`src/api/auth.js`

| 函数名 | 参数 | 返回值 | 后端 URL | 调用组件 |
|--------|------|--------|----------|----------|
| `login(password)` | `password: string` | `{ token: string }` | `POST /api/auth/login` | `Login.vue` |

### 2.3 api/dashboard.js — 设备总览

**文件路径**：`src/api/dashboard.js`

| 函数名 | 参数 | 返回值 | 后端 URL | 调用组件 |
|--------|------|--------|----------|----------|
| `getDeviceInfo()` | 无 | 设备总览数据对象 | `GET /api/dashboard/` | `Dashboard.vue`, `stores/deviceStore.js` |

> **2026-05-19 修复**：离线设备的 `health` 和 `components[].health` 不再设为 `null`，始终从诊断数据计算。离线仅标记 `status: 'offline'`。

### 2.4 api/monitor.js — 实时监测

**文件路径**：`src/api/monitor.js`

| 函数名 | 参数 | 返回值 | 后端 URL | 调用组件 |
|--------|------|--------|----------|----------|
| `getRealtimeVibrationData(device_id, prefer_special)` | `device_id: string`<br>`prefer_special?: boolean`（默认 `false`） | 实时振动数据数组 | `GET /api/monitor/latest?device_id=...&prefer_special=...` | `Monitor.vue` |
| `getMonitorHistory(device_id, channel, batches, include_special)` | `device_id: string`<br>`channel?: number`（默认 `1`）<br>`batches?: number`（默认 `16`）<br>`include_special?: boolean`（默认 `true`） | `{ device_id, channel, items: [{batch_index, ...}] }` | `GET /api/monitor/history?device_id=...&channel=...&batches=...&include_special=...` | 预留（当前无视图调用） |

```javascript
// 使用示例
import { getRealtimeVibrationData } from '@/api/monitor';

const data = await getRealtimeVibrationData('WTG-001', true);
```

### 2.5 api/data.js — 数据查看

**文件路径**：`src/api/data.js`

设备/批次列表、原始波形、各频谱计算、数据删除与 CSV 导出。

| 函数名 | 参数 | 返回值 | 后端 URL | 调用组件 |
|--------|------|--------|----------|----------|
| `getAllDeviceData()` | 无 | 所有设备及批次数据 | `GET /api/data/devices` | `DataView.vue`, `ResearchDiagnosis.vue` |
| `getDeviceBatches(deviceId)` | `deviceId: string` | 批次列表 | `GET /api/data/{deviceId}/batches` | 预留（当前无视图调用） |
| `getChannelData(deviceId, batchIndex, channel, detrend, denoise)` | `deviceId: string`<br>`batchIndex: number`<br>`channel: number`<br>`detrend?: bool`<br>`denoise?: string` | 时域数据点数组 | `GET /api/data/{deviceId}/{batchIndex}/{channel}` | `DataView.vue` |
| `getChannelFFT(deviceId, batchIndex, channel, max_freq, detrend, denoise)` | `deviceId: string`<br>`batchIndex: number`<br>`channel: number`<br>`max_freq?: number`<br>`detrend?: bool`<br>`denoise?: string` | FFT 频谱数据 | `GET /api/data/{deviceId}/{batchIndex}/{channel}/fft?...` | `DataView.vue` |
| `getChannelSTFT(deviceId, batchIndex, channel, max_freq, nperseg, noverlap, detrend, denoise)` | `deviceId: string`<br>`batchIndex: number`<br>`channel: number`<br>`max_freq?: number`<br>`nperseg?: number`<br>`noverlap?: number`<br>`detrend?: bool`<br>`denoise?: string` | STFT 时频图数据 | `GET /api/data/{deviceId}/{batchIndex}/{channel}/stft?...` | `DataView.vue` |
| `getChannelEnvelope(deviceId, batchIndex, channel, max_freq, detrend, method, denoise)` | `deviceId: string`<br>`batchIndex: number`<br>`channel: number`<br>`max_freq?: number`<br>`detrend?: bool`<br>`method?: string`<br>`denoise?: string` | 结构化轴承包络分析结果 | `GET /api/data/{deviceId}/{batchIndex}/{channel}/envelope?...` | `DataView.vue` |
| `getChannelGear(deviceId, batchIndex, channel, method, denoise)` | `deviceId: string`<br>`batchIndex: number`<br>`channel: number`<br>`method?: string`<br>`denoise?: string` | 齿轮诊断指标 | `GET /api/data/{deviceId}/{batchIndex}/{channel}/gear?...` | `DataView.vue` |
| `getChannelOrder(deviceId, batchIndex, channel, freq_min, freq_max, samples_per_rev, max_order, rot_freq, detrend, denoise)` | `deviceId: string`<br>`batchIndex: number`<br>`channel: number`<br>`freq_min?: number`<br>`freq_max?: number`<br>`samples_per_rev?: number`<br>`max_order?: number`<br>`rot_freq?: number`<br>`detrend?: bool`<br>`denoise?: string` | 阶次谱数据 | `GET /api/data/{deviceId}/{batchIndex}/{channel}/order?...` | `DataView.vue` |
| `getChannelCepstrum(deviceId, batchIndex, channel, max_quefrency, detrend, denoise)` | `deviceId: string`<br>`batchIndex: number`<br>`channel: number`<br>`max_quefrency?: number`<br>`detrend?: bool`<br>`denoise?: string` | 倒谱数据 | `GET /api/data/{deviceId}/{batchIndex}/{channel}/cepstrum?...` | `DataView.vue` |
| `getChannelStats(deviceId, batchIndex, channel, window_size, step, detrend, denoise)` | `deviceId: string`<br>`batchIndex: number`<br>`channel: number`<br>`window_size?: number`<br>`step?: number`<br>`detrend?: bool`<br>`denoise?: string` | 统计指标数据 | `GET /api/data/{deviceId}/{batchIndex}/{channel}/stats?...` | `DataView.vue` |
| `deleteBatch(deviceId, batchIndex)` | `deviceId: string`<br>`batchIndex: number` | 删除结果 | `DELETE /api/data/{deviceId}/{batchIndex}` | `DataView.vue`, `DeviceTable.vue` |
| `deleteSpecialBatches(deviceId)` | `deviceId: string` | 删除结果 | `DELETE /api/data/{deviceId}/special` | `DataView.vue`, `DeviceTable.vue` |
| `exportChannelCSV(deviceId, batchIndex, channel, detrend, denoise)` | `deviceId: string`<br>`batchIndex: number`<br>`channel: number`<br>`detrend?: bool`<br>`denoise?: string` | 无（`window.open` 触发下载） | `GET /api/data/{deviceId}/{batchIndex}/{channel}/export` | `DataView.vue` |

> **轴承响应契约（2026-11-11）**：`data.spectrum` 为 `{frequency_hz, amplitude, amplitude_unit, scaling}`，图表读取实际单位与缩放；TEO 的幅值单位为输入单位平方。`band` 是实际频带，`features` 为指标，`evaluation {status,indicators}` 是独立评估。`indeterminate/not_evaluable` 不渲染为正常。SC/SCoh 通过 `evaluation_kind=sc_scoh` 读取同一规范 `evaluation.indicators`，没有普通谱时不创建空图；专属二维谱读取 `cyclic_spectrum` 的循环/载波 Hz、SC 和 SCoh。前端不回读旧 `sc_scoh_indicators`、`envelope_freq/envelope_amp` 或轴承顶层 `fault_indicators`。齿轮按自己的规范评估与兼容字段展示。

高级方法选项使用 `filter_bank_sk` 的真实名称，不保留旧 `kurtogram`；CPW 需要重复 query 的 `comb_frequencies_hz` 与稳定性声明；MCKD 可传 `target_fault/target_frequency_hz/period_samples`。研究 API 封装通过 config 对象传递这些先验并使用重复 query 序列化，具体签名以源码为准。结果存在 `requested_method/fallback_reason` 时显示实际 MED 回退；`analysis_status/reason` 与评估状态分开显示。

行星结果以 `is_planetary` 与 `method=planetary_gear` 进入专属组件。读取 `mechanical_model/sideband_analysis/metrics/planetary_methods/tsa/evaluation`；计算状态、`evaluation_status` 和 `diagnosis_conclusion` 分开。缺可比基线的 HTTP 200 不是健康，原始值可继续展示。公开方法只从 method-info 读取四个基础路径，旧复合标识不保留兼容调用。设置保存每通道 `sun/ring/planet/planet_count/reference_axis/fixed_member`，转频单位为所选轴 Hz；不从另一通道借参数。

DataView 计算、CSV 与研究分析去噪失败会得到 HTTP 422 `detail {status:not_evaluable,method,reason}`；前端显示失败原因，不读取为成功 data、不将原信号当作去噪输出。健康分 `null` 与 `indeterminate` 显示未知；完整错误结构见 [后端 API](../api/backend_api.md)。

### 2.6 api/diagnosis.js — 诊断

**文件路径**：`src/api/diagnosis.js`

诊断缓存读取、综合/全量/研究级分析、方法级分析、诊断更新与重新诊断。

**#77/#84 外部响应更新**：所有诊断消费完整 `contract_version=1` Domain：evaluation_status、diagnosis_conclusion、health_score、coverage、evaluations、deductions、fault_propositions、recommendation/reason。局部对象同样保留顶层 Domain；不再读取 status、fault_likelihood、votes/best 或旧概率。展示统一交 `getDiagnosisView`，partial 必须显示未覆盖对象，null 不能 Number() 变成 0。

缓存 GET 严格传当前通道与 `{denoise_method}`，不存在精确键不借其他方法/批次。旧缓存返回 unknown/null 与需重新分析原因；直接重评 POST reevaluate 只消费已有规范 Evidence，旧载荷返回 409。手工 reanalyze 返回完整批次 Domain+channels+实际 batch_index，前端选择实际通道。无 selection 参数不发送请求体并保持原批复跑；DC24 文件批次可传样本/秒区间与 channels 创建新特殊批次。PUT 批次 diagnosis 只发送 `{rot_freq}`，不发送 order_analysis。

生产 analyze/full-analysis 参数收敛为 denoise 与可选 rot_freq_hz，gear 另含 standard/advanced。旧策略/bearing_method/gear_method 不再作为该生产入口选择协议；研究方法选择仍在 method-analysis。`runCompositeResearch` 使用专用 POST body method/rot_freq_hz/options/alignment，研究运行不写生产缓存。

| 函数名 | 参数 | 返回值 | 后端 URL | 调用组件 |
|--------|------|--------|----------|----------|
| `getChannelDiagnosis` | 记录身份与 config.denoise_method | 精确缓存 Domain | `GET /api/data/{id}/{batch}/{ch}/diagnosis` | DataView/详情 |
| `getChannelAnalyze` | 记录身份与 config.denoise/rot_freq_hz | runtime Domain | `GET /api/data/{id}/{batch}/{ch}/analyze` | DataView |
| `getChannelFullAnalysis(deviceId, batchIndex, channel, denoise)` | `deviceId: string`<br>`batchIndex: number`<br>`channel: number`<br>`denoise?: string` | 全算法分析结果 | `GET /api/data/{deviceId}/{batchIndex}/{channel}/full-analysis?denoise=...` | `DataView.vue` |
| `getChannelResearchAnalysis` | 记录身份与研究 config | 顶层 Domain/对象方法结果，不保存生产缓存 | `GET /api/data/{id}/{batch}/{ch}/research-analysis` | Research |
| `getMethodInfo()` | 无 | 可用分析方法列表 | `GET /api/data/method-info` | `ResearchDiagnosis.vue` |
| `getChannelMethodAnalysis` | 记录身份、method 和 config | 单方法完整 Domain/原始表示 | `GET /api/data/{id}/{batch}/{ch}/method-analysis` | Research |
| `runCompositeResearch` | 记录身份和 body | 研究限定 Domain 与阶段/原始指标 | `POST /api/data/{id}/{batch}/{ch}/composite-analysis` | Research |
| `updateBatchDiagnosis` | 设备/批次与 `{rot_freq}` | 仅转频更新 | `PUT /api/data/{id}/{batch}/diagnosis` | DataView |
| `reanalyzeBatch(deviceId, batchIndex, selection?)` | `deviceId: string`<br>`batchIndex: number`<br>`selection?: {start_sample,end_sample,channels} 或 {start_time,end_time,channels}` | 原批或新特殊批次的重新诊断结果，含实际 batch_index | `POST /api/data/{deviceId}/{batchIndex}/reanalyze` | `DataView.vue` |
| `reanalyzeAllDevice(deviceId)` | `deviceId: string` | 批量重新诊断汇总 | `POST /api/data/{deviceId}/reanalyze-all` | `DataView.vue` |

```javascript
// 典型调用示例
import { getChannelFFT } from '@/api/data';
import { getChannelFullAnalysis, reanalyzeBatch } from '@/api/diagnosis';

const fft = await getChannelFFT('WTG-001', 1, 1, 5000);
const full = await getChannelFullAnalysis('WTG-001', 1, 1, { denoise: 'wavelet' });
await reanalyzeBatch('WTG-001', 1);
```

### 2.7 api/devices.js — 设备配置

`getDiagnosisProfiles()` 获取 `/api/devices/diagnosis-profiles` 的完整解析来源列表。设置页机械参数卡接收 `diagnosisProfiles/selectedProfile/savedProfileLabel`，发送 `profile-change/load-profile`：两者均重建目标来源的机械参数与速度比并移除旧来源校准标识；表单展示继承字段，保存时只写入与来源不同的明确覆盖。来源选择保存于 `bearing_params.diagnosis_profile`，空值使用共用 YAML 与手工参数。保留采集采样率与通道非表单元数据；变更后提示重新诊断，综合结果显示其配置来源。

2026-12-07：设备配置读回包含按实际设备通道数解析的 `resolved_channels`（轴承、齿轮、来源及对象）。设置页加载实际设备，显示各测点轴速与电机轴速之比；“同步轴承几何”仅同步 n/d/D/alpha，各轴齿数、速度比及校准信息分别保留。CQU 四通道与其他三通道设备均按设备配置渲染。

设备配置的 `channel_ids` 优先取实存测点和已命名测点，并用于 `resolved_channels`、设置页机械参数及通道名称表单；仅启用 CH4 时不会按通道数量 1 虚造 CH1。设置页同时显示每测点来源的轴承/齿轮方法，通道自选来源按其自身继承值展示与保存。CQU 缺少采集参考转速时明确提示填写电机参考 Hz。

高级诊断按所选批次的真实 `channels` 选择测点，支持仅存 CH4 等非连续集合，路由参数不被设备初始化覆盖。页面在运行前显示实际来源、几何、齿数及轴速比。已知电机转频字段用 `reference_rot_freq_hz` 发送，批次提供 `motor_rpm` 时预填为 rpm/60，由后端换算到所选轴一次；机械组合 POST 按该倍率换算为其要求的所选轴 `rot_freq_hz`。神经网络在单方法菜单中为独立选项 `neural`，读取真实模型结果，以 `NeuralPrediction` 展示，调用不传机械去噪参数。切换设备、批次、测点或方法后不展示旧请求的迟到结果。

诊断页面统一以中文展示配置来源、对象、方法、指标和失败原因，保留必要的业内缩写。配置绝对路径、证据内部编号与后端枚举仅保留在原始接口数据中；相关方法显示为共享测点信号的分组摘要。阈值、真实读数、健康分及不可判定状态保持原语义。告警详情对历史技术字段作中文展示转换，原告警记录不被改写。

阶次谱搜索上下界留空时不发送 `freq_min/freq_max`，继承来源配置；有真实采集转速时后端优先使用。前端不再把某测点轴速自动 POST 为整批参考速度。全方法结果区展示各方法不可判定理由及实际规则值/阈值；健康分为扣分汇总，状态由有效证据严重度判定，不能解释为正常概率。

**文件路径**：`src/api/devices.js`（原 `api/device.js`，2026-11 更名）

| 函数名 | 参数 | 返回值 | 后端 URL | 调用组件 |
|--------|------|--------|----------|----------|
| `getDevices()` | 无 | 设备列表 | `GET /api/devices/` | `Settings.vue`, `Monitor.vue`, `Alarm.vue` |
| `getDeviceConfig(deviceId)` | `deviceId: string` | 设备配置对象 | `GET /api/devices/{deviceId}/config` | `Settings.vue` |
| `updateDeviceConfig(deviceId, payload)` | `deviceId: string`<br>`payload: object` | 更新结果 | `PUT /api/devices/{deviceId}/config` | `Settings.vue` |
| `updateBatchDeviceConfig(payload)` | `payload: object` | 批量更新结果 | `PUT /api/devices/batch-config` | `Settings.vue` |
| `getAlarmThresholds(deviceId)` | `deviceId: string` | 告警阈值对象 | `GET /api/devices/{deviceId}/alarm-thresholds` | `Settings.vue` |
| `updateAlarmThresholds(deviceId, payload)` | `deviceId: string`<br>`payload: object` | 更新结果 | `PUT /api/devices/{deviceId}/alarm-thresholds` | `Settings.vue` |

```javascript
// 使用示例
import { getDevices, getDeviceConfig, updateDeviceConfig } from '@/api/devices';

const devices = await getDevices();
const config = await getDeviceConfig('WTG-001');
await updateDeviceConfig('WTG-001', { sample_rate: 25600 });
```

### 2.8 api/alarms.js — 告警管理

**文件路径**：`src/api/alarms.js`（原 `api/alarm.js`，2026-11 更名）

| 函数名 | 参数 | 返回值 | 后端 URL | 调用组件 |
|--------|------|--------|----------|----------|
| `getHistoryAlarmList(page, size, level, resolved, device_id)` | `page?: number`（默认 `1`）<br>`size?: number`（默认 `20`）<br>`level?: string`<br>`resolved?: boolean`<br>`device_id?: string` | 分页告警列表 | `GET /api/alarms/?page=...&size=...&level=...&resolved=...&device_id=...` | `Alarm.vue` |
| `updateAlarmStatus(alarmId)` | `alarmId: number \| string` | 更新结果 | `POST /api/alarms/{alarmId}/resolve` | `Alarm.vue` |
| `deleteAlarm(alarmId)` | `alarmId: number \| string` | 删除结果 | `DELETE /api/alarms/{alarmId}` | `Alarm.vue` |

```javascript
// 使用示例
import { getHistoryAlarmList, updateAlarmStatus, deleteAlarm } from '@/api/alarms';

const alarms = await getHistoryAlarmList(1, 20, 'critical', false, 'WTG-001');
await updateAlarmStatus(42);
await deleteAlarm(42);
```

### 2.9 api/system.js — 系统与采集

**文件路径**：`src/api/system.js`

| 函数名 | 参数 | 返回值 | 后端 URL | 调用组件 |
|--------|------|--------|----------|----------|
| `getSystemLogs(lines)` | `lines?: number`（默认 `100`） | 日志文本数组 | `GET /api/logs/?lines=...` | `Logs.vue` |
| `requestCollection(deviceId)` | `deviceId: string` | 旧任务对象 `{ task_id }` | `POST /api/collect/request?device_id=...` | 旧接口，监测页不再调用 |
| `getTaskStatus(taskId)` | `taskId: string` | 旧任务状态对象 | `GET /api/collect/tasks/{taskId}/status` | 旧接口，监测页不再调用 |
| `getCollectionHistory(deviceId, limit)` | `deviceId?: string`（默认 `null`，不传则查所有设备）<br>`limit?: number`（默认 `20`） | `{ code, data: [{task_id, device_id, status, ...}] }` | `GET /api/collect/history?device_id=...&limit=...` | 预留（当前无视图调用） |

```javascript
// 使用示例
import { getSystemLogs, requestCollection, getTaskStatus } from '@/api/system';

const logs = await getSystemLogs(200);
const task = await requestCollection('WTG-001');
const status = await getTaskStatus(task.task_id);
```

### 2.10 api/acquisition.js — DC24 采集与实时示波

**文件路径**：`src/api/acquisition.js`

| 函数名 | 参数 | 返回值 | 后端 URL | 调用组件 |
|--------|------|--------|----------|----------|
| `getAcquisitionAgents()` | 无 | 边端代理列表及上报的采样率档位 | `GET /api/acquisition/agents` | `Acquisition.vue`, `Monitor.vue` |
| `getAcquisitionCapabilities()` | 无 | 服务能力（原厂采样率档位、可启用 `channels` 等） | `GET /api/acquisition/capabilities` | `Acquisition.vue` |
| `startLiveSession(data)` | `{ agent_id, sample_rate }` | 示波会话 | `POST /api/acquisition/sessions` | `Acquisition.vue` |
| `getLiveSession(id)` | `id: string` | 会话状态（404 静默） | `GET /api/acquisition/sessions/{id}` | `Acquisition.vue` |
| `getCurrentLiveSession(agent)` | `agent: string` | 边端当前会话（可为 `null`） | `GET /api/acquisition/agents/{agent}/session` | `Acquisition.vue` |
| `stopLiveSession(id)` | `id: string` | 停止后会话状态 | `POST /api/acquisition/sessions/{id}/stop` | `Acquisition.vue` |
| `getLiveView(id, params)` | `id: string`<br>`params: object`（波形/频谱/RMS/包络开关） | 实时窗口分析结果（错误静默） | `GET /api/acquisition/sessions/{id}/view` | `Acquisition.vue` |
| `startLiveRecording(id, data)` | `{ duration, save_directory, enabled_channels, analysis }` | 保存任务（含实际启用通道） | `POST /api/acquisition/sessions/{id}/record` | `Acquisition.vue` |
| `stopLiveRecording(id)` | `id: string` | 停止保存 | `POST /api/acquisition/sessions/{id}/record/stop` | `Acquisition.vue` |
| `selectAcquisitionDirectory(agent)` | `agent: string` | 目录选择器 `{ id, status }` | `POST /api/acquisition/agents/{agent}/select-directory` | `Acquisition.vue` |
| `getAcquisitionDirectory(agent)` | `agent: string` | 目录选择结果 | `GET /api/acquisition/agents/{agent}/directory` | `Acquisition.vue` |
| `getAcquisitionJobs()` | 无 | 已保存任务列表 | `GET /api/acquisition/jobs` | `Acquisition.vue` |
| `createAcquisition(data)` | 任务参数 | 新任务 | `POST /api/acquisition/jobs` | 预留（回放任务族，当前无视图调用） |
| `createRemoteRecording(data)` | `{ agent_id, sample_rate?, duration? }` | 标准采集任务快照 | `POST /api/acquisition/remote-recordings` | `Monitor.vue` |
| `getAcquisition(id, options)` | 任务 ID 与可选请求配置 | 标准采集任务快照 | `GET /api/acquisition/jobs/{id}` | `Monitor.vue` |
| `stopAcquisition(id)` | `id: string` | 取消结果 | `POST /api/acquisition/jobs/{id}/cancel` | 预留 |
| `getAcquisitionAnalysis(id)` | `id: string` | 任务分析结果 | `GET /api/acquisition/jobs/{id}/analysis` | 预留 |
| `getAcquisitionWaveform(id, params)` | `id: string`<br>`params: object` | 波形数据 | `GET /api/acquisition/jobs/{id}/waveform` | 预留 |
| `downloadAcquisitionFile(id, name)` | `id: string`<br>`name: string` | 无（Blob 触发下载） | `GET /api/acquisition/jobs/{id}/files/{name}` | `Acquisition.vue` |

任务下载与波形封装在云端和本地共用同一 URL。本地后端直接读取采集进程登记的现场原件目录，不向前端暴露另一套存储接口；移动或删除原件会使既有任务下载、波形与诊断读取失败。

### 2.11 api/ingest.js — 边端数据接入（预留）

**文件路径**：`src/api/ingest.js`

`/api/ingest/` 由边端客户端（Rust `edge/acquire/`）调用，前端暂不直接调用；模块保留为占位说明，无导出函数。

---

## 3. Views 页面组件

> 所有页面组件位于 `src/views/` 目录下，通过 Vue Router 进行路由切换。以下按字母顺序列出。
>
> **2026-11-08（issue #50）拆分**：五大超长视图（DataView 2268 行、ResearchDiagnosis 778、Settings 693、Monitor 690、Dashboard 640）已拆分为「视图(薄壳) + `src/composables/` 逻辑 + `src/components/<view>/` 子组件」，视觉与行为零变化。下文各视图条目中的"关键状态/关键方法"已移入对应 composable（见第 6 节），视图本身仅保留组合与布局。

### 3.1 Alarm.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/views/Alarm.vue` |
| **用途** | 告警历史列表展示、筛选、标记已处理、删除及跳转到关联数据 |

**关键状态（`data` / `setup`）**

| 状态名 | 类型 | 说明 |
|--------|------|------|
| `alarmList` | `Array` | 当前页告警列表 |
| `total` | `number` | 告警总条数 |
| `currentPage` | `number` | 当前页码 |
| `pageSize` | `number` | 每页条数 |
| `filterLevel` | `string` | 告警级别筛选（如 `critical` / `warning`） |
| `filterDevice` | `string` | 按设备 ID 筛选 |

**关键方法**

| 方法名 | 说明 |
|--------|------|
| `loadData()` | 加载告警列表（带分页与筛选） |
| `loadDeviceList()` | 加载设备列表供筛选下拉框使用 |
| `handleResolve(alarmId)` | 将告警标记为已处理 |
| `handleDelete(alarmId)` | 删除单条告警 |
| `handleViewData(deviceId, batchIndex)` | 跳转到对应设备的 `DataView` 页面查看原始数据 |

**调用 API**

```javascript
import { getHistoryAlarmList, updateAlarmStatus, deleteAlarm } from '@/api/alarms';
import { getDevices } from '@/api/devices';
```

---

### 3.2 Dashboard.vue

**2026-10-21 生命周期与刷新约定**：卸载钩子在 setup 同步注册，退出时取消订阅、60 秒轮询和 resize 监听并销毁图表；等待请求/nextTick 期间退出，不再初始化资源。刷新后按 `deviceId` 重新绑定选中设备，仪表盘不再引用旧对象。状态 `critical` 与原有 `fault` 均显示为故障并纳入故障计数。

`loadData()` 将首次加载、上线/离线推送和轮询串行执行；请求期间的事件合并为一次后续查询。若当前请求失败但已有待刷新事件，记录错误并继续查询；没有后续事件时向调用方抛出错误并释放刷新状态。卸载后丢弃响应和待刷新事件。

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/views/Dashboard.vue` |
| **用途** | 系统总览面板，展示设备在线状态、健康度仪表盘、告警统计饼图 |

**关键状态**

| 状态名 | 类型 | 说明 |
|--------|------|------|
| `devices` | `Array` | 设备列表及状态 |
| `selectedDevice` | `object \| null` | 当前选中的设备 |
| `alarmStats` | `object` | 告警统计数据（各级别数量） |
| `gaugeChart` | `ECharts Instance` | 健康度仪表盘实例 |
| `pieChart` | `ECharts Instance` | 告警分布饼图实例 |

**关键方法**

| 方法名 | 说明 |
|--------|------|
| `loadData()` | 串行加载设备总览与告警统计，合并在途刷新；返回整轮刷新 Promise |
| `fetchDashboardData()` | 执行一次总览查询并更新设备、统计和当前选中对象 |
| `selectDevice(device)` | 选中设备并更新仪表盘数据 |
| `initGaugeChart()` | 初始化健康度仪表盘 |
| `initPieChart()` | 初始化告警饼图 |

**调用 API**

```javascript
import { getDeviceInfo } from '@/api';
```

**WebSocket 事件**

| 事件名 | 说明 |
|--------|------|
| `device_online` | 设备上线时刷新列表 |
| `device_offline` | 设备下线时刷新列表 |

---

### 3.3 DataView.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/views/DataView.vue` |
| **用途** | 最核心的数据分析页面，支持时域/频域/时频/包络/阶次/倒谱/齿轮/全分析等多维度查看与诊断 |

**关键状态**

| 状态名 | 类型 | 说明 |
|--------|------|------|
| `loading` | `boolean` | 全局加载状态 |
| `selectedDevice` | `string` | 当前选中设备 ID |
| `selectedBatch` | `number` | 当前选中批次号 |
| `selectedChannel` | `number` | 当前选中通道号（1/2/3...） |
| `maxFreq` | `number` | 频谱显示最大频率 |
| `enableDetrend` | `boolean` | 是否去趋势 |
| `denoiseMethod` | `string` | 去噪方式（`none` / `wavelet` / `vmd` / `med`） |

**关键方法**

| 方法名 | 说明 |
|--------|------|
| `loadAllDevices()` | 加载所有设备及批次列表 |
| `selectBatch(batchIndex)` | 切换批次并加载时域数据 |
| `loadTimeDomain()` | 加载时域波形 |
| `computeFFT()` | 计算并展示 FFT 频谱 |
| `computeSTFT()` | 计算并展示 STFT 时频图 |
| `computeEnvelope()` | 计算并展示包络谱 |
| `computeOrder()` | 计算并展示阶次谱 |
| `computeGear()` | 计算并展示齿轮诊断指标 |
| `computeFullAnalysis()` | 执行全算法分析 |
| `computeStats()` | 计算并展示统计指标 |
| `onReanalyze()` | 无请求体，对当前批次发起原批重新诊断 |
| `openReanalyzeDialog()` / `submitReanalyzeSelection()` | 在现有页面选择 DC24 原件时间/样本范围及通道，创建并切换到新特殊批次 |
| `onReanalyzeAll()` | 对当前设备全部批次重新诊断 |
| `onDeleteBatch()` | 删除当前批次 |
| `gotoResearchDiagnosis()` | 跳转到研究级诊断页面 |

**调用 API**

```javascript
import {
  getDeviceBatches,
  getChannelData,
  getChannelFFT,
  getChannelSTFT,
  getChannelEnvelope,
  getChannelGear,
  getChannelAnalyze,
  getChannelFullAnalysis,
  getChannelDiagnosis,
  getChannelOrder,
  getChannelCepstrum,
  getChannelStats,
  deleteBatch,
  deleteSpecialBatches,
  exportChannelCSV
} from '@/api/data';
import {
  getChannelAnalyze,
  getChannelFullAnalysis,
  getChannelDiagnosis,
  updateBatchDiagnosis,
  reanalyzeBatch,
  reanalyzeAllDevice
} from '@/api/diagnosis';
```

---

### 3.4 Login.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/views/Login.vue` |
| **用途** | 系统登录页，输入密码获取 JWT Token |

**关键状态**

| 状态名 | 类型 | 说明 |
|--------|------|------|
| `form.password` | `string` | 用户输入的密码 |
| `loading` | `boolean` | 登录请求中状态 |

**关键方法**

| 方法名 | 说明 |
|--------|------|
| `handleLogin()` | 调用登录 API，成功后保存 `token` 并跳转首页 |

**调用 API**

```javascript
import { login } from '@/api/auth';
```

---

### 3.5 Logs.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/views/Logs.vue` |
| **用途** | 系统日志实时查看，支持定时轮询刷新 |

**关键状态**

| 状态名 | 类型 | 说明 |
|--------|------|------|
| `logs` | `Array<string>` | 日志行数组 |
| `error` | `string \| null` | 加载错误信息 |
| `loading` | `boolean` | 加载状态 |
| `lines` | `number` | 每次拉取的日志行数 |
| `timer` | `number \| null` | 5 秒轮询定时器 ID |

**关键方法**

| 方法名 | 说明 |
|--------|------|
| `fetchLogs()` | 拉取最新系统日志并更新列表 |

**调用 API**

```javascript
import { getSystemLogs } from '@/api/system';
```

---

### 3.6 Monitor.vue

**2026-10-21 请求调度**：WebSocket 只响应当前设备的事件，将 100 ms 内的连续事件合并；同一页面最多一个监测刷新请求在途，在途事件保留一次后续刷新。`refreshLatestData(preferSpecial=false)` 供初始化、设备切换和采集完成复用，后续刷新保留特殊采集优先请求。切换设备后丢弃旧设备响应，通道数减少时重置无效通道选择，空数据清空图表。卸载取消待执行定时器。

**请求采集**：采集选择与运行参数中的监测设备选择独立。只向真实 DC24 边端提交任务；历史/模拟设备仍可监测但不能从此处提交。采样率只使用所选边端上报的档位，优先设备配置中的有效值，否则由用户选定；已有设备沿用配置时长，无需填写目录或先开启示波。

**采集轮询**：显示任务快照中的等待、配置、采集、上传、处理与终态；采集阶段仅按实际样本数显示百分比。串行查询直到任务终态或离开页面；查询失联时明确提示状态暂不可用，不误报任务失败。完成后切换到采集设备并优先加载特殊批次。

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/views/Monitor.vue` |
| **用途** | 实时振动监控页面，支持手动采集任务、实时波形/频谱展示 |

**关键状态**

| 状态名 | 类型 | 说明 |
|--------|------|------|
| `activeChannel` | `number` | 当前活动通道 |
| `channels` | `Array` | 通道列表 |
| `params` | `object` | 显示参数配置 |
| `timeDomainChart` | `ECharts Instance` | 时域波形图实例 |
| `frequencyChart` | `ECharts Instance` | 频谱图实例 |
| `isCollecting` | `boolean` | 是否正在采集 |
| `collectionStatus` | `string` | 采集任务状态文本 |
| `collectionProgress` | `number` | 采集进度百分比 |

**关键方法**

| 方法名 | 说明 |
|--------|------|
| `reloadCollectAgents()` | 重新查询真实边端及其在线状态、支持的档位 |
| `requestCollect()` | 发起远程采集，并按任务 ID 串行查询状态 |
| `loadLatestData()` | 加载最新实时振动数据 |
| `updateCharts()` | 更新时域和频谱图表 |
| `initCharts()` | 挂载后先创建时域和频谱实例，再加载设备和波形数据 |
| `setupWebSocket()` | 注册具名推送回调；离开页面时移除订阅并关闭连接 |
| `handleResize()` | 调整图表尺寸；随页面挂载注册、卸载移除 |

**生命周期约定（2026-10-19 修复）**：首次进入和路由返回均先初始化图表，再请求数据并绘制默认通道，无需手动切换通道。`onUnmounted` 在 setup 阶段同步注册，清理采集轮询、WebSocket 订阅、图表实例及 resize 监听；异步初始化和波形请求在页面卸载后不再继续建立连接或绘图。波形读取云端数据库中的已有记录，显示波形不代表本机边端正在采集。

**WebSocket 工具约定（2026-10-21）**：`utils/websocket.js` 的 `connect()` 对 OPEN/CONNECTING 均幂等；旧连接的迟到回调不影响新连接。重连定时器和心跳各最多一个，主动 close 禁止安排重连；`on/off` 的现有接口保持兼容。

**调用 API**

```javascript
import { getRealtimeVibrationData } from '@/api/monitor';
import { getAcquisitionAgents, createRemoteRecording, getAcquisition } from '@/api/acquisition';
import { getDevices } from '@/api/devices';
```

**WebSocket 事件**

| 事件名 | 说明 |
|--------|------|
| `sensor_update` | 收到新的传感器数据，更新图表 |
| `diagnosis_update` | 收到新的诊断结果，更新状态展示 |

---

### 3.7 ResearchDiagnosis.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/views/ResearchDiagnosis.vue` |
| **用途** | 研究级诊断页面，支持单方法分析、多方法集成分析（profile 模式） |

**关键状态**

| 状态名 | 类型 | 说明 |
|--------|------|------|
| `devices` | `Array` | 设备列表（含批次） |
| `selectedDeviceId` | `string` | 选中设备 ID |
| `selectedBatchIndex` | `number` | 选中批次号 |
| `selectedChannel` | `number` | 选中通道号 |
| `runMode` | `string` | 运行模式（`single` 单方法 / `profile` 集成分析） |
| `selectedMethod` | `string` | 单方法模式下选中的分析方法 |
| `denoise` | `string` | 去噪方式 |
| `profile` | `string` | 集成分析配置名 |

**关键方法**

| 方法名 | 说明 |
|--------|------|
| `loadDevices()` | 加载所有设备及批次 |
| `loadMethodInfo()` | 加载可用分析方法列表 |
| `runAnalysis()` | 根据 `runMode` 执行单方法分析或集成分析 |

**调用 API**

```javascript
import {
  getAllDeviceData
} from '@/api/data';
import {
  getMethodInfo,
  getChannelMethodAnalysis,
  getChannelResearchAnalysis
} from '@/api/diagnosis';
```

---

### 3.8 Settings.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/views/Settings.vue` |
| **用途** | 系统设置页，管理设备配置、机械参数、告警阈值，支持批量配置 |

**关键状态**

| 状态名 | 类型 | 说明 |
|--------|------|------|
| `deviceList` | `Array` | 设备下拉列表 |
| `form` | `object` | 当前设备的表单数据（配置项） |
| `thresholds` | `object` | 当前设备的告警阈值 |
| `activeMechanicalChannel` | `number` | 当前正在编辑机械参数的通道 |

**关键方法**

| 方法名 | 说明 |
|--------|------|
| `loadDevices()` | 加载设备列表 |
| `onDeviceChange(deviceId)` | 切换设备时加载其配置与阈值 |
| `onSaveEdgeConfig()` | 保存边端/设备基础配置 |
| `onSaveMechanical()` | 保存机械参数（轴承/齿轮参数） |
| `onSaveThresholds()` | 保存告警阈值 |

**调用 API**

```javascript
import {
  getDevices,
  getDeviceConfig,
  updateDeviceConfig,
  updateBatchDeviceConfig,
  getAlarmThresholds,
  updateAlarmThresholds
} from '@/api/devices';
```

---

### 3.9 Acquisition.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/views/Acquisition.vue` |
| **用途** | DC24 实时示波与采集:选择现场边端与采样率开始示波,按启用通道显示波形/频谱/RMS/包络,随时开始/停止原始数据保存；从 capabilities 动态生成显示与诊断通道控件，至少一路并随保存任务提交，原始帧仍保存四路 |

**实时窗口数据流（2026-11-08,issue #51）**：会话激活时经 `utils/websocket.js::createWebSocketClient` 订阅 `WS /ws/acquisition/sessions/{id}/view`;连接建立即发送当前分析选项(显示开关/时间窗/包络带),`view` 推送驱动 ECharts 绘制,`session` 推送更新会话状态;WS 未连上时回退 `api/acquisition.js::getLiveView` REST 轮询,断线由客户端指数退避重连,会话停止/404 恢复/页面卸载时关闭订阅。

**调用 API**：`api/acquisition.js` 全部函数(见 2.10 节)。

---

## 4. Components 通用组件

> 2026-11-08 起组件目录分两层：`src/components/` 通用组件（本节）与 `src/components/<view>/` 页面专属子组件（dashboard/、monitor/、settings/、research/、dataview/ 下各节，Props/Emits 见源码头部 defineProps/defineEmits/defineModel 声明）。

> 所有通用组件位于 `src/components/` 目录下，供多个页面复用。

### 4.1 Layout.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/components/Layout.vue` |
| **用途** | 系统整体布局，包含侧边导航栏、顶部栏、内容区插槽 |

**Props**

| 属性名 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| （无显著对外 Props） | — | — | 主要通过路由和内部状态管理导航 |

**Emits**

| 事件名 | 说明 |
|--------|------|
| （无显著对外 Emits） | — |

**关键方法**

| 方法名 | 说明 |
|--------|------|
| `handleMenuSelect(index)` | 菜单选中切换路由 |
| `handleLogout()` | 退出登录，清除 Token 并跳转登录页 |

---

### 4.2 VibrationChart.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/components/VibrationChart.vue` |
| **用途** | 基于 ECharts 的振动数据图表封装，统一处理图表初始化与自适应 |

**Props**

| 属性名 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| `option` | `object` | `{}` | ECharts 配置项对象 |
| `height` | `string \| number` | `'300px'` | 图表容器高度 |

**Emits**

| 事件名 | 说明 |
|--------|------|
| （通常不对外触发事件） | — |

---

### 4.3 DiagnosisDetail.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/components/DiagnosisDetail.vue` |
| **用途** | 诊断结果明细展示，包括阶次分析、转频、健康度、故障概率、轴承包络评估与 SC/SCoh 专属指标 |

**Props**

| 属性名 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| `orderAnalysis` | `object \| null` | `null` | 阶次/包络/频谱分析明细对象 |
| `rotFreq` | `number \| null` | `null` | 估计转频（Hz） |
| `rotRpm` | `number \| null` | `null` | 估计转速（RPM） |

**数据读取约定**：完整结果先由 getDiagnosisView/DiagnosisCoverage 显示诊断及覆盖；轴承原始指标来自 evaluation.indicators，以 evaluation_kind 区分 SC。频率、snr、score 和 coherence_background_ratio 保持原单位。齿轮/行星指标只作原始明细，不在组件重新判诊断或健康分。

**Emits**

| 事件名 | 说明 |
|--------|------|
| （通常纯展示组件） | — |

**内部方法**

| 方法名 | 说明 |
|--------|------|
| `faultLabelText` | 故障类型中文标签映射 |
| `statusTagType` | 状态转 Element Plus 标签类型 |
| `scoreClass` | 健康度分数 CSS 类名映射 |
| `statusText` | 状态文本映射（含空值保护） |
| `fmtVal` | 数值格式化（保留小数 + 空值显示 `-`） |

---

### 4.4 DetailHeader.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/components/DetailHeader.vue` |
| **用途** | 数据详情页头部工具栏，包含设备/批次/通道选择器、操作按钮 |

**Props**

| 属性名 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| （大量 Props，典型如下） | — | — | — |
| `devices` | `Array` | `[]` | 设备列表 |
| `selectedDevice` | `string` | `''` | 当前选中设备 |
| `batches` | `Array` | `[]` | 批次列表 |
| `selectedBatch` | `number` | `null` | 当前选中批次 |
| `channels` | `Array` | `[]` | 通道列表 |
| `selectedChannel` | `number` | `1` | 当前选中通道 |
| `loading` | `boolean` | `false` | 加载状态 |

**Emits**

| 事件名 | 说明 |
|--------|------|
| `update:selectedDevice` | 设备切换 |
| `update:selectedBatch` | 批次切换 |
| `update:selectedChannel` | 通道切换 |
| `reanalyze` | 点击原批重新诊断按钮 |
| `reanalyze-selection` | 点击 DC24 文件批次的选段重诊按钮 |
| `reanalyzeAll` | 点击全部重新诊断按钮 |
| `deleteBatch` | 点击删除批次按钮 |
| `exportCsv` | 点击导出 CSV 按钮 |

---

### 4.5 DeviceTable.vue

| 属性 | 说明 |
|------|------|
| **文件路径** | `src/components/DeviceTable.vue` |
| **用途** | 设备批次数据表格展示，支持加载状态 |

**Props**

| 属性名 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| `data` | `Array` | `[]` | 表格数据（批次列表） |
| `loading` | `boolean` | `false` | 表格加载状态 |

**Emits**

| 事件名 | 说明 |
|--------|------|
| `rowClick` | 点击某一行时触发，通常携带批次信息 |
| `batchSelect` | 选中某个批次 |

---

## 5. WebSocket 事件汇总

前端通过 WebSocket 与后端建立长连接，监听以下事件实现实时推送：

| 事件名 | 来源页面 | 说明 |
|--------|----------|------|
| `device_online` | `Dashboard.vue` | 设备上线通知，刷新设备列表 |
| `device_offline` | `Dashboard.vue` | 设备离线通知，刷新设备列表 |
| `sensor_update` | `Monitor.vue` | 实时传感器数据更新，驱动图表刷新 |
| `diagnosis_update` | `Monitor.vue` | 实时诊断结果更新，展示最新健康状态 |

> **注意**：WebSocket 连接通常在 `app/main.py` 的 `/ws` 端点建立，前端通过原生 `WebSocket` 或封装库进行订阅。

---

> **文档结束**。如有接口变更，请务必同步更新本文件，保持与代码的一致性。

---

## 6. Composables 组合式函数（2026-11 拆分）

> 五大视图的业务逻辑层，位于 `src/composables/`。均在视图 `setup` 中调用一次，内部注册生命周期钩子（挂载加载/卸载清理），返回响应式状态与方法；模块级具名导出为跨组件共享的常量与工具。

| 文件 | 服务视图 | 返回内容(概要) | 模块级导出 |
|------|---------|---------------|-----------|
| `useDashboard.js` | `Dashboard.vue` | 串行刷新、选择与图表，读取完整 Domain；不补默认分或部件偏移 | 诊断展示统一使用 getDiagnosisView |
| `useMonitor.js` | `Monitor.vue` | `channels/params/sensors/devices`、真实边端与采样率选择、`requestCollect()`、任务状态、`onMonitorDeviceChange()`、图表 ref | — |
| `useSettings.js` | `Settings.vue` | `form/channelNames/thresholds/thresholdEnabled`、三级加载、`onSaveEdgeConfig/onSaveMechanical/onSaveThresholds/onSyncMechanical`、`intervalValue/intervalUnit` 与 `computedSeconds` | `unitOptions`(采集间隔单位)、`thresholdItems`(阈值指标定义) |
| `useResearchDiagnosis.js` | `ResearchDiagnosis.vue` | 三模式运行/组合 POST/顶层局部结果；规范 Evidence 汇总，研究不投票 | runModeOptions；原始格式在 researchDisplay，诊断统一 getDiagnosisView |
| `useDataView.js` | `DataView.vue` | 设备批次表格数据与实际 channels 选择、时域自动加载、FFT/STFT/结构化包络谱/阶次/倒谱/统计/齿轮 `computeX/clearX`、轴承与齿轮特征频率标注、综合/策略诊断、删除/原批复跑/文件选段重诊/导出、路由联动 | `dc24ChannelOptions`、`bearingMethodLabel`、`statsGroups`、`statsDisplay`(预留) |

**配套子组件目录**：`src/components/dashboard/`(SummaryCards、DeviceCardList)、`src/components/monitor/`(SensorStatusCard、RunParamsCard、CollectionProgress)、`src/components/settings/`(EdgeConfigCard、MechanicalParamsCard、ThresholdsCard、ConfigNotesCard)、`src/components/research/`(ResearchToolbar、SingleResultPanels、EnsembleResultPanels)、`src/components/dataview/`(StatsSection、FftEnvelopeSection、GearSection、ComprehensiveSection、OrderSection、CepstrumSection、StftSection、DiagnosisDetailSection)。

**适配点**：FftEnvelopeSection/Comprehensive/详情/研究单方法以 bearingDiagnosis 只读派生指标；诊断文字、颜色、分数及 coverage 统一由 getDiagnosisView/DiagnosisCoverage 展示。EnsembleResultPanels 读 Evidence、依赖融合与扣分，不再读 strongest_score 投票协议。纯 bearingMethodLabel 位于工具模块，展示组件不因取方法名间接加载浏览器请求客户端。

**回归测试约定**：`tests/dashboard_lifecycle.test.cjs`、`tests/monitor_lifecycle.test.cjs` 在同一 VM 上下文装载 composable 源码并以空壳桩替换子组件标识符,断言语义与拆分前一致;修改 composable 时两套测试必须保持全绿。`tests/bearing_contract.test.cjs` 直接验证结构化包络图 option、轴承/SC/齿轮标注与汇总，并通过 SFC 编译后的 `setup` 验证 `DiagnosisDetail` 和 `SingleResultPanels` 的派生数据；修改轴承响应读取逻辑后必须运行该测试及完整 `node --test tests/*.test.cjs`。

## 神经网络附加快照

既有getChannelDiagnosis与reanalyzeBatch结果包含可选neural_prediction；组件只显示实际返回结果，字段语义见[后端API](../api/backend_api.md)。未新增独立推理端点。

### 方法评估与校准原始读数

`getChannelFullAnalysis` 传递 `denoise` 和可选 `rot_freq_hz`，与后端完整分析接口保持一致。方法级、齿轮级和汇总页面使用 `evaluation.indicators` 读取当前阈值证据；校准前指标只从 `calibration.original_indicators` 读取并单独标注。

批次校准显示使用 `getChannelDiagnosis(device,batch,0,{denoise_method:"none"})`，独立于当前通道缓存。channel=0 响应中的 `record_calibration` 只解释批次 gear 结论，各通道明细仍使用真实通道号。
