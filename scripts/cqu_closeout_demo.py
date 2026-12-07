"""准备或导入CQU验证记录演示包；不读取测试编号；显式refresh时更新演示参数并追加诊断，保留原波形和历史。"""

import argparse
import json
import hashlib
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from experiment_config import load_experiment, physical_config, resolution, limited, require_cqu


def prepare(manifest_path, cfg, destination):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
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
    for i, (label, entry) in enumerate(limited(sorted(chosen.items()), cfg), cfg["demo_batch_index"]):
        group = Path(entry["original_path"]).parent
        channels = [int(channel) for channel in cfg["channels"]]
        columns = []
        evidence = []
        for channel in channels:
            path = group / f"{group.name}#6-{channel}.tim"
            packed = np.fromfile(path, dtype="<i4", count=count)
            if not len(packed) or not np.all((packed & 255) == channel - 1):
                raise ValueError(f"TIM通道标签与文件通道不一致: {path}")
            columns.append(packed >> 8)
            evidence.append({"channel": channel, "path": str(path),
                             "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        if len({len(column) for column in columns}) != 1:
            raise ValueError(f"TIM通道长度不一致: {group}")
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
                "storage_channels": channels,
                "source_files": evidence,
            }
        )
    (destination / "bundle.json").write_text(
        json.dumps({"records": records, "config": cfg, "configuration": resolution(cfg)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"验证演示包: {destination}, {len(records)}条记录")


def cfg_label(label, manifest):
    return manifest["config"]["class_names_zh"][manifest["class_mapping"][label]]


def register(bundle_dir, cfg, refresh=False):
    from app.database import Base, SessionLocal, engine
    from app.models import Device, SensorData
    from app.services.analyzer import analyze_device
    from app.services.diagnosis_store import save_batch
    from app.services.alarms import generate_alarms

    bundle = json.loads((bundle_dir / "bundle.json").read_text(encoding="utf-8"))
    # 整包校验后才写数据库，避免导到一半才发现通道或文件错误。
    for item in limited(bundle["records"], cfg):
        channels = item.get("storage_channels", [int(ch) for ch in cfg["channels"]])
        if set(channels) != {int(ch) for ch in cfg["channels"]} or len(set(channels)) != len(channels):
            raise ValueError(f"演示包通道与来源配置不一致: {item['device_id']}")
        path = bundle_dir / item["counts_file"]
        if path.stat().st_size != item["samples"] * len(channels) * np.dtype("<i4").itemsize:
            raise ValueError(f"演示包文件大小与通道/点数不符: {path}")
    Base.metadata.create_all(engine)
    outcomes = []
    with SessionLocal() as db:
        for item in limited(bundle["records"], cfg):
            existing = db.query(Device).filter(Device.device_id == item["device_id"]).first()
            if existing is not None and not refresh:
                print(f"已存在，保留原记录: {item['device_id']}")
                continue
            bearings = {
                ch: {**cfg["bearing_geometry"], "reference_speed_ratio": values["reference_speed_ratio"], "calibration_profile": cfg["_resolved_profile"]["calibration"]["channel_profile_template"].format(channel=ch)}
                for ch, values in cfg["channels"].items()
            }
            bearings["diagnosis_profile"] = cfg["dataset_profile"]
            gears = {ch: {**values, "calibration_profile": cfg["_resolved_profile"]["calibration"]["channel_profile_template"].format(channel=ch)} for ch, values in cfg["channels"].items()}
            gears["record_calibration_profile"] = cfg["record_calibration_profile"]
            bearings["neural_reference_channel"] = cfg["neural_reference_channel"]
            device = existing if existing is not None else Device(
                device_id=item["device_id"], name=item["name"], location=item["record_id"],
                channel_count=len(cfg["channels"]), sample_rate=item["sample_rate_hz"],
                channel_names={ch: cfg["channel_name_template"].format(channel=ch) for ch in cfg["channels"]}, is_online=0,
            )
            device.bearing_params = bearings
            device.gear_teeth = gears
            device.channel_count = len(cfg["channels"])
            device.channel_names = {ch: cfg["channel_name_template"].format(channel=ch) for ch in cfg["channels"]}
            device.sample_rate = item["sample_rate_hz"]
            db.add(device)
            db.flush()
            path = (bundle_dir / item["counts_file"]).resolve()
            channels = item.get("storage_channels", [int(ch) for ch in cfg["channels"]])
            matrix = np.memmap(path, dtype="<i4", mode="r").reshape(-1, len(channels))
            signals = {f"ch{ch}": matrix[:, channels.index(int(ch))].astype(float) for ch in cfg["channels"]}
            for ch in cfg["channels"]:
                record = db.query(SensorData).filter_by(device_id=device.device_id, batch_index=cfg["demo_batch_index"], channel=int(ch)).first()
                source = {"kind": "dc24_counts", "job_id": item["record_id"], "path": str(path),
                          "start_sample": 0, "end_sample": len(matrix), "storage_channels": channels,
                          "motor_rpm": item["motor_rpm"], "speed_source": "cqu_manifest_motor_rpm"}
                if record is None:
                    db.add(SensorData(
                        device_id=device.device_id, batch_index=cfg["demo_batch_index"], channel=int(ch),
                        sample_rate=item["sample_rate_hz"], is_special=1, is_analyzed=1,
                        data=source,
                    ))
                else:
                    record.data = source
                    record.sample_rate = item["sample_rate_hz"]
            result = analyze_device(signals, item["sample_rate_hz"], device, item["motor_rpm"]/60, cfg["_resolved_profile"]["analysis"]["denoise_method"], cfg["demo_batch_index"])
            save_batch(db, device.device_id, cfg["demo_batch_index"], cfg["_resolved_profile"]["analysis"]["denoise_method"], result)
            generate_alarms(db, device.device_id, result, batch_index=cfg["demo_batch_index"])
            db.commit()
            neural = result["neural_prediction"]
            outcomes.append({
                "configuration": resolution(cfg), "device_id": device.device_id, "expected_label": item["expected_label"],
                "record_prediction": neural["prediction"] if neural else None,
                "channel3_prediction": result["channels"]["ch3"]["neural_prediction"]["prediction"] if neural else None,
                "traditional_conclusion": result["diagnosis_conclusion"],
                "record_calibration": result["record_calibration"],
            })
            print(f"诊断已保存: {device.device_id} {result['diagnosis_conclusion']}", flush=True)
    (bundle_dir / "registration_results.json").write_text(json.dumps(outcomes, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已处理{len(outcomes)}个验证演示设备；原始SensorData未重复导入。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", type=Path, help="训练库manifest.json")
    parser.add_argument(
        "--config", type=Path, default=ROOT / "configs/experiments/closeout_demo.yaml"
    )
    parser.add_argument("--bundle", type=Path, default=None)
    parser.add_argument("--register", action="store_true")
    parser.add_argument("--refresh-diagnostics", action="store_true", help="更新已存在的CQU演示设备参数并追加本次诊断，不重复导入波形")
    parser.add_argument("--dataset-profile")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    cfg = load_experiment(args.config, args.dataset_profile)
    require_cqu(cfg)
    cfg = physical_config(cfg)
    if args.limit is not None:
        cfg["limit_records"] = args.limit
    bundle = (args.bundle or ROOT / cfg["bundle"]).resolve()
    if args.prepare:
        prepare(args.prepare, cfg, bundle)
    if args.register:
        # CLI 与 CNN.service 使用同一服务工作目录，避免相对 SQLite URL
        # 因调用位置不同而静默创建另一份数据库。
        os.chdir(ROOT / "server")
        register(bundle, cfg, args.refresh_diagnostics)


if __name__ == "__main__":
    main()
