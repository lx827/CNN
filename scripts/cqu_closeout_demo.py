"""准备或导入CQU验证记录演示包；不读取测试编号，不覆盖已有业务数据。"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))


def prepare(manifest_path, config_path, destination):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    cfg = json.loads(config_path.read_text(encoding="utf-8-sig"))
    chosen = {}
    for entry in manifest["files"]:
        if entry["source"] == "CQU" and entry["split"] == "validation":
            chosen.setdefault(entry["label"], entry)
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    count = (
        -1
        if cfg["demo_full_record"]
        else int(cfg["sample_rate_hz"] * cfg["window_seconds"])
    )
    for i, (label, entry) in enumerate(sorted(chosen.items()), 101):
        group = Path(entry["original_path"]).parent
        columns = [
            np.fromfile(
                group / f"{group.name}#6-{channel}.tim", dtype="<i4", count=count
            )
            >> 8
            for channel in cfg["channels"]
        ]
        file = f"{i}.counts.bin"
        np.stack(columns, axis=1).astype("<i4").tofile(destination / file)
        records.append(
            {
                "device_id": f"CQU-DEMO-{i}",
                "name": f"CQU验证 · {cfg_label(label, manifest)}",
                "record_id": entry["record_id"],
                "expected_label": label,
                "motor_rpm": entry["motor_rpm"],
                "counts_file": file,
                "samples": len(columns[0]),
                "sample_rate_hz": cfg["sample_rate_hz"],
            }
        )
    (destination / "bundle.json").write_text(
        json.dumps({"records": records, "config": cfg}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"验证演示包: {destination}, {len(records)}条记录")


def cfg_label(label, manifest):
    return manifest["config"]["class_names_zh"][manifest["class_mapping"][label]]


def register(bundle_dir):
    from app.database import Base, SessionLocal, engine
    from app.models import Device, SensorData
    from app.services.analyzer import analyze_device
    from app.services.diagnosis_store import save_batch

    bundle = json.loads((bundle_dir / "bundle.json").read_text(encoding="utf-8"))
    cfg = bundle["config"]
    Base.metadata.create_all(engine)
    outcomes = []
    with SessionLocal() as db:
        for item in bundle["records"]:
            existing = (
                db.query(Device).filter(Device.device_id == item["device_id"]).first()
            )
            if existing is not None:
                print(f"已存在，保留原记录: {item['device_id']}")
                continue
            bearings = {
                ch: {
                    **cfg["bearing_geometry"],
                    "reference_speed_ratio": v["reference_speed_ratio"],
                    "calibration_profile": f"cqu_ch{ch}",
                }
                for ch, v in cfg["channels"].items()
            }
            gears = {
                ch: {**v, "calibration_profile": f"cqu_ch{ch}"}
                for ch, v in cfg["channels"].items()
            }
            bearings["neural_reference_channel"] = cfg["neural_reference_channel"]
            device = Device(
                device_id=item["device_id"],
                name=item["name"],
                location=item["record_id"],
                channel_count=len(cfg["channels"]),
                sample_rate=item["sample_rate_hz"],
                bearing_params=bearings,
                gear_teeth=gears,
                channel_names={ch: f"测点6-{ch}" for ch in cfg["channels"]},
                is_online=0,
            )
            db.add(device)
            path = (bundle_dir / item["counts_file"]).resolve()
            matrix = np.memmap(path, dtype="<i4", mode="r").reshape(-1, 4)
            signals = {
                f"ch{ch}": matrix[:, int(ch) - 1].astype(float)
                for ch in cfg["channels"]
            }
            for ch in cfg["channels"]:
                db.add(
                    SensorData(
                        device_id=device.device_id,
                        batch_index=101,
                        channel=int(ch),
                        sample_rate=item["sample_rate_hz"],
                        is_special=1,
                        is_analyzed=1,
                        data={
                            "kind": "dc24_counts",
                            "job_id": item["record_id"],
                            "path": str(path),
                            "start_sample": 0,
                            "end_sample": len(matrix),
                        },
                    )
                )
            result = analyze_device(
                signals,
                item["sample_rate_hz"],
                device,
                item["motor_rpm"] / 60,
                "none",
                101,
            )
            save_batch(db, device.device_id, 101, "none", result)
            db.commit()
            outcomes.append(
                {
                    "device_id": device.device_id,
                    "expected_label": item["expected_label"],
                    "record_prediction": result["neural_prediction"]["prediction"],
                    "channel3_prediction": result["channels"]["ch3"][
                        "neural_prediction"
                    ]["prediction"],
                    "traditional_conclusion": result["diagnosis_conclusion"],
                }
            )
    (bundle_dir / "registration_results.json").write_text(
        json.dumps(outcomes, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(outcomes, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", type=Path, help="训练库manifest.json")
    parser.add_argument(
        "--config", type=Path, default=ROOT / "scripts/cqu_closeout_config.json"
    )
    parser.add_argument("--bundle", type=Path, default=ROOT / "data/cqu_closeout_demo")
    parser.add_argument("--register", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare, args.config, args.bundle)
    if args.register:
        register(args.bundle)


if __name__ == "__main__":
    main()
