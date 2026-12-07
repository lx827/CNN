"""诊断 API 按所选通道继承来源配置，保留现场校准和参考轴元数据。"""


from app.core.diagnosis_profiles import load_profile
from fastapi import HTTPException
from app.services.diagnosis.configuration import resolve_configuration, reference_frequency_from_records
import math


def bearing_config_for_channel(values, channel):
    """选择当前通道并继承设备来源，保持前后台同一优先级。"""
    from app.services.diagnosis.configuration import parameters_for_channel

    return parameters_for_channel(values, channel)


def calibration_parameters_for_request(values, detrend):
    """线性去趋势改变冻结规则的输入表示，仅移除本次局部校准选择。"""
    return {**{key: value for key, value in values.items() if key != "calibration_profile"}, "calibration_disabled": True} if detrend else values


def sampling_parameters_for_channel(bearing_values, gear_values, channel):
    """读取所选来源的采样前提；实际波形采样率由记录提供。"""
    bearing = bearing_config_for_channel(bearing_values, channel)
    gear = bearing_config_for_channel(gear_values, channel)
    selected = bearing.get("diagnosis_profile") or gear.get("diagnosis_profile")
    return load_profile(selected or "common.yaml")["sampling"]


def speed_parameters_for_channel(record, device, channel, shaft_frequency=None, reference_frequency=None):
    """显式轴转频优先；参考转频/原件电机转速仅在此乘一次本通道传动比。"""
    if shaft_frequency is not None and reference_frequency is not None:
        raise ValueError("rot_freq_hz 与 reference_rot_freq_hz 不能同时指定")
    bearing = bearing_config_for_channel(getattr(device, "bearing_params", None), channel)
    gear = bearing_config_for_channel(getattr(device, "gear_teeth", None), channel)
    profile, bearing, gear = resolve_configuration(None, bearing, gear, channel)
    ratio = bearing.get("reference_speed_ratio", gear.get("reference_speed_ratio", 1.0))
    if ratio is None:
        ratio = 1.0
    ratio = float(ratio)
    metadata = record.data if isinstance(record.data, dict) else {}
    if shaft_frequency is not None:
        frequency, source, reference = shaft_frequency, "explicit_shaft_frequency", None
    elif reference_frequency is not None:
        reference, source = reference_frequency, "explicit_reference_frequency"
        frequency = reference * ratio
    elif metadata.get("motor_rpm") is not None:
        reference, source = reference_frequency_from_records([record]), "record_motor_rpm"
        frequency = reference * ratio
    else:
        if profile["analysis"].get("require_reference_speed"):
            raise HTTPException(status_code=422, detail="当前来源缺少可靠转速，请输入电机参考转速；本通道轴速将按配置倍率换算")
        return None, {"source": "signal_estimation", "reference_speed_ratio": ratio, "shaft_frequency_hz": None}
    if not math.isfinite(frequency) or frequency <= 0 or not math.isfinite(ratio) or ratio <= 0:
        raise ValueError("原件或请求的转速及通道倍率必须是有限正数")
    return float(frequency), {
        "source": source,
        "reference_frequency_hz": reference,
        "reference_speed_ratio": ratio,
        "shaft_frequency_hz": float(frequency),
    }
