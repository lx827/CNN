"""研究和包络入口共用高级轴承方法的显式参数校验。"""

from typing import Literal, Optional

from fastapi import Query


def get_bearing_options(
    target_fault: Optional[Literal["BPFO", "BPFI", "BSF", "FTF"]] = Query(default=None),
    target_frequency_hz: Optional[float] = Query(default=None, gt=0),
    period_samples: Optional[int] = Query(default=None, ge=1),
    comb_frequencies_hz: Optional[list[float]] = Query(default=None),
    comb_is_stable: Optional[bool] = Query(default=None),
) -> dict:
    """只传递显式请求值；省略字段保留来源 YAML 的方法参数。"""
    values = {
        "target_fault": target_fault,
        "target_frequency_hz": target_frequency_hz,
        "period_samples": period_samples,
        "comb_frequencies_hz": comb_frequencies_hz,
        "comb_is_stable": comb_is_stable,
    }

    return {key: value for key, value in values.items() if value is not None}
