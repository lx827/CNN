"""把同方法、同预处理的现场规则应用于已有指标；不重算信号。"""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.core.config import DIAGNOSIS_CALIBRATION_PATH


@lru_cache(maxsize=None)
def calibration_document(artifact=None):
    return json.loads(Path(artifact or DIAGNOSIS_CALIBRATION_PATH).read_text(encoding="utf-8"))


def profiles(parameters=None):
    return calibration_document((parameters or {}).get("calibration_artifact"))["profiles"]


def calibration_rule(parameters, object_id, method, denoise_method="none", method_variant=None):
    """按方法精确选规则；未标定的方法保留其原生评估。"""
    profile_name = (parameters or {}).get("calibration_profile")
    if profile_name is None:
        return None
    configured = profiles(parameters)[profile_name][object_id]
    rule = configured.get("methods", {}).get(method_variant or method) if "methods" in configured else configured
    if rule is None or rule["method"] != method:
        return None
    if rule.get("denoise_method", "none") != denoise_method:
        return None
    return rule


def calibrated_default_method(parameters, object_id):
    """运行模式可选用验证集确定的默认方法；研究模式仍逐项执行。"""
    profile_name = (parameters or {}).get("calibration_profile")
    if profile_name is None:
        return None
    configured = profiles(parameters)[profile_name][object_id]
    return configured["default_method"] if "methods" in configured else configured["method"]


def evaluate_rule(indicators, rule):
    """校准阈值消费有限统计量，也尊重单指标明确的不可评估状态。"""
    selected = indicators[rule["metric"]]
    value = selected.get(rule["field"])
    status = selected.get("status", selected.get("evaluation_status"))
    evaluable = (
        selected.get("evaluable") is not False
        and status not in {"not_evaluable", "indeterminate"}
        and isinstance(value, (int, float, np.number))
        and np.isfinite(value)
    )
    active = bool(value > rule["threshold"] if rule["direction"] == "above" else value < rule["threshold"]) if evaluable else None
    return {
        "metric": rule["metric"],
        "field": rule["field"],
        "direction": rule["direction"],
        "threshold": rule["threshold"],
        "status": "evaluated" if evaluable else "not_evaluable",
        "evaluable": bool(evaluable),
        "value": value,
        "warning": active,
        "critical": False if evaluable else None,
        "reason": None if evaluable else "selected_metric_unavailable",
    }


def mechanical_scope_mismatches(parameters, object_id, channel):
    """仅核对制品中已冻结的机械配置，不从当前可编辑来源推造范围。"""
    frozen = calibration_document(parameters.get("calibration_artifact")).get("config", {})
    expected = dict(frozen.get("bearing_geometry", {})) if object_id == "bearing" else {}
    channels = frozen.get("channels", {})
    if channels:
        local = channels.get(str(channel))
        if local is None:
            return {"channel": {"expected": list(channels), "actual": channel}}
        if object_id == "gear":
            expected.update({key: local[key] for key in ("input", "output") if key in local})
        if "reference_speed_ratio" in local:
            expected["reference_speed_ratio"] = local["reference_speed_ratio"]
    mismatches = {}
    for name, value in expected.items():
        actual = parameters.get(name)
        try:
            same = not isinstance(actual, bool) and float(actual) == float(value)
        except (TypeError, ValueError):
            same = actual == value
        if not same:
            mismatches[name] = {"expected": value, "actual": actual}
    if object_id == "bearing" and expected and parameters.get("characteristic_orders"):
        mismatches["characteristic_orders"] = {
            "expected": None, "actual": parameters["characteristic_orders"]
        }
    return mismatches


def apply_calibration(raw, parameters, object_id, denoise_method="none", *, window_seconds=None, sample_rate_hz=None, method_options=None, channel=None):
    """原始指标保留在calibration中，实际判断只应用本方法冻结规则。"""
    method = raw["method"]
    variant = f"mckd_{raw["target_fault"]}" if method == "mckd" and raw.get("target_fault") else None
    rule = calibration_rule(parameters, object_id, method, denoise_method, variant)
    if rule is None:
        return raw
    mismatches = mechanical_scope_mismatches(parameters, object_id, channel)
    if mismatches:
        raw["calibration_not_applied"] = {
            "reason": "mechanical_scope_mismatch",
            "profile": parameters["calibration_profile"],
            "mismatches": mismatches,
        }
        raw["evaluation"] = {
            **raw["evaluation"], "status": "indeterminate",
            "reason": "calibration_mechanical_scope_mismatch",
        }
        return raw
    if ((window_seconds is not None and "window_seconds" in rule and window_seconds != rule["window_seconds"])
        or (sample_rate_hz is not None and "sample_rate_hz" in rule and sample_rate_hz != rule["sample_rate_hz"])):
        raw["calibration_not_applied"] = {"reason": "sampling_or_window_scope_mismatch", "profile": parameters["calibration_profile"]}
        return raw
    if method_options is not None and any(method_options.get(key) != value for key, value in rule.get("bearing_options", {}).items()):
        raw["calibration_not_applied"] = {"reason": "method_options_scope_mismatch", "profile": parameters["calibration_profile"]}
        return raw
    original = raw["evaluation"]["indicators"]
    rules = [rule, *rule.get("additional_rules", [])]
    decisions = [evaluate_rule(original, item) for item in rules]
    # OR规则有一项阳性即可检出；判为阴性则每一项都必须可评估。
    positive = any(item["warning"] is True for item in decisions)
    evaluable = positive or all(item["evaluable"] for item in decisions)
    indicators = {
        f"calibrated_{object_id}": {
            "status": "evaluated" if evaluable else "not_evaluable",
            "evaluable": bool(evaluable),
            "value": decisions[0]["value"],
            "warning": positive if evaluable else None,
            "critical": False if evaluable else None,
            "reason": None if evaluable else "selected_metric_unavailable",
            "rule_evaluations": decisions,
        }
    }
    for target, target_rule in rule.get("target_rules", {}).items():
        indicators[target] = evaluate_rule(original, target_rule)
    raw["calibration"] = {
        "profile": parameters["calibration_profile"],
        "applied": True,
        **rule,
        "original_indicators": original,
    }
    raw["evaluation"] = {
        "status": "evaluated" if any(item["evaluable"] for item in indicators.values()) else "indeterminate",
        "indicators": indicators,
    }
    return raw


def record_calibration_evidence(channels, parameters, device_id, batch_index, denoise):
    """复用固定测点指标，以真实通道对象的最严重结论执行记录级OR。

    不同通道保留独立对象身份，不进入同通道D-S。缺少规则要求的通道、
    方法或指标时留下未知；无阳性且规则不完整时不能判记录为阴性。
    """
    from dataclasses import replace

    from .domain import (
        DiagnosisConclusion as C,
        DiagnosisKey,
        EvaluationStatus as S,
        Evidence,
        FaultProposition,
        PenaltyRequest,
    )

    profile_name = (parameters or {}).get("record_calibration_profile")
    if profile_name is None or denoise != "none":
        return None
    configured = calibration_document(parameters.get("calibration_artifact"))["record_profiles"][profile_name]
    evidence, decisions = [], []
    for index, rule in enumerate(configured["rules"]):
        channel = int(rule["channel"])
        key = DiagnosisKey(device_id, batch_index, channel, denoise)
        object_id = f"ch{channel}/gear"
        local = channels.get(f"ch{channel}")
        result = (
            local.get("gear_results", {}).get(f"none:{rule['method']}")
            if local is not None
            else None
        )
        source = None
        reason = None
        if local is None:
            reason = "record_rule_required_channel_missing"
        elif result is None:
            reason = "record_rule_required_method_unavailable"
        elif parameters.get("diagnosis_profile") and result.get("configuration", {}).get("profile") != parameters["diagnosis_profile"]:
            reason = "record_rule_dataset_profile_mismatch"
        else:
            source = result["evaluations"][0]["evidence"][0]
            indicators = (
                result["calibration"]["original_indicators"]
                if result.get("calibration")
                else result["evaluation"]["indicators"]
            )
            if result.get("calibration_not_applied"):
                reason = (
                    "record_rule_mechanical_scope_mismatch"
                    if result["calibration_not_applied"]["reason"] == "mechanical_scope_mismatch"
                    else "record_rule_sampling_or_window_scope_mismatch"
                )
            elif rule["metric"] not in indicators:
                reason = "record_rule_required_metric_unavailable"
            elif source["evaluation_status"] != S.EVALUATED.value:
                reason = source["reason"] or "record_rule_source_not_evaluated"
        decision = (
            {
                "status": "not_evaluable",
                "evaluable": False,
                "value": None,
                "warning": None,
                "critical": None,
                "reason": reason,
            }
            if reason
            else evaluate_rule(indicators, rule)
        )
        active, available = decision["warning"], decision["evaluable"]
        evidence.append(
            Evidence(
                f"{key.record_id}:record-rule:{index}",
                key,
                object_id,
                rule["method"],
                frozenset(source["dependencies"])
                if source is not None
                else frozenset({f"{key.record_id}:gear:raw_signal"}),
                S.EVALUATED if available else S.INDETERMINATE,
                (C.WARNING if active else C.NORMAL) if available else C.UNKNOWN,
                source["confidence"] if available else None,
                source["signal_rms"] if source is not None else None,
                (FaultProposition.GEAR_ANOMALY,) if active else (),
                (PenaltyRequest("gear_calibrated", 12.0),) if active else (),
                reason=decision["reason"],
            )
        )
        decisions.append({**rule, **decision, "object_id": object_id})
    if not any(item["warning"] is True for item in decisions) and not all(
        item["evaluable"] for item in decisions
    ):
        evidence = [
            replace(
                item,
                evaluation_status=S.INDETERMINATE,
                diagnosis_conclusion=C.UNKNOWN,
                confidence=None,
                reason="incomplete_record_rules",
            )
            for item in evidence
        ]
    return tuple(evidence), {
        "profile": profile_name,
        "rules": decisions,
        "object_ids": list(dict.fromkeys(item.object_id for item in evidence)),
        "selection": configured["selection"],
    }
