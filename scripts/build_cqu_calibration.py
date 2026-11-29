"""合并已冻结的轴承/齿轮方法与记录级规则，不读信号或重新选参。"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=ROOT / "server/models/o9_cqu/traditional_calibration.json")
    parser.add_argument("--bearing", type=Path)
    parser.add_argument("--gear", type=Path, default=ROOT / "server/tests/output/cqu_gear_methods/cqu_profiles.json")
    parser.add_argument("--record", type=Path, default=ROOT / "server/tests/output/cqu_gear_methods/cqu_record_profile.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = read(args.base)
    gear = read(args.gear)
    record = read(args.record)
    bearing = read(args.bearing) if args.bearing else None
    for name, profile in result["profiles"].items():
        profile["gear"] = gear["profiles"][name]["gear"]
        channel = name.removeprefix("cqu_ch")
        profile["gear"]["default_method"] = record["record_profiles"]["cqu_gear"]["channel_methods"][channel]
        if bearing is not None:
            profile["bearing"] = bearing["profiles"][name]["bearing"]
    for profile in result["profiles"].values():
        for object_id in ("bearing", "gear"):
            configured = profile[object_id]
            rules = configured["methods"].values() if "methods" in configured else [configured]
            for rule in rules:
                rule["preprocess"] = False
                rule["window_seconds"] = 5.0
                rule["sample_rate_hz"] = 10000
                rule["denoise_method"] = "none"
    result["record_profiles"] = record["record_profiles"]
    result["scope"] = "CQU本台设备10kHz首5秒原始计数；同方法/无去噪精确绑定；其他数据不套本规则。"
    result["selection"] = "阈值仅由编号1拟合，方法/方向/固定OR仅由编号2选择。"
    result["test_exposure"] = "编号3此前已读；本轮追加方法与规则结果为研发估计，非全新盲测。"
    result["source_configs"] = {"gear": str(args.gear), "bearing": str(args.bearing) if args.bearing else None, "record": str(args.record)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已合并{len(result['profiles'])}个通道profile和{len(result['record_profiles'])}个记录规则，不重新选参。")


if __name__ == "__main__":
    main()
