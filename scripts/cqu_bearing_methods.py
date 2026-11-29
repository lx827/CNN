"""CQU原采样率轴承全方法评估；先训练/验证冻结规则，再读已曝光的编号3。

仅编排既有Pipeline，不复制信号算法。measure -> freeze -> test三个阶段分开落盘。
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from experiment_config import load_experiment, physical_config, method_options, resolution, limited, require_cqu, frozen_config_matches, source_profile, source_entries
from app.algorithms.mechanics import PublishedFaultOrders
from app.algorithms.bearing.analysis import analyze_envelope_spectrum
from app.algorithms.bearing.envelope import EnvelopeParameters
from app.algorithms.bearing.evaluation import EnvelopeThresholds, evaluate_envelope
from app.algorithms.bearing.cepstral import CPWEnvelopePipeline
from app.algorithms.bearing.cyclostationary import CyclostationaryPipeline
from app.algorithms.bearing.deconvolution import MEDEnvelopePipeline, MEDParameters, MCKDEnvelopePipeline, MCKDParameters
from app.algorithms.bearing.spectral_kurtosis import FilterBankKurtogramPipeline, ReweightedSpectralKurtosisPipeline, FilterBankKurtogramParameters
from app.algorithms.bearing.teo import TEOEnvelopePipeline
from app.algorithms.pipelines.bearing import BearingEnvelopePipeline
from app.services.diagnosis.engine import bearing_geometry_from_config
from app.services.diagnosis.modality_bearing import emd_bearing_analysis, ceemdan_bearing_analysis, vmd_bearing_analysis
from app.services.diagnosis.wavelet_bearing import wavelet_packet_bearing_analysis, dwt_bearing_analysis


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def binary_metrics(truth, prediction):
    truth, prediction = np.asarray(truth, bool), np.asarray(prediction, bool)
    tp, tn = int(np.sum(truth & prediction)), int(np.sum(~truth & ~prediction))
    fp, fn = int(np.sum(~truth & prediction)), int(np.sum(truth & ~prediction))
    return {"count": len(truth), "tp": tp, "tn": tn, "fp": fp, "fn": fn,
            "accuracy": float(np.mean(truth == prediction)),
            "macro_f1": float(np.mean([2 * tp / max(1, 2 * tp + fp + fn), 2 * tn / max(1, 2 * tn + fp + fn)])),
            "detection_rate": tp / max(1, tp + fn), "false_positive_rate": fp / max(1, fp + tn)}


def analyze(method, signal, fs, geometry, rotation, options, profile):
    """唯一数值来源为现有Pipeline；记录失败，不换算法、几何或速度。"""
    thresholds = EnvelopeThresholds(**profile["analysis"]["bearing_thresholds"])
    base = method.split("_")[0] if method.startswith("mckd_") else method
    if base == "envelope":
        result = BearingEnvelopePipeline(geometry, EnvelopeParameters(**options), thresholds).run(signal, fs, rotation)
        return {"analysis_status": "computed", "evaluation_status": result.evaluation.status,
                "indicators": result.evaluation.indicators, "reason": None}
    if base == "sc_scoh":
        result = CyclostationaryPipeline().run(signal, fs, geometry=geometry, rot_frequency_hz=rotation, **options)
        return {"analysis_status": result.status, "evaluation_status": result.evaluation.status,
                "indicators": result.evaluation.indicators, "reason": result.reason}
    if base == "mckd" and (geometry is None or rotation is None):
        return {"analysis_status": "indeterminate", "evaluation_status": "indeterminate", "indicators": {}, "reason": "missing_target_frequency_or_period"}
    if base in {"wp", "dwt", "emd_envelope", "ceemdan_envelope", "vmd_envelope"}:
        function = {"wp": wavelet_packet_bearing_analysis, "dwt": dwt_bearing_analysis,
                    "emd_envelope": emd_bearing_analysis, "ceemdan_envelope": ceemdan_bearing_analysis,
                    "vmd_envelope": vmd_bearing_analysis}[base]
        result = function(signal, fs, **options)
        spectrum = result.get("native_spectrum")
        if spectrum is None:
            return {"analysis_status": "indeterminate", "evaluation_status": "indeterminate", "indicators": {}, "reason": result.get("reason") or result.get("error")}
        evaluation = evaluate_envelope(analyze_envelope_spectrum(spectrum, geometry, rotation), thresholds)
        return {"analysis_status": "computed", "evaluation_status": evaluation.status, "indicators": evaluation.indicators, "reason": result.get("reason")}
    if base in {"filter_bank_sk", "spectral_kurtosis"}:
        pipeline = FilterBankKurtogramPipeline if base == "filter_bank_sk" else ReweightedSpectralKurtosisPipeline
        result = pipeline().run(signal, fs, FilterBankKurtogramParameters(**options))
    elif base == "cpw":
        result = CPWEnvelopePipeline().run(signal, fs, options["comb_frequencies_hz"], options["comb_is_stable"])
    elif base == "med":
        result = MEDEnvelopePipeline().run(signal, fs, MEDParameters(**options))
    elif base == "mckd":
        result = MCKDEnvelopePipeline().run(signal, fs, MCKDParameters(**options), geometry, rotation)
    elif base == "teager":
        result = TEOEnvelopePipeline().run(signal, fs, EnvelopeParameters(**options))
    else:
        raise ValueError(method)
    if result.representation is None:
        return {"analysis_status": result.status, "evaluation_status": "indeterminate", "indicators": {}, "reason": result.reason}
    pipeline = BearingEnvelopePipeline(geometry, thresholds=thresholds)
    evaluation = pipeline.evaluate(pipeline.analyze_representation(result.representation, rotation))
    return {"analysis_status": result.status, "evaluation_status": evaluation.status, "indicators": evaluation.indicators, "reason": result.reason}


def clean(value):
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(item) for item in value]
    if isinstance(value, (float, np.floating)) and not np.isfinite(value):
        return None
    if isinstance(value, np.generic):
        return value.item()
    return value


def measure(cfg, physical, splits, output):
    manifest = read_json(cfg["manifest"])
    groups = {entry["record_id"]: entry for entry in manifest["files"]
              if entry["source"] == "CQU" and entry["split"] in splits
              and ("record_ids" not in cfg or entry["record_id"] in cfg["record_ids"])}
    geometry = bearing_geometry_from_config(physical["bearing_geometry"])
    count = round(cfg["window_seconds"] * cfg["sample_rate_hz"])
    completed = {(row["record_id"], row["channel"], row["method"]) for row in load_rows(output)} if output.exists() else set()
    with output.open("a", encoding="utf-8") as handle:
        for index, entry in enumerate(limited(groups.values(), cfg), 1):
            directory = Path(entry["original_path"]).parent
            for channel in cfg["channels"]:
                path = directory / f"{directory.name}#6-{channel}.tim"
                signal = (np.fromfile(path, dtype="<i4", count=count) >> 8).astype(float)
                rotation = entry["motor_rpm"] / 60 * physical["channels"][channel]["reference_speed_ratio"]
                for method, options in method_options(cfg).items():
                    if (entry["record_id"], channel, method) in completed:
                        continue
                    started = time.perf_counter()
                    try:
                        result = analyze(method, signal, cfg["sample_rate_hz"], geometry, rotation, options, cfg["_resolved_profile"])
                    except Exception as error:
                        result = {"analysis_status": "error", "evaluation_status": "indeterminate", "indicators": {}, "reason": f"{type(error).__name__}: {error}"}
                    row = clean({"record_id": entry["record_id"], "split": entry["split"], "label": entry["label"],
                                 "channel": channel, "method": method, "rotation_hz": rotation, "configuration": resolution(cfg),
                                 "sample_rate_hz": cfg["sample_rate_hz"], "sample_count": len(signal),
                                 "elapsed_seconds": time.perf_counter() - started, **result})
                    handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                    handle.flush()
            print(f"{','.join(splits)} {index}/{len(groups)} {entry['record_id']}", flush=True)


def load_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def metric_value(row, metric, field):
    item = row["indicators"].get(metric, {})
    value = item.get(field)
    return value if item.get("evaluable", True) and isinstance(value, (int, float)) and np.isfinite(value) else None


def positives(rows, label=None):
    return [row["label"] == label if label else row["label"].startswith("Bearing_") for row in rows]


def select_rule(rows, cfg, target=None):
    train = [row for row in rows if row["split"] == "train"]
    validation = [row for row in rows if row["split"] == "validation"]
    features = sorted({(metric, field) for row in train for metric in row["indicators"]
                       for field in cfg["numeric_fields"] if metric_value(row, metric, field) is not None
                       and (target is None or metric == target)})
    label = cfg["positive_labels"].get(target)
    truth = positives(train, label)
    expected = positives(validation, label)
    best = None
    for metric, field in features:
        values = [metric_value(row, metric, field) for row in train]
        validation_values = [metric_value(row, metric, field) for row in validation]
        feature_train, feature_validation = train, validation
        if target:
            feature_train = [row for row in train if metric_value(row, metric, field) is not None]
            feature_validation = [row for row in validation if metric_value(row, metric, field) is not None]
            truth, expected = positives(feature_train, label), positives(feature_validation, label)
            values = [metric_value(row, metric, field) for row in feature_train]
            validation_values = [metric_value(row, metric, field) for row in feature_validation]
            if len(set(truth)) != 2 or len(set(expected)) != 2:
                continue
        elif None in values or None in validation_values:
            continue
        values, validation_values = np.array(values), np.array(validation_values)
        thresholds = np.unique(np.quantile(values, np.linspace(0, 1, cfg["threshold_quantile_count"])))
        for direction in (cfg["target_directions"] if target else cfg["calibration_directions"]):
            candidates = []
            for threshold in thresholds:
                prediction = values > threshold if direction == "above" else values < threshold
                score = binary_metrics(truth, prediction)
                candidates.append((score["macro_f1"] - cfg["false_positive_penalty"] * score["false_positive_rate"], threshold, score))
            _, threshold, score = max(candidates, key=lambda value: value[0])
            prediction = validation_values > threshold if direction == "above" else validation_values < threshold
            validation_score = binary_metrics(expected, prediction)
            objective = validation_score["macro_f1"] - cfg["false_positive_penalty"] * validation_score["false_positive_rate"]
            rule = {"method": rows[0]["method"], "metric": metric, "field": field, "direction": direction,
                    "threshold": float(threshold), "train": score, "validation": validation_score,
                    "train_observable_count": len(feature_train), "validation_observable_count": len(feature_validation)}
            if best is None or objective > best[0]:
                best = objective, rule
    return best[1] if best else None


def predict_rule(row, rule):
    value = metric_value(row, rule["metric"], rule["field"])
    return None if value is None else bool(value > rule["threshold"] if rule["direction"] == "above" else value < rule["threshold"])


def combined_prediction(row, rule):
    flags = [predict_rule(row, rule)] + [predict_rule(row, target_rule) for target_rule in rule.get("target_rules", {}).values()]
    return any(flag is True for flag in flags)


def freeze(cfg, rows):
    profiles = {}
    for channel in cfg["channels"]:
        methods, targets = {}, {}
        for method in cfg["methods"]:
            selected = [row for row in rows if row["channel"] == channel and row["method"] == method]
            rule = select_rule(selected, cfg)
            targets[method] = {target: select_rule(selected, cfg, target) for target in cfg["positive_labels"]}
            if rule:
                methods[method] = {**rule, "method": "mckd" if method.startswith("mckd_") else method, "method_variant": method, "preprocess": False, "denoise_method": "none", "sample_rate_hz": cfg["sample_rate_hz"], "bearing_options": method_options(cfg)[method], "window_seconds": cfg["window_seconds"], "target_rules": {key: value for key, value in targets[method].items() if value is not None}}
        for method, rule in methods.items():
            for split in ("train", "validation"):
                selected = [row for row in rows if row["channel"] == channel and row["method"] == method and row["split"] == split]
                rule[f"{split}_combined"] = binary_metrics(positives(selected), [combined_prediction(row, rule) for row in selected])
        eligible = {key: value for key, value in methods.items() if not key.startswith("mckd_")}
        default_method = max(eligible, key=lambda key: eligible[key]["validation_combined"]["macro_f1"] - cfg["false_positive_penalty"] * eligible[key]["validation_combined"]["false_positive_rate"]) if eligible else None
        profiles[f"cqu_ch{channel}"] = {"bearing": {"methods": methods, "default_method": default_method}, "target_rules": targets}
    return {"profiles": profiles, "config": cfg, "test_set_used_for_this_selection": False,
            "test_exposure": cfg["test_exposure"], "scope": "Conditional bench geometry; first configured 5s by default; four channels are correlated observations, not independent records.",
            "selection": "Threshold fitted only on repeat1; metric/direction selected only on repeat2; parameters fixed before repeat3 read."}


def summarize(cfg, rows, frozen):
    output = {"test_exposure": cfg["test_exposure"], "by_channel": {},
              "independent_records_by_split": dict(Counter({split: len({r['record_id'] for r in rows if r['split'] == split}) for split in ("train", "validation", "test")}))}
    for channel in cfg["channels"]:
        output["by_channel"][channel] = {}
        for method in cfg["methods"]:
            rule = frozen["profiles"][f"cqu_ch{channel}"]["bearing"]["methods"].get(method)
            summary = {}
            for split in ("train", "validation", "test"):
                selected = [r for r in rows if r["channel"] == channel and r["method"] == method and r["split"] == split]
                result = {"count": len(selected), "analysis_status": dict(Counter(r["analysis_status"] for r in selected)),
                          "reasons": dict(Counter(str(r["reason"]) for r in selected if r["reason"])),
                          "elapsed_seconds": sum(r["elapsed_seconds"] for r in selected)}
                available = [r for r in selected if rule and metric_value(r, rule["metric"], rule["field"]) is not None]
                if available:
                    values = [metric_value(r, rule["metric"], rule["field"]) for r in available]
                    prediction = [v > rule["threshold"] if rule["direction"] == "above" else v < rule["threshold"] for v in values]
                    result["calibrated_anomaly"] = binary_metrics(positives(available), prediction)
                    combined = [combined_prediction(row, rule) for row in available]
                    result["combined_calibrated_anomaly"] = binary_metrics(positives(available), combined)
                    result["combined_by_label"] = {label: {"count": sum(r["label"] == label for r in available),
                                                              "positive_rate": float(np.mean([p for r, p in zip(available, combined) if r["label"] == label]))}
                                                   for label in sorted({r["label"] for r in available})}
                    result["by_label"] = {label: {"count": sum(r["label"] == label for r in available),
                                                   "positive_rate": float(np.mean([p for r, p in zip(available, prediction) if r["label"] == label]))}
                                          for label in sorted({r["label"] for r in available})}
                result["unavailable_for_calibrated_rule"] = len(selected) - len(available)
                result["calibrated_target_detection"] = {}
                for target, target_rule in (rule or {}).get("target_rules", {}).items():
                    observations = [r for r in selected if metric_value(r, target_rule["metric"], target_rule["field"]) is not None]
                    if observations:
                        result["calibrated_target_detection"][target] = {
                            **binary_metrics([r["label"] == cfg["positive_labels"][target] for r in observations],
                                             [metric_value(r, target_rule["metric"], target_rule["field"]) > target_rule["threshold"] for r in observations]),
                            "unavailable": len(selected) - len(observations)}
                result["physical_target_detection"] = {}
                for target, label in cfg["positive_labels"].items():
                    observations = [r for r in selected if r["indicators"].get(target, {}).get("evaluable", False)]
                    if observations:
                        result["physical_target_detection"][target] = binary_metrics([r["label"] == label for r in observations], [r["indicators"][target]["significant"] for r in observations])
                summary[split] = result
            output["by_channel"][channel][method] = summary
    return output


def public_measure(cfg, output):
    from tests.diagnosis.real_data.bearing import load_record
    entries = read_json(ROOT / cfg["public_manifest"])["samples"]
    rows = []
    for entry in limited(source_entries(cfg, entries), cfg):
        profile = source_profile(cfg, entry["dataset_id"])
        record = load_record({**entry, "_window": {"duration_seconds": cfg["public_window_seconds"]}}, ROOT / cfg["public_data_root"])
        channel, signal = next(iter(record.vibration.items()))
        for method, options in method_options(cfg, profile).items():
            started = time.perf_counter()
            try:
                result = analyze(method, signal, record.sample_rate_hz, None, None, options, profile)
            except Exception as error:
                result = {"analysis_status": "error", "evaluation_status": "indeterminate", "reason": f"{type(error).__name__}: {error}"}
            rows.append(clean({"sample_id": record.sample_id, "dataset_id": record.dataset_id, "label": entry["label"], "method": method,
                               "channel": channel, "sample_rate_hz": record.sample_rate_hz, "sample_count": len(signal),
                               "elapsed_seconds": time.perf_counter() - started,
                               "configuration": resolution(cfg, profile), "physical_limit": "Unknown calibrated speed; source geometry incomplete. No physical classification or CQU threshold transfer.", **result}))
        write_json(output, rows)
        print(f"public {record.sample_id} done", flush=True)


def cwru_measure(cfg, output):
    """CWRU只用本源MAT真实RPM与官方阶次；不补几何，不移植CQU规则。"""
    from scipy.io import loadmat
    profile = source_profile(cfg, "cwru")
    sample_rate = profile["sampling"]["sample_rate_hz"]
    source_orders = profile["mechanics"]["bearing_characteristic_orders"]
    records = {row["record_id"]: row for row in read_json(cfg["manifest"])["files"] if row["source"] == "CWRU"}
    sources = {path.stem: path for path in Path(cfg["cwru_original_root"]).rglob("*.mat")}
    rows = []
    for identity, entry in limited(records.items(), cfg):
        source = sources[identity.split("/")[1]]
        arrays = loadmat(source)
        rpm_items = [value for key, value in arrays.items() if key.endswith("RPM")]
        if not rpm_items:
            rows.append({"record_id": identity, "label": entry["label"], "split": entry["split"],
                         "source_path": str(source), "method": "sc_scoh", "analysis_status": "indeterminate",
                         "evaluation_status": "indeterminate", "indicators": {}, "reason": "missing_original_rpm"})
            continue
        rpm = float(rpm_items[0].item())
        signal = next(value for key, value in arrays.items() if key.endswith("DE_time")).ravel()
        signal = signal[:round(cfg["cwru_window_seconds"] * sample_rate)]
        candidates = {key: order * rpm / 60 for key, order in source_orders.items()}
        started = time.perf_counter()
        result = CyclostationaryPipeline().run(signal, sample_rate, candidates=candidates, **method_options(cfg, profile)["sc_scoh"])
        rows.append(clean({"record_id": identity, "label": entry["label"], "split": entry["split"],
                           "method": "sc_scoh", "source_path": str(source), "rotation_hz": rpm / 60,
                           "sample_rate_hz": sample_rate, "sample_count": len(signal), "configuration": resolution(cfg, profile),
                           "analysis_status": result.status, "evaluation_status": result.evaluation.status,
                           "indicators": result.evaluation.indicators, "reason": result.reason,
                           "elapsed_seconds": time.perf_counter() - started}))
    metrics = {}
    for split in ("train", "validation", "test"):
        selected = [row for row in rows if row["split"] == split]
        metrics[split] = {}
        for target, label in {("2BSF" if key == "BSF" else key): label for key, label in cfg["positive_labels"].items() if key != "FTF"}.items():
            observable = [row for row in selected if row["indicators"].get(target, {}).get("evaluable")]
            metrics[split][target] = binary_metrics([r["label"] == label for r in observable], [r["indicators"][target]["significant"] for r in observable]) if observable else {"count": 0}
    for values in metrics.values():
        for item in values.values():
            if "false_positive_rate" in item:
                item["other_fault_confusion_rate"] = item.pop("false_positive_rate")
    write_json(output, {"rows": rows, "metrics": metrics, "source": profile["mechanics"]["geometry_source"],
                        "scope": "60 original 12kHz DE faulty records; default SC/SCoh thresholds; no healthy records available in this source selection. FPR is other-fault confusion, not healthy false alarm. 2BSF is official rolling-element encounter frequency."})
    print(f"CWRU {len(rows)} original records completed", flush=True)


def cwru_all_methods(cfg, directory):
    from scipy.io import loadmat
    profile = source_profile(cfg, "cwru")
    sample_rate = profile["sampling"]["sample_rate_hz"]
    source_orders = profile["mechanics"]["bearing_characteristic_orders"]
    records = {row["record_id"]: row for row in read_json(cfg["manifest"])["files"] if row["source"] == "CWRU"}
    sources = {path.stem: path for path in Path(cfg["cwru_original_root"]).rglob("*.mat")}
    orders = dict(source_orders)
    orders["BSF"] = orders.pop("2BSF") / 2
    prior = PublishedFaultOrders(orders)
    rows = []
    output = directory / "cwru_all_methods.jsonl"
    with output.open("w", encoding="utf-8") as handle:
        for index, (identity, entry) in enumerate(limited(records.items(), cfg), 1):
            source = sources[identity.split("/")[1]]
            arrays = loadmat(source)
            rpm_items = [value for key, value in arrays.items() if key.endswith("RPM")]
            signal = next(value for key, value in arrays.items() if key.endswith("DE_time")).ravel()
            signal = signal[:round(cfg["cwru_window_seconds"] * sample_rate)]
            for method, options in method_options(cfg, profile).items():
                started = time.perf_counter()
                if rpm_items:
                    try:
                        result = analyze(method, signal, sample_rate, prior, float(rpm_items[0].item()) / 60, options, profile)
                    except Exception as error:
                        result = {"analysis_status": "error", "evaluation_status": "indeterminate", "indicators": {}, "reason": f"{type(error).__name__}: {error}"}
                else:
                    result = {"analysis_status": "indeterminate", "evaluation_status": "indeterminate", "indicators": {}, "reason": "missing_original_rpm"}
                row = clean({"record_id": identity, "label": entry["label"], "split": entry["split"], "method": method,
                             "sample_rate_hz": sample_rate, "sample_count": len(signal), "configuration": resolution(cfg, profile),
                             "source_path": str(source), "elapsed_seconds": time.perf_counter() - started, **result})
                handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                handle.flush()
                rows.append(row)
            print(f"CWRU all methods {index}/{len(records)} {identity}", flush=True)
    summarize_cwru_all(cfg, rows, directory)


def summarize_cwru_all(cfg, rows, directory):
    profile = source_profile(cfg, "cwru")
    source_orders = profile["mechanics"]["bearing_characteristic_orders"]
    orders = dict(source_orders)
    orders["BSF"] = orders.pop("2BSF") / 2
    summary = {}
    for method in cfg["methods"]:
        summary[method] = {}
        for target, label in cfg["positive_labels"].items():
            selected = [row for row in rows if row["method"] == method and row["label"] == label]
            observable = [row for row in selected if row["indicators"].get(target, {}).get("evaluable")]
            other_faults = [row for row in rows if row["method"] == method and row["label"] != label and row["indicators"].get(target, {}).get("evaluable")]
            detected = sum(bool(row["indicators"][target]["significant"]) for row in observable)
            wrong_location = sum(bool(row["indicators"][target]["significant"]) for row in other_faults)
            summary[method][target] = {"fault_record_count": len(selected), "observable": len(observable), "detected": detected,
                                       "unavailable": len(selected) - len(observable), "detection_rate": detected / len(observable) if observable else None,
                                       "other_fault_observable_count": len(other_faults), "wrong_location_predictions": wrong_location}
        summary[method]["analysis_status"] = dict(Counter(row["analysis_status"] for row in rows if row["method"] == method))
    write_json(directory / "cwru_all_methods_summary.json", {"methods": summary, "source": profile["mechanics"]["geometry_source"].replace("bearing-specifications", "bearing-information"),
               "source_characteristic_orders": source_orders, "pipeline_spin_orders": orders,
               "scope": "Official DE characteristic orders only; geometry n/contact angle stay unknown. BSF=official 2BSF/2. Default method parameters fixed before these reads; no CQU thresholds transferred. No healthy controls in this selection; no healthy false-positive rate can be computed. Wrong-location counts quantify confusion among already faulty records."})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/experiments/bearing_methods.yaml")
    parser.add_argument("--phase", choices=("development", "freeze", "test", "summary", "public", "cwru", "cwru-all", "cwru-summary", "all"), default="all")
    parser.add_argument("--dataset-profile")
    parser.add_argument("--limit", type=int, help="只运行前N个独立原始记录，不冻结或重新选参")
    parser.add_argument("--methods", nargs="+")
    parser.add_argument("--channels", nargs="+")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cfg = load_experiment(args.config, args.dataset_profile)
    if args.limit is not None:
        cfg["limit_records"] = args.limit
    if args.methods:
        cfg["methods"] = {key: cfg["methods"][key] for key in args.methods}
    if args.channels:
        cfg["channels"] = args.channels
    if args.phase not in {"public", "cwru", "cwru-all", "cwru-summary"}:
        require_cqu(cfg)
    if args.phase in {"cwru", "cwru-all", "cwru-summary"} and cfg["_dataset_filter"] not in {None, "cwru"}:
        parser.error("CWRU阶段只能选择cwru来源配置")
    physical = physical_config(cfg) if args.phase not in {"public", "cwru", "cwru-all", "cwru-summary"} else None
    cfg["sample_rate_hz"] = cfg["_resolved_profile"]["sampling"]["sample_rate_hz"]
    cfg["window_seconds"] = cfg["_resolved_profile"]["sampling"]["window_seconds"]
    if args.output:
        cfg["output_dir"] = str(args.output)
    if args.limit is not None and args.phase not in {"development", "test", "public", "cwru", "cwru-all"}:
        parser.error("--limit仅用于运行记录，不允许用不完整样本冻结或汇总全矩阵")
    directory = ROOT / cfg["output_dir"]
    directory.mkdir(parents=True, exist_ok=True)
    write_json(directory / "resolved_configuration.json", resolution(cfg))
    if args.phase in {"development", "all"}:
        measure(cfg, physical, ("train", "validation"), directory / "development_rows.jsonl")
    if args.phase in {"freeze", "all"}:
        write_json(directory / "frozen_profiles.json", freeze(cfg, load_rows(directory / "development_rows.jsonl")))
        print("FROZEN profiles written before test data read", flush=True)
    if args.phase in {"test", "all"}:
        frozen = read_json(directory / "frozen_profiles.json")
        if not frozen_config_matches(frozen["config"], cfg):
            raise ValueError("Configuration differs from the frozen development configuration")
        measure(cfg, physical, ("test",), directory / "test_rows.jsonl")
    if args.phase in {"summary", "all"}:
        rows = load_rows(directory / "development_rows.jsonl") + load_rows(directory / "test_rows.jsonl")
        write_json(directory / "summary.json", summarize(cfg, rows, read_json(directory / "frozen_profiles.json")))
    if args.phase == "public":
        public_measure(cfg, directory / "public_applicability.json")
    if args.phase == "cwru":
        cwru_measure(cfg, directory / "cwru_sc_scoh.json")
    if args.phase == "cwru-all":
        cwru_all_methods(cfg, directory)
    if args.phase == "cwru-summary":
        summarize_cwru_all(cfg, load_rows(directory / "cwru_all_methods.jsonl"), directory)


if __name__ == "__main__":
    main()
