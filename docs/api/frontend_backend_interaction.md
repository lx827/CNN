# 前后端交互详细映射文档

> **文档用途**：建立前端 Vue 组件与后端 FastAPI 端点之间的完整映射关系，让 AI Agent 在修改 API 时能同步知道哪些前端组件会受影响。
>
> **维护提醒**：
>
> - 新增或修改 API 端点时，必须同步更新本文档
> - 修改 `async` 状态或请求/响应结构时，需检查前端对应调用点
> - 本文档按功能模块分组，便于快速定位影响范围

---

## 目录

1. [认证 (Auth)](#1-认证-auth)
2. [Dashboard](#2-dashboard)
3. [数据查看 (DataView)](#3-数据查看-dataview)
4. [高级诊断 (ResearchDiagnosis)](#4-高级诊断-researchdiagnosis)
5. [实时监测 (Monitor)](#5-实时监测-monitor)
6. [告警 (Alarm)](#6-告警-alarm)
7. [系统设置 (Settings)](#7-系统设置-settings)
8. [日志 (Logs)](#8-日志-logs)
9. [边端 (Edge)](#9-边端-edge)

---

## 1. 认证 (Auth)

| 前端调用点 | API 函数 | HTTP 方法 + URL | 后端处理函数 | 说明 |
|-----------|---------|----------------|-------------|------|
| `Login.vue` → 登录提交 | `api/auth.js::login(password)` | `POST /api/auth/login` | `auth.py::login` | ⚠️ 影响前端：返回 JWT Token，前端存入 `localStorage` |
| `request.js` → 请求拦截器 | — | 自动注入 `Authorization: Bearer <token>` | — | 所有 HTTP 请求自动携带 Token |
| `request.js` → 响应拦截器 | — | 处理 `401 Unauthorized` | — | ⚠️ 影响前端：Token 过期或无效时自动跳转登录页 |

本地工作站仍使用同一份前端源码与构建产物。后端通过 `/dc24/` 注入 `window.__DEPLOYMENT_MODE__='local'`：路由守卫不要求 Token，请求与 WebSocket 不携带旧 Token，本地响应中的 401 不触发登录跳转。云端静态托管没有该注入，或注入值为 `cloud` 时，上表认证流程保持不变。

---

## 2. Dashboard

**2026-10-21**：后端批量筛选最新诊断摘要并聚合告警统计（有设备时三次 SELECT），响应结构保持兼容。前端刷新后按设备 ID 更新选中对象；`critical` 与 `fault` 均按故障呈现。卸载清理同步注册，防止路由切换后遗留轮询/订阅。

总览首次加载、上线/离线推送和 60 秒轮询均经 `loadData()` 串行刷新，在途事件合并为一次后续查询，避免并发响应倒序覆盖和重复 SQL。请求失败后释放刷新状态；已有待刷新事件时继续处理。卸载后不再处理响应或排队刷新。

| 前端调用点 | API 函数 | HTTP 方法 + URL | 后端处理函数 | 说明 |
|-----------|---------|----------------|-------------|------|
| `Dashboard.vue::loadData()` | `api/dashboard.js::getDeviceInfo()` | `GET /api/dashboard/` | `dashboard.py::get_dashboard` | 获取设备总览信息 |
| `Dashboard.vue` → WebSocket | — | `WS /ws/monitor` | `main.py` WebSocket 端点 | 🌐 WebSocket 推送：`device_online`, `device_offline` |

---

## 3. 数据查看 (DataView)

**2026-10-21**：批次列表在数据库侧统一筛选最新摘要，只读取摘要字段；全部设备与单设备列表均以 `analyzed_at/id` 决定最新记录。STFT/阶次/倒谱中的去噪改为使用现有两线程池，接口参数和响应结构不变。

| 前端调用点 | API 函数 | HTTP 方法 + URL | 后端处理函数 | 说明 |
|-----------|---------|----------------|-------------|------|
| `DataView.vue::loadAllDevices()` | `api/data.js::getAllDeviceData()` | `GET /api/data/devices` | `data_view/core.py::get_all_device_data` | 加载所有设备及批次列表 |
| `DataView.vue::selectBatch()` | `api/data.js::getChannelData()` | `GET /api/data/{id}/{batch}/{ch}` | `data_view/core.py::get_channel_data` | 获取指定通道原始波形数据 |
| `DataView.vue::computeFFT()` | `api/data.js::getChannelFFT()` | `GET /api/data/{id}/{batch}/{ch}/fft` | `data_view/spectrum.py::get_channel_fft` | 计算 FFT 频谱 |
| `DataView.vue::computeSTFT()` | `api/data.js::getChannelSTFT()` | `GET /api/data/{id}/{batch}/{ch}/stft` | `data_view/spectrum.py::get_channel_stft` | ⏳ async：计算 STFT 时频图 |
| `DataView.vue::computeEnvelope()` | `api/data.js::getChannelEnvelope()` | `GET /api/data/{id}/{batch}/{ch}/envelope` | `data_view/envelope.py::get_channel_envelope` | ⏳ async：计算包络谱 |
| `DataView.vue::computeOrder()` | `api/data.js::getChannelOrder()` | `GET /api/data/{id}/{batch}/{ch}/order` | `data_view/order.py::get_channel_order` | ⏳ async：计算阶次跟踪谱 |
| `DataView.vue::computeCepstrum()` | `api/data.js::getChannelCepstrum()` | `GET /api/data/{id}/{batch}/{ch}/cepstrum` | `data_view/cepstrum.py::get_channel_cepstrum` | ⏳ async：计算倒频谱 |
| `DataView.vue::computeGear()` | `api/data.js::getChannelGear()` | `GET /api/data/{id}/{batch}/{ch}/gear` | `data_view/gear.py::get_channel_gear` | ⏳ async：齿轮诊断分析 |
| `DataView.vue::computeFullAnalysis()` | `api/diagnosis.js::getChannelFullAnalysis()` | `GET /api/data/{id}/{batch}/{ch}/full-analysis` | `data_view/gear.py::get_channel_full_analysis` | ⏳ async：全算法综合分析 |
| `DataView.vue::computeStrategyAnalyze()` | `api/diagnosis.js::getChannelAnalyze()` | `GET /api/data/{id}/{batch}/{ch}/analyze` | `data_view/gear.py::get_channel_analyze` | ⏳ async：策略分析（综合诊断） |
| `DataView.vue::computeStats()` | `api/data.js::getChannelStats()` | `GET /api/data/{id}/{batch}/{ch}/stats` | `data_view/spectrum.py::get_channel_stats` | 计算时域统计指标 |
| `DataView.vue::onReanalyze()` | `api/diagnosis.js::reanalyzeBatch()` | `POST /api/data/{id}/{batch}/reanalyze` | `data_view/diagnosis_ops.py::reanalyze_batch` | ⏳ async：无请求体，原批次重新诊断 |
| `DataView.vue::submitReanalyzeSelection()` | `api/diagnosis.js::reanalyzeBatch()` | `POST /api/data/{id}/{batch}/reanalyze` | `data_view/diagnosis_ops.py::reanalyze_batch` | ⏳ async：文件批次选时间/样本范围与通道，创建并选择新特殊批次 |
| `DataView.vue::onReanalyzeAll()` | `api/diagnosis.js::reanalyzeAllDevice()` | `POST /api/data/{id}/reanalyze-all` | `data_view/diagnosis_ops.py::reanalyze_all_batches` | ⏳ async：全部批次重新诊断 |
| `DataView.vue::onDeleteBatch()` | `api/data.js::deleteBatch()` | `DELETE /api/data/{id}/{batch}` | `data_view/core.py::delete_batch` | 删除指定批次数据 |
| `DataView.vue::exportChannelCSV()` | `window.open()` 直接打开 | `GET /api/data/{id}/{batch}/{ch}/export` | `data_view/export.py::export_channel_csv` | 导出通道数据为 CSV 文件 |
| `DataView.vue::gotoResearchDiagnosis()` | — | 路由跳转带 query 参数 | — | 跳转到高级诊断页面，携带设备/批次/通道参数 |

> **2026-11-11 轴承响应**：`/envelope` 返回 `spectrum {frequency_hz,amplitude,amplitude_unit,scaling}`、实际 `band`、`features`、`evaluation {status,indicators}`；DataView 与研究组件均已按规范字段适配。SC/SCoh 由 `evaluation_kind=sc_scoh` 区分并读取同一 `evaluation.indicators`，普通谱可为空；二维谱轴为循环/载波 Hz。TEO 包络谱保持平方单位。未知/不可评估不能渲染正常；不再回读旧顶层或 `sc_scoh_indicators` 字段。展示 `max_freq` 不影响完整诊断。
>
> **2026-11-08 阶次契约保持兼容**：`/order` 的 URL、参数和响应字段不变，前端无需改动。`orders` 明确为 FFT bin 阶次轴，`spectrum` 为单边峰值幅值，数值精度提高到六位小数；`tracking_method` 的可选值不变。估计或快速变速脊线不可判定时后端返回 HTTP 400，不再以固定转频生成正常图。没有既有批次诊断时只返回阶次结果，不创建伪健康记录，也不覆盖通道缓存。
>
> **2026-11-09 基础数值契约（#76 / PR #81）**：FFT/STFT/统计/倒谱及 Monitor 的响应字段保持兼容，但 FFT 幅值统一为周期 Hann 相干增益补偿的单边峰值幅值，STFT `magnitude` 为对应幅值的 dB 表示，倒谱明确为 log-amplitude 实倒谱。展示截断不先于完整计算；前端不得按旧未归一化 FFT 数值标定固定视觉阈值。数学语义见 `docs/algorithms/numeric/INDEX.md`。
>
> **⚠️ 影响前端**：`DataView.vue` 是核心数据查看组件，任何 `/api/data/{id}/{batch}/{ch}/*` 端点的 URL 变更、参数增减或响应结构调整，都需要同步修改 `frontend/src/views/DataView.vue` 和 `frontend/src/api/data.js`。

---

## 4. 高级诊断 (ResearchDiagnosis)

2026-12-07：通道选择使用当前批次真实 `channels`，保留跳转指定的测点。页面读取已保存机械配置的 `resolved_channels`；电机参考频率由批次 `motor_rpm / 60` 预填，通过 `reference_rot_freq_hz` 传递，由后端只乘一次通道轴速比。`neural` 经同一单方法入口单独显示实际模型输出。全部方法与集成采用当前去噪选择，完成计算与故障检出按各方法状态分别展示。数据查看阶次默认频率范围留空继承来源配置，取消将测点轴频再 POST 成批次电机参考频率的重复回写。

| 前端调用点 | API 函数 | HTTP 方法 + URL | 后端处理函数 | 说明 |
|-----------|---------|----------------|-------------|------|
| `ResearchDiagnosis.vue::loadDevices()` | `api/data.js::getAllDeviceData()` | `GET /api/data/devices` | `data_view/core.py::get_all_device_data` | 加载设备列表（复用 DataView API） |
| `ResearchDiagnosis.vue::loadMethodInfo()` | `api/diagnosis.js::getMethodInfo()` | `GET /api/data/method-info` | `data_view/research.py::get_method_info` | 获取可用分析方法列表 |
| `ResearchDiagnosis.vue::runAnalysis()` | `api/diagnosis.js::getChannelMethodAnalysis()` | `GET /api/data/{id}/{batch}/{ch}/method-analysis` | `data_view/research.py` | ⏳ async：指定方法单分析 |
| `ResearchDiagnosis.vue::runAnalysis()` | `api/diagnosis.js::getChannelResearchAnalysis()` | `GET /api/data/{id}/{batch}/{ch}/research-analysis` | `data_view/research.py` | async：顶层 Domain、对象 Evidence/依赖融合，不写生产缓存 |

**数据流说明**：

- **实时分析**：Research 运行 → research-analysis → 对象 Pipeline 与统一 assessment → 顶层 Domain、局部完整结果与依赖融合；不返回旧 votes/best 协议。
- **缓存读取**：DataView 使用真实 channel+denoise_method → GET diagnosis → 精确四元键最新 engine_result；没有缓存 404，旧 JSON 返回规范 unknown/null 与需重新分析原因，不跨方法/通道回退。
- **两种重新计算**：POST reevaluate 只重评已有规范 Evidence，旧 JSON 为 409；POST reanalyze 运行统一批次事务并返回 Domain+channels，随后前端选择实际通道。无选择 body 保持原批复跑；DC24 文件批次可在现有 DataView 对话框发送样本/秒区间和 CH1～CH4 集合，响应的新 `batch_index` 用于切换新特殊批次。批次选择优先使用后端实际 `channels`，仅存 CH4 时显示并请求 CH4。PUT diagnosis 只发 `{rot_freq}`，不写旧 order_analysis。

> **⚠️ 影响前端**：`ResearchDiagnosis.vue` 依赖 `method-info` 返回的方法元数据来动态渲染分析选项，修改方法列表结构需同步前端。

**高级先验传递**：`useResearchDiagnosis` → `api/diagnosis.js` 的 config → method/research-analysis 公共轴承选项依赖 → `advanced_bearing` → 族专属 Pipeline。MCKD 目标/周期与 CPW 频率/稳定性必须由调用方确认；重复梳状频率使用 `paramsSerializer.indexes=null`，不能编码成带方括号的另一参数名。`filter_bank_sk` 使用真实滤波器组名称；实际 MED 回退、未满足前提和分解质量不足均由状态/原因显示。SC 专属评估不与包络评估合票覆盖。

**行星接入（2026-11-11）**：设置页按通道保存完整几何、`reference_axis` 与 `fixed_member`，研究页从 method-info 只显示当前四条基础方法；method-analysis/gear_advanced、Engine、后台与 ensemble 共用行星业务入口。`PlanetaryResult.vue` 配合 `planetaryDiagnosis.js` 展示机械模型、同步轴、原始指标、事件候选与 `diagnosis_conclusion`，各综合/单方法结果区复用该组件。基线不足显示“不可评估”，不从 SER/矩或候选峰推导具体损伤；未校准结果不作为正常票或告警。旧行星散列字段和旧 Level 1–5 展示已退役。

**失败链路（2026-11-11）**：去噪执行错误可返回结构化 HTTP 422 detail，其他业务参数错误可为字符串/参数校验数组，由共享 formatErrorMessage 处理。合法前提不足也可能是 HTTP 200 的 unknown/null Domain，不能与执行失败混为成功正常。后台保留局部未知与原因、总体 coverage；不转规则备用成功，告警只消费有效统一结论。runtime 使用实际配置去噪。

**复合研究（#75）**：method-info 的 category=composite 五方法在单方法模式下，经 `buildCompositeRequest` → `api/diagnosis.js::runCompositeResearch` → POST `composite-analysis`。工具栏采集显式恒转频和 CVS 对齐 JSON；GET method-analysis 仍可查看无相位时的明确缺前提。`CompositeResult.vue` 显示阶段、近似/失败原因、实际单位、模态中心/ICA 秩/CVS 圈数与 AM/FM/MSB/熵曲线，固定提示研究限定和未知结论；没有生产分数或投票条目。研究运行不写生产缓存；all/ensemble 不隐式纳入这些组合。

**#77/#84 一次性状态迁移**：生产与研究各局部结果顶层直接是完整 Domain，evaluation_status 与 diagnosis_conclusion 分开，health_score 允许 null，coverage/局部 evaluations 保留。getDiagnosisView 是唯一诊断颜色/文字/分数适配，DiagnosisCoverage 显示 partial 与局部 unknown/reason；不读旧 status/votes/best/probability，也不从健康分或 RMS 重判状态。Dashboard/Monitor/详情/综合/谱/齿轮/研究汇总均使用此入口；在线、任务和告警处理状态单独保留。

Research EnsembleResultPanels 展示对象 Evidence/依赖组/支持量/冲突/扣分与覆盖，不再将多个同源包络变体计作独立票。研究 all/ensemble 只计算返回，不写生产缓存；生产 gear/analyze/full-analysis 则成功追加精确通道缓存，批次摘要仅由统一 process_batch 保存。

---

## 5. 实时监测 (Monitor)

**2026-10-21 请求合并**：仅当前设备的推送触发刷新；100 ms 内的连续推送合并，最多一个监测刷新请求在途，期间新推送会触发一次后续刷新。旧设备慢响应不更新当前图表。采集状态轮询在上一轮结束后再等待 2 秒，避免慢响应堆积。后端 `/latest` 删除一次无用波形查询，诊断仅选取转频；`/history` 将 N+1 改为两次查询，保持批次顺序和响应字段。

**JSON 约定**：算法结果经公共转换器将非有限数值转成 `null`，代表结果缺失。研究诊断缓存保存修复 UTC 时间导入，不改变缓存键和结果计算逻辑。

| 前端调用点 | API 函数 | HTTP 方法 + URL | 后端处理函数 | 说明 |
|-----------|---------|----------------|-------------|------|
| `Monitor.vue::loadLatestData()` | `api/monitor.js::getRealtimeVibrationData()` | `GET /api/monitor/latest` | `monitor.py::get_latest_monitor` | 获取最新监测数据 |
| `Monitor.vue::loadHistory()` | `api/monitor.js::getMonitorHistory()` | `GET /api/monitor/history` | `monitor.py::get_monitor_history` | 获取某通道最近N批次历史数据 |
| `Monitor.vue` 请求采集 | `api/acquisition.js` | `POST /api/acquisition/remote-recordings` | `acquisition_live.py::request_remote_recording` | 使用边端上报的档位下发云端录制，不要求提前示波或填写目录 |
| `Monitor.vue` 轮询进度 | `api/acquisition.js` | `GET /api/acquisition/jobs/{id}` | `acquisition.py::get_job` | 显示边端实际阶段，完成后刷新云端诊断批次 |
| `Monitor.vue` → WebSocket | — | `WS /ws/monitor` | `main.py` WebSocket 端点 | 🌐 WebSocket 推送：`sensor_update`, `diagnosis_update` |

> **⚠️ 影响前端**：`Monitor.vue` 同时依赖 HTTP 轮询和 WebSocket 推送，修改推送消息格式需同步前端 WebSocket 处理器。

**页面初始化与清理（2026-10-19）**：每次挂载先创建图表实例，再加载设备列表和 `/api/monitor/latest` 数据，直接绘制默认通道；HTTP 轮询仅用于手动采集任务状态。离开页面时移除本页的 WebSocket 回调、关闭连接、清理轮询和 resize 监听并销毁图表，避免返回后重复订阅。若请求期间页面已卸载，忽略返回的波形并停止后续连接初始化。`/latest` 查询的是云端数据库记录，不要求当前电脑的边端进程正在运行；记录的新鲜程度需结合其 `timestamp` 判断。

`Acquisition.vue` 使用 `/api/acquisition` 的实时会话，按边端报告的 `source=dc24_tcp` 选择真实设备。Windows 边端可选择 `jmserver`、`python_tcp` 或 `rust_tcp`，通过同一帧接口交付四路 ADC 计数。`state.transport` 用于本机启动器校验已运行的边端，页面沿用同一套示波和保存接口。本地保存完成后由采集进程登记原件目录，远程仍逐文件上传；前端的任务下载、波形与诊断调用不增加部署分支。详见 [DC24 现场采集](../DC24_ACQUISITION.md)。

---

## 6. 告警 (Alarm)

| 前端调用点 | API 函数 | HTTP 方法 + URL | 后端处理函数 | 说明 |
|-----------|---------|----------------|-------------|------|
| `Alarm.vue::loadData()` | `api/alarms.js::getHistoryAlarmList()` | `GET /api/alarms/` | `alarms.py::get_alarms` | 获取告警历史列表 |
| `Alarm.vue::handleResolve()` | `api/alarms.js::updateAlarmStatus()` | `POST /api/alarms/{id}/resolve` | `alarms.py::resolve_alarm` | 将告警标记为已处理 |
| `Alarm.vue::handleDelete()` | `api/alarms.js::deleteAlarm()` | `DELETE /api/alarms/{id}` | `alarms.py::delete_alarm` | 删除告警记录 |
| `Alarm.vue::loadDeviceList()` | `api/devices.js::getDevices()` | `GET /api/devices/` | `devices/core.py::get_devices` | 加载设备列表用于筛选 |

> **⚠️ 影响前端**：`Alarm.vue` 中告警状态流转（未处理 → 已处理）依赖响应数据实时更新列表。

---

## 7. 系统设置 (Settings)

设置页通过 `api/devices.js::getDiagnosisProfiles()` 请求 `GET /api/devices/diagnosis-profiles`，显示共用/来源配置选择与合并参数预览。`onSaveMechanical()` 将选择保存至 `bearing_params.diagnosis_profile` 并保留通道元数据。选择不会修改采集采样率；用户选择来源或点击“加载机械参数到表单”时替换通道机械覆盖，未证实字段保持空值。切换设备会重建完整表单，切换来源会重建目标来源的几何、速度比并移除旧来源校准标识；保存时仅写入与来源不同的明确覆盖，后续 YAML 调整可继续生效。来源或参数变化后后端清理旧诊断缓存，页面提示重新诊断。数据查看的综合诊断区域显示本次结果的 `configuration` 来源。

| 前端调用点 | API 函数 | HTTP 方法 + URL | 后端处理函数 | 说明 |
|-----------|---------|----------------|-------------|------|
| `Settings.vue::loadDevices()` | `api/devices.js::getDevices()` | `GET /api/devices/` | `devices/core.py::get_devices` | 加载设备列表 |
| `Settings.vue::onDeviceChange()` | `api/devices.js::getDeviceConfig()` | `GET /api/devices/{id}/config` | `devices/config.py::get_device_config` | 获取指定设备配置 |
| `Settings.vue::onSaveEdgeConfig()` | `api/devices.js::updateDeviceConfig()` | `PUT /api/devices/{id}/config` | `devices/config.py::update_device_config` | 保存边端采集配置 |
| `Settings.vue::onSaveMechanical()` | `api/devices.js::updateDeviceConfig()` | `PUT /api/devices/{id}/config` | `devices/config.py::update_device_config` | 保存机械参数（轴承/齿轮参数） |
| `Settings.vue::onSaveThresholds()` | `api/devices.js::updateAlarmThresholds()` | `PUT /api/devices/{id}/alarm-thresholds` | `devices/config.py::update_alarm_thresholds` | 保存告警阈值 |

> **⚠️ 影响前端**：`Settings.vue` 中机械参数（轴承 `n/d/D`、齿轮齿数等）直接影响后端诊断引擎的 `skip_bearing` / `skip_gear` 逻辑，前端表单校验需与后端参数有效性校验保持一致。

---

## 8. 日志 (Logs)

| 前端调用点 | API 函数 | HTTP 方法 + URL | 后端处理函数 | 说明 |
|-----------|---------|----------------|-------------|------|
| `Logs.vue::fetchLogs()` | `api/system.js::getSystemLogs()` | `GET /api/logs/` | `system.py::get_logs` | 获取系统日志（journalctl） |

---

## 9. 边端 (Edge)

> 以下映射非前端 Vue 组件调用，但属于前后端交互的一部分，需记录以便完整理解数据流。

| 调用方 | API 函数 | HTTP 方法 + URL | 后端处理函数 | 说明 |
|--------|---------|----------------|-------------|------|
| 边端（Rust `edge/acquire/`） | — | `POST /api/ingest/` | `ingest.py::ingest_data` | 边端上传压缩后的传感器数据 |
| 边端（Rust `edge/acquire/`） | — | `GET /api/devices/edge/config?device_id=xxx` | `devices/config.py::get_edge_config` | 边端拉取设备配置 |
| 边端（Rust `edge/acquire/`） | — | `GET /api/collect/tasks?device_id=xxx` | `collect.py::get_pending_tasks` | 边端查询待执行的采集任务 |
| 边端（Rust `edge/acquire/`） | — | `POST /api/collect/tasks/{id}/complete` | `collect.py::complete_task` | 边端上报采集任务完成 |

> **⚠️ 注意**：边端与 `ingest.py` 之间的数据格式（msgpack + zlib 压缩结构）变更时，必须同步修改边端实现（旧 `edge_client.py`/`compressor.py` 已随 2026-11 布局重构退役）和后端 `ingest.py` 的解压逻辑。

---

## 10. DC24 实时采集 (Acquisition)

> 2026-11-08（issue #51）：实时窗口读取从 HTTP 轮询迁到 WebSocket 推送；边端上报链路保持 HTTP。

| 调用方 | API/工具 | 方式 | 说明 |
|--------|---------|------|------|
| `Acquisition.vue` | `api/acquisition.js::getAcquisitionAgents/getAcquisitionJobs` | REST 轮询(每 2s) | 边端列表与保存记录 |
| `Acquisition.vue` | `api/acquisition.js::startLiveSession/stopLiveSession/...` | REST | 会话生命周期、录制、目录选择；录制请求携带 `enabled_channels`，任务快照保存该选择 |
| `Acquisition.vue` | `utils/websocket.js::createWebSocketClient('/ws/acquisition/sessions/{id}/view')` | **WS 推送** | 连接即上报 options；`view` 推送驱动图表、`session` 推送更新状态;WS 未连上回退 `getLiveView` REST 轮询,断线指数退避重连 |
| 边端（DC24） | — | HTTP 不变 | `POST /api/acquisition/sessions/{id}/frames` 原始计数帧上报、`POST .../state` 状态上报 |

采集页从 capabilities 的 `channels` 生成显示与诊断通道控件，至少启用一路；`visibleChannels` 只渲染启用通道的波形、频谱和统计，保存任务沿用同一 `enabled_channels`，原始帧与文件仍为四路。采集完成后后端自动分段登记并诊断，页面不新增本地历史视图。本地单次与流式任务均只登记现场原件，远程任务保留 ZIP/逐文件上传。用户通过现有 DataView、Diagnosis、Alarm、Monitor 与 Settings 读取同一设备/批次结果，历史重新分析仍走 `POST /api/data/{device_id}/{batch_index}/reanalyze`。

---

## 图例说明

| 标记 | 含义 |
|------|------|
| ⏳ async | 后端端点为 `async def`，核心计算通过 `asyncio.to_thread()` 在线程池执行 |
| 🌐 WebSocket | 该模块依赖 WebSocket 实时推送，消息格式变更需同步前端 |
| ⚠️ 影响前端 | 修改该端点时，前端对应组件需要同步调整 |

---

## 快速索引：后端文件 → 前端影响范围

| 后端文件 | 受影响的前端组件 |
|---------|----------------|
| `auth.py` | `Login.vue`, `request.js` |
| `dashboard.py` | `Dashboard.vue` |
| `data_view/core.py` | `DataView.vue`, `ResearchDiagnosis.vue` |
| `data_view/spectrum.py` | `DataView.vue` |
| `data_view/envelope.py` | `DataView.vue` |
| `data_view/order.py` | `DataView.vue` |
| `data_view/cepstrum.py` | `DataView.vue` |
| `data_view/gear.py` | `DataView.vue` |
| `data_view/export.py` | `DataView.vue` |
| `data_view/diagnosis_ops.py` | `DataView.vue` |
| `data_view/research.py` | `ResearchDiagnosis.vue` |
| `monitor.py` | `Monitor.vue` |
| `collect.py` | `Monitor.vue`、边端（Rust `edge/acquire/`） |
| `alarms.py` | `Alarm.vue` |
| `devices/core.py` | `Alarm.vue`, `Settings.vue` |
| `devices/config.py` | `Settings.vue`、边端（Rust `edge/acquire/`） |
| `system.py` | `Logs.vue`, `Monitor.vue` |
| `ingest.py` | 边端（Rust `edge/acquire/`） |

---

*文档生成时间：2026-05-17*
*维护者：AI Agent（修改 API 时请务必同步更新）*

## O9模型展示（2026-11-30）

DataView既有通道诊断读取/重分析链路消费neural_prediction，DiagnosisDetail内的NeuralPrediction展示故障类型、前三项余弦相似度、窗数和EMA轮次。关闭或历史无模型结果时不显示该区域；长度不足时显示需要更长区间。继续显示同快照的传统Evidence与健康度，不把余弦分数转成概率。

### 方法分析的测点与校准显示

研究页方法下拉从 `/api/data/method-info` 分类生成，单方法请求保留所选通道和显式转频。方法页、数据页和诊断明细均从 `evaluation.indicators` 展示当前阈值证据；`calibration.original_indicators` 在“校准前指标”折叠区单独展示，避免将校准前严重超阈值解释为当前故障结论。

批次选择后，DataView 单独读取 channel=0、none 的诊断缓存，并在批次摘要下显示跨测点齿轮校准来源。当前通道的频谱、方法计算、缓存明细继续读取真实通道号；切换当前通道不改变批次 OR 规则的来源。
