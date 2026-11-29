"""来源配置实际进入数值计算与校准边界的定向回归。"""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from app.api.data_view.channel_parameters import calibration_parameters_for_request
from app.core.diagnosis_profiles import DEFAULT_CONFIG_DIR, load_profile
from app.services.diagnosis.calibration import calibration_rule
from app.services.diagnosis.configuration import resolve_configuration
from app.services.diagnosis.domain import DiagnosisKey
from app.services.diagnosis.engine import DiagnosisEngine
from app.services.diagnosis.ensemble import run_research_ensemble
from app.services.diagnosis.features import compute_time_features


class DiagnosisConfigurationIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.fs = 4000
        time = np.arange(self.fs) / self.fs
        self.signal = (1 + 0.4 * np.cos(2 * np.pi * 90 * time)) * np.sin(2 * np.pi * 700 * time)
        self.signal += 0.3 * (1 + 0.8 * np.cos(2 * np.pi * 130 * time)) * np.sin(2 * np.pi * 1100 * time)

    def source(self, name="test_bearing"):
        profile = load_profile("common.yaml")
        profile["id"] = name
        profile["profile_name"] = name
        profile["sampling"].update(sample_rate_hz=self.fs, preprocess=False)
        profile["mechanics"]["bearing_geometry"] = {"n": 8, "d": 6.0, "D": 25.26, "alpha": 0.0}
        profile["analysis"]["objects"] = ["bearing"]
        profile["analysis"]["bearing_options"]["envelope"].update(band_center_hz=700.0, band_width_hz=300.0)
        return profile

    def test_two_yaml_sources_change_actual_filter_bands_and_threshold_decisions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, center, peak_snr in (("low", 700, 0), ("high", 1100, 1e12)):
                (root / f"{name}.yaml").write_text(
                    f"extends: {DEFAULT_CONFIG_DIR.as_posix()}/common.yaml\nid: {name}\n"
                    "sampling: {preprocess: false}\n"
                    "mechanics: {bearing_geometry: {n: 8, d: 6, D: 25.26, alpha: 0}}\n"
                    "analysis:\n  objects: [bearing]\n  bearing_options:\n"
                    f"    envelope: {{band_center_hz: {center}, band_width_hz: 300}}\n"
                    f"  bearing_thresholds: {{peak_snr: {peak_snr}}}\n", encoding="utf-8"
                )
            results = [DiagnosisEngine(dataset_profile=root / f"{name}.yaml").analyze_bearing(self.signal, self.fs, rot_freq=30) for name in ("low", "high")]
        self.assertEqual(results[0]["band"]["center_hz"], 700.0)
        self.assertEqual(results[1]["band"]["center_hz"], 1100.0)
        self.assertTrue(results[0]["evaluation"]["indicators"]["envelope_peak_snr_stat"]["significant"])
        self.assertFalse(results[1]["evaluation"]["indicators"]["envelope_peak_snr_stat"]["significant"])
        self.assertFalse(np.allclose(results[0]["spectrum"]["amplitude"], results[1]["spectrum"]["amplitude"]))

    def test_device_geometry_and_explicit_algorithm_options_override_source(self):
        engine = DiagnosisEngine(
            dataset_profile=self.source(), bearing_params={"n": 10, "D": None},
            bearing_options={"band_center_hz": 1100.0, "band_width_hz": 400.0},
        )
        result = engine.analyze_bearing(self.signal, self.fs, rot_freq=30)
        self.assertEqual(engine.bearing_params["n"], 10)
        self.assertEqual(engine.bearing_params["D"], 25.26)
        self.assertEqual(result["band"]["low_hz"], 900.0)
        self.assertEqual(result["band"]["high_hz"], 1300.0)
        self.assertEqual(engine.profile["analysis"]["bearing_options"]["envelope"]["band_center_hz"], 700.0)

    def test_cqu_channel_three_uses_its_own_mechanics_and_calibration(self):
        engine = DiagnosisEngine(dataset_profile="cqu", diagnosis_key=DiagnosisKey("D", 1, 3, "none"))
        self.assertEqual(engine.bearing_method.value, "dwt")
        self.assertEqual(engine.gear_method.value, "advanced")
        self.assertEqual(engine.bearing_params["D"], 25.26)
        self.assertEqual(engine.bearing_params["reference_speed_ratio"], 2.0)
        self.assertEqual(engine.gear_teeth["input"], 40)
        self.assertEqual(engine.gear_teeth["output"], 80)
        self.assertEqual(engine.gear_teeth["calibration_profile"], "cqu_ch3")
        self.assertTrue(Path(engine.gear_teeth["calibration_artifact"]).is_absolute())

    def test_cqu_runtime_methods_preserve_all_frozen_channel_selections(self):
        from app.services.diagnosis.calibration import calibrated_default_method

        for channel in range(1, 5):
            engine = DiagnosisEngine(dataset_profile="cqu", diagnosis_key=DiagnosisKey("D", 1, channel, "none"))
            self.assertEqual(engine.bearing_method.value, calibrated_default_method(engine.bearing_params, "bearing"))
            self.assertEqual(engine.gear_method.value, calibrated_default_method(engine.gear_teeth, "gear"))

    def test_non_cqu_source_clears_stale_cqu_calibration_without_loading_artifact(self):
        stale = {"calibration_profile": "cqu_ch1", "calibration_artifact": "missing-cqu.json", "record_calibration_profile": "cqu_gear"}
        _, bearing, gear = resolve_configuration("hust_gearbox", stale, stale)
        with patch("app.services.diagnosis.calibration.calibration_document", side_effect=AssertionError("跨来源读取校准")):
            self.assertIsNone(calibration_rule(bearing, "bearing", "envelope"))
            self.assertIsNone(calibration_rule(gear, "gear", "standard"))
        for parameters in (bearing, gear):
            self.assertNotIn("calibration_profile", parameters)
            self.assertNotIn("calibration_artifact", parameters)
            self.assertNotIn("record_calibration_profile", parameters)

    def test_detrend_request_retains_source_and_keeps_calibration_disabled(self):
        original = {"diagnosis_profile": "cqu", "calibration_profile": "cqu_ch3"}
        request = calibration_parameters_for_request(original, detrend=True)
        _, bearing, gear = resolve_configuration(None, request, request, channel=3)
        self.assertEqual(original["calibration_profile"], "cqu_ch3")
        self.assertEqual(bearing["diagnosis_profile"], "cqu")
        self.assertEqual(bearing["reference_speed_ratio"], 2.0)
        self.assertNotIn("calibration_profile", bearing)
        self.assertNotIn("calibration_profile", gear)
        self.assertTrue(bearing["calibration_disabled"])
        self.assertEqual(bearing["n"], 8)

    def test_runtime_uses_source_window_and_actual_record_sample_rate(self):
        profile = self.source()
        profile["sampling"].update(window_seconds=0.25, sample_rate_hz=12000)
        tail = np.full(len(self.signal), np.nan)
        result = run_research_ensemble(np.concatenate((self.signal[:1000], tail)), self.fs, dataset_profile=profile, rot_freq=30)
        self.assertEqual(result["time_features"], compute_time_features(self.signal[:1000]))
        self.assertEqual(result["configuration"]["sampling"]["actual_sample_rate_hz"], self.fs)
        self.assertEqual(result["configuration"]["sampling"]["sample_rate_hz"], 12000)
        self.assertEqual(set(result["bearing_results"]), {"none:envelope"})
        self.assertEqual(result["gear_results"], {})
        self.assertAlmostEqual(result["bearing"]["spectrum"]["frequency_hz"][1], 4.0)

    def test_channel_source_override_and_gear_only_source_are_inherited_consistently(self):
        from app.services.diagnosis.configuration import parameters_for_channel
        from app.services.diagnosis.gear.planetary import gear_config_for_channel

        raw = {"diagnosis_profile": "cqu", "2": {"diagnosis_profile": "hust_bearing"}}
        selected = parameters_for_channel(raw, 2)
        profile, bearing, _ = resolve_configuration(None, selected, channel=2)
        self.assertEqual(profile["id"], "hust_bearing")
        self.assertNotIn("calibration_profile", bearing)
        gear = gear_config_for_channel({"diagnosis_profile": "wt_planetary"}, 1)
        self.assertEqual(resolve_configuration(None, {}, gear)[0]["id"], "wt_planetary")

    def test_runtime_consumes_yaml_mckd_target_without_request_override(self):
        profile = self.source()
        profile["analysis"]["bearing_method"] = "mckd"
        profile["analysis"]["bearing_options"]["mckd"].update(target_fault="BPFO", max_iterations=1)
        result = run_research_ensemble(self.signal, self.fs, dataset_profile=profile, rot_freq=30)
        self.assertEqual(set(result["bearing_results"]), {"none:mckd"})
        self.assertEqual(result["bearing"]["method"], "mckd")

    def test_explicitly_unknown_contact_angle_cannot_become_zero_angle_geometry(self):
        profile = load_profile("ottawa")
        result = DiagnosisEngine(dataset_profile=profile).analyze_bearing(self.signal, self.fs, rot_freq=30)
        self.assertEqual(result["evaluation_status"], "indeterminate")
        self.assertEqual(result["diagnosis_conclusion"], "unknown")
        self.assertNotIn("band", result)


if __name__ == "__main__":
    unittest.main()
