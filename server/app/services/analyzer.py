"""后台设备编排：按真实通道号运行对象诊断并保留每个局部评估。"""

from __future__ import annotations

import re
from dataclasses import replace

from app.core.config import ANALYZE_DENOISE_METHOD
from app.services.diagnosis import DiagnosisEngine
from app.services.diagnosis.adapters import combine_method_results, unavailable_result
from app.services.diagnosis.assessment import assess_evidence
from app.services.diagnosis.calibration import record_calibration_evidence
from app.services.diagnosis.domain import DiagnosisKey, Evidence
from app.services.diagnosis.configuration import resolve_configuration, configuration_evidence, parameters_for_channel
from app.services.diagnosis.gear.planetary import gear_config_for_channel
from app.services.nn_predictor import predict as predict_neural


def channel_number(value):
    match = re.fullmatch(r"(?:ch)?([1-9][0-9]*)", str(value))
    if not match:
        raise ValueError(f"invalid_real_channel_identity:{value}")
    return int(match.group(1))


def analyze_device(
    channels_data,
    sample_rate=25600,
    device=None,
    rot_freq=None,
    denoise_method="",
    batch_index=1,
):
    denoise = (
        denoise_method
        or getattr(device, "denoise_method", None)
        or ANALYZE_DENOISE_METHOD
    )
    device_id = getattr(device, "device_id", "interactive")
    channels, combined = {}, {}
    raw_bearing = getattr(device, "bearing_params", None) or {}
    reference = raw_bearing.get("neural_reference_channel")
    neural = predict_neural(
        channels_data,
        sample_rate,
        summary_channel=f"ch{reference}" if reference else None,
    )
    raw_gear = getattr(device, "gear_teeth", None) or {}
    source_profile = raw_bearing.get("diagnosis_profile") or raw_gear.get("diagnosis_profile")
    record_parameters = raw_gear
    if source_profile:
        _, _, record_parameters = resolve_configuration(source_profile)
    for channel_key, signal in sorted(
        channels_data.items(), key=lambda item: channel_number(item[0])
    ):
        channel = channel_number(channel_key)
        bearing = parameters_for_channel(raw_bearing, channel)
        gear = gear_config_for_channel(raw_gear, channel)
        profile, bearing, gear = resolve_configuration(None, bearing, gear, channel)
        # 传入转频以设备配置的参考轴为准，各测点显式给出相对轴速。
        ratio = bearing.get(
            "reference_speed_ratio", gear.get("reference_speed_ratio", 1.0)
        )
        channel_rot_freq = rot_freq * float(ratio) if rot_freq is not None else None
        key = DiagnosisKey(device_id, batch_index, channel, denoise)
        try:
            engine = DiagnosisEngine(
                bearing_params=bearing,
                gear_teeth=gear,
                denoise_method=denoise,
                diagnosis_key=key,
                dataset_profile=profile,
            )
            result = engine.analyze_research_ensemble(
                signal, sample_rate, rot_freq=channel_rot_freq, profile="runtime"
            )
        except Exception as exc:
            # 单个坏通道保留未知评估，不能清空其他通道的有效结果。
            local = {
                "bearing": unavailable_result(
                    str(exc),
                    key=key,
                    object_id="bearing",
                    method="envelope",
                    indeterminate=True,
                ),
                "gear": unavailable_result(
                    str(exc),
                    key=key,
                    object_id="gear",
                    method="advanced",
                    indeterminate=True,
                ),
            }
            result = {**combine_method_results(local), **local, "reason": str(exc)}
        if neural is not None:
            result["neural_prediction"] = neural["channels"][channel_key]
        channels[f"ch{channel}"] = result
        for evaluation in result["evaluations"]:
            scoped_id = f"ch{channel}/{evaluation['object_id']}"
            # 对象身份包含真实通道，跨通道不当作同一个假设再次乘票。
            combined[scoped_id] = tuple(
                replace(Evidence.from_dict(value), object_id=scoped_id)
                for value in evaluation["evidence"]
            )
    record_rules = record_calibration_evidence(channels, record_parameters, device_id, batch_index, denoise)
    if record_rules is not None:
        combined = {name: evidence for name, evidence in combined.items() if not name.endswith("/gear")}
        for evidence in record_rules[0]:
            combined[evidence.object_id] = (
                *combined.get(evidence.object_id, ()),
                evidence,
            )
    assessment = assess_evidence(combined).to_dict()
    return {
        **assessment,
        "channels": channels,
        "configuration": configuration_evidence(profile, sample_rate_hz=sample_rate) if channels else None,
        "neural_prediction": neural,
        "rot_freq": rot_freq,
        "record_calibration": record_rules[1] if record_rules is not None else None,
        "aggregation": {
            "policy": "worst_valid_object_conclusion_with_partial_coverage",
            "channel_numbers": [channel_number(key) for key in channels],
        },
    }
