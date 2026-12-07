"""
设备配置接口
包含边端配置、告警阈值、机械参数
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Device, Diagnosis, SensorData
from app.core.diagnosis_profiles import load_profile, list_profiles
from app.services.diagnosis_store import summary_state
from app.services.diagnosis.configuration import parameters_for_channel, resolve_configuration

router = APIRouter()


@router.get("/diagnosis-profiles")
def get_diagnosis_profiles():
    """列出可选择的来源 YAML，包含共用配置合并后的完整字段。"""
    return {"code": 200, "data": list_profiles()}


def _validate_diagnosis_profile(value):
    """来源标识必须指向已注册 YAML；空标识表示仅使用共用配置。"""
    if not isinstance(value, dict):
        return
    profile_ids = {profile["id"] for profile in list_profiles()}
    configs = [value, *(item for key, item in value.items() if key.isdigit() and isinstance(item, dict))]
    for config in configs:
        profile = config.get("diagnosis_profile")
        if profile is not None and (not isinstance(profile, str) or profile and profile not in profile_ids):
            raise HTTPException(status_code=422, detail="diagnosis_profile 必须为可选来源标识或空字符串")


def _clear_diagnosis_cache(db, device):
    """参数变更使旧诊断失效；测量原件和历史告警保留。"""
    deleted = db.query(Diagnosis).filter(Diagnosis.device_id == device.device_id).delete(synchronize_session=False)
    for field, value in summary_state(None).items():
        setattr(device, field, value)
    return deleted


# ========== 边端专用接口（必须放在 /{device_id}/config 之前）==========


@router.get("/edge/config")
def get_edge_config(device_id: str, db: Session = Depends(get_db)):
    """
    边端拉取配置接口（边端启动时调用）
    返回该设备的全部运行参数
    """
    device = db.query(Device).filter(Device.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")

    return {
        "code": 200,
        "data": {
            "device_id": device.device_id,
            "upload_interval": device.upload_interval or 10,
            "task_poll_interval": device.task_poll_interval or 5,
            "sample_rate": device.sample_rate or 25600,
            "window_seconds": device.window_seconds or 10,
            "channel_count": device.channel_count or 3,
            "compression_enabled": bool(device.compression_enabled)
            if device.compression_enabled is not None
            else True,
            "downsample_ratio": device.downsample_ratio
            if device.downsample_ratio is not None
            else 8,
        },
    }


@router.get("/{device_id}/config")
def get_device_config(device_id: str, db: Session = Depends(get_db)):
    """
    获取某设备的边端配置参数（前端调用）
    """
    device = db.query(Device).filter(Device.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")

    resolved_channels = {}
    recorded_channels = {channel for (channel,) in db.query(SensorData.channel).filter(SensorData.device_id == device_id).distinct()}
    named_channels = {int(channel) for channel in (device.channel_names or {}) if channel.isdigit() and int(channel) > 0}
    channel_ids = sorted(recorded_channels | named_channels) or list(range(1, device.channel_count + 1))
    for channel in channel_ids:
        profile, bearing, gear = resolve_configuration(
            bearing_params=parameters_for_channel(device.bearing_params, channel),
            gear_teeth=parameters_for_channel(device.gear_teeth, channel),
            channel=channel,
        )
        resolved_channels[str(channel)] = {
            "profile": profile.get("id"),
            "bearing_params": bearing,
            "gear_teeth": gear,
            "objects": profile["analysis"]["objects"],
        }
    selected_profile = (device.bearing_params or {}).get("diagnosis_profile") or (device.gear_teeth or {}).get("diagnosis_profile")

    return {
        "code": 200,
        "data": {
            "device_id": device.device_id,
            "upload_interval": device.upload_interval,
            "task_poll_interval": device.task_poll_interval,
            "sample_rate": device.sample_rate,
            "window_seconds": device.window_seconds,
            "channel_count": device.channel_count,
            "channel_ids": channel_ids,
            "channel_names": device.channel_names,
            "gear_teeth": device.gear_teeth,
            "bearing_params": device.bearing_params,
            "resolved_diagnosis_profile": load_profile(selected_profile) if selected_profile else None,
            "resolved_channels": resolved_channels,
            "compression_enabled": device.compression_enabled,
            "downsample_ratio": device.downsample_ratio,
        },
    }


@router.put("/{device_id}/config")
def update_device_config(device_id: str, payload: dict, db: Session = Depends(get_db)):
    """
    更新某设备的边端配置参数（前端调用）

    可更新字段：
    - upload_interval: 自动采集上传间隔(秒)，建议 >= 5
    - task_poll_interval: 任务轮询间隔(秒)，建议 >= 3
    - sample_rate: 采样率 Hz
    - window_seconds: 采集窗口秒数
    - channel_count: 通道数
    """
    device = db.query(Device).filter(Device.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")

    for field in ("bearing_params", "gear_teeth"):
        if field in payload:
            _validate_diagnosis_profile(payload[field])
    mechanical_changed = any(field in payload and payload[field] != getattr(device, field) for field in ("bearing_params", "gear_teeth"))

    # 更新允许的字段
    allowed_fields = [
        "upload_interval",
        "task_poll_interval",
        "sample_rate",
        "window_seconds",
        "channel_count",
        "channel_names",
        "gear_teeth",
        "bearing_params",
        "compression_enabled",
        "downsample_ratio",
    ]
    updated = {}
    for field in allowed_fields:
        if field in payload:
            value = payload[field]
            # 基础校验
            if field in ("upload_interval", "task_poll_interval") and value < 1:
                raise HTTPException(status_code=422, detail=f"{field} 必须 >= 1")
            if (
                field in ("sample_rate", "window_seconds", "channel_count")
                and value < 1
            ):
                raise HTTPException(status_code=422, detail=f"{field} 必须 >= 1")
            if field == "channel_names" and not isinstance(value, dict):
                raise HTTPException(status_code=422, detail="channel_names 必须为对象")
            if (
                field in ("gear_teeth", "bearing_params")
                and value is not None
                and not isinstance(value, dict)
            ):
                raise HTTPException(
                    status_code=422, detail=f"{field} 必须为对象或 null"
                )
            if field == "compression_enabled" and value is not None:
                if isinstance(value, bool):
                    value = 1 if value else 0
                elif not isinstance(value, int) or value not in (0, 1):
                    raise HTTPException(
                        status_code=422, detail="compression_enabled 必须为 0 或 1"
                    )
                payload[field] = value
            if (
                field == "downsample_ratio"
                and value is not None
                and (not isinstance(value, int) or value < 1)
            ):
                raise HTTPException(
                    status_code=422, detail="downsample_ratio 必须 >= 1"
                )
            setattr(device, field, value)
            updated[field] = value

    cleared = _clear_diagnosis_cache(db, device) if mechanical_changed else 0
    db.commit()

    return {
        "code": 200,
        "message": "配置已更新",
        "data": {
            "device_id": device.device_id,
            "updated": updated,
            "diagnosis_cache_cleared": cleared,
            "requires_reanalysis": mechanical_changed,
        },
    }


@router.put("/batch-config")
def update_batch_config(payload: dict, db: Session = Depends(get_db)):
    """
    批量更新所有设备的配置参数
    只更新 payload 中存在的字段，不影响其他字段
    """
    for field in ("bearing_params", "gear_teeth"):
        if field in payload:
            _validate_diagnosis_profile(payload[field])
    devices = db.query(Device).all()
    if not devices:
        return {
            "code": 200,
            "message": "没有设备需要更新",
            "data": {"updated_count": 0},
        }

    allowed_fields = [
        "upload_interval",
        "task_poll_interval",
        "sample_rate",
        "window_seconds",
        "channel_count",
        "gear_teeth",
        "bearing_params",
        "compression_enabled",
        "downsample_ratio",
    ]

    updated_count = 0
    reanalysis_devices = []
    for device in devices:
        mechanical_changed = any(field in payload and payload[field] != getattr(device, field) for field in ("bearing_params", "gear_teeth"))
        has_update = False
        for field in allowed_fields:
            if field in payload:
                value = payload[field]
                # 复用相同的校验逻辑
                if field in ("upload_interval", "task_poll_interval") and value < 1:
                    raise HTTPException(status_code=422, detail=f"{field} 必须 >= 1")
                if (
                    field in ("sample_rate", "window_seconds", "channel_count")
                    and value < 1
                ):
                    raise HTTPException(status_code=422, detail=f"{field} 必须 >= 1")
                if (
                    field in ("gear_teeth", "bearing_params")
                    and value is not None
                    and not isinstance(value, dict)
                ):
                    raise HTTPException(
                        status_code=422, detail=f"{field} 必须为对象或 null"
                    )
                if field == "compression_enabled" and value is not None:
                    if isinstance(value, bool):
                        value = 1 if value else 0
                    elif not isinstance(value, int) or value not in (0, 1):
                        raise HTTPException(
                            status_code=422, detail="compression_enabled 必须为 0 或 1"
                        )
                if (
                    field == "downsample_ratio"
                    and value is not None
                    and (not isinstance(value, int) or value < 1)
                ):
                    raise HTTPException(
                        status_code=422, detail="downsample_ratio 必须 >= 1"
                    )
                setattr(device, field, value)
                has_update = True
        if mechanical_changed:
            _clear_diagnosis_cache(db, device)
            reanalysis_devices.append(device.device_id)
        if has_update:
            updated_count += 1

    db.commit()
    return {
        "code": 200,
        "message": f"已更新 {updated_count} 台设备",
        "data": {
            "updated_count": updated_count,
            "requires_reanalysis": reanalysis_devices,
            "updated_fields": {k: v for k, v in payload.items() if k in allowed_fields},
        },
    }


# ========== 告警阈值配置接口 ==========


@router.get("/{device_id}/alarm-thresholds")
def get_alarm_thresholds(device_id: str, db: Session = Depends(get_db)):
    """
    获取设备的告警阈值配置
    返回用户自定义配置 + 实际生效阈值（含默认值回退）
    """
    from app.core.thresholds import DEVICE_DEFAULT_THRESHOLDS as DEFAULT_THRESHOLDS

    device = db.query(Device).filter(Device.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")

    user_cfg = device.alarm_thresholds or {}
    default_keys = ["rms", "peak", "kurtosis", "crest_factor"]

    # 计算实际生效的阈值（用户配置 + 默认值回退）
    effective = {}
    for key in default_keys:
        user_metric = user_cfg.get(key, {})
        default_metric = DEFAULT_THRESHOLDS.get(key, {})
        effective[key] = {
            "warning": user_metric.get("warning")
            if user_metric.get("warning") is not None
            else default_metric.get("warning"),
            "critical": user_metric.get("critical")
            if user_metric.get("critical") is not None
            else default_metric.get("critical"),
        }
        if key not in user_cfg:
            user_cfg[key] = {"warning": None, "critical": None}

    return {
        "code": 200,
        "data": {
            "device_id": device.device_id,
            "alarm_thresholds": user_cfg,
            "effective_thresholds": effective,
        },
    }


@router.put("/{device_id}/alarm-thresholds")
def update_alarm_thresholds(
    device_id: str, payload: dict, db: Session = Depends(get_db)
):
    """
    更新设备的告警阈值配置

    请求体示例：
    {
        "rms": {"warning": 5.0, "critical": 10.0},
        "peak": {"warning": 15.0, "critical": 30.0},
        "kurtosis": {"warning": 4.0, "critical": 6.0},
        "crest_factor": {"warning": 6.0, "critical": 10.0}
    }
    （默认值来自 DEVICE_DEFAULT_THRESHOLDS）
    """
    device = db.query(Device).filter(Device.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")

    new_thresholds = payload.get("alarm_thresholds", payload)
    if not isinstance(new_thresholds, dict):
        raise HTTPException(status_code=422, detail="阈值配置必须为对象")

    allowed_metrics = {"rms", "peak", "kurtosis", "crest_factor"}
    validated = {}

    for metric, levels in new_thresholds.items():
        if metric not in allowed_metrics:
            continue
        if not isinstance(levels, dict):
            continue
        warning = levels.get("warning")
        critical = levels.get("critical")

        # 校验：如果都填了，必须 warning < critical
        if warning is not None and critical is not None and warning >= critical:
            raise HTTPException(
                status_code=422, detail=f"{metric} 的预警阈值必须小于严重阈值"
            )
        validated[metric] = {
            "warning": float(warning) if warning is not None else None,
            "critical": float(critical) if critical is not None else None,
        }

    device.alarm_thresholds = validated
    db.commit()

    return {
        "code": 200,
        "message": "告警阈值已更新",
        "data": {
            "device_id": device.device_id,
            "alarm_thresholds": validated,
        },
    }
