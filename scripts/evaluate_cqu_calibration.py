"""固定现场阈值后独立评估CQU编号3，不改变规则或重新选择参数。"""
import argparse
import json
from pathlib import Path
from calibrate_cqu import ROOT, binary_metrics, extract
from experiment_config import load_experiment, physical_config, resolution, require_cqu


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/experiments/closeout_demo.yaml")
    parser.add_argument("--dataset-profile")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cfg = load_experiment(args.config, args.dataset_profile)
    require_cqu(cfg)
    cfg = physical_config(cfg)
    if args.limit is not None:
        cfg["limit_records"] = args.limit
    artifact = args.profile or ROOT / cfg["_resolved_profile"]["calibration"]["artifact"]
    profile = json.loads(artifact.read_text(encoding="utf-8"))
    for key in ("sample_rate_hz", "window_seconds", "bearing_geometry", "methods"):
        if profile["config"][key] != cfg[key]:
            raise ValueError(f"YAML {key}与冻结校准物理配置不一致")
    manifest = json.loads((args.manifest or ROOT / cfg["manifest"]).read_text(encoding="utf-8"))
    rows = extract(manifest, cfg, splits=("test",))
    summary = {}
    template = cfg["_resolved_profile"]["calibration"]["channel_profile_template"]
    for channel in cfg["channels"]:
        selected = [row for row in rows if row["channel"] == channel]
        result = {}
        for obj in ("bearing", "gear"):
            rule = profile["profiles"][template.format(channel=channel)][obj]
            if "methods" in rule:
                rule = rule["methods"][cfg["methods"][obj]]
            values = [row[obj][rule["metric"]][rule["field"]] for row in selected]
            truth = [row["label"].startswith("Bearing_" if obj == "bearing" else "Gear_") for row in selected]
            predicted = [v > rule["threshold"] if rule["direction"] == "above" else v < rule["threshold"] for v in values]
            result[obj] = binary_metrics(truth, predicted)
        summary[channel] = result
    output = args.output or ROOT / cfg["evaluation_output"]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"protocol": "rules frozen before reading repeat3; no test tuning", "by_channel": summary,
                                 "configuration": resolution(cfg)}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
