"""逐方法、逐故障运行真实齿轮记录；复用已有算法，不生成细分类机械结论。"""

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from experiment_config import load_experiment, physical_config, resolution, limited, require_cqu, source_profile, source_entries
from app.algorithms.gear.fixed_axis.cepstrum import CARParameters
from app.algorithms.gear.fixed_axis.evaluation import FixedAxisThresholds
from app.algorithms.gear.planetary.types import PlanetaryParameters
from app.algorithms.gear.fixed_axis.metrics import compute_na4, compute_nb4, residual_envelope
from app.algorithms.gear.fixed_axis.types import TSAParameters, TrendHistory, ZoomParameters
from app.algorithms.gear.fixed_axis.zoom import compute_zoom_spectrum
from app.algorithms.gear.planetary.evaluation import collect_planetary_metrics
from app.algorithms.mechanics import FixedAxisGearGeometry
from app.algorithms.mechanics.planetary import PlanetaryGearGeometry
from app.algorithms.order import ScalarSpeed
from app.algorithms.pipelines.gear.fixed_axis import FixedAxisGearPipeline
from app.algorithms.pipelines.gear.planetary import PlanetaryGearPipeline
from tests.diagnosis.real_data.gear import load_record
from calibrate_cqu import binary_metrics, select_rule


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def score_rows(rows):
    valid = [r for r in rows if r["prediction"] is not None]
    truth = [r["positive"] for r in valid]
    prediction = [r["prediction"] for r in valid]
    result = binary_metrics(truth, prediction) if valid else {}
    positives = [r for r in rows if r["positive"]]
    negatives = [r for r in rows if not r["positive"]]
    result.update(total=len(rows), evaluated=len(valid), unknown=len(rows)-len(valid),
        recall_including_unknown=sum(r["prediction"] is True for r in positives)/len(positives) if positives else None,
        false_positive_rate_including_unknown=sum(r["prediction"] is True for r in negatives)/len(negatives) if negatives else None)
    return result


def grouped_scores(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["label"]].append(row)
    return {"all": score_rows(rows), "by_label": {k: score_rows(v) for k, v in sorted(groups.items())}}


def prediction(rule, metrics):
    item = metrics.get(rule["metric"], {})
    value = item.get(rule["field"])
    if not item.get("evaluable") or value is None:
        return None
    return bool(value > rule["threshold"] if rule["direction"] == "above" else value < rule["threshold"])


def fixed(signal, fs, hz, teeth, method, cfg):
    pipeline = FixedAxisGearPipeline(FixedAxisGearGeometry(input_teeth=teeth), TSAParameters(**cfg["tsa_parameters"]), CARParameters(**cfg["car_parameters"]), cfg["n_sidebands"], FixedAxisThresholds(**cfg["_resolved_profile"]["analysis"]["gear_thresholds"]))
    result = pipeline.run(signal, fs, ScalarSpeed(hz, "recorded_motor_rpm_and_declared_shaft_ratio"), include_tsa=method == "advanced")
    analysis = result.analysis
    metrics = result.evaluation.indicators
    return analysis, metrics


def zoom(signal, fs, hz, teeth, cfg):
    result = compute_zoom_spectrum(signal, fs, ZoomParameters(teeth*hz, 2*cfg["zoom_half_width_orders"]*hz, cfg["zoom_output_points"]))
    index = int(np.argmax(result.spectrum.amplitude))
    return {"status": "computed", "peak_frequency_hz": float(result.spectrum.frequency_hz[index]),
        "peak_amplitude": float(result.spectrum.amplitude[index]), "rayleigh_resolution_hz": result.rayleigh_resolution_hz,
        "frequency_grid_step_hz": result.frequency_step_hz, "diagnosis": "representation_only_no_validated_fault_threshold"}


def cqu(manifest_path, cfg, base, output):
    records = {}
    for entry in read_json(manifest_path)["files"]:
        if entry["source"] == "CQU":
            records.setdefault(entry["record_id"], entry)
    ordered = sorted(records.values(), key=lambda e: (e["split"] != "train", e["label"] != "Health", e["record_id"]))
    histories = {}
    rows = []
    for index, entry in enumerate(limited(ordered, cfg), 1):
        folder = Path(entry["original_path"]).parent
        for channel, physical in base["channels"].items():
            signal = (np.fromfile(folder/f"{folder.name}#6-{channel}.tim", dtype="<i4", count=int(base["sample_rate_hz"]*base["window_seconds"])) >> 8).astype(float)
            hz = entry["motor_rpm"]/60*physical["reference_speed_ratio"]
            for method in cfg["methods"]:
                analysis, metrics = fixed(signal, base["sample_rate_hz"], hz, physical["input"], method, cfg)
                history_source = None
                if analysis.tsa is not None:
                    tsa = analysis.tsa
                    key = (channel, round(entry["motor_rpm"]/cfg["history_rpm_group_width"]), tsa.synchronous.revolutions)
                    if entry["split"] == "train" and entry["label"] == "Health":
                        history = TrendHistory(tsa.synchronous.angle_domain.samples_per_revolution, tsa.mesh_order,
                            len(tsa.mesh_orders), tsa.regular_sideband_order, tsa.synchronous.revolutions,
                            (float(np.var(tsa.residual_signal)),), (float(np.var(residual_envelope(tsa))),))
                        histories[key] = (history, entry["record_id"])
                    if key in histories:
                        history, history_source = histories[key]
                        for name, metric in (("na4", compute_na4(tsa, history)), ("nb4", compute_nb4(tsa, history))):
                            metrics[name] = {**asdict(metric), "evaluable": metric.status == "evaluated", "warning": None, "critical": None}
                rows.append({"record_id": entry["record_id"], "split": entry["split"], "channel": channel,
                    "configuration": resolution(cfg), "label": entry["label"], "method": method, "motor_rpm": entry["motor_rpm"], "reference_hz": hz,
                    "duration_seconds": len(signal)/base["sample_rate_hz"], "metrics": metrics,
                    "history_source": history_source, "history_condition": "same nominal 100rpm condition/channel/exact TSA revolution count; slight recorded rpm differences remain",
                    "tsa_status": analysis.tsa_status, "tsa_reason": analysis.tsa_reason,
                    "zoom": zoom(signal, base["sample_rate_hz"], hz, physical["input"], cfg) if method == "advanced" else None})
        if index % 20 == 0:
            print(f"CQU {index}/{len(ordered)} records", flush=True)
    write_json(output/"cqu_rows.json", rows)
    if cfg["limit_records"] is not None:
        return
    profiles, summaries, metric_rules = {}, {}, {}
    for channel in base["channels"]:
        profiles[f"cqu_ch{channel}"] = {"gear": {"methods": {}}}
        for method in cfg["methods"]:
            selected = [r for r in rows if r["channel"] == channel and r["method"] == method]
            calibration = [{**r, "gear": {k: v for k,v in r["metrics"].items() if k not in cfg["excluded_calibration_metrics"]}} for r in selected if r["split"] != "test"]
            rule = select_rule(calibration, "gear", {**cfg, "methods": {"gear": method}})
            profiles[f"cqu_ch{channel}"]["gear"]["methods"][method] = rule
            scores = []
            for row in selected:
                if row["split"] == "test":
                    scores.append({**row, "positive": row["label"].startswith("Gear_"), "prediction": prediction(rule, row["metrics"])})
            summaries[f"ch{channel}/{method}"] = grouped_scores(scores)
            # 每个指标单独给出真实检出率，不以选中的一个指标代替方法全貌。
            for metric in selected[0]["metrics"]:
                candidate = [{**r, "gear": {metric: r["metrics"][metric]}} for r in selected if r["split"] != "test"]
                try:
                    individual = select_rule(candidate, "gear", {**cfg, "methods": {"gear": method}})
                except ValueError:
                    metric_rules[f"ch{channel}/{method}/{metric}"] = {"status": "not_calibrated", "reason": "metric does not cover every train/validation record", "test_available": sum(r["metrics"][metric].get("evaluable",False) for r in selected if r["split"] == "test")}
                    continue
                tested = [{**r, "positive": r["label"].startswith("Gear_"), "prediction": prediction(individual,r["metrics"])} for r in selected if r["split"] == "test"]
                metric_rules[f"ch{channel}/{method}/{metric}"] = {"rule": individual, "test": grouped_scores(tested)}
    aggregate = {}
    for method in cfg["methods"]:
        records_test = defaultdict(list)
        for row in rows:
            if row["split"] == "test" and row["method"] == method:
                rule = profiles[f"cqu_ch{row['channel']}"]["gear"]["methods"][method]
                records_test[row["record_id"]].append({**row, "prediction": prediction(rule, row["metrics"])})
        fused = [{"label":v[0]["label"], "positive":v[0]["label"].startswith("Gear_"),
            "prediction": True if any(r["prediction"] is True for r in v) else False if all(r["prediction"] is False for r in v) else None} for v in records_test.values()]
        aggregate[method] = grouped_scores(fused)
    summary = {"profiles": summaries, "record_any_channel": aggregate, "metric_rules": metric_rules,
        "scope": "gear anomaly vs all other CQU labels; repeat1 fit/repeat2 select/repeat3 estimate; repeat3 was previously observed, so this is not a new blind test",
        "record_count": len(records), "channel_method_rows": len(rows), "independent_channels": False,
        "na4_nb4_scope": "raw historical metrics only; not consumed by production engine which has no historical variance input"}
    write_json(output/"cqu_profiles.json", {"profiles": profiles, "config": cfg, "test_used_for_selection": False})
    write_json(output/"cqu_summary.json", summary)
    print(json.dumps(aggregate, ensure_ascii=False, indent=2), flush=True)


def public(cfg, data_root, output):
    entries = [e for e in read_json(ROOT/cfg["public_manifest"])["samples"] if e["dataset_id"] in ("hust_gearbox", "wt_planetary")]
    entries = source_entries(cfg, entries)
    rows, healthy = [], {}
    profile = source_profile(cfg, "wt_planetary")
    gear = profile["mechanics"]["gear"]
    geometry = PlanetaryGearGeometry(gear["sun"], gear["ring"], gear["planet"], gear["planet_count"], gear["reference_axis"], gear["fixed_member"])
    planetary = PlanetaryGearPipeline(geometry, PlanetaryParameters(**profile["analysis"]["gear_options"]["planetary_parameters"]))
    # N1训练窗口只产生健康界限，不读取N2与故障来改阈值。
    for entry in entries:
        if entry["dataset_id"] != "wt_planetary" or entry["label"] != "healthy" or entry["installation_batch"] != cfg["public_baseline_installation_batch"]:
            continue
        hz = entry["speed"]["nominal_hz"]
        for start in cfg["public_baseline_windows_seconds"]:
            record = load_record({**entry, "_window": {"start_seconds":start,"duration_seconds":cfg["public_window_seconds"]}}, data_root)
            for channel, signal in record.vibration.items():
                analysis = planetary.analyze(signal,record.sample_rate_hz,ScalarSpeed(hz,"conditional_nominal_sun_speed"))
                for metric, value in collect_planetary_metrics(analysis).items():
                    healthy.setdefault((hz,channel,metric),[]).append(value)
    for entry in limited(entries, cfg):
        profile = source_profile(cfg, entry["dataset_id"])
        source_cfg = {**cfg, **profile["analysis"]["gear_options"], "_resolved_profile": profile}
        hz = entry["speed"]["nominal_hz"]
        try:
            record = load_record(entry, data_root)
        except ValueError as error:
            methods = cfg["methods"] if entry["dataset_id"] == "hust_gearbox" else cfg["planetary_methods"]+cfg["planetary_auxiliary_methods"]
            for channel in entry["channels"]["vibration"]:
                for method in methods:
                    rows.append({"record_id":entry["sample_id"],"dataset_id":entry["dataset_id"],"label":entry["label"],
                        "channel":channel,"nominal_hz":hz,"duration_seconds":None,"positive":entry["label"]!="healthy",
                        "installation_batch":entry.get("installation_batch"),"method":method,"metrics":{},"prediction":None,
                        "method_status":"not_evaluable","reason":f"source_reader_rejected: {error}",
                        "current_contract_prediction":None,"current_contract_reason":f"source_reader_rejected: {error}"})
            print(f"public {entry['sample_id']} source_reader_rejected: {error}",flush=True)
            continue
        for channel, signal in record.vibration.items():
            identity = {"record_id": entry["sample_id"], "dataset_id": entry["dataset_id"], "label": entry["label"],
                "channel":channel, "nominal_hz":hz, "duration_seconds":len(signal)/record.sample_rate_hz, "configuration": resolution(cfg, profile),
                "positive":entry["label"] != "healthy", "installation_batch": entry.get("installation_batch")}
            if entry["dataset_id"] == "hust_gearbox":
                for method in cfg["methods"]:
                    analysis, metrics = fixed(signal,record.sample_rate_hz,hz,profile["mechanics"]["gear"]["input"],method,source_cfg)
                    flags = [m["warning"] for m in metrics.values() if m.get("warning") is not None]
                    rows.append({**identity,"method":method,"metrics":metrics,"prediction":any(flags) if flags else None,
                        "scope":"conditional nominal Hz assumed 18-tooth shaft; not established mechanical speed; engineering default thresholds uncalibrated here",
                        "current_contract_prediction":None,"current_contract_reason":"nominal_speed_reference_axis_unknown"})
            else:
                analysis = planetary.analyze(signal,record.sample_rate_hz,ScalarSpeed(hz,"conditional_nominal_sun_speed"))
                metrics = collect_planetary_metrics(analysis)
                for method in cfg["planetary_methods"]+cfg["planetary_auxiliary_methods"]:
                    chosen = {k:v for k,v in metrics.items() if k.startswith(method+".")}
                    decisions, thresholds = [], {}
                    for key, value in chosen.items():
                        baseline = healthy.get((hz,channel,key),[])
                        if not baseline:
                            continue
                        reference = np.asarray(baseline)
                        median = float(np.median(reference))
                        margin = max(cfg["public_mad_multiplier"]*cfg["public_mad_normal_scale"]*float(np.median(np.abs(reference-median))), abs(median)*cfg["public_health_margin_fraction"],cfg["public_minimum_margin"])
                        warning = float(np.max(reference))+margin
                        thresholds[key] = warning
                        decisions.append(value > warning)
                    method_analysis = next((m for m in analysis.methods if m.method == method), None)
                    rows.append({**identity,"method":method,"metrics":chosen,"thresholds":thresholds,
                        "prediction":any(decisions) if decisions else None,
                        "method_status":method_analysis.status if method_analysis else analysis.status,
                        "reason":method_analysis.reason if method_analysis else analysis.reason,
                        "raw_metrics":{k:asdict(v) for k,v in analysis.metrics.items()} if method == "metrics" else {},
                        "scope":"conditional constant nominal sun speed; N1 healthy windows 0/10/20s baseline; anomaly only, no damage subtype localization",
                        "current_contract_prediction":None,"current_contract_reason":"encoder calibration/verified constant speed unavailable; baseline conditional only"})
        print(f"public {entry['sample_id']} {entry['label']}",flush=True)
    write_json(output/"public_rows.json",rows)
    summary = {}
    for dataset in ("hust_gearbox","wt_planetary"):
        for method in sorted({r["method"] for r in rows if r["dataset_id"]==dataset}):
            selected = [r for r in rows if r["dataset_id"]==dataset and r["method"]==method and not (dataset=="wt_planetary" and r["installation_batch"]==cfg["public_baseline_installation_batch"] and r["label"]=="healthy")]
            by_record = defaultdict(list)
            for row in selected:
                by_record[row["record_id"]].append(row)
            fused = [{"label":v[0]["label"],"positive":v[0]["positive"],"prediction":True if any(r["prediction"] is True for r in v) else False if all(r["prediction"] is False for r in v) else None} for v in by_record.values()]
            speed_scores = {}
            for speed in sorted({r["nominal_hz"] for r in selected}):
                speed_records = defaultdict(list)
                for row in selected:
                    if row["nominal_hz"] == speed:
                        speed_records[row["record_id"]].append(row)
                speed_fused = [{"label":v[0]["label"],"positive":v[0]["positive"],"prediction":True if any(r["prediction"] is True for r in v) else False if all(r["prediction"] is False for r in v) else None} for v in speed_records.values()]
                speed_scores[str(speed)] = grouped_scores(speed_fused)
            summary[f"{dataset}/{method}"] = {"record_any_channel":grouped_scores(fused),"by_nominal_hz":speed_scores,"channel_observations":len(selected)}
    write_json(output/"public_summary.json",{"conditional_effect_estimates":summary,"record_count":len(entries),
        "current_contract":"unknown: no independently measured speed/verified healthy baseline; conditional metrics must not be advertised as validated generalization",
        "fixed_axis_methods_on_wt":"not applicable: planetary kinematics and carrier-spaced sidebands require dedicated pipeline",
        "planetary_methods_on_cqu_hust":"not applicable: fixed-axis gearboxes"})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path)
    parser.add_argument("--config",type=Path,default=ROOT/"configs/experiments/gear_methods.yaml")
    parser.add_argument("--data-root",type=Path)
    parser.add_argument("--section",choices=("all","cqu","public"),default="all")
    parser.add_argument("--public-only",action="store_true",help="仅运行公开齿轮原件，不读取CQU指标或重选规则")
    parser.add_argument("--public-manifest",type=Path,help="公开原件清单，路径相对--data-root")
    parser.add_argument("--output",type=Path,help="独立输出目录，默认使用配置")
    parser.add_argument("--dataset-profile")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--methods", nargs="+")
    args=parser.parse_args()
    cfg=load_experiment(args.config, args.dataset_profile)
    cfg.update(cfg["_resolved_profile"]["analysis"]["gear_options"])
    if args.limit is not None:
        cfg["limit_records"] = args.limit
    if args.methods:
        cfg["methods"] = args.methods
    if args.public_manifest is not None:
        cfg["public_manifest"] = str(args.public_manifest.resolve())
    section = "public" if args.public_only else args.section
    manifest = args.manifest or ROOT/cfg["manifest"]
    output=args.output if args.output is not None else ROOT/cfg["output_directory"]
    output.mkdir(parents=True, exist_ok=True)
    write_json(output/"resolved_configuration.json", resolution(cfg))
    if section in ("all","cqu"):
        require_cqu(cfg)
        cqu(manifest,cfg,physical_config(cfg),output)
    if section in ("all","public"):
        public(cfg,args.data_root or ROOT/cfg["data_root"],output)


if __name__ == "__main__":
    main()
