"""实际公开方法/去噪接线审计；只写临时 SQLite 和忽略的报告，不修改业务库。

默认覆盖包中全部标签、公开方法和去噪。可用 --sections、--labels、--methods
切分运行；rows.jsonl 包含每次 HTTP 的真实状态/结论，HTTP 200 不等于检出。
"""

import argparse
import csv
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
os.environ["USE_SQLITE"] = "true"
os.environ["DATABASE_URL"] = "sqlite://"

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from experiment_config import load_experiment, physical_config, resolution, limited, require_cqu
from app.api.data_view import router
from app.api.data_view.research import METHOD_INFO
from app.database import Base, get_db
from app.models import Device, SensorData, Diagnosis
from app.services.diagnosis.engine import DenoiseMethod


def summarize_result(response):
    payload = response.json()
    if response.status_code != 200:
        return {"outcome": "http_error", "detail": payload}
    result = payload["data"]
    evaluations = result.get("evaluations", [])
    evidence = [item for value in evaluations for item in value.get("evidence", [])]
    state = result.get("evaluation_status", result.get("analysis", {}).get("status"))
    return {
        "outcome": "evaluated" if state == "evaluated" else "not_applicable",
        "evaluation_status": state,
        "diagnosis_conclusion": result.get("diagnosis_conclusion"),
        "health_score": result.get("health_score"),
        "fault_propositions": result.get("fault_propositions", []),
        "actual_method": result.get("method", result.get("analysis_method")),
        "algorithm": result.get("algorithm"),
        "reason": result.get("reason"),
        "evidence_reasons": [item["reason"] for item in evidence if item.get("reason")],
        "calibration_profile": result.get("calibration", {}).get("profile"),
        "indicators": result.get("evaluation", {}).get("indicators", {}),
        "rot_freq_hz": result.get("rot_freq_hz"),
        "research_only": result.get("research_only", False),
        "production_eligible": result.get("production_eligible"),
    }


def run(config, sections, labels, methods):
    bundle_dir = ROOT / config["bundle"]
    bundle = json.loads((bundle_dir / "bundle.json").read_text(encoding="utf-8"))
    physical = physical_config(config)
    output = ROOT / config["output"]
    output.mkdir(parents=True, exist_ok=True)
    database = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(database)
    sessions = sessionmaker(bind=database)
    selected = limited([record for record in bundle["records"] if not labels or record["expected_label"] in labels], config)
    with sessions() as db:
        for record in selected:
            bearings = {channel: {
                **physical["bearing_geometry"],
                "reference_speed_ratio": values["reference_speed_ratio"],
                **({"calibration_profile": config["calibration_profile_template"].format(channel=channel)} if config["calibration_profiles"] else {}),
            } for channel, values in physical["channels"].items()}
            bearings["diagnosis_profile"] = config["dataset_profile"]
            gears = {channel: {**values, **({"calibration_profile": config["calibration_profile_template"].format(channel=channel)} if config["calibration_profiles"] else {})}
                     for channel, values in physical["channels"].items()}
            db.add(Device(device_id=record["device_id"], name=record["name"], channel_count=len(physical["channels"]),
                          sample_rate=record["sample_rate_hz"], bearing_params=bearings, gear_teeth=gears))
            for channel in config["channels"]:
                db.add(SensorData(device_id=record["device_id"], batch_index=101, channel=channel,
                                  sample_rate=record["sample_rate_hz"], is_special=1, data={
                                      "kind": "dc24_counts", "path": str((bundle_dir / record["counts_file"]).resolve()),
                                      "start_sample": 0, "end_sample": min(record["samples"], int(record["sample_rate_hz"] * config["window_seconds"])),
                                  }))
        db.commit()
    application = FastAPI()
    application.include_router(router)
    def session():
        with sessions() as db:
            yield db
    application.dependency_overrides[get_db] = session
    rows = []
    with TestClient(application, raise_server_exceptions=False) as client, (output / "rows.jsonl").open("w", encoding="utf-8") as stream:
        advertised = client.get("/api/data/method-info").json()["data"]
        (output / "methods.json").write_text(json.dumps(advertised, ensure_ascii=False, indent=2), encoding="utf-8")
        def execute(record, channel, section, name, endpoint, params):
            started = time.perf_counter()
            response = client.get(endpoint, params=params)
            try:
                result = summarize_result(response)
            except (ValueError, KeyError) as exc:
                result = {"outcome": "invalid_response", "detail": response.text, "error": str(exc)}
            row = {
                "label": record["expected_label"], "record_id": record["record_id"], "channel": channel,
                "section": section, "method": name, "http_status": response.status_code,
                "configuration": resolution(config), "request_parameters": params, "elapsed_seconds": round(time.perf_counter() - started, 3), **result,
            }
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            rows.append(row)
            print(f"{section} {row['label']} ch{channel} {name}: {row['http_status']} {row.get('evaluation_status')} {row.get('diagnosis_conclusion')} {row.get('reason')}", flush=True)
        for record in selected:
            for channel in config["channels"]:
                base = f"/api/data/{record['device_id']}/101/{channel}"
                # API 接受的是所选通道参考轴转频；电机 RPM 只在这里换算一次。
                rotation = record["motor_rpm"] / 60 * physical["channels"][str(channel)]["reference_speed_ratio"]
                if "methods" in sections:
                    for method in advertised:
                        if methods and method not in methods:
                            continue
                        params = {"method": method, "denoise": config["_resolved_profile"]["analysis"]["denoise_method"], "rot_freq_hz": rotation, **config["bearing_options"]}
                        execute(record, channel, "methods", method, base + "/method-analysis", params)
                if "denoise" in sections:
                    for denoise in DenoiseMethod:
                        if config["denoise_methods"] and denoise.value not in config["denoise_methods"]:
                            continue
                        for object_id, endpoint, method in (
                            ("bearing", "envelope", config["denoise_bearing_method"]),
                            ("gear", "gear", config["denoise_gear_method"]),
                        ):
                            params = {"method": method, "denoise": denoise.value, "rot_freq_hz": rotation}
                            execute(record, channel, "denoise", f"{object_id}:{denoise.value}", base + "/" + endpoint, params)
                            # gear 路由写入真实临时诊断缓存；立即读取对照持久化链路。
                            if object_id == "gear":
                                cached = client.get(base + "/diagnosis", params={"denoise_method": denoise.value})
                                row = rows[-1]
                                row["cache_http_status"] = cached.status_code
                                if cached.status_code == 200:
                                    cached_result = summarize_result(cached)
                                    row["cache_matches_state"] = all(row.get(key) == cached_result.get(key) for key in ("evaluation_status", "diagnosis_conclusion", "fault_propositions"))
        with sessions() as db:
            cached_count = db.query(Diagnosis).count()
    counts = {}
    for row in rows:
        key = f"{row['section']}:{row['outcome']}"
        counts[key] = counts.get(key, 0) + 1
    summary = {"config": config, "sections": sections, "labels": sorted({row["label"] for row in rows}),
               "advertised_methods": len(METHOD_INFO), "run_count": len(rows), "counts": counts,
               "temporary_cache_rows": cached_count,
               "rows": rows}
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_matrices(output, rows)
    database.dispose()
    print(json.dumps({key: value for key, value in summary.items() if key not in {"rows", "config"}}, ensure_ascii=False, indent=2))



def write_matrices(output, rows):
    """单元格保留评估与结论，避免将请求成功替代故障效果。"""
    labels = sorted({row["label"] for row in rows})
    for section in sorted({row["section"] for row in rows}):
        selected = [row for row in rows if row["section"] == section]
        with (output / f"{section}_matrix.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["method", "channel", *labels])
            for method, channel in sorted({(row["method"], row["channel"]) for row in selected}):
                values = {row["label"]: row for row in selected if row["method"] == method and row["channel"] == channel}
                writer.writerow([method, channel, *[
                    "/".join(str(values[label].get(key) or "-") for key in ("http_status", "evaluation_status", "diagnosis_conclusion", "reason"))
                    if label in values else "not_run" for label in labels
                ]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/experiments/wiring.yaml")
    parser.add_argument("--sections", nargs="+", choices=("methods", "denoise"))
    parser.add_argument("--labels", nargs="+")
    parser.add_argument("--methods", nargs="+")
    parser.add_argument("--denoise", nargs="+", choices=[method.value for method in DenoiseMethod])
    parser.add_argument("--output", help="相对仓库根的报告目录")
    parser.add_argument("--dataset-profile")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    config = load_experiment(args.config, args.dataset_profile)
    require_cqu(config)
    config["window_seconds"] = config["_resolved_profile"]["sampling"]["window_seconds"]
    config["calibration_profile_template"] = config["_resolved_profile"]["calibration"]["channel_profile_template"]
    if args.limit is not None:
        config["limit_records"] = args.limit
    if args.denoise:
        config["denoise_methods"] = args.denoise
    if args.output:
        config["output"] = args.output
    run(config, args.sections or config["sections"], args.labels or config["labels"], args.methods or config["methods"])


if __name__ == "__main__":
    main()
