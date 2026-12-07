# 前端服务层与工具函数接口文档

> **文档用途**：完整记录前端 `stores/`、`utils/` 和 `components/` 目录下的所有模块接口，便于 AI Agent 快速定位和修改代码。
> **维护要求**：新增、修改或删除任何公共函数/组件时，必须同步更新本文档。

---

## 目录

1. [状态管理 (Stores)](#1-状态管理-stores)
0. [组合式函数 (Composables)](#0-组合式函数-composables)
2. [工具函数 (Utils)](#2-工具函数-utils)
3. [通用组件 (Components)](#3-通用组件-components)
4. [路由配置](#4-路由配置)

---

## 0. 组合式函数 (Composables)

> 2026-11-08（issue #50）五大视图拆分引入,位于 `src/composables/`,详细返回值与配套子组件见 `docs/frontend/frontend_api.md` 第 6 节。

| 文件 | 服务视图 | 职责 |
|------|---------|------|
| `useDashboard.js` | Dashboard | 总览拉取(推送/轮询共享串行刷新)、状态统计、仪表盘/饼图 |
| `useMonitor.js` | Monitor | 最新数据拉取、传感器状态、真实边端与采样率选择、远程采集任务提交与状态轮询、时域/频域图 |
| `useSettings.js` | Settings | 实际设备/配置/阈值加载与保存、YAML 来源选择与合并字段预览、通道轴速比显示、仅轴承几何同步、元数据保留与切源隔离 |
| `useResearchDiagnosis.js` | ResearchDiagnosis | 按批次真实通道选择、三模式分析与独立神经识别、实际机械配置展示、电机参考转频与轴速倍率、路由联动及丢弃过期结果 |
| `useDataView.js` | DataView | 按实际 channels 选择批次通道、七类频谱按需计算、结构化包络图、轴承/齿轮特征频率标注、删除/原批复跑/文件选段重诊 |

高级诊断 `currentMechanics/currentSpeedRatio` 来自设备配置接口的 `resolved_channels`，`currentChannels` 优先采用批次 `channels`，不以固定三路或四路代替实存通道。`ResearchToolbar` 接收 `neuralMethodGroup/currentSpeedRatio`，已知输入为电机参考 Hz；`SingleResultPanels` 的 neural 分支复用真实神经识别组件。`EnsembleResultPanels` 保留不可评估状态，并展开后端规则的 metric/field/value/direction/threshold。

---

## 1. 状态管理 (Stores)

> 使用 Pinia 进行状态管理，所有 Store 位于 `src/stores/` 目录下。

### 1.1 用户状态 (`userStore.js`)

**文件路径**：`src/stores/userStore.js`

| 属性/方法 | 类型 | 说明 |
|-----------|------|------|
| `state.token` | `string \| null` | JWT Token |
| `state.isLoggedIn` | `computed` | 是否已登录 |
| `login(token)` | `Action` | 保存 Token 到 localStorage 和 state |
| `logout()` | `Action` | 清除 Token 和状态 |
| `initToken()` | `Action` | 从 localStorage 初始化 Token |

### 1.2 设备状态 (`deviceStore.js`)

**文件路径**：`src/stores/deviceStore.js`

| 属性/方法 | 类型 | 说明 |
|-----------|------|------|
| `state.devices` | `Array` | 设备列表 |
| `state.selectedDevice` | `object \| null` | 当前选中设备 |
| `state.batches` | `Array` | 当前设备的批次列表 |
| `state.selectedBatch` | `number \| null` | 当前选中批次号 |
| `state.selectedChannel` | `number` | 当前选中通道号（默认 1） |
| `setDevices(devices)` | `Action` | 更新设备列表 |
| `selectDevice(device)` | `Action` | 选中设备 |
| `setBatches(batches)` | `Action` | 更新批次列表 |
| `selectBatch(batchIndex)` | `Action` | 选中批次 |
| `setChannel(channel)` | `Action` | 切换通道 |

### 1.3 Store 入口 (`index.js`)

**文件路径**：`src/stores/index.js`

```javascript
// 使用方式
import { useUserStore, useDeviceStore } from '@/stores';

const userStore = useUserStore();
const deviceStore = useDeviceStore();
```

---

## 2. 工具函数 (Utils)

### 2.1 Axios 请求封装 (`request.js`)

**文件路径**：`src/utils/request.js`

| 配置/拦截器 | 说明 |
|-------------|------|
| `baseURL` | 动态获取当前 host（开发环境通过 Vite 代理） |
| 请求拦截器 | 云端从 `localStorage` 读取 `token` 并注入 Bearer；本地部署不携带 Token |
| 响应拦截器 | `code !== 200` 抛错；云端 `401` 清除 Token 并跳转登录页，本地部署不跳转 |

```javascript
// 使用方式
import request from '@/utils/request';

request.get('/api/dashboard/').then(res => { ... });
request.post('/api/auth/login', { password: 'xxx' }).then(res => { ... });
```

### 2.2 WebSocket 工具 (`websocket.js`)

**文件路径**：`src/utils/websocket.js`

带断线自动重连(指数退避,最大 30s,最多 20 次)与 30s 心跳(ping/pong)的 WebSocket 客户端。云端连接从 `localStorage` 读取 Token 查询参数；本地部署忽略旧 Token，使用后端允许空令牌的本机 WS 入口。

| 导出 | 类型 | 说明 |
|------|------|------|
| `getWebSocketClient()` | `() -> WebSocketClient` | 单例客户端,固定端点 `/ws/monitor`(Dashboard/Monitor 使用) |
| `createWebSocketClient(path)` | `(path: string) -> WebSocketClient` | 按端点新建独立客户端(2026-11 新增,Acquisition 实时窗口使用);连接/心跳/重连逻辑与单例一致,生命周期由调用方管理 |

**实例方法**:`connect()`(幂等,OPEN/CONNECTING 期间不重复建连)、`close()`(主动关闭,阻止后续重连)、`send(data)`(对象自动 JSON 序列化)、`on(event, cb)`(返回解绑函数)、`off(event, cb)`。

**事件**:连接层 `open`/`close`/`error`/`max_retries`;消息层按服务端 `type` 字段分发(如 `sensor_update`、`device_online`、`view`、`session`、`pong`);非 JSON 消息进 `message`。

```javascript
import { getWebSocketClient, createWebSocketClient } from '@/utils/websocket';

const monitor = getWebSocketClient();
monitor.connect();
monitor.on('device_online', (data) => { console.log('设备上线:', data); });

const view = createWebSocketClient(`/ws/acquisition/sessions/${id}/view`);
view.on('view', (data) => render(data));
view.connect();
```

### 2.3 后端交互工具 (`backend.js`)

**文件路径**：`src/utils/backend.js`

| 函数 | 签名 | 说明 |
|------|------|------|
| `getBaseUrl` | `getBaseUrl() -> string` | 获取后端基础 URL |
| `buildUrl` | `buildUrl(path: string, params?: object) -> string` | 构建完整 URL（带查询参数） |
| `getApiBaseURL` | `getApiBaseURL() -> string` | 获取 API 基础 URL（优先使用配置/存储的值，其次自动判断同源，最后回退到默认地址） |
| `getWebSocketURL` | `getWebSocketURL(path?: string) -> string` | 获取 WebSocket 完整 URL（自动拼接 `ws://`/`wss://` 协议） |
| `isLocalDeployment` | `isLocalDeployment() -> boolean` | 仅当后端向页面注入 `window.__DEPLOYMENT_MODE__ === 'local'` 时为真；未注入按云端处理 |

### 2.4 常量定义 (`constants.js`)

**文件路径**：`src/utils/constants.js`

| 常量 | 类型 | 说明 |
|------|------|------|
| `DEVICE_STATUS_MAP` | `object` | 设备状态映射（normal/warning/critical → 中文） |
| `FAULT_TYPE_MAP` | `object` | 故障类型映射 |
| `ALARM_LEVEL_MAP` | `object` | 告警级别映射 |
| `DENOISE_METHODS` | `Array` | 可用去噪方法列表 |
| `BEARING_METHODS` | `Array` | 可用轴承分析方法列表 |
| `GEAR_METHODS` | `Array` | 可用齿轮分析方法列表 |
| `HEALTH_THRESHOLD_WARNING` | `number` | `60` — 健康度预警阈值 |
| `HEALTH_THRESHOLD_NORMAL` | `number` | `80` — 健康度正常阈值 |
| `DEFAULT_SAMPLE_RATE` | `number` | `25600` — 默认采样率 Hz |
| `DEFAULT_DURATION` | `number` | `10` — 默认采集时长秒 |
| `COLORS` | `object` | Element Plus 主题色常量 `{primary, success, warning, danger, info}` |
| `DEFAULT_CHANNEL_NAMES` | `object` | 默认通道名称映射 `{1: '通道1-轴承附近', 2: '通道2-驱动端', 3: '通道3-风扇端'}` |

### 2.5 格式化工具 (`format.js`)

**文件路径**：`src/utils/format.js`

| 函数 | 签名 | 说明 |
|------|------|------|
| `formatDateTime` | `formatDateTime(dt: string \| Date) -> string` | 格式化完整日期时间（`YYYY-MM-DD HH:mm:ss`） |
| `formatTime` | `formatTime(dt: string \| Date) -> string` | 格式化短日期时间（`MM-DD HH:mm`） |
| `formatNumber` | `formatNumber(num: number, decimals: number = 2) -> string` | 格式化数字 |
| `formatPercent` | `formatPercent(value: number, digits: number = 0) -> string` | 格式化为百分比（如 `85%`） |
| `formatHealthScore` | `formatHealthScore(score: number) -> string` | 格式化健康度（带状态颜色） |
| `formatFileSize` | `formatFileSize(bytes: number) -> string` | 格式化文件大小 |

### 2.6 数学计算工具 (`math.js`)

**文件路径**：`src/utils/math.js`

| 函数 | 签名 | 说明 |
|------|------|------|
| `linearInterpolate` | `linearInterpolate(x: number, x0: number, x1: number, y0: number, y1: number) -> number` | 线性插值 |
| `clamp` | `clamp(value: number, min: number, max: number) -> number` | 限制值范围 |
| `calcRms` | `calcRms(arr: number[]) -> number` | 计算数组 RMS 均方根值 |
| `calcPeak` | `calcPeak(arr: number[]) -> number` | 计算数组峰值（最大绝对值） |

### 2.7 唯一诊断展示 (`diagnosisStatus.js`)

`getDiagnosisView` 接收完整 Domain 对象，返回 label/text/tone/icon/tagType/alertType/scoreText/color，供文字、标签、提示和 ECharts 共用。只有明确 evaluated + normal/warning/fault 且健康分为有限数字 0–100 才显示正常/预警/故障；不从分数分档推导结论。null、缺失、非法值、未来枚举、旧 status 字符串均中性 info，scoreText=`-`。合法 indeterminate/not_evaluable + unknown/null 分别显示不可判定/不可评估。

局部 Evaluation 有 object_id 且不含 health_score 时，允许按合法两维结论着色，分数仍为 `-`，不借父对象评分。`DiagnosisCoverage.vue` 展示 partial 提示与每个局部对象状态/reason；未知局部不被总体颜色掩盖。设备在线/离线、采集任务和告警处理状态单独解释，不进入此诊断 adapter。

旧 `utils/status.js` 与 Dashboard getStatus/getHealth 映射已删除。Dashboard 卡/仪表、Monitor 传感器、DataView 头/表/告警/谱、详情/综合/齿轮、Research 都消费完整对象；不补默认 87 分、不按部件偏移造分、不以 RMS 或旧概率判健康。

### 2.8 轴承诊断结果适配 (`bearingDiagnosis.js`)

**文件路径**：`src/utils/bearingDiagnosis.js`

只处理轴承新响应契约，不得用于齿轮；齿轮仍直接读取 `fault_indicators`。所有函数均为无副作用只读派生，缺失对象按空指标处理。

| 函数 | 签名 | 说明 |
|------|------|------|
| `bearingEvaluationIndicators` | `(result: object \| null) -> object` | `evaluation_kind` 非 `sc_scoh` 时读取 `evaluation.indicators`，不回退旧顶层 |
| `scScohIndicators` | `(result: object \| null) -> object` | `evaluation_kind=sc_scoh` 时读取同一规范 `evaluation.indicators` |
| `bearingEvaluationEntries` | `(result) -> Array<{key,name,info,source}>` | 包络评估指标条目，`source=evaluation` |
| `scScohEntries` | `(result) -> Array<{key,name,info,source}>` | SC/SCoh 指标条目，`source=sc_scoh` |
| `bearingIndicatorEntries` | `(result) -> Array` | 按包络评估、SC/SCoh 顺序合并条目，key 带来源前缀避免冲突 |
| `significantBearingFaults` | `(result) -> Array` | 汇总 `significant/critical`；真实 `snr`、一般 `score`、循环相干背景比各自保留，不混称 SNR |
| `bearingFrequencyAnnotations` | `(result) -> Array` | 从 `detected_hz ?? theory_hz ?? frequency_hz` 生成图表标注，区分 `bearing` 与 `bearing_sc_scoh` |
| `indicatorDisplayValue` | `(info: object) -> number \| string` | 依次选择 `value/snr/scoh_peak/detected_hz`，空值返回 `-` |

**状态读取**：业务对象的 `evaluation.evaluation_status` 与顶层完整 Domain 分开，原始算法指标仍可有数学 status。诊断颜色/分数统一交 getDiagnosisView，不读旧 strongest_score 投票协议；真实峰背景比、一般指标分与循环相干背景比分别展示。

`bearingReasonText` 将稳定梳状先验、缺 MCKD 目标/周期、数值解卷积失败、零能量、无冲击频带与变速限制显示为可读原因。实际回退 MED 显示请求方法和回退原因；SC 无普通包络谱时不创建伪空谱。TEO 最终包络谱单位为输入单位平方，单位标签读取响应。分解质量不足不得渲染为成功去噪或健康。

---

## 3. 通用组件 (Components)

### 行星对象结果与机械表单

`utils/errorMessage.js::formatErrorMessage` 是公共错误显示边界。request 拦截器、DataView 与研究页共同使用：HTTP 422 的去噪对象显示实际方法和 reason，参数校验数组合并 msg，既有字符串与网络 message 继续可读；原错误仍向调用方抛出。不把 detail 对象直接交给消息组件，也不替换成成功原信号。

`PlanetaryResult.vue` 在研究单方法、集成、DataView 综合与诊断详情复用。原始指标/参考轴/候选事件/原因只读派生，SER 标行星架间隔。计算态在 analysis，完整 Domain 交统一 adapter；无基线不可评估/unknown，空值为 `-`。矩和候选峰不直接命名损伤，TSA residual 无峰不排除同步损伤。

### 研究组合与汇总

`CompositeResult.vue/compositeResearch.js` 显示真实阶段、近似/失败、AM 输入单位、FM Hz、MSB 四阶单位、中心/收敛/ICA 秩/CVS 圈与覆盖；固定研究限定提示，不生成健康分或投票。`buildCompositeRequest` 将显式恒转频与实际 CVS 对齐 JSON 送专用 POST。

Research 的单方法/all/ensemble 结果直接读顶层完整 Domain；局部结果也在顶层，不读 `.diagnosis`。`EnsembleResultPanels` 展示 evaluations/Evidence、依赖组、normal/anomaly/ignorance 支持、冲突、deductions 与 coverage，不读取旧 votes/best/confidence/probability。`researchDisplay.js` 的原始指标状态与数值格式仅用于指标，不是第二个诊断结论映射。

`mechanicalGearForm/mechanicalGearPayload` 在设置流程保存结构类型与完整行星配置：sun/ring/planet/planet_count、reference_axis、fixed_member。缺失项保留空值等待用户配置，不默认太阳轴或固定齿圈；当前唯一支持的固定构件是 ring。定轴提交 input/output，行星提交完整模型；服务端继续做合法几何与物理前提门控。

### 3.1 Layout.vue

**文件路径**：`src/components/Layout.vue`

| 属性 | 类型 | 说明 |
|------|------|------|
| **用途** | — | 系统整体布局（侧边导航、顶部栏、内容区） |

**关键方法**：

| 方法 | 说明 |
|------|------|
| `handleMenuSelect(index)` | 菜单选中切换路由 |
| `handleLogout()` | 退出登录 |

---

### 3.2 DiagnosisDetail.vue

**文件路径**：`src/components/DiagnosisDetail.vue`

| 属性 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `orderAnalysis` | `object \| null` | `null` | 阶次/包络/频谱分析明细 |
| `rotFreq` | `number \| null` | `null` | 估计转频（Hz） |
| `rotRpm` | `number \| null` | `null` | 估计转速（RPM） |

**用途**：诊断结果明细展示（健康度、故障概率、阶次分析、轴承包络评估、SC/SCoh 专属指标）

**数据读取**：轴承指标统一来自 `bearing.evaluation.indicators`；SC/SCoh 通过 `evaluation_kind` 分组并保存循环频率与相干背景比。定轴可读规范评估兼容视图，行星复用 `PlanetaryResult`。`indeterminate/not_evaluable`、空健康分与质量不足均保留未知，不按正常处理。

---

### 3.3 VibrationChart.vue

**文件路径**：`src/components/charts/VibrationChart.vue`

| 属性 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `option` | `object` | `{}` | ECharts 配置项 |
| `height` | `string \| number` | `'300px'` | 图表高度 |

**用途**：ECharts 振动数据图表封装

---

### 3.4 DetailHeader.vue

**文件路径**：`src/components/dataview/DetailHeader.vue`

| Props | 类型 | 默认值 | 说明 |
|-------|------|--------|------|
| `devices` | `Array` | `[]` | 设备列表 |
| `selectedDevice` | `string` | `''` | 当前设备 ID |
| `batches` | `Array` | `[]` | 批次列表 |
| `selectedBatch` | `number` | `null` | 当前批次号 |
| `channels` | `Array` | `[]` | 通道列表 |
| `selectedChannel` | `number` | `1` | 当前通道号 |
| `loading` | `boolean` | `false` | 加载状态 |
| `denoiseMethod` | `string` | `'none'` | 去噪方法 |

| Emits | 说明 |
|-------|------|
| `update:selectedDevice` | 设备切换 |
| `update:selectedBatch` | 批次切换 |
| `update:selectedChannel` | 通道切换 |
| `update:denoiseMethod` | 去噪方法切换 |
| `reanalyze` | 原批重新诊断 |
| `reanalyze-selection` | 打开 DC24 文件选段重诊对话框 |
| `reanalyzeAll` | 全部重新诊断 |
| `deleteBatch` | 删除批次 |
| `exportCsv` | 导出 CSV |

**用途**：数据详情页头部工具栏

---

### 3.5 DeviceTable.vue

**文件路径**：`src/components/dataview/DeviceTable.vue`

| Props | 类型 | 默认值 | 说明 |
|-------|------|--------|------|
| `data` | `Array` | `[]` | 表格数据（批次列表） |
| `loading` | `boolean` | `false` | 加载状态 |

| Emits | 说明 |
|-------|------|
| `rowClick` | 点击行 |
| `batchSelect` | 选中批次 |

**用途**：设备批次数据表格

---

### 3.6 DiagnosisAlert.vue

**文件路径**：`src/components/dataview/DiagnosisAlert.vue`

| Props | 类型 | 默认值 | 说明 |
|-------|------|--------|------|
| `diagnosis` | `object \| null` | `null` | 诊断结果对象 |
| `healthScore` | `number` | `100` | 健康度分数 |

**用途**：诊断告警提示组件（根据健康度显示不同级别警告）

---

### 3.7 TimeDomainPanel.vue

**文件路径**：`src/components/dataview/TimeDomainPanel.vue`

| Props | 类型 | 默认值 | 说明 |
|-------|------|--------|------|
| `timeData` | `Array` | `[]` | 时域数据点数组 |
| `sampleRate` | `number` | `25600` | 采样率 |
| `channelName` | `string` | `''` | 通道名称 |

**用途**：时域波形展示面板

---

## 4. 路由配置

**文件路径**：`src/router/index.js`

| 路由路径 | 组件 | 说明 |
|---------|------|------|
| `/login` | `Login.vue` | 登录页 |
| `/` | `Layout.vue` | 布局容器 |
| `/dashboard` | `Dashboard.vue` | 总览页 |
| `/monitor` | `Monitor.vue` | 监测页 |
| `/data` | `DataView.vue` | 数据查看页 |
| `/research` | `ResearchDiagnosis.vue` | 研究诊断页 |
| `/alarm` | `Alarm.vue` | 告警页 |
| `/settings` | `Settings.vue` | 设置页 |
| `/logs` | `Logs.vue` | 日志页 |

**导航守卫**：

| 守卫 | 说明 |
|------|------|
| `beforeEach` | 云端检查 Token，未登录跳转 `/login`；本地部署直接放行 |

---

*文档生成时间：2026-05-17*
*维护者：AI Agent（修改前端代码时请务必同步更新）*

## 联合模型诊断

DiagnosisDetail组合NeuralPrediction展示同一诊断快照的neural_prediction，沿用通道诊断加载与重分析请求。模型相似度和传统诊断各自呈现，模型不足整窗时显示长度提示。

### 校准证据展示

`CalibrationEvidence.vue` 供研究单方法、数据页齿轮面板和诊断明细复用，显示实际校准规则，并在折叠区保留校准前读数。各面板的显著性和告警汇总统一消费 `evaluation.indicators`，不再用齿轮顶层旧指标覆盖当前校准评估。

校准面板逐项显示主规则与附加规则，并明确“任一成立”组合语义；目标规则单独显示阈值和当前评估。`calibrated_gear` 显示为“齿轮校准异常”。`wavelet_lms` 选择项显示“小波+归一化LMS”。

`RecordCalibrationEvidence.vue` 在批次页面和收到批次 payload 的诊断明细中展示跨测点 gear 校准：显示每条冻结规则的来源通道、方法、阈值、本批次读数与可评估性，并明确 OR 语义。`useDataView` 把 channel=0/none 缓存保存到独立的 `batchDiagnosisData`，不覆盖当前通道的 `diagnosisDetailData`。

批次校准面板按 `record_calibration.object_ids`（或 rules 的来源通道）定位 `chN/gear` 对象；任一有效 warning/fault 显示最严重异常，全部对象有效且 normal 才显示正常，否则显示不可判定。它不寻找一个虚构的跨通道 gear 对象。
