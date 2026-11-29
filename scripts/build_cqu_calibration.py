"""合并已冻结的轴承/齿轮方法与记录级规则，不读信号或重新选参。"""
import argparse
import json
from pathlib import Path

from experiment_config import ROOT, load_experiment, resolution, require_cqu


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=None)
    parser.add_argument("--bearing", type=Path)
    parser.add_argument("--gear", type=Path, default=None)
    parser.add_argument("--record", type=Path, default=None)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/experiments/closeout_demo.yaml")
    parser.add_argument("--dataset-profile")
    args = parser.parse_args()
    cfg = load_experiment(args.config, args.dataset_profile)
    require_cqu(cfg)
    inputs = cfg["calibration_inputs"]
    args.base = args.base or ROOT / inputs["base"]
    args.gear = args.gear or ROOT / inputs["gear"]
    args.record = args.record or ROOT / inputs["record"]
    args.bearing = args.bearing or (ROOT / inputs["bearing"] if inputs["bearing"] is not None else None)
    source = cfg["_resolved_profile"]
    template = source["calibration"]["channel_profile_template"]
    record_name = source["calibration"]["record_profile"]
    result = read(args.base)
    gear = read(args.gear)
    record = read(args.record)
    bearing = read(args.bearing) if args.bearing else None
    for name, profile in result["profiles"].items():
        profile["gear"] = gear["profiles"][name]["gear"]
        channel = next(channel for channel in source["mechanics"]["channels"] if template.format(channel=channel) == name)
        profile["gear"]["default_method"] = record["record_profiles"][record_name]["channel_methods"][channel]
        if bearing is not None:
            profile["bearing"] = bearing["profiles"][name]["bearing"]
    for profile in result["profiles"].values():
        for object_id in ("bearing", "gear"):
            configured = profile[object_id]
            rules = configured["methods"].values() if "methods" in configured else [configured]
            for rule in rules:
                rule["preprocess"] = source["sampling"]["preprocess"]
                rule["window_seconds"] = source["sampling"]["window_seconds"]
                rule["sample_rate_hz"] = source["sampling"]["sample_rate_hz"]
                rule["denoise_method"] = source["analysis"]["denoise_method"]
    result["record_profiles"] = record["record_profiles"]
    result["configuration"] = resolution(cfg)
    result["scope"] = "CQU本台设备10kHz首5秒原始计数；同方法/无去噪精确绑定；其他数据不套本规则。"
    result["selection"] = "阈值仅由编号1拟合，方法/方向/固定OR仅由编号2选择。"
    result["test_exposure"] = "编号3此前已读；本轮追加方法与规则结果为研发估计，非全新盲测。"
    result["source_configs"] = {"gear": str(args.gear), "bearing": str(args.bearing) if args.bearing else None, "record": str(args.record)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已合并{len(result['profiles'])}个通道profile和{len(result['record_profiles'])}个记录规则，不重新选参。")


if __name__ == "__main__":
    main()
