"""对已算指标应用现场校准规则，不重复进行信号变换。"""

import json
from functools import lru_cache
from pathlib import Path

from app.core.config import DIAGNOSIS_CALIBRATION_PATH


@lru_cache(maxsize=1)
def profiles():
    return json.loads(Path(DIAGNOSIS_CALIBRATION_PATH).read_text(encoding="utf-8"))[
        "profiles"
    ]


def apply_calibration(raw, parameters, object_id):
    """仅对设备显式选择的profile使用规则；保留原始指标和选样证据。"""
    profile_name = (parameters or {}).get("calibration_profile")
    if profile_name is None:
        return raw
    profile = profiles()[profile_name][object_id]
    original = raw["evaluation"]["indicators"]
    selected = original[profile["metric"]]
    value = selected.get(profile["field"])
    # 原始不可评估状态继续传递，不把缺失值解释成正常。
    evaluable = (
        selected.get("evaluable", selected.get("status") == "evaluated")
        and value is not None
    )
    active = (
        (
            value > profile["threshold"]
            if profile["direction"] == "above"
            else value < profile["threshold"]
        )
        if evaluable
        else None
    )
    name = "calibrated_bearing" if object_id == "bearing" else profile["metric"]
    raw["calibration"] = {
        "profile": profile_name,
        **profile,
        "original_indicators": original,
    }
    raw["evaluation"] = {
        "status": "evaluated" if evaluable else "indeterminate",
        "indicators": {
            name: {
                "status": "evaluated" if evaluable else "not_evaluable",
                "evaluable": bool(evaluable),
                "value": value,
                "warning": active,
                "critical": False if evaluable else None,
                "reason": None if evaluable else "selected_metric_unavailable",
            }
        },
    }
    return raw
