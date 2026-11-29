"""诊断 API 按所选通道读取完整轴承配置，保留现场校准与参考轴信息。"""


def bearing_config_for_channel(values, channel):
    """设备级几何直接使用；通道级只使用明确选择的通道。"""
    if not isinstance(values, dict):
        return {}
    if any(key in values for key in ("n", "d", "D")):
        return values
    return values.get(str(channel), {})


def calibration_parameters_for_request(values, detrend):
    """线性去趋势改变冻结规则的输入表示，仅移除本次局部校准选择。"""
    return {key: value for key, value in values.items() if key != "calibration_profile"} if detrend else values
