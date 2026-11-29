"""一次性验证CPU单核/串行/首次加载复用，并记录真实CQU验证样本耗时与内存。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import ctypes
import json
import os
from pathlib import Path
import sys
from threading import Barrier, Lock
from time import perf_counter, process_time


if sys.platform == 'win32':
    from ctypes import wintypes

    class GroupAffinity(ctypes.Structure):
        _fields_ = [('Mask', ctypes.c_size_t), ('Group', wintypes.WORD),
                    ('Reserved', wintypes.WORD * 3)]

    class MemoryCounters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in (
                'PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
                'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage',
                'PagefileUsage', 'PeakPagefileUsage', 'PrivateUsage'
            )
        ]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentThread.restype = wintypes.HANDLE
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetThreadGroupAffinity.argtypes = [wintypes.HANDLE, ctypes.POINTER(GroupAffinity)]
    kernel.GetThreadGroupAffinity.restype = wintypes.BOOL
    kernel.K32GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD
    ]
    kernel.K32GetProcessMemoryInfo.restype = wintypes.BOOL

    def affinity():
        value = GroupAffinity()
        if not kernel.GetThreadGroupAffinity(kernel.GetCurrentThread(), ctypes.byref(value)):
            raise ctypes.WinError(ctypes.get_last_error())
        return [i for i in range(64) if value.Mask & (1 << i)]

    def memory():
        value = MemoryCounters()
        value.cb = ctypes.sizeof(value)
        if not kernel.K32GetProcessMemoryInfo(
            kernel.GetCurrentProcess(), ctypes.byref(value), value.cb
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        return {'rss_mib': value.WorkingSetSize / 2**20,
                'peak_rss_mib': value.PeakWorkingSetSize / 2**20,
                'private_mib': value.PrivateUsage / 2**20}
else:
    def affinity():
        return sorted(os.sched_getaffinity(0))

    def memory():
        status = dict(line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines())
        return {key: int(status[field].split()[0]) / 1024
                for key, field in [('rss_mib', 'VmRSS'), ('peak_rss_mib', 'VmHWM')]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    args = parser.parse_args()
    # 环境变量试图扩大线程数时，配置仍必须固定为1。
    os.environ['NN_THREADS'] = '8'
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    baseline = memory()
    started = perf_counter()
    import numpy as np
    from app.services import nn_predictor as nn
    import_seconds = perf_counter() - started
    assert nn.config.NN_THREADS == 1
    assert 'torch' not in sys.modules
    before_load = memory()
    normal_affinity = affinity()
    load_affinities = []
    real_single_cpu = nn._single_cpu

    @contextmanager
    def observed_single_cpu():
        before = affinity()
        with real_single_cpu():
            current = affinity()
            assert len(current) == 1, current
            load_affinities.append(current)
            yield
        assert affinity() == before

    nn._single_cpu = observed_single_cpu
    start_gate = Barrier(2)

    def load():
        start_gate.wait()
        started = perf_counter()
        predictor = nn.get_predictor()
        return predictor, perf_counter() - started

    with ThreadPoolExecutor(max_workers=2) as workers:
        loaded = list(workers.map(lambda _: load(), range(2)))
    predictor = loaded[0][0]
    assert loaded[1][0] is predictor
    assert nn._load_predictor.cache_info().misses == 1
    options = predictor.session.get_session_options()
    assert options.intra_op_num_threads == options.inter_op_num_threads == 1
    assert str(options.execution_mode).endswith('ORT_SEQUENTIAL')
    assert predictor.session.get_providers() == ['CPUExecutionProvider']
    after_load = memory()
    manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
    row = next(row for row in manifest['files']
               if row['source'] == 'CQU' and row['split'] == 'validation' and row['channel'] == '3')
    signal = (np.fromfile(row['original_path'], dtype='<i4') >> 8).astype(np.float64)
    timings = []
    execution_lock = Lock()
    active = 0
    maximum_active = 0
    actual_predict = predictor._predict

    def observed_predict(*args, **kwargs):
        nonlocal active, maximum_active
        with execution_lock:
            active += 1
            maximum_active = max(maximum_active, active)
        assert len(affinity()) == 1
        wall_started = perf_counter()
        cpu_started = process_time()
        try:
            return actual_predict(*args, **kwargs)
        finally:
            timings.append({'wall_seconds': perf_counter() - wall_started,
                            'process_cpu_seconds': process_time() - cpu_started})
            with execution_lock:
                active -= 1

    predictor._predict = observed_predict
    result = predictor.predict({'3': signal}, row['source_sample_rate_hz'])
    start_gate = Barrier(2)

    def infer():
        previous = affinity()
        start_gate.wait()
        value = predictor.predict({'3': signal}, row['source_sample_rate_hz'])
        assert affinity() == previous
        return value

    with ThreadPoolExecutor(max_workers=2) as workers:
        subsequent = list(workers.map(lambda _: infer(), range(2)))
    assert maximum_active == 1
    assert affinity() == normal_affinity
    assert all(value['ranking'] == result['ranking'] for value in subsequent)
    assert 'torch' not in sys.modules
    print(json.dumps({
        'platform': sys.platform, 'sample': row['original_path'], 'split': row['split'],
        'channel': row['channel'], 'sample_count': len(signal),
        'import_seconds': import_seconds, 'concurrent_initial_load_seconds': [value[1] for value in loaded],
        'model_cache': nn._load_predictor.cache_info()._asdict(),
        'provider': predictor.session.get_providers(),
        'intra_op_threads': options.intra_op_num_threads, 'inter_op_threads': options.inter_op_num_threads,
        'execution_mode': str(options.execution_mode), 'requested_env_threads': os.environ['NN_THREADS'],
        'enforced_threads': nn.config.NN_THREADS, 'observed_single_cpu_affinities': load_affinities,
        'original_thread_affinity': normal_affinity, 'restored_thread_affinity': affinity(),
        'maximum_concurrent_predictions': maximum_active, 'predictions': timings,
        'window_count': result['window_count'], 'prediction': result['prediction'],
        'training_epoch': result['training_epoch'],
        'memory': {'baseline': baseline, 'before_load': before_load, 'after_load': after_load,
                   'after_three_predictions': memory()}, 'torch_loaded': 'torch' in sys.modules,
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
