"""诊断 API 按所选通道继承来源配置，保留现场校准和参考轴元数据。"""


from app.core.diagnosis_profiles import load_profile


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
