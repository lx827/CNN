"""从CQU训练/验证采集提取既有Pipeline指标，选择每测点的现场阈值规则。"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from experiment_config import load_experiment, physical_config, resolution, limited, require_cqu
from app.services.diagnosis.engine import DiagnosisEngine
from app.services.diagnosis.domain import DiagnosisKey


def binary_metrics(truth, predicted):
    truth, predicted = np.asarray(truth, dtype=bool), np.asarray(predicted, dtype=bool)
    scores = []
    for label in (False, True):
        tp = np.sum((truth == label) & (predicted == label))
        fp = np.sum((truth != label) & (predicted == label))
        fn = np.sum((truth == label) & (predicted != label))
        scores.append(float(2 * tp / max(1, 2 * tp + fp + fn)))
    return {
        "count": len(truth),
        "accuracy": float(np.mean(truth == predicted)),
        "macro_f1": float(np.mean(scores)),
        "false_positive_rate": float(
            np.sum(predicted & ~truth) / max(1, np.sum(~truth))
        ),
    }


def extract(manifest, cfg, splits=("train", "validation")):
    groups = {}
    for entry in manifest["files"]:
        if entry["source"] == "CQU" and entry["split"] in splits:
            groups.setdefault(entry["record_id"], entry)
    rows = []
    samples = int(cfg["sample_rate_hz"] * cfg["window_seconds"])
    for i, entry in enumerate(limited(groups.values(), cfg), 1):
        group_dir = Path(entry["original_path"]).parent
        for channel, physical in cfg["channels"].items():
            path = group_dir / f"{group_dir.name}#6-{channel}.tim"
            signal = (np.fromfile(path, dtype="<i4", count=samples) >> 8).astype(float)
            rotation = entry["motor_rpm"] / 60 * physical["reference_speed_ratio"]
            engine = DiagnosisEngine(
                dataset_profile=cfg["_resolved_profile"],
                bearing_params={**cfg["bearing_geometry"], "calibration_disabled": True},
                gear_teeth={**physical, "calibration_disabled": True},
                diagnosis_key=DiagnosisKey(entry["record_id"], 1, int(channel), cfg["_resolved_profile"]["analysis"]["denoise_method"]),
                bearing_method=cfg["methods"]["bearing"],
                gear_method=cfg["methods"]["gear"],
            )
            bearing = engine._analyze_bearing(
                signal, cfg["sample_rate_hz"], rotation, preprocess=False
            )
            gear = engine._analyze_gear(
                signal, cfg["sample_rate_hz"], rotation, preprocess=False
            )
            rows.append(
                {
                    "configuration": resolution(cfg),
                    "record_id": entry["record_id"],
                    "split": entry["split"],
                    "channel": channel,
                    "label": entry["label"],
                    "bearing": bearing["evaluation"]["indicators"],
                    "gear": gear["evaluation"]["indicators"],
                }
            )
        if i % 20 == 0:
            print(f"指标提取 {i}/{len(groups)} 组", flush=True)
    return rows


def select_rule(rows, object_id, cfg):
    features = sorted(
        {
            (metric, field)
            for row in rows
            for metric, values in row[object_id].items()
            for field in cfg["calibration_numeric_fields"]
            if isinstance(values.get(field), (int, float))
            and np.isfinite(values[field])
            and values.get("evaluable", True)
        }
    )

    def positive(row):
        return (
            row["label"].startswith("Bearing_")
            if object_id == "bearing"
            else row["label"].startswith("Gear_")
        )

    best = None
    for metric, field in features:
        sides = {}
        for split in ("train", "validation"):
            selected = [
                r
                for r in rows
                if r["split"] == split
                and isinstance(r[object_id].get(metric, {}).get(field), (int, float))
                and np.isfinite(r[object_id][metric][field])
                and r[object_id][metric].get("evaluable", True)
            ]
            sides[split] = (
                np.array([r[object_id][metric][field] for r in selected]),
                [positive(r) for r in selected],
            )
        train, truth = sides["train"]
        validation, expected = sides["validation"]
        if len(train) != sum(r["split"] == "train" for r in rows) or len(
            validation
        ) != sum(r["split"] == "validation" for r in rows):
            continue
        thresholds = np.unique(
            np.quantile(train, np.linspace(0, 1, cfg["threshold_quantile_count"]))
        )
        for direction in cfg["calibration_directions"]:
            candidates = []
            for threshold in thresholds:
                prediction = (
                    train > threshold if direction == "above" else train < threshold
                )
                score = binary_metrics(truth, prediction)
                candidates.append(
                    (
                        score["macro_f1"]
                        - cfg["validation_false_positive_penalty"]
                        * score["false_positive_rate"],
                        threshold,
                        score,
                    )
                )
            _, threshold, train_score = max(candidates, key=lambda value: value[0])
            predicted = (
                validation > threshold
                if direction == "above"
                else validation < threshold
            )
            val_score = binary_metrics(expected, predicted)
            selection_score = (
                val_score["macro_f1"]
                - cfg["validation_false_positive_penalty"]
                * val_score["false_positive_rate"]
            )
            candidate = {
                "method": cfg["methods"][object_id],
                "metric": metric,
                "field": field,
                "direction": direction,
                "threshold": float(threshold),
                "train": train_score,
                "validation": val_score,
            }
            if best is None or selection_score > best[0]:
                best = (selection_score, candidate)
    if best is None:
        raise ValueError(f"{object_id}没有覆盖全部校准记录的可评估指标")
    return best[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument(
        "--config", type=Path, default=ROOT / "configs/experiments/closeout_demo.yaml"
    )
    parser.add_argument("--dataset-profile")
    parser.add_argument("--limit", type=int, help="仅提取N条原始记录，不重新选择阈值")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cfg = load_experiment(args.config, args.dataset_profile)
    require_cqu(cfg)
    cfg = physical_config(cfg)
    if args.limit is not None:
        cfg["limit_records"] = args.limit
    if args.output:
        cfg["output"] = str(args.output)
    manifest = json.loads((args.manifest or ROOT / cfg["manifest"]).read_text(encoding="utf-8-sig"))
    rows = extract(manifest, cfg)
    if args.limit is not None:
        output = args.output or ROOT / cfg["calibration_metrics_output"]
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps({"configuration": resolution(cfg), "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    profiles = {}
    for channel in cfg["channels"]:
        selected = [r for r in rows if r["channel"] == channel]
        profiles[f"cqu_ch{channel}"] = {
            obj: select_rule(selected, obj, cfg) for obj in ("bearing", "gear")
        }
    result = {
        "profiles": profiles,
        "config": cfg,
        "test_set_used": False,
        "selection": "thresholds fitted on repeat1; metrics/direction selected on repeat2",
        "scope": "本台设备、固定首5秒窗口、手册轴承几何的条件性校准；不是公开数据通用阈值",
    }
    output = ROOT / cfg["output"]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    cache = ROOT / cfg["calibration_metrics_output"]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(profiles, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
