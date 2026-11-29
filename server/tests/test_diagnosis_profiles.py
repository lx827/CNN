"""配置合并与真实来源隔离，不读数据集、不执行诊断计算。"""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.core.diagnosis_profiles import list_profiles, load_profile, load_yaml


class DiagnosisProfilesTest(unittest.TestCase):
    def test_nested_inheritance_replaces_lists_and_explicit_unknowns(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "base.yaml").write_text(
                "sampling: {sample_rate_hz: 10000, window_seconds: 5}\n"
                "mechanics: {bearing_geometry: {n: 8}}\n"
                "methods: [envelope, med]\n", encoding="utf-8"
            )
            (root / "source.yaml").write_text(
                "extends: base.yaml\nid: test_source\n"
                "sampling: {sample_rate_hz: 12000}\n"
                "mechanics: {bearing_geometry: null}\nmethods: [envelope]\n",
                encoding="utf-8",
            )
            profile = load_yaml(root / "source.yaml")
            self.assertEqual(profile["sampling"], {"sample_rate_hz": 12000, "window_seconds": 5})
            self.assertIsNone(profile["mechanics"]["bearing_geometry"])
            self.assertEqual(profile["methods"], ["envelope"])
            self.assertEqual(profile["source_files"], [(root / "base.yaml").as_posix(), (root / "source.yaml").as_posix()])

    def test_real_sources_keep_their_physical_evidence_separate(self):
        profiles = {profile["id"]: profile for profile in list_profiles()}
        self.assertEqual(set(profiles), {"cqu", "cwru", "ottawa", "hust_bearing", "hust_gearbox", "wt_planetary"})
        self.assertEqual(profiles["cqu"]["mechanics"]["bearing_geometry"]["D"], 25.26)
        self.assertEqual(profiles["ottawa"]["sampling"]["sample_rate_hz"], 200000)
        self.assertIsNone(profiles["ottawa"]["mechanics"]["bearing_geometry"]["alpha"])
        self.assertIsNone(profiles["hust_bearing"]["mechanics"]["bearing_geometry"]["D"])
        self.assertIsNone(profiles["cwru"]["mechanics"]["bearing_geometry"])
        self.assertEqual(profiles["hust_gearbox"]["sampling"]["window_seconds"], 1.28)
        self.assertIsNone(profiles["hust_gearbox"]["mechanics"]["channels"]["1"]["reference_speed_ratio"])
        self.assertEqual(profiles["wt_planetary"]["mechanics"]["gear"]["reference_axis"], "sun")
        for name, profile in profiles.items():
            if name != "cqu":
                self.assertIsNone(profile["calibration"]["artifact"])
        self.assertEqual(load_profile("ottawa_bearing")["id"], "ottawa")

    def test_explicit_directory_precedes_environment_and_loads_fresh_values(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "datasets").mkdir()
            path = root / "datasets" / "source.yaml"
            path.write_text("id: source\nsampling: {sample_rate_hz: 4000}\n", encoding="utf-8")
            with patch.dict(os.environ, {"DIAGNOSIS_CONFIG_DIR": str(root)}):
                first = load_profile("source")
                first["sampling"]["sample_rate_hz"] = 1
                self.assertEqual(load_profile("source")["sampling"]["sample_rate_hz"], 4000)
                self.assertEqual(load_profile("cqu", config_dir=Path(__file__).resolve().parents[2] / "configs" / "diagnosis")["id"], "cqu")
                path.write_text("id: source\nsampling: {sample_rate_hz: 8000}\n", encoding="utf-8")
                self.assertEqual(load_profile("source")["sampling"]["sample_rate_hz"], 8000)

    def test_unknown_profiles_and_invalid_inheritance_report_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(ValueError):
                load_profile("missing", config_dir=root)
            (root / "cycle.yaml").write_text("extends: cycle.yaml\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "循环继承"):
                load_yaml(root / "cycle.yaml")


if __name__ == "__main__":
    unittest.main()
