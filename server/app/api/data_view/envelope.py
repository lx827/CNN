from typing import Optional
from fastapi import Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Device
from app.schemas import DiagnosisResponse
from app.services.diagnosis.signal_utils import (
    DenoisingError,
)
from .errors import denoising_http_error, configured_denoise
from app.services.diagnosis import DiagnosisEngine, BearingMethod
from app.services.diagnosis.domain import DiagnosisKey
from app.services.diagnosis.gear.planetary import gear_config_for_channel
from . import (
    router,
    prepare_signal,
    _get_channel_name,
    _sanitize_for_json,
    _load_channel_waveform,
)
from .bearing_options import get_bearing_options
from .channel_parameters import bearing_config_for_channel, calibration_parameters_for_request, sampling_parameters_for_channel, speed_parameters_for_channel
import logging
import asyncio

logger = logging.getLogger(__name__)


@router.get(
    "/{device_id}/{batch_index}/{channel}/envelope", response_model=DiagnosisResponse
)
async def get_channel_envelope(
    device_id: str,
    batch_index: int,
    channel: int,
    max_freq: Optional[float] = Query(default=None, gt=0),
    detrend: bool = Query(default=False, description="是否线性去趋势"),
    method: str = Query(
        default="envelope",
        description="包络分析方法: envelope/filter_bank_sk/cpw/med/teager/spectral_kurtosis/sc_scoh/mckd/wp/dwt/emd_envelope/ceemdan_envelope/vmd_envelope",
    ),
    denoise: str = Query(
        default="none",
        description="去噪方法: none/wavelet/vmd/wavelet_vmd/wavelet_lms/emd/ceemdan/savgol/wavelet_packet/ceemdan_wp/eemd",
    ),
    db: Session = Depends(get_db),
    bearing_options: dict = Depends(get_bearing_options),
    rot_freq_hz: Optional[float] = Query(default=None, gt=0),
    reference_rot_freq_hz: Optional[float] = None,
):
    """
    实时计算某批次某通道的包络谱（Envelope Spectrum）
    支持标准包络、滤波器组复谱峭度、CPW、MED 等显式方法。
    请求时计算，不预存。
    """
    waveform = _load_channel_waveform(db, device_id, batch_index, channel)
    record = waveform.records[0]
    device = db.query(Device).filter(Device.device_id == device_id).first()

    try:
        rot_freq_hz, speed_reference = speed_parameters_for_channel(record, device, channel, rot_freq_hz, reference_rot_freq_hz)
        sample_rate = waveform.sample_rate
        sampling = sampling_parameters_for_channel(getattr(device, "bearing_params", None), getattr(device, "gear_teeth", None), channel)
        signal = waveform.signals[f"ch{channel}"][: int(sample_rate * min(sampling["window_seconds"], 5.0))]
        if detrend:
            signal = prepare_signal(signal, detrend=True)

        if len(signal) < 64:
            raise HTTPException(
                status_code=400, detail="信号长度不足（至少64点），无法计算包络谱"
            )

        # 获取设备参数
        bearing_params = {}
        gear_teeth = {}
        if device:
            bearing_params = device.bearing_params or {}
            gear_teeth = device.gear_teeth or {}
        bearing_params = bearing_config_for_channel(bearing_params, channel)
        gear_teeth = gear_config_for_channel(gear_teeth, channel)

        bearing_params = calibration_parameters_for_request(bearing_params, detrend)
        gear_teeth = calibration_parameters_for_request(gear_teeth, detrend)

        # 未配置轴承几何参数时不再注入默认型号；
        # 诊断引擎会改走包络统计指标，尽量判断是否存在异常冲击。

        # 方法映射
        method_map = {
            "envelope": BearingMethod.ENVELOPE,
            "filter_bank_sk": BearingMethod.FILTER_BANK_SK,
            "cpw": BearingMethod.CPW,
            "med": BearingMethod.MED,
            "teager": BearingMethod.TEAGER,
            "spectral_kurtosis": BearingMethod.SPECTRAL_KURTOSIS,
            "sc_scoh": BearingMethod.SC_SCOH,
            "mckd": BearingMethod.MCKD,
            "wp": BearingMethod.WP,
            "dwt": BearingMethod.DWT,
            "emd_envelope": BearingMethod.EMD_ENVELOPE,
            "ceemdan_envelope": BearingMethod.CEEMDAN_ENVELOPE,
            "vmd_envelope": BearingMethod.VMD_ENVELOPE,
        }
        if method not in method_map:
            raise ValueError(f"不支持的轴承方法: {method}")
        bearing_method = method_map[method]

        denoise_method = configured_denoise(denoise)

        engine = DiagnosisEngine(
            bearing_method=bearing_method,
            bearing_params=bearing_params,
            gear_teeth=gear_teeth,
            denoise_method=denoise_method,
            bearing_options=bearing_options,
            diagnosis_key=DiagnosisKey(device_id, batch_index, channel, denoise),
        )

        # CPU 密集型轴承分析放入线程池
        result = await asyncio.to_thread(
            engine.analyze_bearing,
            signal,
            sample_rate,
            rot_freq_hz,
            None,
            max_freq,
        )

        # 新契约直接返回结构化 spectrum、band、features 和 evaluation。
        return _sanitize_for_json(
            {
                "code": 200,
                "data": {
                    "device_id": record.device_id,
                    "batch_index": record.batch_index,
                    "channel": record.channel,
                    "channel_name": _get_channel_name(device, record.channel),
                    "sample_rate": sample_rate,
                    "is_special": bool(record.is_special),
                    "speed_reference": speed_reference,
                    **result,
                },
            }
        )
    except HTTPException:
        raise
    except DenoisingError as e:
        raise denoising_http_error(e) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"包络谱参数无效: {e}") from e
    except Exception as e:
        logger.error(f"包络谱计算失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"包络谱计算失败: {e}")
