"""离线实验配置：YAML负责可调参数，来源profile负责采样、机械前提和方法默认值。"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from app.core.diagnosis_profiles import load_profile, load_yaml, _merge


def load_experiment(path, dataset_profile=None):
    config = load_yaml(Path(path))
    profile = load_profile(dataset_profile or config["dataset_profile"])
    config["dataset_profile"] = profile["profile_name"]
    config["_dataset_filter"] = profile["dataset_id"] if dataset_profile is not None else None
    config["_resolved_profile"] = profile
    config["_source_files"] = config.pop("source_files")
    config.pop("profile_name", None)
    return config


def require_cqu(config):
    if config["_resolved_profile"]["dataset_id"].lower() != "cqu":
        raise ValueError("CQU原始TIM/划分/冻结阈值只适用于CQU；公开数据请使用public/cwru阶段按来源profile运行")


def physical_config(config):
    profile = config["_resolved_profile"]
    mechanics = profile["mechanics"]
    channels = {str(channel): {**values["gear_teeth"], "reference_speed_ratio": values["reference_speed_ratio"]}
                for channel, values in mechanics["channels"].items()}
    return {**config, "sample_rate_hz": profile["sampling"]["sample_rate_hz"],
            "window_seconds": profile["sampling"]["window_seconds"],
            "bearing_geometry": mechanics["bearing_geometry"], "channels": channels,
            "methods": {"bearing": profile["analysis"]["bearing_method"], "gear": profile["analysis"]["gear_method"]},
            "record_calibration_profile": profile["calibration"]["record_profile"]}


def method_options(config, profile=None):
    profile = profile or config["_resolved_profile"]
    defaults = profile["analysis"]["bearing_options"]
    return {method: _merge(defaults["mckd" if method.startswith("mckd_") else method], options)
            for method, options in config["methods"].items()}


def resolution(config, profile=None):
    profile = profile or config["_resolved_profile"]
    return {"profile": profile["profile_name"], "dataset_id": profile["dataset_id"],
            "source_files": list(dict.fromkeys(config["_source_files"] + profile["source_files"])),
            "resolved_profile": profile,
            "experiment_parameters": {key: value for key, value in config.items() if not key.startswith("_")}}


def limited(values, config):
    values = list(values)
    return values[:config["limit_records"]] if config["limit_records"] is not None else values


def frozen_config_matches(frozen, current):
    """比较历史显式参数与当前有效值；新冻结记录还比较完整来源配置。"""
    migrated = {"physical_config", "base_config", "cwru_sample_rate_hz", "cwru_characteristic_orders", "cwru_frequency_source"}
    for key, value in frozen.items():
        if key in migrated:
            continue
        if key == "methods":
            effective = method_options(current)
            if any(any(effective[method].get(name) != item for name, item in options.items())
                   for method, options in value.items()) or set(value) != set(effective):
                return False
        elif key == "_resolved_profile":
            if value != current[key]:
                return False
        elif not key.startswith("_") and current.get(key) != value:
            return False
    return True


def source_profile(config, dataset_id):
    selected = config["_resolved_profile"]
    return selected if selected["dataset_id"] == dataset_id else load_profile(dataset_id)


def source_entries(config, entries):
    return [entry for entry in entries if config["_dataset_filter"] is None or entry["dataset_id"] == config["_dataset_filter"]]
