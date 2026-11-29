# 离线诊断实验配置

`configs/diagnosis/common.yaml` 提供共用算法参数；`configs/diagnosis/datasets/*.yaml` 声明每个来源的采样率、窗口、机械前提和允许使用的校准制品。这里的五个实验 YAML 通过 `extends: defaults.yaml` 共享实验入口、数据路径及选择规则，数据路径不进入共用算法配置。

`--config` 选择实验 YAML，`--dataset-profile` 选择来源名称或来源 YAML 绝对路径。修改实验方法候选、测点或阈值搜索设置时编辑实验 YAML；修改某个采集来源的采样、机械或算法缺省值时编辑它的来源 YAML。轴承候选的显式实验参数覆盖该来源同方法缺省值。每次运行输出 `resolved_configuration.json` 或报告中的 `configuration`，记录实际 profile、继承文件和解析后的参数。

以下命令仅执行一个原始记录，输出到独立目录；不会重新选择阈值：

```powershell
uv run python scripts/cqu_bearing_methods.py --config configs/experiments/bearing_methods.yaml --dataset-profile cqu --phase development --limit 1 --methods envelope dwt --channels 3 --output server/tests/output/yaml_smoke/bearing
uv run python scripts/cqu_gear_methods.py --config configs/experiments/gear_methods.yaml --dataset-profile cqu --section cqu --limit 1 --output server/tests/output/yaml_smoke/gear
uv run python scripts/calibrate_cqu.py --dataset-profile cqu --limit 1 --output server/tests/output/yaml_smoke/raw_metrics.json
uv run python scripts/evaluate_cqu_calibration.py --dataset-profile cqu --limit 1 --output server/tests/output/yaml_smoke/frozen_evaluation.json
uv run python scripts/cqu_gear_fusion.py --config configs/experiments/gear_fusion.yaml --dataset-profile cqu --phase evaluate --limit 1 --output server/tests/output/yaml_smoke/fusion
```

公开数据按每条原件的 `dataset_id` 读取对应来源 YAML；显式指定来源时只选择该来源的记录。CWRU 使用该来源官方阶次和原件真实 RPM，HUST/Ottawa 的未知几何或速度保持未知。HUST 齿轮和 WT 行星箱使用各自配置中的条件性机械前提，报告仍保留其适用性限制。

```powershell
uv run python scripts/cqu_bearing_methods.py --dataset-profile cwru --phase cwru-all --limit 1 --methods envelope dwt --output server/tests/output/yaml_smoke/cwru
uv run python scripts/cqu_bearing_methods.py --dataset-profile hust_bearing --phase public --limit 1 --output server/tests/output/yaml_smoke/hust_bearing
uv run python scripts/cqu_gear_methods.py --dataset-profile hust_gearbox --public-only --limit 1 --output server/tests/output/yaml_smoke/hust_gear
uv run python scripts/cqu_gear_methods.py --dataset-profile wt_planetary --public-only --limit 1 --output server/tests/output/yaml_smoke/wt
```

CQU TIM 划分、演示包、接线审计和冻结规则只接受 `dataset_id: cqu`。CQU 校准规则不能传给其他来源。`cqu_gear_fusion.py` 默认阶段为 `evaluate`，仅重放冻结规则；显式 `--phase freeze` 才重新选择规则。轴承 `--phase freeze/all`、完整齿轮 CQU 实验及不带 `--limit` 的校准仍为研发拟合入口，应按原训练/验证/测试流程使用。历史冻结规则与结果继续使用 JSON 作为制品，不构成第二套可调配置。

演示准备、导入、已保存诊断核对和 TCP 回放共用 `closeout_demo.yaml`；`audit_diagnosis_wiring.py` 使用 `wiring.yaml`。演示设备会持久化所选 `diagnosis_profile`。`build_cqu_calibration.py --output <新制品路径>` 合并现有冻结制品，并从所选来源绑定采样率、窗口、预处理和去噪。`cqu_dc24_replay.py --inspect` 只读取一个采集目录及配置，不连接 TCP。
