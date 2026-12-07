# 后端 API 接口文档

> **文档用途**：完整记录云端 FastAPI 后端的所有 REST API 端点、WebSocket 接口、请求/响应参数及调用约束。
> **维护要求**：新增、修改或删除任何 API 端点时，必须同步更新本文档、`frontend_backend_interaction.md` 与机器可读 `openapi.json`。算法数学语义不在本文复制，统一链接 `docs/algorithms/`。

---

## 目录

1. [认证接口](#1-认证接口)
2. [Dashboard 总览](#2-dashboard-总览)
3. [设备管理](#3-设备管理)
4. [实时监测](#4-实时监测)
5. [数据采集任务](#5-数据采集任务)
6. [数据查看与诊断 (data_view)](#6-数据查看与诊断-data_view)
7. [告警管理](#7-告警管理)
8. [系统日志](#8-系统日志)
9. [边端数据接入](#9-边端数据接入)
10. [WebSocket 实时推送](#10-websocket-实时推送)
11. [OpenAPI 契约与端点使用清点](#11-openapi-契约与端点使用清点)

---

## 通用约定

### 诊断 Domain（#77/#84，破坏性响应更新）

生产诊断与研究结果统一使用顶层 `contract_version=1`；局部对象同样保留自己的完整 Domain，不额外嵌套 diagnosis。诊断领域不输出旧 `status`，也不从分数反推结论。

| 字段 | 契约 |
|------|------|
| evaluation_status | evaluated / indeterminate / not_evaluable |
| diagnosis_conclusion | normal / warning / fault / unknown |
| health_score | 0–100 有限浮点或 null；不可评/不可判定必须 unknown/null |
| coverage | complete / partial / none；partial 只覆盖有效对象，局部未知不隐藏 |
| evaluations | 对象评估，含每个方法 Evidence、依赖组、融合支持、冲突与原因 |
| deductions | code、来源证据、原量、权重和实际扣分；不再由前端重算 |
| fault_propositions | 可共存的规范物理命题，不是旧主导标签或概率字典 |
| recommendation/reason | 单源建议、前提/冲突/旧缓存等原因 |

对象计算态保留在 `analysis`，指标保留在对应 evaluation；计算完成不等于诊断 normal。`DiagnosisResponse/DiagnosisSnapshot` 约束状态与分数不变量。旧 votes/best/fault_likelihood/fault_probabilities/status 不作为新诊断读取协议；依赖融合和覆盖语义见 [业务契约](../backend/assessment.md)。

### 基础 URL

2026-12-07：批次列表增加 `motor_rpm`，仅返回原件元数据中一致的电机参考转速；真实通道集合由批次 `channels` 提供，设备通道数不替代批次身份。`method-analysis`、`research-analysis`、`envelope`、齿轮与 `/order` 支持可选 `reference_rot_freq_hz`（电机参考 Hz），按所选通道的 `reference_speed_ratio` 换算一次。既有显式 `rot_freq_hz`（`/order` 为 `rot_freq`）仍是当前测点轴 Hz，不能与参考转频同时传入。省略时优先读取原件 `motor_rpm`；CQU 缺参考转速时返回 422 要求填写，不把未验证的振动峰当作可靠基频。其他允许估速的来源使用自己的搜索范围。阶次响应增加 `speed_reference` 与 `reference_rot_freq_hz`，只有原件/显式来源允许归一化回写批次参考频率，自动估速不持久化为已知转速。

`method-info` 增加 `neural`；`method-analysis?method=neural` 使用当前真实通道整段原件进行生产 ONNX 推理，返回 `neural_prediction` 与 `channel_prediction`。模型未启用返回 409；去噪/去趋势改变模型输入时返回 400。神经类别与余弦分数单独展示，不生成传统机械健康分或覆盖其证据。全部方法及研究集成只运行当前所选去噪下的方法集合，不隐式展开去噪笛卡尔积；缺少方法先验仍返回对应不可判定原因。

设备配置 GET 增加真实 `channel_ids`（已采通道与已命名通道集合）及按来源和显式覆盖解析的 `resolved_channels`，供页面展示实际几何、齿数及轴速比。只采 CH4 时不能用通道数量 1 虚造 CH1。原始记录采样率不随配置来源改变。

- 开发环境：`http://localhost:8000`
- 生产环境：`http://8.137.96.104:8000`

### 响应格式

2026-10-21：经过 DataView 公共转换器的算法结果，NumPy 类型递归转为 JSON 原生类型，NaN/Infinity 使用 `null` 表示缺失值，避免严格 JSON 编码失败。

成功的 REST API 使用以下业务响应；HTTP 错误使用 FastAPI 的 `detail`，不能按成功体解读：

```json
{
  "code": 200,
  "message": "success",
  "data": { ... }
}
```

- `code=200` 表示成功，非 200 时前端会 `ElMessage.error` 提示
- `code=401` 表示登录过期，前端会清除 token 并跳转登录页

**诊断去噪错误（2026-11-11）**：DataView 时域、CSV 导出、FFT/STFT/stats/cepstrum/order、包络、gear/analyze/full-analysis/method-analysis/research-analysis 的去噪失败返回 HTTP **422**，响应 `detail` 为对象，含 `status=not_evaluable`、实际去噪 `method` 与失败 `reason`。无合法分量、选中分量质量不足和未知去噪方法都明确拒绝，不返回原信号假装成功。该 422 不表示设备故障；结果对象内的算法前提状态与 HTTP 去噪执行错误须分开处理。其他端点既有认证/数据不存在/非法分析方法错误仍服从各自 HTTP 语义。

同一 HTTP 422 也可表示 FastAPI 请求参数校验失败，此时 `detail` 是问题数组（位置/消息/类型）。OpenAPI 使用 `DataViewUnprocessableResponse` 的 `anyOf` 如实声明对象与数组两种形状。前端共享 `formatErrorMessage` 处理结构化原因、旧字符串、参数校验数组及网络错误。

### 认证方式

| 场景 | 方式 | 头部 |
|------|------|------|
| 前端页面 | JWT Bearer Token | `Authorization: Bearer <token>` |
| 边端采集 | API Key | `X-Edge-Key: <EDGE_API_KEY>` |
| 部分公共接口 | 可选认证 | `optional_auth` 依赖，兼容以上两种 |

部署模式默认为 `cloud`，上述认证行为不变。`DEPLOYMENT_MODE=local` 时，应用配置和本地启动器均强制使用 `127.0.0.1`；`optional_auth` 允许无凭据的本机 HTTP 请求，两个 WebSocket 入口允许空 `token`，边端专用接口仍按 `edge_only` 校验边端身份。`/dc24/` 返回同一前端 `dist/index.html` 时注入 `window.__BACKEND_BASE_URL__` 和 `window.__DEPLOYMENT_MODE__`，供页面、请求及 WS 工具识别部署状态；没有新增认证或部署状态 REST 端点。

### OpenAPI 契约（唯一事实源）

机器可读契约入库于 [`docs/api/openapi.json`](./openapi.json)，由 FastAPI 自动生成。**修改任何后端路由后**，在仓库根执行以下命令刷新并随代码提交：

```bash
uv run python scripts/export_openapi.py
```

> 新鲜度机制（issue #49 决策）：采用手动导出命令，不做 CI 校验——本项目无 CI 流水线，端点变更频率低，文档评审时核对 openapi.json diff 即可。

---

## 1. 认证接口

### 1.1 用户登录

```
POST /api/auth/login
```

**请求体** (`LoginRequest`)：

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `password` | `string` | ✅ | 管理密码（默认 `admin123`） |

**响应** (`TokenResponse`)：

| 字段 | 类型 | 说明 |
|------|------|------|
| `access_token` | `string` | JWT Token |
| `token_type` | `string` | 固定 `"bearer"` |

**调用方**：`views/Login.vue` → `api/auth.js::login()`

认证依赖同时兼容 JWT Bearer 与边端 API Key，具体适用端点见下文。令牌生成、校验和认证依赖的函数签名以 `server/app/api/auth.py` 源码 docstring 为准，不在 API 文档复制内部函数接口。

---

## 2. Dashboard 总览

2026-10-21：设备最新诊断摘要改由数据库统一筛选（`analyzed_at` 降序、同时间 `id` 降序），不加载完整算法大字段。告警四项统计合并为一次条件聚合；有设备时总览共三次 SELECT，响应字段不变。

### 2.1 获取设备总览

```
GET /api/dashboard/
```

**参数**：无（仅需认证）

**响应** (`dict`)：

| 字段路径 | 类型 | 说明 |
|---------|------|------|
| `data.devices` | `List[Device]` | 全部设备列表及状态 |
| `data.diagnosis` | `dict` | device_id → 最新 channel=0/none 批次诊断摘要 |
| `data.alarm_stats` | `dict` | 告警统计（按级别分组） |

**内部常量**：

- `VALID_FAULT_TYPES`：17 种有效故障类型白名单
- `BEARING_FAULT_MAP`：轴承频率指示器 → 中文故障名映射

设备项和诊断摘要使用两维状态、health_score 与 coverage；离线通过 is_offline/is_online 单独表达，不替代诊断结论。没有有效评估时分数为 null，不能沿用旧“离线才空分”规则。摘要只取批次 channel=0、denoise=none，手动通道计算不覆盖它。

**调用方**：`views/Dashboard.vue` → `api/dashboard.js::getDeviceInfo()`

---

## 3. 设备管理

### 3.1 获取所有设备列表

```
GET /api/devices/
```

**响应** (`dict`)：

| 字段路径 | 类型 | 说明 |
|---------|------|------|
| `data` | `List[Device]` | 设备完整字段列表 |

**返回字段包含**：设备身份/配置、`evaluation_status/diagnosis_conclusion/health_score/coverage` 与独立 `is_online/last_seen_at`；不返回旧诊断 status。runtime、采样、通道、阈值与机械参数字段仍按设备配置读取。

**调用方**：`views/Settings.vue`, `views/Alarm.vue`, `views/Monitor.vue` → `api/devices.js::getDevices()`

---

### 3.2 获取设备配置

```
GET /api/devices/{device_id}/config
```

**路径参数**：

| 参数 | 类型 | 说明 |
|------|------|------|
| `device_id` | `string` | 设备编号 |

**响应**：设备完整配置（含 `gear_teeth`, `bearing_params`, `channel_names` 等）

**调用方**：`views/Settings.vue` → `api/devices.js::getDeviceConfig(deviceId)`

---

### 3.3 更新设备配置

```
PUT /api/devices/{device_id}/config
```

**路径参数**：`device_id: string`

**请求体** (`dict`)：

| 可更新字段 | 类型 | 说明 |
|-----------|------|------|
| `upload_interval` | `int` | 自动采集上传间隔(秒) |
| `task_poll_interval` | `int` | 任务轮询间隔(秒) |
| `sample_rate` | `int` | 采样率 Hz |
| `window_seconds` | `int` | 采集窗口秒数 |
| `channel_count` | `int` | 通道数 |
| `channel_names` | `dict` | 通道名称映射 |
| `gear_teeth` | `dict` | 齿轮参数 |
| `bearing_params` | `dict` | 轴承参数 |
| `compression_enabled` | `int` | 压缩开关 (0/1) |
| `downsample_ratio` | `int` | 降采样压缩比 |

**调用方**：`views/Settings.vue` → `api/devices.js::updateDeviceConfig(deviceId, payload)`

---

### 3.4 批量更新设备配置

```
PUT /api/devices/batch-config
```

**请求体** (`dict`)：同上，应用到所有设备

**响应**：`{ updated_count, updated_fields }`

**调用方**：`views/Settings.vue` → `api/devices.js::updateBatchDeviceConfig(payload)`

---

### 3.5 获取边端运行配置

```
GET /api/devices/edge/config?device_id={device_id}
```

**查询参数**：`device_id: string`

**响应**：

| 字段 | 类型 | 说明 |
|------|------|------|
| `device_id` | `string` | 设备编号 |
| `upload_interval` | `int` | 上传间隔 |
| `task_poll_interval` | `int` | 任务轮询间隔 |
| `sample_rate` | `int` | 采样率 |
| `window_seconds` | `int` | 窗口时长 |
| `channel_count` | `int` | 通道数 |
| `compression_enabled` | `int` | 压缩开关 |
| `downsample_ratio` | `int` | 降采样比 |

**调用方**：边端（Rust `edge/acquire/`；旧 `edge_client.py` 已随 2026-11 布局重构退役）启动时拉取

---

### 3.6 获取告警阈值

```
GET /api/devices/{device_id}/alarm-thresholds
```

**响应**：

| 字段 | 类型 | 说明 |
|------|------|------|
| `alarm_thresholds` | `dict` | 原始配置 |
| `effective_thresholds` | `dict` | 生效阈值（含默认值回退） |

**可配置指标**：`rms`, `peak`, `kurtosis`, `crest_factor`（每项含 `warning` / `critical` 两级）

**调用方**：`views/Settings.vue` → `api/devices.js::getAlarmThresholds(deviceId)`

---

### 3.7 更新告警阈值

```
PUT /api/devices/{device_id}/alarm-thresholds
```

**请求体** (`dict`)：阈值配置对象

**调用方**：`views/Settings.vue` → `api/devices.js::updateAlarmThresholds(deviceId, payload)`

---

## 4. 实时监测

2026-10-21：`/latest` 不再额外加载一条完整波形用于判断未使用的特殊标记，最新诊断只选取转频列；`/history` 通过批次 IN 查询消除 N+1。有数据时分别最多四次（特殊优先回退时五次）和两次 SELECT。保留既有批次选择与返回格式；`limit` 目前仍是兼容参数，不裁剪通道。

### 4.1 获取最新监测数据

```
GET /api/monitor/latest?device_id={device_id}&prefer_special={prefer_special}&limit={limit}
```

**查询参数**：

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `device_id` | `string` | `"WTG-001"` | 设备编号 |
| `prefer_special` | `bool` | `false` | 优先取特殊采集批次 |
| `limit` | `int` | `3` | 返回通道数 |

**响应**：每条含 `data`（时域）、`fft_freq`、`fft_amp`、`channel_name` 等。FFT 对最多 `FFT_POINTS` 个采样完整计算后再按 `FFT_MAX_FREQ` 截断显示；采用去均值、周期 Hann 和单边峰值幅值，频率单位 Hz、幅值单位与输入一致，DC/Nyquist 不翻倍。

**内部常量**：

- `TIME_DOMAIN_POINTS = 2560`（时域返回点数）
- `FFT_POINTS = 25600`（FFT用1秒数据）
- `FFT_MAX_FREQ = 5000`（FFT最高返回频率）

**调用方**：`views/Monitor.vue` → `api/monitor.js::getRealtimeVibrationData()`

---

### 4.2 获取历史监测数据

```
GET /api/monitor/history?device_id={device_id}&channel={channel}&batches={batches}&include_special={include_special}
```

**查询参数**：

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `device_id` | `string` | `"WTG-001"` | 设备编号 |
| `channel` | `int` | `1` | 通道号 |
| `batches` | `int` | `16` | 返回批次数量 |
| `include_special` | `bool` | `true` | 包含特殊批次 |

**调用方**：`views/Monitor.vue`

---

## 5. 数据采集任务

### 5.1 发起采集请求

```
POST /api/collect/request?device_id={device_id}&sample_rate={sample_rate}&duration={duration}
```

**查询参数**：

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `device_id` | `string` | — | 目标设备 |
| `sample_rate` | `int` | `25600` | 采样率 |
| `duration` | `int` | `10` | 采集时长(秒) |

**响应**：`{ task_id, status, sample_rate, duration, created_at }`

**调用方**：`views/Monitor.vue` → `api/system.js::requestCollection()`

---

### 5.2 边端轮询待执行任务

```
GET /api/collect/tasks?device_id={device_id}
```

**响应**：`{ has_task, task_id, device_id, sample_rate, duration }`

**调用方**：边端（Rust `edge/acquire/`；旧 `edge_client.py` 已退役）

---

### 5.3 标记任务完成

```
POST /api/collect/tasks/{task_id}/complete?batch_index={batch_index}
```

**调用方**：边端（Rust `edge/acquire/`；旧 `edge_client.py` 已退役）

---

### 5.4 查询任务状态

```
GET /api/collect/tasks/{task_id}/status
```

**响应**：任务完整状态（含 `started_at`, `completed_at`, `result_batch_index`, `error_message`）

**调用方**：`views/Monitor.vue` → `api/system.js::getTaskStatus()`

---

### 5.5 采集历史

```
GET /api/collect/history?device_id={device_id}&limit={limit}
```

**调用方**：前端采集任务历史页面

---

### 5.6 DC24 实时采集边端

`POST /api/acquisition/remote-recordings` 接受 `{agent_id, sample_rate?, duration?}`，返回统一采集任务快照。省略时使用所选设备的有效配置；采样率必须是边端报告的档位。原件暂存路径由边端心跳提供，用户不填写。请求可复用同采样率示波，或自动创建临时会话并在录制结束后关闭；不会打断不同档位的示波。`GET /api/acquisition/jobs/{id}` 返回实际进度与错误。采集完成后走已有流式上传、云端文件保存和数据库登记诊断批次；旧 `/api/collect` 不再是监测页的 DC24 入口。

`POST /api/acquisition/agents/heartbeat` 的 `state.transport` 可选，真实边端上报 `jmserver`、`python_tcp` 或 `rust_tcp`。`GET /api/acquisition/agents` 返回该字段供本机启动器识别连接方式。没有该字段的旧真实边端按 `python_tcp` 处理。三种方式的采集来源均为 `dc24_tcp`，已保存记录在 `metadata.transport` 中标记本次连接方式。

采样率档位表是采集侧硬件知识，云端不持有：边端心跳在 `state.sample_rates` 上报支持档位，`GET /api/acquisition/capabilities` 只回答服务身份与通道配置（不返回 `sample_rates`）。实时示波 `POST /sessions` 按所选边端上报的档位当场校验（不在列 422）；保存任务创建时不预知档位，非法档位由采集端执行时拒绝并置任务 `failed`（`error_message` 携带原因），前端两者均可见。

`POST /api/acquisition/jobs` 与 `POST /api/acquisition/sessions/{session_id}/record` 均接受 `enabled_channels`：非空、无重复的真实通道号数组，默认取 `GET /api/acquisition/capabilities` 返回的 `data.channels`。有效集合由后端统一配置 `DC24_CHANNELS` 决定；硬件原始文件始终保存四路，只有启用通道显示并生成诊断数据。任务快照返回实际 `enabled_channels`。

完整任务经 `POST /api/acquisition/jobs/{job_id}/upload` 或 `POST /api/acquisition/jobs/{job_id}/finish-stream` 完成后，按 `DC24_DIAGNOSIS_WINDOW_SECONDS`（默认 5 秒）自动登记特殊诊断批次并交给现有 worker。远程单次任务仍向 `/upload?agent_id=...` 发送 ZIP 请求体；本地单次任务不打包，也不上传副本，改为 `/upload?agent_id=...&local_directory=现场任务目录绝对路径`。两种 `/upload` 输入共用元数据、CSV、显示分析和诊断登记校验；单次 record 尚未生成 `counts.i32` 时，后端在现场原目录由已校验 CSV 生成该统一读取文件，不伪造计数。

远程流式边端先 PUT 五个原始文件，再以无请求体的 `finish-stream` 完成；本地流式边端不 PUT 文件，发送 `{ "local_directory": "现场任务目录绝对路径" }`。本地目录输入仅由 `DEPLOYMENT_MODE=local` 接受，后端校验五件套、元数据和 counts 长度，并在 `data.metadata.local_directory` 返回实际登记目录。任务文件下载、任务波形与诊断均直接读取此目录；远程任务仍读取后端上传目录。响应 `data.metadata.diagnosis_device_id` 为真实 agent 对应的 Device，`data.metadata.diagnosis_batches` 为窗口批次号列表；重复完成通知保持幂等，不重复创建批次。结果显示继续使用既有 DataView、Diagnosis、Alarm 与 Monitor API，不增加本地专用结果端点。操作见 [DC24 现场采集](../DC24_ACQUISITION.md)。

## 6. 数据查看与诊断 (data_view)

> Router Prefix: `/api/data`
> Tag: `振动数据查看`

### 6.1 设备与批次查询

#### 6.1.1 获取所有设备批次列表

```
GET /api/data/devices
```

**响应**：设备列表及其批次、诊断概要

#### 6.1.2 获取某设备批次

```
GET /api/data/{device_id}/batches?include_special={include_special}
```

**参数**：`include_special: bool = True`

两个批次列表的每项均保留旧 `channel_count`，并返回实际 `channels` 升序数组与 `source_kind`（DC24 文件批次为 `dc24_counts`，数据库数组为 `null`）。例如仅存 CH4 时返回 `channels: [4]`、`channel_count: 1`；前端按该数组选择和请求通道，不从数量推测连续编号。批次摘要 `sample_rate` 是显示采样率。旧 NULL 记录在启动迁移中物化为统一配置采样率以保持旧显示语义，设备采样率另存诊断覆盖；普通新记录没有覆盖，显示与诊断采样率相同。

#### 6.1.3 获取某通道原始时域数据

```
GET /api/data/{device_id}/{batch_index}/{channel}?detrend={detrend}&denoise={denoise}
```

**参数**：

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `detrend` | `bool` | `False` | 线性去趋势 |
| `denoise` | `str` | `"none"` | 预处理方法 |

#### 6.1.4 删除某设备所有特殊批次

```
DELETE /api/data/{device_id}/special
```

#### 6.1.5 删除某批次

```
DELETE /api/data/{device_id}/{batch_index}
```

---

### 6.2 频谱分析

三个端点均在业务层先截取最多 5 秒，再去趋势/去噪并复用现有线程池计算。完整数值表示先于展示截断生成；数学定义见 [基础数值表示契约](../algorithms/numeric/INDEX.md)。

#### 6.2.1 FFT 频谱

```
GET /api/data/{device_id}/{batch_index}/{channel}/fft?max_freq={max_freq}&detrend={detrend}&denoise={denoise}
```

| 参数 | 类型 | 默认值 | 约束 | 说明 |
|------|------|--------|------|------|
| `max_freq` | `Optional[int]` | `5000` | — | 最大频率 |
| `detrend` | `bool` | `False` | — | 线性去趋势 |
| `denoise` | `str` | `"none"` | — | 预处理方法 |

**响应 data**：`{device_id, batch_index, channel, channel_name, sample_rate, is_special, fft_freq, fft_amp}`。`fft_freq` 为 Hz，保留两位小数；`fft_amp` 为去均值、周期 Hann 相干增益补偿后的单边峰值幅值，保留四位小数，单位与输入一致。DC/Nyquist 不翻倍；`max_freq` 只截断显示，传空值时不截断。

#### 6.2.2 STFT 时频谱

```
GET /api/data/{device_id}/{batch_index}/{channel}/stft?max_freq={max_freq}&nperseg={nperseg}&noverlap={noverlap}&detrend={detrend}&denoise={denoise}
```

| 参数 | 类型 | 默认值 | 约束 | 说明 |
|------|------|--------|------|------|
| `max_freq` | `Optional[int]` | `5000` | — | 最大频率 |
| `nperseg` | `int` | `512` | `ge=64, le=4096` | 窗口长度 |
| `noverlap` | `int` | `256` | `ge=0, le=4095` | 重叠长度 |
| `detrend` | `bool` | `False` | — | 线性去趋势 |
| `denoise` | `str` | `"none"` | — | 预处理方法 |

**注意**：该端点为 `async def`，核心计算放入线程池。实际窗口随短记录缩小，重叠不超过实际窗口减 1，FFT 长度至少覆盖实际窗口。

**响应 data**：`{device_id, batch_index, channel, channel_name, sample_rate, is_special, time, freq, magnitude}`。`time` 为秒、`freq` 为 Hz；`magnitude` 形状为 `(frequency, time)`，由单边峰值幅值计算 `20*log10(amplitude+1e-10)` dB。两端补零使首帧时间通常为 0；`max_freq` 只截断显示。

#### 6.2.3 统计特征指标

```
GET /api/data/{device_id}/{batch_index}/{channel}/stats?window_size={window_size}&step={step}&detrend={detrend}&denoise={denoise}
```

| 参数 | 类型 | 默认值 | 约束 | 说明 |
|------|------|--------|------|------|
| `window_size` | `int` | `1024` | `ge=64, le=8192` | 窗口大小 |
| `step` | `Optional[int]` | `None` | `ge=1, le=4096` | 滑动步长 |
| `detrend` | `bool` | `False` | — | 线性去趋势 |
| `denoise` | `str` | `"none"` | — | 预处理方法 |

**响应 data**：包含 `peak/rms/kurtosis/skewness/margin/shape_factor/impulse_factor/crest_factor`、`windowed_kurtosis`、`window_series` 和 `window_params`，以及设备/批次/通道元数据。总体指标使用 5 秒限制内的完整信号；窗口序列只使用周期 Hann 完整窗口，`window_params` 返回实际窗口和步长。绘图抽点不参与统计。

---

### 6.3 包络与阶次分析

#### 6.3.1 包络谱分析

```
GET /api/data/{device_id}/{batch_index}/{channel}/envelope?max_freq={max_freq}&detrend={detrend}&method={method}&denoise={denoise}
```

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `max_freq` | `Optional[int]` | `1000` | 最大包络频率 |
| `detrend` | `bool` | `False` | 去趋势 |
| `method` | `str` | `"envelope"` | 包络方法 |
| `denoise` | `str` | `"none"` | 去噪方法 |

高级轴承补充参数：`rot_freq_hz` 为可选正值恒转频 Hz；`target_fault` 为 BPFO/BPFI/BSF/FTF，`target_frequency_hz` 或 `period_samples` 给 MCKD 显式周期；`comb_frequencies_hz` 使用重复 query 参数传多个正频率，`comb_is_stable=true` 表示调用方确认整段梳状干扰稳定。完整约束以 OpenAPI 为准。

**注意**：该端点为 `async def`。`max_freq` 只截断展示频谱，不改变完整分析范围或诊断结果。

**响应 data（新契约）**：

- `spectrum`：`{frequency_hz, amplitude, amplitude_unit, scaling}`；标准包络为 `single_sided_amplitude`。
- `band`：`{low_hz, high_hz, center_hz, width_hz}`，为实际滤波频带。
- `features`：`spectral_power_proxy`（幅值平方和）、`spectral_power_unit`、故障频率及谐波能量比。
- `evaluation`：业务对象评估使用 `{evaluation_status, indicators}`；算法指标内部的 not_evaluable 带 reason 和未知显著性，不表示未检出或健康。顶层完整 Domain 另有结论、分数与覆盖。
- 另含 `method/strategy/rot_freq_hz/envelope_low_pass_hz` 和方法元数据；不再返回 `envelope_freq`、`envelope_amp` 或顶层 `fault_indicators`。

当前高级方法标识为 `filter_bank_sk/spectral_kurtosis/cpw/med/mckd/teager/sc_scoh`，不接受旧 kurtogram 冒名。计算态保留在 analysis，与业务 evaluation_status 分开；无稳定 CPW 先验不生成谱，MCKD 缺目标实际 MED 并保存请求/回退。SC/SCoh 以 evaluation_kind 区分专属指标，cyclic_spectrum 的循环/载波 Hz、SC 输入平方/Hz 与无量纲 SCoh 保留；TEO 包络谱为输入平方单位。

#### 6.3.2 阶次跟踪

```
GET /api/data/{device_id}/{batch_index}/{channel}/order?freq_min={freq_min}&freq_max={freq_max}&samples_per_rev={samples_per_rev}&max_order={max_order}&rot_freq={rot_freq}&detrend={detrend}&denoise={denoise}
```

| 参数 | 类型 | 默认值 | 约束 | 说明 |
|------|------|--------|------|------|
| `freq_min` | `float` | `10.0` | `ge=1.0, le=500.0` | 转频搜索下限 |
| `freq_max` | `float` | `100.0` | `ge=1.0, le=500.0` | 转频搜索上限 |
| `samples_per_rev` | `int` | `1024` | `ge=64, le=4096` | 每转采样点数 |
| `max_order` | `int` | `50` | `ge=5, le=200` | 最大阶次 |
| `rot_freq` | `Optional[float]` | `None` | `ge=1.0, le=500.0` | 已知转频（可选） |
| `detrend` | `bool` | `False` | — | 去趋势 |
| `denoise` | `str` | `"none"` | — | 预处理方法 |

**注意**：该端点为 `async def`

**响应与算法契约（2026-11-08）**：响应字段不变。`orders` 为 FFT bin 阶次轴，`spectrum` 为输入单位下的 `single_sided_amplitude`，两者保留六位小数；不再使用窗能量归一化幅值。已知 `rot_freq` 走恒速等角采样；自动模式按局部转频 CV 区分逐帧谱平均与 STFT 连续相位重采样，单帧或 slow 失败也会尝试 fast。快速变速无可靠脊线、持续触及搜索边界或标量估计不可判定时返回 HTTP 400，不默认 10 Hz、不返回伪正常谱。转速估计使用未去噪信号，`denoise` 只影响重采样输入。仅更新已有 `channel=0/denoise_method="none"` 批次记录（兼容两列均 NULL 的旧记录）；无记录时不创建健康诊断，通道缓存不被覆盖。

#### 6.3.3 倒谱分析

```
GET /api/data/{device_id}/{batch_index}/{channel}/cepstrum?max_quefrency={max_quefrency}&detrend={detrend}&denoise={denoise}
```

| 参数 | 类型 | 默认值 | 约束 | 说明 |
|------|------|--------|------|------|
| `max_quefrency` | `float` | `500.0` | `ge=10.0, le=2000.0` | 最大倒频率 |
| `detrend` | `bool` | `False` | — | 线性去趋势 |
| `denoise` | `str` | `"none"` | — | 预处理方法 |

**注意**：该端点为 `async def`。倒谱算法内部倒频率单位为秒，HTTP 查询与响应使用毫秒。

**响应 data**：`{device_id, batch_index, channel, channel_name, sample_rate, is_special, max_quefrency, quefrency, cepstrum, peaks}`。`quefrency` 为非负倒频率轴（ms），`cepstrum` 为周期 Hann、去均值 log 幅值谱的实 IFFT，不是 log-power 倒谱。`peaks` 含 `{quefrency_ms, freq_hz, amplitude}`；`freq_hz=1/quefrency_s` 表示谱线间隔，显示峰不构成机械故障阈值。

---

### 6.4 齿轮与综合诊断

#### 6.4.1 齿轮诊断分析

```
GET /api/data/{device_id}/{batch_index}/{channel}/gear?method={method}&denoise={denoise}&rot_freq_hz={rot_freq_hz}
```

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `method` | `str` | `"standard"` | 齿轮分析方法 |
| `denoise` | `str` | `"none"` | 去噪方法 |

**注意**：该端点为 `async def`

gear/analyze/full-analysis 生产请求统一精确 DiagnosisKey，成功后追加通道缓存，不更新 channel=0 摘要。去噪失败结构化 422，其他业务参数 ValueError 为字符串 detail 的 422；前端错误工具需同时处理这些形状。

**齿轮对象契约（2026-11-11）**：定轴结果的规范指标来自 `evaluation.indicators`，`fault_indicators` 是兼容视图；TSA 采样率是点/转，缺历史的 NA4/NB4 保留未知。设备或当前通道含行星专属配置时进入同一行星入口，不因缺某项几何退回定轴。行星配置须显式含 `gear_type=planetary`、`sun/ring/planet/planet_count`、`reference_axis=sun|carrier`、`fixed_member=ring`；不按其他通道或 input 齿数推断。

行星响应 `method=planetary_gear`、`is_planetary=true`，稳定字段如下：

| 字段 | 含义 |
|------|------|
| `analysis_status` | 方法表示/指标计算是否完成 |
| `evaluation_status`、`diagnosis_conclusion` | 评估状态与结论分开；缺可比基线为 not_evaluable/unknown |
| `mechanical_model` | 固定齿圈模型、参考轴、齿数、carrier/mesh/相对自转及事件候选 |
| `sideband_analysis` | carrier 间隔 SER、网格观测和可评估原因 |
| `metrics` | 原始 FM0/矩/CAR/历史指标，含值、单位、状态、原因 |
| `planetary_methods` | narrowband/fullband/highpass/tsa_residual 的谱、峰、指标、细节与状态 |
| `tsa` | 同步轴、完整转数、每转点数；不足时为空 |
| `evaluation` | 基线评估、原因与未消费指标；不以运动学候选命名具体损伤 |
| `validation` | 合成物理向量与真实效果未验证的边界 |

方法谱 `points` 是 `[order,amplitude]` 绘图摘要，保留 `order_resolution/total_revolutions/amplitude_scaling/samples_per_revolution`；只在响应边界抽点。原始矩和 SER 无已验证可比基线时不进入健康票或告警。当前 HTTP 不接收任意健康基线 JSON；Python 业务入口可显式传结构化 baseline/history，不能把保存过一次诊断等同于已有健康标定。

#### 6.4.2 综合故障诊断分析（统一入口）

```
GET /api/data/{device_id}/{batch_index}/{channel}/analyze?denoise={denoise}&rot_freq_hz={rot_freq_hz}
```

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `denoise` | `str` | `"none"` | 去噪方法 |
| `rot_freq_hz` | `float/null` | `null` | 可选恒定参考轴转频，正数 Hz；未给时自动工况分析 |

**注意**：该端点为 `async def`

#### 6.4.3 全算法对比分析

```
GET /api/data/{device_id}/{batch_index}/{channel}/full-analysis?denoise={denoise}&rot_freq_hz={rot_freq_hz}
```

**注意**：该端点为 `async def`

---

### 6.5 研究方法元数据与独立分析

#### 6.5.1 获取分析方法元数据

```
GET /api/data/method-info
```

**响应**：当前源码所开放方法的分类、名称、前提与状态；前端据此动态渲染，不固定方法总数。未迁移的复合研究流程不得显示为已接入融合。

#### 6.5.2 独立运行单个/全部分析方法

```
GET /api/data/{device_id}/{batch_index}/{channel}/method-analysis?method={method}&denoise={denoise}&detrend={detrend}
```

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `method` | `str` | `"all"` | 方法标识或 `"all"` |

**注意**：该端点为 `async def`

`method-analysis` 开放 `planetary_narrowband`、`planetary_fullband`、`planetary_tsa_residual`、`planetary_highpass` 四条基础行星路径，可传正 `rot_freq_hz` 声明所选参考轴恒转频；`gear_advanced` 对行星配置运行同一对象 Pipeline。缺基线可正常返回 HTTP 200 的原始证据与 unknown；非法旧方法标识返回 HTTP 400。旧 `planetary_tsa_envelope/planetary_hp_envelope/planetary_vmd_demod/planetary_sc_scoh/planetary_msb` 不作为当前可用方法，完整复合流程归 #75。

#### 6.5.3 研究级多算法集成诊断

```
GET /api/data/{device_id}/{batch_index}/{channel}/research-analysis?detrend={detrend}&profile={profile}&denoise={denoise}&max_seconds={max_seconds}
```

| 参数 | 类型 | 默认值 | 约束 | 说明 |
|------|------|--------|------|------|
| `profile` | `str` | `"balanced"` | — | 诊断配置：balanced/exhaustive |
| `max_seconds` | `float` | `5.0` | `ge=1.0, le=10.0` | 信号截断秒数 |

**注意**：该端点为 `async def`

---

#### 6.5.4 复合流程研究分析

```
POST /api/data/{device_id}/{batch_index}/{channel}/composite-analysis
```

请求体含 `method`、可选正值 `rot_freq_hz`、`options` 对象和可选 `alignment` 对象。method 为 `composite_vmd_amfm/composite_msb/composite_cvs_med_msb/composite_vmd_ica/composite_mswpee`；元数据 category=composite、research_only=true、production_eligible=false。POST 使用原始记录并先执行最多 5 秒业务窗口，不隐式增加去噪/去趋势。

`options` 控制算法族资源与数学参数；模态、迭代、滤波长度、段长、小波层数/尺度和分量数均有上限，准确约束以源码和 OpenAPI 为准。`alignment` 用于 CVS，包含逐样本 carrier/planet 连续相位 rad、行星方位/编号、传感器方位与窗口、相对自转 Hz、角域点/转及最少独立重组圈。它必须来自实际对齐记录，不能由振动或齿数伪造零位；具体数学责任见 [复合契约](../algorithms/composite/INDEX.md)。

GET `method-analysis` 同样接受这五个 method，但没有 options/alignment 载荷；额外 `denoise!=none` 或 `detrend=true` 返回 400 防止隐式附加阶段。CVS 无相位时返回明确缺前提结果，不回退原信号。

| 响应/错误 | 语义 |
|-----------|------|
| HTTP 200 | 研究计算或合法前提不足结果；后者 analysis.status=indeterminate 并有 reason |
| HTTP 400 | 畸形几何、非法数学/资源参数、无效 alignment 或不允许的隐式前处理 |
| HTTP 404 | 指定采样数据不存在 |
| HTTP 422 | 请求体 method/类型/非正转频等校验失败 |

响应 data 顶层为完整 Domain、内部 `method`、请求 `analysis_method` 与记录身份，另含 `analysis {status,stages,data,metrics,reason}`、研究原始 `evaluation`、research_only/production_eligible 与共同 evidence_family。Domain 固定 not_evaluable/unknown/null、coverage=none，不再携带空的旧故障概率/生产指标字段。计算状态和阶段状态不等于诊断结论，未标定指标 warning/critical 为 null。

大型原始模态/源数组留在算法内；HTTP 返回中心 Hz、有效区间、选择、ICA 秩/收敛、CVS 圈/覆盖、MED 迭代历史与摘要曲线。AM/FM 图最多 800 点显示抽样；MSB 返回有限网格四阶幅值/相干。空值保留 null，抽点不改变完整分析。

复合结果不进入 runtime 聚合、Device/Diagnosis 生产缓存或告警；研究 all/ensemble 也不写生产诊断缓存。生产重新诊断须用相应生产入口。

### 6.6 诊断结果操作

#### 6.6.1 查询通道诊断结果

```
GET /api/data/{device_id}/{batch_index}/{channel}/diagnosis?denoise_method={denoise_method}
```

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `denoise_method` | `str` | `none` | 精确去噪缓存身份，不跨方法回退 |

只读精确四元键最新行，按 analyzed_at/id 排序；没有精确行返回 404。符合键但旧 engine_result 缺版本或不合法时，HTTP 200 返回规范 not_evaluable/unknown/null、coverage=none 与 reason=stored_contract_requires_reanalysis。不回退 full_analysis、order_analysis、其他通道/去噪或批次 JSON。

响应使用 DiagnosisResponse。集成结果可附 bearing/gear 代表对象、全部 bearing_results/gear_results、time_features、rot_freq_hz 和 ensemble；每个局部对象仍有完整 Domain。ensemble 只描述 profile、dependency_policy 与 object_fusion，不再返回旧票数/最佳方法/概率协议。局部原始谱和指标保留自己的分析/评估语义。

#### 6.6.2 更新批次诊断结果

```
PUT /api/data/{device_id}/{batch_index}/diagnosis
```

**请求体**：

| 字段 | 类型 | 说明 |
|------|------|------|
| `rot_freq` | `float` | JSON 对象中的有限正数，只更新准确 channel=0/none 批次转频 |

不再接收 order_analysis。无批次摘要返回 404，非法转频 422；不创建诊断、不写通道缓存、不修改状态/分数或 analyzed_at。

#### 6.6.3 单批次重新诊断

```
POST /api/data/{device_id}/{batch_index}/reanalyze
```

**说明**：与后台 worker 复用 process_batch，在线程池/单批信号量内重新计算，追加所有通道与 channel=0 摘要、标记原始数据、生成规范告警并一次 commit。设备不存在 404，业务输入不合法 422；不以在线状态作为计算前提。响应是完整批次 Domain，含 channels 与实际 `batch_index`；失败 rollback，成功 commit 后才推 WS。

无请求体或空对象保持原批次、原时间范围和原通道的旧重新诊断行为。仅 `source_kind=dc24_counts` 的文件批次接受以下可选选择对象；提供任一范围或通道字段即创建新的 `is_special=1` 批次，再进入同一 `process_batch`，原批次和原始文件不变：

| 字段 | 类型 | 说明 |
|------|------|------|
| `start_sample` / `end_sample` | `int` | 可选的半开样本区间，须同时提供且 start < end |
| `start_time` / `end_time` | `float` | 可选的半开秒区间，须同时提供；与样本区间互斥，按原批次采样率换算 |
| `channels` | `int[]` | 可选的非空、无重复真实通道集合，可包含原任务未启用通道；缺省沿用原批次实际通道 |

新区间必须位于原始文件全长内，而非仅限当前窗口。响应 `batch_index` 是新特殊批次身份，DataView 据此切换到新结果。非文件批次携带这些额外字段返回 422。

#### 6.6.4 全部批次重新诊断

```
POST /api/data/{device_id}/reanalyze-all
```

**说明**：逐批次串行执行以避免 OOM，返回 `{total, updated, errors, results}`

#### 6.6.5 已有证据直接重评

```
POST /api/data/{device_id}/{batch_index}/{channel}/reevaluate?denoise_method=none
```

读取精确键规范 Evidence，不运行算法或重读信号；追加新诊断历史行并返回 DiagnosisResponse，不更新设备批次摘要。无精确缓存 404，旧 JSON 需要重新分析时 409；合法规范缓存按统一策略重评，保持局部未知与 coverage。

---

### 6.7 CSV 导出

```
GET /api/data/{device_id}/{batch_index}/{channel}/export?detrend={detrend}&denoise={denoise}
```

**响应**：`StreamingResponse`（`text/csv; charset=utf-8-sig`，带 `Content-Disposition` 附件头）

**调用方**：`views/DataView.vue` → `window.open()`

---

## 7. 告警管理

### 7.1 获取告警列表

```
GET /api/alarms/?page={page}&size={size}&level={level}&resolved={resolved}&device_id={device_id}
```

**查询参数**：

| 参数 | 类型 | 默认值 | 约束 | 说明 |
|------|------|--------|------|------|
| `page` | `int` | `1` | `ge=1` | 页码 |
| `size` | `int` | `10` | `ge=1, le=100` | 每页条数 |
| `level` | `Optional[str]` | `None` | — | 级别过滤 |
| `resolved` | `Optional[int]` | `None` | — | 是否已处理 |
| `device_id` | `Optional[str]` | `None` | — | 设备过滤 |

**响应**：`{ code, data: { items, total, page, size } }`

**调用方**：`views/Alarm.vue` → `api/alarms.js::getHistoryAlarmList()`

---

### 7.2 处理告警

```
POST /api/alarms/{alarm_id}/resolve
```

**调用方**：`views/Alarm.vue` → `api/alarms.js::updateAlarmStatus(alarmId)`

---

### 7.3 删除告警

```
DELETE /api/alarms/{alarm_id}
```

**调用方**：`views/Alarm.vue` → `api/alarms.js::deleteAlarm(alarmId)`

---

## 8. 系统日志

### 8.1 获取日志

```
GET /api/logs/?lines={lines}
```

**查询参数**：`lines: int = 200`

**说明**：优先返回内存环形缓冲区日志；Linux 环境下追加 `journalctl -u CNN` 输出

**调用方**：`views/Logs.vue` → `api/system.js::getSystemLogs()`

---

## 9. 边端数据接入

### 9.1 数据上传

```
POST /api/ingest/
```

**请求体** (`dict`)：

| 字段 | 类型 | 说明 |
|------|------|------|
| `device_id` | `string` | 设备编号 |
| `channels` | `List[dict]` | 通道数据列表（`{channel, data, sample_rate}`） |
| `compressed_data` | `Optional[str]` | Base64编码的压缩数据（替代 `channels`） |
| `batch_index` | `Optional[int]` | 指定批次号 |
| `is_special` | `Optional[int]` | 是否特殊采集 |

**内部辅助函数**：

- `_decompress_channels(payload)`：支持 `compressed_data`（base64+zlib+msgpack/json）和原图模式
- `_get_next_batch_index(db, device_id, is_special)`：普通数据 1~16 循环覆盖，特殊数据从 101 起自增永不覆盖

**调用方**：边端（Rust `edge/acquire/`；旧 `edge_client.py` 已退役）

---

## 10. WebSocket 实时推送

### 10.1 监测数据推送

```
WS /ws/monitor?token={token}
```

**连接流程**：

1. 前端连接 WebSocket，携带 `token` 查询参数
2. 后端校验 `token`，通过后 `manager.connect(websocket)`
3. 心跳机制：前端发送 `{"type":"ping"}`，后端回复 `{"type":"pong"}`

**推送事件类型**：

| 事件类型 | 来源 | 说明 |
|---------|------|------|
| `sensor_update` | `ingest.py` | 新传感器数据到达 |
| `diagnosis_update` | `diagnosis_workflow.py` | commit 后发布完整批次 Domain 与 channels |
| `new_alarm` | `diagnosis_workflow.py` | 同事务告警提交后通知 id/title/level/channel |
| `device_online` | `offline_monitor.py` | 设备上线 |
| `device_offline` | `offline_monitor.py` | 设备离线 |

**前端订阅**：`views/Dashboard.vue`, `views/Monitor.vue`

### 10.2 DC24 实时示波窗口推送（2026-11 新增，issue #51）

```
WS /ws/acquisition/sessions/{session_id}/view?token={token}
```

网页读取实时窗口的主通道：边端 `POST /sessions/{id}/frames` 上报保持 HTTP 不变；原 REST `GET /sessions/{id}/view` 轮询保留作兼容与回退，两者共用 `build_view_payload()` 同一套窗口计算。

**连接**：`token` 查询参数经 `verify_token_string` 校验（浏览器 WS 无法携带 Authorization 头）；无效令牌以 `WS_1008` 拒绝；会话不存在（后端可能已重启）接受握手后以 `4404` 关闭，前端走既有 REST 恢复路径（`GET /agents/{agent_id}/session`）。

**连接查询参数**（与 REST view 一致的初始选项）：`waveform/fft/rms/envelope/band_low/band_high/wave_seconds`。

**客户端消息**：

| 消息 | 说明 |
|------|------|
| `{"type":"ping"}` | 心跳，服务端回 `{"type":"pong"}` |
| `{"type":"options", fft?, rms?, envelope?, band_low?, band_high?, wave_seconds?}` | 更新分析选项；包络频带校验与 REST 一致（`0 < 下限 < 上限 < 采样率/2`），非法频带回 `{"type":"error","data":{"detail":...}}` 且不改选项 |

**服务端推送**（限频 0.4s，与原 500ms 轮询同节奏；计算走共享两线程池）：

| 消息 | 触发 | data |
|------|------|------|
| `{"type":"session","data":{...}}` | 会话快照变化（状态/录制进度/错误） | `live.snapshot()` |
| `{"type":"view","data":{...}}` | 连接即推 + `revision` 变化（新帧）或选项变化 | 与 REST view 的 `data` 完全同构（含 `waiting` 短数据分支、`fresh` 标记） |

**前端订阅**：`views/Acquisition.vue`（`utils/websocket.js::createWebSocketClient`，WS 未连上时回退 REST 轮询，断线自动重连）

---

## 附录 A：API 端点总表

### A.1 认证与系统

| 方法 | 路径 | 函数名 | 文件 | async |
|------|------|--------|------|-------|
| `POST` | `/api/auth/login` | `login` | `auth.py` | — |
| `GET` | `/api/dashboard/` | `get_dashboard` | `dashboard.py` | — |
| `GET` | `/api/logs/` | `get_logs` | `system.py` | — |

### A.2 设备管理

诊断来源由 `bearing_params.diagnosis_profile` 保存，空字符串表示共用 YAML 与设备手工参数；来源可选项由 `/api/devices/diagnosis-profiles` 提供，返回共用 YAML 合并后的来源元信息、采样前提、机械参数、分析选项与校准信息。设备配置查询额外返回 `resolved_diagnosis_profile`。覆盖顺序为共用 YAML → 来源 YAML → 设备/通道明确值 → 请求临时值；空机械字段不代填其他数据集几何。

来源或机械参数变更时，配置更新事务清理该设备旧诊断缓存并将设备诊断摘要重置为不可判定，返回 `requires_reanalysis`；原始测量与历史告警保留，用户通过既有重新诊断入口重算批次。来源选择不会修改设备采集采样率或已有波形采样率，实时分析仍读取波形的真实采样率。新诊断结果的 `configuration` 记录来源标识与配置文件。

| 方法 | 路径 | 函数名 | 文件 | async |
|------|------|--------|------|-------|
| `GET` | `/api/devices/` | `get_devices` | `devices/core.py` | — |
| `GET` | `/api/devices/diagnosis-profiles` | `get_diagnosis_profiles` | `devices/config.py` | — |
| `GET` | `/api/devices/edge/config` | `get_edge_config` | `devices/config.py` | — |
| `GET` | `/api/devices/{id}/config` | `get_device_config` | `devices/config.py` | — |
| `PUT` | `/api/devices/{id}/config` | `update_device_config` | `devices/config.py` | — |
| `PUT` | `/api/devices/batch-config` | `update_batch_config` | `devices/config.py` | — |
| `GET` | `/api/devices/{id}/alarm-thresholds` | `get_alarm_thresholds` | `devices/config.py` | — |
| `PUT` | `/api/devices/{id}/alarm-thresholds` | `update_alarm_thresholds` | `devices/config.py` | — |

### A.3 监测与采集

| 方法 | 路径 | 函数名 | 文件 | async |
|------|------|--------|------|-------|
| `GET` | `/api/monitor/latest` | `get_latest_monitor` | `monitor.py` | — |
| `GET` | `/api/monitor/history` | `get_monitor_history` | `monitor.py` | — |
| `POST` | `/api/collect/request` | `request_collection` | `collect.py` | — |
| `GET` | `/api/collect/tasks` | `get_pending_tasks` | `collect.py` | — |
| `POST` | `/api/collect/tasks/{id}/complete` | `complete_task` | `collect.py` | — |
| `GET` | `/api/collect/tasks/{id}/status` | `get_task_status` | `collect.py` | — |
| `GET` | `/api/collect/history` | `get_collection_history` | `collect.py` | — |

### A.4 数据查看 (data_view)

| 方法 | 路径 | 函数名 | 文件 | async |
|------|------|--------|------|-------|
| `GET` | `/api/data/devices` | `get_all_device_data` | `data_view/core.py` | — |
| `GET` | `/api/data/{id}/batches` | `get_device_batches` | `data_view/core.py` | — |
| `GET` | `/api/data/{id}/{batch}/{ch}` | `get_channel_data` | `data_view/core.py` | — |
| `DELETE` | `/api/data/{id}/special` | `delete_special_batches` | `data_view/core.py` | — |
| `DELETE` | `/api/data/{id}/{batch}` | `delete_batch` | `data_view/core.py` | — |
| `GET` | `/api/data/{id}/{batch}/{ch}/fft` | `get_channel_fft` | `data_view/spectrum.py` | — |
| `GET` | `/api/data/{id}/{batch}/{ch}/stft` | `get_channel_stft` | `data_view/spectrum.py` | ✅ |
| `GET` | `/api/data/{id}/{batch}/{ch}/stats` | `get_channel_stats` | `data_view/spectrum.py` | — |
| `GET` | `/api/data/{id}/{batch}/{ch}/envelope` | `get_channel_envelope` | `data_view/envelope.py` | ✅ |
| `GET` | `/api/data/{id}/{batch}/{ch}/order` | `get_channel_order` | `data_view/order.py` | ✅ |
| `GET` | `/api/data/{id}/{batch}/{ch}/cepstrum` | `get_channel_cepstrum` | `data_view/cepstrum.py` | ✅ |
| `GET` | `/api/data/{id}/{batch}/{ch}/gear` | `get_channel_gear` | `data_view/gear.py` | ✅ |
| `GET` | `/api/data/{id}/{batch}/{ch}/analyze` | `get_channel_analyze` | `data_view/gear.py` | ✅ |
| `GET` | `/api/data/{id}/{batch}/{ch}/full-analysis` | `get_channel_full_analysis` | `data_view/gear.py` | ✅ |
| `GET` | `/api/data/method-info` | `get_method_info` | `data_view/research.py` | ✅ |
| `GET` | `/api/data/{id}/{batch}/{ch}/method-analysis` | `get_channel_method_analysis` | `data_view/research.py` | ✅ |
| `GET` | `/api/data/{id}/{batch}/{ch}/research-analysis` | `get_channel_research_analysis` | `data_view/research.py` | ✅ |
| `GET` | `/api/data/{id}/{batch}/{ch}/export` | `export_channel_csv` | `data_view/export.py` | — |
| `PUT` | `/api/data/{id}/{batch}/diagnosis` | `update_batch_diagnosis` | `data_view/diagnosis_ops.py` | ✅ |
| `GET` | `/api/data/{id}/{batch}/{ch}/diagnosis` | `get_channel_diagnosis` | `data_view/diagnosis_ops.py` | — |
| `POST` | `/api/data/{id}/{batch}/reanalyze` | `reanalyze_batch` | `data_view/diagnosis_ops.py` | ✅ |
| `POST` | `/api/data/{id}/reanalyze-all` | `reanalyze_all_batches` | `data_view/diagnosis_ops.py` | ✅ |

### A.5 告警

| 方法 | 路径 | 函数名 | 文件 | async |
|------|------|--------|------|-------|
| `GET` | `/api/alarms/` | `get_alarms` | `alarms.py` | — |
| `POST` | `/api/alarms/{id}/resolve` | `resolve_alarm` | `alarms.py` | — |
| `DELETE` | `/api/alarms/{id}` | `delete_alarm` | `alarms.py` | — |

### A.6 边端接入

| 方法 | 路径 | 函数名 | 文件 | async |
|------|------|--------|------|-------|
| `POST` | `/api/ingest/` | `ingest_data` | `ingest.py` | — |

### A.7 WebSocket

| 路径 | 函数名 | 文件 |
|------|--------|------|
| `/ws/monitor?token={token}` | `websocket_endpoint` | `main.py` |
| `/ws/acquisition/sessions/{id}/view?token={token}` | `ws_view` | `acquisition_live.py` |

---

## 11. OpenAPI 契约与端点使用清点

> 2026-11-08（issue #49）：以 `docs/api/openapi.json` 为准，对照前端 `src/api/` 按域模块清点端点使用情况。**只记录，不删除任何后端端点。**

### 11.1 总量

| 分类 | 数量 |
|------|------|
| OpenAPI 路径总数 | 69 |
| 前端 `src/api/` 已封装 | 54 |
| 前端未封装（边端/系统专用） | 15 |

### 11.2 前端未封装的端点（15 个）

以下端点无任何前端 `src/api/` 模块引用，调用方为 Rust 边端（`edge/`）、已退役的旧边端脚本或运维场景，**保留不动**：

| 方法 | 路径 | 实际调用方 |
|------|------|-----------|
| `GET` | `/` | 浏览器/运维手动访问的服务信息页 |
| `POST` | `/api/ingest/` | 边端数据上报（Rust `edge/acquire/`） |
| `GET` | `/api/devices/diagnosis-profiles` | `get_diagnosis_profiles` | `devices/config.py` | — |
| `GET` | `/api/devices/edge/config` | 边端拉取采集配置（Rust `edge/acquire/`） |
| `GET` | `/api/collect/tasks` | 待领采集任务列表（边端轮询） |
| `POST` | `/api/collect/tasks/{task_id}/complete` | 边端完成任务回报 |
| `POST` | `/api/acquisition/agents/heartbeat` | DC24 边端心跳 |
| `GET` | `/api/acquisition/agents/{agent_id}/next` | DC24 边端领取任务 |
| `GET` | `/api/acquisition/agents/{agent_id}/control` | DC24 边端控制轮询（`edge_only`） |
| `POST` | `/api/acquisition/agents/{agent_id}/directory-result` | DC24 边端回传目录选择结果（`edge_only`） |
| `POST` | `/api/acquisition/jobs/{job_id}/progress` | DC24 边端任务进度上报 |
| `POST` | `/api/acquisition/jobs/{job_id}/upload` | DC24 边端整包上传 |
| `PUT` | `/api/acquisition/jobs/{job_id}/stream-files/{name}` | DC24 边端流式上传（`edge_only`） |
| `POST` | `/api/acquisition/jobs/{job_id}/finish-stream` | DC24 边端完成远程流式上传，或本地登记原件目录（`edge_only`） |
| `POST` | `/api/acquisition/sessions/{session_id}/frames` | DC24 边端示波帧上报（`edge_only`，HTTP 保持不变） |
| `POST` | `/api/acquisition/sessions/{session_id}/state` | DC24 边端会话状态上报（`edge_only`） |

### 11.3 已封装但当前无视图调用的函数（预留）

以下前端 api 模块函数无任何视图消费，属预留能力，端点本身有其他价值（调试、后续功能），保留：

| 函数 | 模块 | 端点 |
|------|------|------|
| `getMonitorHistory` | `api/monitor.js` | `GET /api/monitor/history` |
| `getDeviceBatches` | `api/data.js` | `GET /api/data/{device_id}/batches` |
| `getCollectionHistory` | `api/system.js` | `GET /api/collect/history` |
| `createAcquisition` / `getAcquisition` / `stopAcquisition` / `getAcquisitionAnalysis` / `getAcquisitionWaveform` | `api/acquisition.js` | `POST/GET /api/acquisition/jobs*`（回放任务族） |

## 联合模型附加结果（2026-11-30）

现有通道诊断GET、批次重分析响应和diagnosis_update事件的诊断快照新增可选`neural_prediction`。其中evaluation_status为evaluated/not_evaluable，成功时包含prediction、prediction_zh、class_id、cosine_score、score_type=cosine_similarity、window_count、training_epoch及ranking（class_name/label/score）。批次摘要还含channels（每通道相同格式）、summary_channels及真实/模型采样率。模型关闭时为null；此字段不替代传统诊断状态或健康度。

### 诊断方法接线与通道配置

`envelope`、`method-analysis`、`research-analysis` 与生产诊断接口按请求的 channel 读取完整轴承配置，保留该测点的 `calibration_profile`，不借用首个通道。显式 `rot_freq_hz` 是所选机械参考轴的转频，接口不会再乘设备的 `reference_speed_ratio`；从电机 RPM 构造请求的调用方先完成换算。

当前结论的阈值证据统一读取 `evaluation.indicators`。存在 `calibration` 时，它记录实际应用的规则与 `original_indicators`；原始阈值仅作对照，不是当前校准结论。

`wavelet_lms` 的实际级联为小波与归一化 LMS（NLMS），前端保留既有公开方法键并显示完整算法名。采用参考能量归一化更新后，原始 counts 不再放大固定步长；失败仍按现有不可评估契约返回。校准规则存在 `additional_rules` 时按主规则的 OR 组合展示，`target_rules` 分别保留目标定位证据，不将第一条阈值显示成全部判断依据。

### 批次齿轮记录校准契约

设备 `gear_teeth.record_calibration_profile` 位于顶层，选择已冻结的跨测点记录规则；默认仅适用于 `denoise=none`。`GET /api/data/{device_id}/{batch_index}/0/diagnosis?denoise_method=none` 返回批次摘要，应用方案时附 `record_calibration:{profile,object_ids,rules,selection}`。rules 每项保存来源 channel、method、metric、field、direction、threshold，以及本批次 value、warning、evaluable。当前方案的固定三条规则各自保留 `chN/gear` 对象身份，其 object_ids 指向批次 evaluations 中对应对象；最严重有效结论的齿轮结果等价于 OR，阴性要求全部规则均可评估，缺项不能作健康阴性。不会把不同测点 Evidence 合并成同一 gear 对象。`channels` 继续保存每个真实测点的独立结果。正通道号 GET 返回对应通道独立结论，不把批次 OR 结果复制到该通道。

### 冻结校准的输入表示

包络、单方法研究和研究集成接口在默认 `detrend=false` 时，将原始 counts 的前 5 秒直接交给诊断引擎，不提前去均值；非校准方法继续由引擎执行自身预处理。冻结规则只对同方法、同预处理、同采样率和同窗口范围生效。显式 `detrend=true` 先做线性去趋势，并从本次局部 bearing/gear 参数移除 `calibration_profile`，不会修改设备配置或把 raw-counts 规则套在线性去趋势信号上。研究 `max_seconds` 短于冻结窗口时保留计算结果并通过 `calibration_not_applied.reason=sampling_or_window_scope_mismatch` 说明规则未应用。
