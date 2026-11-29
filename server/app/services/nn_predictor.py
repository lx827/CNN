"""O9 CPU 推理：单会话延迟加载，单核串行执行，逐窗余弦分数聚合。"""
from contextlib import contextmanager
from functools import lru_cache
import json
from math import gcd
import os
from pathlib import Path
import sys
from threading import Lock

import numpy as np
from scipy.signal import resample_poly

from app.core import config


if sys.platform == 'win32':
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _kernel32.GetCurrentThread.restype = wintypes.HANDLE
    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    _kernel32.GetProcessAffinityMask.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)
    ]
    _kernel32.GetProcessAffinityMask.restype = wintypes.BOOL
    _kernel32.SetThreadAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    _kernel32.SetThreadAffinityMask.restype = ctypes.c_size_t


@contextmanager
def _single_cpu():
    """仅绑定本次调用线程到一个允许的CPU，退出后恢复原亲和性。"""
    if sys.platform == 'win32':
        process_mask = ctypes.c_size_t()
        system_mask = ctypes.c_size_t()
        if not _kernel32.GetProcessAffinityMask(
            _kernel32.GetCurrentProcess(), ctypes.byref(process_mask), ctypes.byref(system_mask)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        thread = _kernel32.GetCurrentThread()
        previous = _kernel32.SetThreadAffinityMask(thread, process_mask.value & -process_mask.value)
        if not previous:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            if not _kernel32.SetThreadAffinityMask(thread, previous):
                raise ctypes.WinError(ctypes.get_last_error())
    else:
        previous = os.sched_getaffinity(0)
        os.sched_setaffinity(0, {min(previous)})
        try:
            yield
        finally:
            os.sched_setaffinity(0, previous)


class FaultPredictor:
    """单个CPU会话；模型执行与预处理共享一个核，不加载训练框架。"""

    def __init__(self, model_path, metadata_path, *, batch_size, max_windows):
        import onnxruntime as ort

        self.metadata = json.loads(Path(metadata_path).read_text(encoding='utf-8-sig'))
        if self.metadata['smoke_only']:
            raise ValueError('正式推理需要训练完成的模型，不能使用smoke产物')
        self.batch_size = batch_size
        self.max_windows = max_windows
        self._execution_lock = Lock()
        options = ort.SessionOptions()
        options.intra_op_num_threads = config.NN_THREADS
        options.inter_op_num_threads = config.NN_THREADS
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        with _single_cpu():
            self.session = ort.InferenceSession(
                str(model_path), sess_options=options, providers=['CPUExecutionProvider']
            )

    def preprocess(self, signal, sample_rate):
        """与训练相同：抗混叠重采样，整窗均匀选样，不补零或拼接尾段。"""
        values = np.asarray(signal, dtype=np.float64)
        source_fs = int(sample_rate)
        if source_fs != sample_rate or source_fs <= 0:
            raise ValueError('sample_rate必须为实际整数Hz')
        target_fs = self.metadata['model_sample_rate_hz']
        if source_fs != target_fs:
            divisor = gcd(source_fs, target_fs)
            values = resample_poly(values, target_fs//divisor, source_fs//divisor)
        values = values.astype(np.float32)
        length = self.metadata['window_length']
        available = len(values)//length
        if available == 0:
            return np.empty((0, 1, length), dtype=np.float32)
        selected = np.linspace(0, available-1, min(available, self.max_windows), dtype=int)
        windows = np.stack([values[i*length:(i+1)*length] for i in selected])
        windows = (windows-windows.mean(1, keepdims=True))/np.maximum(windows.std(1, keepdims=True), 1e-8)
        return windows[:, None, :]

    def describe(self, scores, windows):
        if not windows:
            return {'evaluation_status': 'not_evaluable', 'reason': 'signal_shorter_than_model_window',
                    'window_count': 0}
        ranking = np.argsort(-scores)
        names = self.metadata['class_names']
        labels = self.metadata['class_names_zh']
        return {'evaluation_status': 'evaluated', 'model': self.metadata['architecture'],
                'training_epoch': self.metadata['completed_epochs'], 'window_count': windows,
                'prediction': names[ranking[0]], 'prediction_zh': labels[ranking[0]],
                'class_id': int(ranking[0]), 'score_type': 'cosine_similarity',
                'cosine_score': float(scores[ranking[0]]),
                'ranking': [{'class_name': names[i], 'label': labels[i], 'score': float(scores[i])} for i in ranking]}

    def predict(self, channels_data, sample_rate, summary_channel=None):
        """串行诊断；summary_channel为预先指定的真实通道键，None按全部窗口平均。"""
        with self._execution_lock, _single_cpu():
            return self._predict(channels_data, sample_rate, summary_channel)

    def _predict(self, channels_data, sample_rate, summary_channel=None):
        channels = {}
        score_sum = np.zeros(len(self.metadata['class_names']), dtype=np.float64)
        count = 0
        for channel, signal in channels_data.items():
            windows = self.preprocess(signal, sample_rate)
            total = np.zeros_like(score_sum)
            for start in range(0, len(windows), self.batch_size):
                scores = self.session.run(['cosine_scores'], {'signal': windows[start:start+self.batch_size]})[0]
                total += scores.sum(0, dtype=np.float64)
            channels[channel] = self.describe(total/max(1, len(windows)), len(windows))
            score_sum += total
            count += len(windows)
        summary = (self.describe(score_sum/max(1, count), count)
                   if summary_channel is None else channels[summary_channel])
        return {**summary, 'channels': channels,
                'summary_channels': list(channels) if summary_channel is None else [summary_channel],
                'source_sample_rate_hz': sample_rate,
                'model_sample_rate_hz': self.metadata['model_sample_rate_hz']}


_load_lock = Lock()


@lru_cache(maxsize=1)
def _load_predictor():
    return FaultPredictor(config.NN_MODEL_PATH, config.NN_METADATA_PATH,
                          batch_size=config.NN_BATCH_SIZE,
                          max_windows=config.NN_MAX_WINDOWS_PER_CHANNEL)


def get_predictor():
    """首次加载在缓存外加锁，所有并发调用复用同一会话。"""
    with _load_lock:
        return _load_predictor()


def predict(channels_data, sample_rate, summary_channel=None):
    """关闭时不参与诊断；预先选定汇总通道，保留全部通道各自的结果。"""
    if not config.NN_ENABLED:
        return None
    return get_predictor().predict(channels_data, sample_rate, summary_channel)
