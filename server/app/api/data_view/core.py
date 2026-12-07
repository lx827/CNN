from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, desc
from app.database import get_db
from app.services.diagnosis_store import summary_state
from app.models import SensorData, Device, Diagnosis
from . import router, _get_channel_name, prepare_signal, _load_channel_waveform
from app.services.diagnosis.signal_utils import denoise_signal, DenoisingError
from .errors import denoising_http_error
from app.services.diagnosis_queries import latest_diagnosis_summaries
from datetime import datetime
import math
import logging

logger = logging.getLogger(__name__)


def _channel_numbers(value):
    return sorted(int(channel) for channel in value.split(",")) if value else []


def _motor_rpm(minimum, maximum):
    """批次内已知电机转速必须一致；不从通道估速或文件名代填。"""
    if minimum is None or maximum is None or minimum != maximum:
        return None
    value = float(minimum)
    return value if math.isfinite(value) and value > 0 else None


@router.get("/devices")
def get_all_device_data(db: Session = Depends(get_db)):
    """
    获取所有设备的批次列表（表格展示用）
    返回每个设备的所有批次，含时间和特殊标记

    性能优化：
    - 使用 IN 查询一次性拉取所有设备的批次和诊断，避免 N+1
    - 设备列表不返回 order_analysis 大字段，减少传输
    """
    devices = db.query(Device).all()
    if not devices:
        return {"code": 200, "data": []}

    device_ids = [d.device_id for d in devices]

    # 1. 一次性查询所有批次（所有设备）
    batch_records = (
        db.query(
            SensorData.device_id,
            SensorData.batch_index,
            func.max(SensorData.created_at).label("created_at"),
            func.max(SensorData.is_special).label("is_special"),
            func.count(SensorData.channel).label("channel_count"),
            func.group_concat(SensorData.channel).label("channels"),
            func.max(SensorData.sample_rate).label("sample_rate"),
            func.max(SensorData.data["kind"].as_string()).label("source_kind"),
            func.min(SensorData.data["motor_rpm"].as_float()).label("motor_rpm_min"),
            func.max(SensorData.data["motor_rpm"].as_float()).label("motor_rpm_max"),
        )
        .filter(SensorData.device_id.in_(device_ids))
        .group_by(SensorData.device_id, SensorData.batch_index)
        .order_by(desc(func.max(SensorData.created_at)))
        .all()
    )

    # 按 device_id 分组
    batch_map = {did: [] for did in device_ids}
    for r in batch_records:
        batch_map[r.device_id].append(r)

    # 2. 数据库筛选最新摘要，避免加载和反序列化完整算法结果。
    diag_records = latest_diagnosis_summaries(db, device_ids, per_batch=True)
    diag_map = {(d.device_id, d.batch_index): d for d in diag_records}

    # 3. 组装结果
    result = []
    for dev in devices:
        batches = []
        for r in batch_map.get(dev.device_id, []):
            diag = diag_map.get((dev.device_id, r.batch_index))

            batches.append(
                {
                    "batch_index": r.batch_index,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                    "is_special": bool(r.is_special),
                    "channel_count": r.channel_count,
                    "channels": _channel_numbers(r.channels),
                    "sample_rate": r.sample_rate,
                    "source_kind": r.source_kind,
                    "motor_rpm": _motor_rpm(r.motor_rpm_min, r.motor_rpm_max),
                    **summary_state(diag),
                    "analyzed_at": diag.analyzed_at.isoformat()
                    if diag and diag.analyzed_at
                    else None,
                }
            )

        result.append(
            {
                "device_id": dev.device_id,
                "device_name": dev.name,
                "channel_count": dev.channel_count,
                "channel_names": dev.channel_names,
                "batches": batches,
            }
        )

    return {"code": 200, "data": result}


@router.get("/{device_id}/batches")
def get_device_batches(
    device_id: str,
    include_special: bool = Query(default=True, description="包含特殊数据"),
    db: Session = Depends(get_db),
):
    """
    获取某设备最近批次（普通+特殊）的概要信息
    特殊数据会用 is_special 标记
    """
    query = (
        db.query(
            SensorData.batch_index,
            func.max(SensorData.created_at).label("created_at"),
            func.max(SensorData.is_special).label("is_special"),
            func.count(SensorData.channel).label("channel_count"),
            func.group_concat(SensorData.channel).label("channels"),
            func.max(SensorData.sample_rate).label("sample_rate"),
            func.max(SensorData.data["kind"].as_string()).label("source_kind"),
            func.min(SensorData.data["motor_rpm"].as_float()).label("motor_rpm_min"),
            func.max(SensorData.data["motor_rpm"].as_float()).label("motor_rpm_max"),
        )
        .filter(SensorData.device_id == device_id)
        .group_by(SensorData.batch_index)
        .order_by(desc(func.max(SensorData.created_at)))
    )

    if not include_special:
        query = query.filter(SensorData.is_special == 0)

    batch_records = query.all()

    # 预加载诊断结果
    diag_records = latest_diagnosis_summaries(db, [device_id], per_batch=True)
    diag_map = {d.batch_index: d for d in diag_records}

    batches = []
    for batch_index, created_at, is_special, ch_count, channels, sr, source_kind, rpm_min, rpm_max in batch_records:
        diag = diag_map.get(batch_index)
        batches.append(
            {
                "batch_index": batch_index,
                "created_at": created_at.isoformat() if created_at else None,
                "is_special": bool(is_special),
                "channel_count": ch_count,
                "channels": _channel_numbers(channels),
                "sample_rate": sr,
                "source_kind": source_kind,
                "motor_rpm": _motor_rpm(rpm_min, rpm_max),
                **summary_state(diag),
                "analyzed_at": diag.analyzed_at.isoformat()
                if diag and diag.analyzed_at
                else None,
            }
        )

    return {"code": 200, "data": batches}


@router.get("/{device_id}/{batch_index}/{channel}")
def get_channel_data(
    device_id: str,
    batch_index: int,
    channel: int,
    detrend: bool = Query(default=False, description="是否线性去趋势"),
    denoise: str = Query(
        default="none",
        description="预处理方法: none/wavelet/vmd/wavelet_vmd/wavelet_lms/emd/ceemdan/savgol/wavelet_packet/ceemdan_wp/eemd",
    ),
    db: Session = Depends(get_db),
):
    """
    查询某批次某通道的原始时域数据
    """
    waveform = _load_channel_waveform(db, device_id, batch_index, channel)
    record = waveform.records[0]

    # 获取通道名称
    device = db.query(Device).filter(Device.device_id == device_id).first()

    # 时域波形返回去均值后的数据，便于观察
    dc_removed = prepare_signal(waveform.signals[f"ch{channel}"], detrend=detrend)
    try:
        dc_removed = denoise_signal(dc_removed, denoise).tolist()
    except DenoisingError as e:
        raise denoising_http_error(e) from e

    return {
        "code": 200,
        "data": {
            "device_id": record.device_id,
            "batch_index": record.batch_index,
            "channel": record.channel,
            "channel_name": _get_channel_name(device, record.channel),
            "sample_rate": waveform.sample_rate,
            "data": dc_removed,
            "is_analyzed": record.is_analyzed,
            "is_special": bool(record.is_special),
            "created_at": record.created_at.isoformat() if record.created_at else None,
        },
    }


@router.delete("/{device_id}/special")
def delete_special_batches(device_id: str, db: Session = Depends(get_db)):
    """
    删除某设备的所有特殊数据批次
    同时删除关联的诊断结果

    注意：此路由必须放在 /{device_id}/{batch_index} 之前，
    否则 "special" 会被当成 batch_index 导致 422 错误。
    """
    # 查询该设备的所有特殊批次
    special_batches = (
        db.query(SensorData.batch_index)
        .filter(SensorData.device_id == device_id, SensorData.is_special == 1)
        .distinct()
        .all()
    )

    if not special_batches:
        return {
            "code": 200,
            "message": "该设备没有特殊数据",
            "data": {"deleted_batches": 0},
        }

    batch_indices = [b[0] for b in special_batches]
    deleted_count = 0

    try:
        for bi in batch_indices:
            # 删除传感器数据
            db.query(SensorData).filter(
                SensorData.device_id == device_id, SensorData.batch_index == bi
            ).delete(synchronize_session=False)

            # 删除关联的诊断结果
            db.query(Diagnosis).filter(
                Diagnosis.device_id == device_id, Diagnosis.batch_index == bi
            ).delete(synchronize_session=False)

            deleted_count += 1

        db.commit()

        return {
            "code": 200,
            "message": f"已删除 {deleted_count} 个特殊批次",
            "data": {
                "device_id": device_id,
                "deleted_batches": deleted_count,
                "batch_indices": batch_indices,
            },
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"删除失败: {e}")


@router.delete("/{device_id}/{batch_index}")
def delete_batch(device_id: str, batch_index: int, db: Session = Depends(get_db)):
    """
    删除某设备的整条批次数据（包括该批次的所有通道）
    同时删除关联的诊断结果和告警记录
    """
    # 先查询确认数据存在
    records = (
        db.query(SensorData)
        .filter(
            SensorData.device_id == device_id, SensorData.batch_index == batch_index
        )
        .all()
    )

    if not records:
        raise HTTPException(status_code=404, detail="批次不存在")

    is_special = any(r.is_special for r in records)

    try:
        # 删除传感器数据
        db.query(SensorData).filter(
            SensorData.device_id == device_id, SensorData.batch_index == batch_index
        ).delete(synchronize_session=False)

        # 删除关联的诊断结果
        db.query(Diagnosis).filter(
            Diagnosis.device_id == device_id, Diagnosis.batch_index == batch_index
        ).delete(synchronize_session=False)

        db.commit()

        return {
            "code": 200,
            "message": f"批次 {batch_index} 删除成功",
            "data": {
                "device_id": device_id,
                "batch_index": batch_index,
                "deleted_channels": len(records),
                "is_special": is_special,
            },
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"删除失败: {e}")
