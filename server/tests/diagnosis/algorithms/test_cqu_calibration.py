"""现场规则接线回归：统计项可评估、方法隔离、OR缺项不伪装阴性。"""
import unittest
from unittest.mock import patch

import numpy as np

from app.services.diagnosis import calibration
from app.services.diagnosis.adapters import adapt_method_result
from app.services.diagnosis.domain import DiagnosisKey


class CQUCalibrationTest(unittest.TestCase):
    def setUp(self):
        self.rule = {"method": "envelope", "metric": "high_freq_ratio_stat", "field": "value", "direction": "above", "threshold": .24}
        self.parameters = {"calibration_profile": "cqu_ch3"}
        self.document = {"profiles": {"cqu_ch3": {"bearing": self.rule}}}

    def raw(self, value=.3):
        return {"method": "envelope", "evaluation": {"status": "evaluated", "indicators": {"high_freq_ratio_stat": {"value": value, "significant": False}}}}

    def test_finite_statistical_metric_produces_real_bearing_evidence(self):
        with patch.object(calibration, "calibration_document", return_value=self.document):
            raw = calibration.apply_calibration(self.raw(), self.parameters, "bearing")
        result = adapt_method_result(raw, key=DiagnosisKey("cqu", 101, 3, "none"), object_id="bearing", method="envelope", signal=np.array([1., -1.]), physical_parameters=True)
        self.assertEqual(result["evaluation_status"], "evaluated")
        self.assertEqual(result["diagnosis_conclusion"], "warning")
        self.assertIn("bearing_anomaly", result["fault_propositions"])
        self.assertFalse(result["calibration"]["original_indicators"]["high_freq_ratio_stat"]["significant"])
        decision = result["evaluation"]["indicators"]["calibrated_bearing"]["rule_evaluations"][0]
        self.assertEqual(decision["metric"], "high_freq_ratio_stat")
        self.assertEqual(decision["threshold"], .24)
        self.assertEqual(decision["direction"], "above")
        self.assertEqual(decision["value"], .3)

    def test_another_method_or_denoise_keeps_its_own_evaluation(self):
        with patch.object(calibration, "calibration_document", return_value=self.document):
            raw = self.raw()
            raw["method"] = "wp"
            self.assertIs(calibration.apply_calibration(raw, self.parameters, "bearing"), raw)
            self.assertNotIn("calibration", raw)
            raw = self.raw()
            self.assertIs(calibration.apply_calibration(raw, self.parameters, "bearing", "wavelet"), raw)
            self.assertNotIn("calibration", raw)

    def test_unknown_rule_is_not_an_or_negative(self):
        self.rule["additional_rules"] = [{**self.rule, "metric": "BPFI"}]
        raw = self.raw(.1)
        raw["evaluation"]["indicators"]["BPFI"] = {"status": "not_evaluable", "evaluable": False, "value": None}
        with patch.object(calibration, "calibration_document", return_value=self.document):
            result = calibration.apply_calibration(raw, self.parameters, "bearing")
        self.assertEqual(result["evaluation"]["status"], "indeterminate")
        self.assertIsNone(result["evaluation"]["indicators"]["calibrated_bearing"]["warning"])

    def test_frozen_mechanical_scope_preserves_matching_parameters(self):
        self.document["config"] = {
            "bearing_geometry": {"n": 8, "d": 6., "D": 25.26, "alpha": 0.},
            "channels": {"3": {"reference_speed_ratio": 2., "input": 40, "output": 80}},
        }
        parameters = {**self.parameters, **self.document["config"]["bearing_geometry"],
                      "reference_speed_ratio": 2.}
        with patch.object(calibration, "calibration_document", return_value=self.document):
            result = calibration.apply_calibration(self.raw(), parameters, "bearing", channel=3)
        self.assertTrue(result["calibration"]["applied"])
        self.assertTrue(result["evaluation"]["indicators"]["calibrated_bearing"]["warning"])

    def test_geometry_axis_ratio_and_gear_overrides_cannot_reuse_frozen_thresholds(self):
        frozen = {
            "bearing_geometry": {"n": 8, "d": 6., "D": 25.26, "alpha": 0.},
            "channels": {"3": {"reference_speed_ratio": 2., "input": 40, "output": 80}},
        }
        self.document["config"] = frozen
        self.document["profiles"]["cqu_ch3"]["gear"] = self.rule
        bearing = {**self.parameters, **frozen["bearing_geometry"], "reference_speed_ratio": 2.}
        gear = {**self.parameters, **frozen["channels"]["3"]}
        cases = [
            ("bearing", {**bearing, "D": 30.}, "D"),
            ("bearing", {**bearing, "reference_speed_ratio": 1.}, "reference_speed_ratio"),
            ("gear", {**gear, "input": 80}, "input"),
        ]
        for object_id, parameters, changed in cases:
            with self.subTest(object_id=object_id, changed=changed):
                with patch.object(calibration, "calibration_document", return_value=self.document):
                    raw = calibration.apply_calibration(self.raw(), parameters, object_id, channel=3)
                self.assertIn(changed, raw["calibration_not_applied"]["mismatches"])
                self.assertEqual(raw["calibration_not_applied"]["reason"], "mechanical_scope_mismatch")
                result = adapt_method_result(raw, key=DiagnosisKey("cqu", 101, 3, "none"),
                    object_id=object_id, method="envelope", signal=np.array([1., -1.]), physical_parameters=True)
                self.assertEqual(result["diagnosis_conclusion"], "unknown")
                self.assertIsNone(result["health_score"])
                self.assertEqual(result["reason"], "calibration_mechanical_scope_mismatch")


if __name__ == "__main__":
    unittest.main()
