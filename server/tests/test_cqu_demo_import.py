"""CQU 原件导入必须验证 packed 通道身份，不能只依赖文件名。"""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import cqu_closeout_demo as demo


class CQUImportTests(unittest.TestCase):
    def prepare(self, swapped=False):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        source = directory / "sample"
        source.mkdir()
        channels = [3, 1, 2]
        for channel in channels:
            tag = 0 if swapped and channel == 3 else channel - 1
            ((np.arange(8, dtype='<i4') + channel * 100) * 256 + tag).tofile(source / f"sample#6-{channel}.tim")
        manifest = {"files": [{"source": "CQU", "split": "validation", "label": "Health",
                               "original_path": str(source / "sample#6-3.tim"),
                               "record_id": "CQU/sample", "motor_rpm": 201}],
                    "config": {"class_names_zh": ["正常"]}, "class_mapping": {"Health": 0}}
        manifest_path = directory / "manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        cfg = {"demo_full_record": True, "sample_rate_hz": 10000, "window_seconds": 5,
               "demo_batch_index": 101, "channels": {str(ch): {} for ch in channels}, "limit_records": None}
        with patch.object(demo, "resolution", return_value={}):
            demo.prepare(manifest_path, cfg, directory / "out")
        return directory / "out"

    def test_import_keeps_explicit_column_order_and_source_hashes(self):
        output = self.prepare()
        bundle = json.loads((output / "bundle.json").read_text(encoding="utf-8"))
        record = bundle["records"][0]
        self.assertEqual(record["storage_channels"], [3, 1, 2])
        self.assertEqual(len(record["source_files"]), 3)
        matrix = np.fromfile(output / record["counts_file"], dtype='<i4').reshape(-1, 3)
        np.testing.assert_array_equal(matrix[0], [300, 100, 200])

    def test_wrong_packed_tag_is_rejected_before_bundle_is_written(self):
        with self.assertRaisesRegex(ValueError, "TIM通道标签与文件通道不一致"):
            self.prepare(swapped=True)

    def test_cli_registration_uses_service_directory_and_absolute_bundle(self):
        previous = Path.cwd()
        observations = []
        def record(bundle, cfg, refresh):
            observations.append((Path.cwd(), bundle, refresh))
        try:
            with patch.object(sys, 'argv', ['cqu_closeout_demo.py', '--register', '--bundle', 'relative-bundle']), patch.object(demo, 'register', side_effect=record):
                demo.main()
        finally:
            os.chdir(previous)
        self.assertEqual(observations, [(ROOT / 'server', previous / 'relative-bundle', False)])


if __name__ == '__main__':
    unittest.main()
