# 诊断编排契约

> #77/#84 核心、生产编排、存储/迁移、HTTP 与统一前端在本批实现。外部字段以 [API](../api/backend_api.md) 为准，验证证据单独记录。

## 稳定责任边界

```text
设备/批次/真实通道配置 → 业务窗口与去噪、工况分析
→ 对象 Pipeline 的表示/指标/独立评估
→ Evidence 适配与共同依赖 → 对象 Evaluation
→ 总体 Diagnosis、单次评分/建议 → 缓存/持久化/告警/展示
```

纯算法生成表示，分析 Pipeline 提取指标，诊断 Pipeline 调用分析并评估；业务层只负责策略与副作用。`assess_evidence` 消费规范 Evidence，已有证据可直接重评，不重做分解、FFT、TSA。状态、覆盖、依赖融合、扣分与建议唯一规则见 [证据与状态契约](assessment.md)，不在多个服务复制第二套阈值解释。

## 数据来源与 YAML 配置

诊断配置从 [共用 YAML](../../configs/diagnosis/common.yaml) 与 `configs/diagnosis/datasets/` 中的来源 YAML 解析。CQU、CWRU、Ottawa、HUSTbear、HUSTgearbox 和 WT 各自声明采样、单位、机械前提、对象类型与校准选择。来源选择与研究执行矩阵 `runtime/balanced/exhaustive` 是不同配置；选择数据来源不会将同一来源的多个方法变成独立证据。

`diagnosis_profiles` 是唯一加载入口。`extends` 相对声明文件解析，可依次继承多个父文件；字典递归合并，列表与显式 `null` 整体替换。文件名、`id` 或 `dataset_id` 必须精确匹配；未知名称、缺文件、无效 YAML 与循环继承直接报错。每次读取当前文件，不使用配置缓存。配置根优先使用显式目录，其次 `DIAGNOSIS_CONFIG_DIR`，最后使用仓库内置目录。

`configuration.resolve_configuration` 将共用配置、来源配置、当前真实通道参数和设备显式非空机械参数合成单通道输入。空表单字段不覆盖来源已知值；源文件中明确未知的物理参数保持未知。通道 `analysis` 递归覆盖来源算法配置；显式方法入参优先于解析后的来源/通道默认方法，显式轴承算法选项优先于同方法 YAML 选项。所选来源的 runtime 方法由 YAML 决定，不能被校准制品中的默认方法重新覆盖；未选来源的旧设备继续使用其显式校准默认方法。`analysis.objects` 限定所选来源实际分析轴承、齿轮或两者，不能因为配置元数据非空而增加另一种机械对象。

来源配置包含业务窗口、默认预处理与展示频率、每方法选项、阶次参数、TSA/CAR/行星参数、去噪参数及独立评估阈值。窗口按原始记录实际采样率换算采样点；HTTP 诊断与研究编排同时受来源窗口及生产五秒上限约束。来源声明采样率用于前提与追溯，不把原始记录重新标记为该值。修改评估阈值不改变原始指标；修改展示上限不改变完整频谱评估。

CQU 四个通道在 YAML 保留验证集冻结选出的轴承默认方法，齿轮 CH1/CH4 使用 standard、CH2/CH3 使用 advanced，以保留记录规则要求的同方法指标；通道 1/2 与 3/4 使用各自的轴速比和齿轮参考齿数；校准制品、通道 profile 模板和记录级规则均由 CQU YAML 明确选择。切换其他来源会移除设备遗留的 CQU 校准字段，不能借用 CQU 制品。冻结规则按方法、去噪、实际采样率、窗口和已冻结方法选项匹配；选项偏离时保留原生评估与未应用原因。显式线性去趋势请求保留来源、几何和轴速比，使用请求局部的禁用校准标记，不能在解析来源时重新开启校准。

诊断结果的 `configuration` 保存来源配置快照、父到子顺序的 `source_files` 与原始记录实际采样率。单方法还保存实际方法、有效算法选项、机械参数、实际窗口与预处理选择，便于区分来源默认值和请求覆盖值。未知几何、速度标定或工程单位仍按 [数据集前提](../datasets.md) 保留，不因 YAML 继承而得到其他来源的物理参数。

## 对象参数与身份

真实通道号来自采样记录，通道缓存身份为 `(device,batch,channel,denoise)`，channel=0 仅为批次摘要；不能用未排序记录枚举序号或第一个有效通道代替。机械配置选该通道，不向其他通道借几何。

| 配置 | 编排行为 |
|------|----------|
| 仅有效轴承几何 | 评估轴承对象；不构造齿轮物理故障 |
| 仅有效定轴/行星模型 | 评估对应齿轮对象；不套默认轴承型号 |
| 对象配置不完整/畸形 | 该对象保留前提原因和 unknown，不能静默落入另一对象 |
| 缺全部物理配置 | 可保留统计表示；不能将缺参或空 Evidence 变成健康正常 |

原始指标、对象局部评估与总体结论分别保存。一个对象未知不抹掉另一有效对象，也不隐瞒未覆盖对象；总体 partial 的含义与 unknown/null 约束按统一状态契约处理。

## 转速与数值前提

原始/去趋势信号用于转速估计，显式去噪信号用于后续故障增强和角域重采样。结构化 OrderAnalysis 保存恒速、逐帧与连续相位工况，不能先缩成标量再绕过物理门控。

- 定轴标准分析使用合法阶次表示，精确 TSA 另需可靠恒速与足够完整转数。
- 标准/高级轴承包络尚未消费快速变速连续相位，不把轨迹中位数当作已补偿恒速。
- 当前行星基础解调与复合 AM/FM/CVS 需要明确恒速及正确参考轴；阶次图有补偿不表示这些下游都支持快速变速。
- 失败/未知转速不默认固定 10 Hz，不生成伪健康谱或正常 Evidence。

数学、单位、频率覆盖与可评估条件见 [算法索引](../algorithms/INDEX.md)。

## 方法编排与依赖

profile 只决定执行矩阵和成本：runtime 使用实际配置去噪与受控方法，balanced/exhaustive 可覆盖更多适用方法。增加去噪或包络变体不会增加独立观测，生产 Evidence 保存共同原始记录依赖，在融合前连通去重。

高级轴承通过族专属 Pipeline：滤波器组/重加权谱峭度、稳定先验 CPW、MED/MCKD、TEO、SC/SCoh。MCKD 无目标实际 MED 回退，证据身份跟随实际方法；SC/SCoh 仍用专属评估，不被包络阈值重算覆盖。

定轴与行星分别有机械模型、边带间隔和基线要求。standard/advanced 对同一行星记录不作为两份独立证据；未校准行星矩、SER 或候选峰不进故障扣分、融合和告警。行星无可比基线为 unknown，而不是正常，也不借定轴阈值。

复合研究流程只展示真实阶段和原始指标，生产适配与存储明确拒绝 `research_only/production_eligible=false`；不是后台 profile 隐式可用方法。公开研究 POST/GET、参数和 JSON 适配见 [API](../api/backend_api.md)。研究 all/ensemble 返回同版本顶层 Domain 与局部结果，不额外嵌套 diagnosis，也不写生产缓存。

## 去噪和方法失败

分解消费者遵守原时间轴、有效区间、选中分量收敛质量。空选择、未收敛、非法频带和异常保留原因；不能吞错返回原信号却声称去噪成功。`DenoisingError` 保存实际方法/原因，直接 HTTP 分析/导出映射结构化 422。

单方法失败由编排保存局部 Evidence 状态并隔离，合法方法可以继续。全部方法失败、空/零数据或没有可评估对象时，统一 unknown/null；不通过另一份规则回退制造成功。算法表示内部计算状态可以保留在 analysis 中，诊断领域只使用两维状态。

## 评分、推荐与告警

assessment 精确消费对象评估的布尔结论，不直接以原始无阈值量重判。共同依赖组最多贡献一次最大加权扣分，冲突系数只乘一次冲突权重。总体结论来自有效对象严重级别，健康分不反向重判状态。

建议保存已评估对象与覆盖限制；告警只消费统一诊断结果和自己的明确策略，不根据未知、null 或非 normal 默认生成故障。设备在线/offline 状态属于运行状态，不替代诊断结论。副作用和轻摘要详见 [业务服务](services.md)、[持久化](persistence.md)。

旧 health_score/health_score_continuous、probability_calibration、recommendation、rule_based、channel_consensus 与旧 fusion/ds_fusion 已删除；评分/建议/依赖融合均收敛到 domain/assessment/adapters/fusion/evidence。旧逐指标告警子模块删除，由统一诊断告警入口消费 Domain。没有为旧 JSON 保留长期双状态解释。历史效果数据保留日期与上下文，不能自动升级成新 Evidence 版本结论。

## 缓存、重新分析与重评

重新分析从原始数据重新运行对象 Pipeline，受 2G 串行约束；直接重评只消费同版本规范 Evidence。两者不是同一个动作，旧载荷缺足够证据时必须重新分析。

通道精确四元键与 channel=0 批次摘要隔离，手动通道分析不覆盖设备/批次摘要，独立阶次转频写回不覆盖通道缓存。直接重评只追加同键新历史行，旧缓存若需重新分析则返回明确冲突提示。具体追加/最新行、迁移与旧缓存拒绝行为见 [持久化契约](persistence.md)；不能用旧 status 猜新评估成立与否。

## O9联合模型与现场校准（2026-11-30）

后台分析同时计算`neural_prediction`，并把每通道结果保存在对应通道诊断、整机结果保存在批次摘要。模型结果与传统Evidence/健康度分开；余弦相似度不解释为概率、不直接进入严重度扣分或告警。启用后模型缺失显式报错，关闭时不加载。

部署包为忽略目录`server/models/o9_cqu/`的model.onnx、model.json、traditional_calibration.json，模型来自O9联合训练验证集选出的第6轮EMA。实际输入按采样率抗混叠到8192Hz、4096整窗、逐窗总体标准差Z-score，最多64个均匀整窗，各窗余弦分数平均。不足整窗返回模型不可评估，不补零。设备bearing_params可预先配置neural_reference_channel作为批次模型摘要的固定测点；所有通道预测仍保留，未配置时各窗共同平均，禁止依据真值动态选通道。

云端模型只用CPUExecutionProvider、顺序执行、线程数固定1；首次加载互斥并缓存一个会话，同会话预测串行。仅加载/推理调用线程临时绑定一个可用CPU，结束恢复，不限制整个Web服务。ONNX Runtime已含原生C++执行引擎，云端不依赖Torch/CUDA。路径、batch、窗口上限在core/config及NN环境变量中，线程数不接受扩核覆盖。

测点bearing/gear配置中的reference_speed_ratio把调用方的参考轴转频换算成本通道轴转频；缺显式转速时继续使用各通道实际估计。CQU的1/2为1倍、3/4为2倍；本通道齿轮参考齿数分别为80/40，啮合频率一致。

CQU现场规则按方法绑定：`scripts/cqu_bearing_methods.py`运行13个轴承方法（MCKD四目标展开为16候选），`scripts/cqu_gear_methods.py`分别运行standard/advanced，`scripts/cqu_gear_fusion.py`选择有限三条记录级OR；`scripts/build_cqu_calibration.py`只合并已冻结制品。阈值来自编号1，方法、方向与固定融合来自编号2。编号3此前已读，本轮结果是研发效果估计，不能重新称全新盲测。每通道profile包含各方法规则及validation选出的default_method；runtime使用来源 YAML 及其通道选定的方法，未选来源的旧设备可使用校准默认方法；balanced/exhaustive不再被校准配置缩成两算法。未标定方法继续返回原生评估，不套其他方法阈值。

冻结规则明确10kHz首5秒原始counts、preprocess=false、denoise_method=none；Engine消费实际bearing_options。其他采样率、窗口或去噪不套本次规则。原始指标和原阈值保留在calibration.original_indicators，当前结论只消费evaluation.indicators。有限统计项不因没有evaluable/status字段而丢失；已明确不可评估的物理指标仍保留unknown。轴承泛异常与BPFO/BPFI/BSF/FTF目标规则分别保留；泛异常不伪造损伤子类型，目标阈值方向为above。手册几何仍为条件性配置，公开源使用自己的物理前提。

现场规则是基线，测试尚有误报漏报；不得把模型100%的CQU记录分类成绩描述成传统方法效果。复现、加载、演示导入见[部署指南](../部署指南.md)。

## 批次齿轮记录校准

设备 `gear_teeth` 顶层的 `record_calibration_profile` 显式选择冻结的跨通道规则，默认只用于 `none` 预处理。各测点仍完整运行并保留独立诊断和原始指标；批次编排另从指定测点、指定方法读取指标，按方案中冻结的三条规则做 OR。任一规则阳性即形成批次齿轮预警；判为阴性要求所有规则可评估且均阴性。没有阳性且存在不可评估项时保持 unknown。

应用记录校准时，每条规则的 Evidence 和对象继续保留 `chN/gear` 真实测点身份，不跨通道做同对象 D-S 融合；批次聚合只纳入冻结规则选定的齿轮对象与全部轴承对象，按最严重有效结论形成摘要，齿轮部分等价于固定规则 OR。`channels` 中的局部结论保持独立。响应附 `record_calibration`：profile、object_ids、含 channel/method/metric/field/direction/threshold/value/warning/evaluable 的 rules，以及规则选取语境 selection。批次缓存使用 channel=0；展示按 object_ids 定位所选齿轮对象，不能冒充当前选中通道的结论。

冻结的 CQU 方法校准使用 raw counts 首 5 秒；诊断 HTTP 边界默认直接交付截取原始数据，由引擎按匹配规则决定是否执行预处理。显式线性去趋势请求仅移除本次局部校准 profile，设备持久化配置不变。研究 runtime 与单方法使用相同表示契约，短窗口不套完整 5 秒的冻结阈值。
