"""数据来源配置到单通道运行配置的唯一适配。"""

from copy import deepcopy
from pathlib import Path
import math

from app.core.diagnosis_profiles import load_profile, _merge


REPOSITORY_ROOT = Path(__file__).resolve().parents[4]


def reference_frequency_from_records(records):
    """原件电机 RPM 转参考轴 Hz；同批所有真实通道必须一致，不读诊断缓存。"""
    values = [record.data.get("motor_rpm") if isinstance(record.data, dict) else None for record in records]
    if not values or all(value is None for value in values):
        return None
    if any(value is None for value in values):
        raise ValueError("同一批次各通道的电机转速元数据必须完整一致")
    values = [float(value) for value in values]
    if any(not math.isfinite(value) or value <= 0 or value != values[0] for value in values):
        raise ValueError("同一批次各通道的电机转速必须为一致的有限正数")
    return values[0] / 60.0


def resolve_configuration(dataset_profile=None, bearing_params=None, gear_teeth=None, channel=1):
    """共用 YAML → 数据来源 YAML → 显式非空机械参数；不重标真实采样率。"""
    bearing, gear = dict(bearing_params or {}), dict(gear_teeth or {})
    selected = dataset_profile or bearing.get("diagnosis_profile") or gear.get("diagnosis_profile")
    profile = deepcopy(selected) if isinstance(selected, dict) else load_profile(selected or "common.yaml")
    selected = profile.get("id")
    mechanics = profile["mechanics"]
    local = mechanics.get("channels", {}).get(str(channel), {})
    profile["analysis"] = _merge(profile["analysis"], local.get("analysis") or {})
    resolved_bearing = _merge(mechanics.get("bearing_geometry") or {}, local.get("bearing_params") or {})
    resolved_gear = _merge(mechanics.get("gear") or {}, local.get("gear_teeth") or {})
    orders = mechanics.get("bearing_characteristic_orders")
    if orders:
        orders = dict(orders)
        if "2BSF" in orders:
            orders["BSF"] = orders.pop("2BSF") / 2
        if all(name in orders for name in ("BPFO", "BPFI", "BSF", "FTF")):
            resolved_bearing["characteristic_orders"] = orders
    ratio = local.get("reference_speed_ratio", mechanics.get("reference_speed_ratio"))
    if ratio is not None:
        resolved_bearing["reference_speed_ratio"] = ratio
        resolved_gear["reference_speed_ratio"] = ratio
    # 空表单值不覆盖来源几何；有值的设备/通道配置为显式覆盖。
    resolved_bearing.update({key: value for key, value in bearing.items() if value is not None})
    resolved_gear.update({key: value for key, value in gear.items() if value is not None})
    calibration = profile.get("calibration") or {}
    if selected:
        for parameters in (resolved_bearing, resolved_gear):
            for key in ("calibration_profile", "calibration_artifact", "record_calibration_profile"):
                parameters.pop(key, None)
            parameters["diagnosis_profile"] = profile["id"]
        artifact = calibration.get("artifact")
        if artifact:
            path = Path(artifact)
            artifact = str(path if path.is_absolute() else REPOSITORY_ROOT / path)
            for parameters in (resolved_bearing, resolved_gear):
                parameters["calibration_artifact"] = artifact
                template = calibration.get("channel_profile_template")
                if template and not parameters.get("calibration_disabled"):
                    parameters["calibration_profile"] = template.format(channel=channel)
            if calibration.get("record_profile"):
                resolved_gear["record_calibration_profile"] = calibration["record_profile"]
    return profile, resolved_bearing, resolved_gear


def configuration_evidence(profile, *, sample_rate_hz=None):
    """随诊断保存实际来源与算法参数；采样率保留记录实值。"""
    sampling = deepcopy(profile["sampling"])
    if sample_rate_hz is not None:
        sampling["actual_sample_rate_hz"] = sample_rate_hz
    return {
        "profile": profile.get("id"),
        "source_files": profile["source_files"],
        "sampling": sampling,
        "analysis": deepcopy(profile["analysis"]),
        "calibration": deepcopy(profile.get("calibration", {})),
    }


def parameters_for_channel(values, channel):
    """选择本通道参数；通道来源优先于设备来源，直传配置保持完整。"""
    if not isinstance(values, dict):
        return {}
    direct_fields = {"n", "d", "D", "input", "output", "gear_type", "sun", "ring", "planet", "planet_count"}
    if direct_fields.intersection(values):
        return dict(values)
    selected = dict(values.get(str(channel)) or {})
    if "diagnosis_profile" not in selected and values.get("diagnosis_profile"):
        selected["diagnosis_profile"] = values["diagnosis_profile"]
    return selected
