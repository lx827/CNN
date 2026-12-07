"""研究端执行范围、真实参考转速与独立神经入口的 HTTP 回归。"""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.data_view import router
from app.api.data_view.channel_parameters import speed_parameters_for_channel
from app.core.diagnosis_profiles import load_profile
from app.database import Base, get_db
from app.models import Device, Diagnosis, SensorData
from app.services.diagnosis import DiagnosisEngine
from app.services.diagnosis.ensemble import _profile_config


class ResearchRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine)
        self.app = FastAPI()
        self.app.include_router(router)

        def database():
            with self.factory() as session:
                yield session

        self.app.dependency_overrides[get_db] = database
        self.rate = 4096
        time = np.arange(self.rate * 6) / self.rate
        signal = np.sin(2 * np.pi * 20 * time) + 0.5 * np.sin(2 * np.pi * 800 * time)
        path = Path(self.directory.name) / "counts.bin"
        np.tile((signal * 10000).astype("<i4")[:, None], (1, 4)).tofile(path)
        self.source = {"kind": "dc24_counts", "path": str(path), "start_sample": 0, "end_sample": len(signal), "motor_rpm": 600, "channel_layout": [1, 2, 3, 4]}
        with self.factory() as session:
            session.add(Device(device_id="RUNTIME", channel_count=4, bearing_params={"diagnosis_profile": "cqu"}))
            session.add(SensorData(device_id="RUNTIME", batch_index=101, channel=3, sample_rate=self.rate, data=self.source))
            session.add(Diagnosis(device_id="RUNTIME", batch_index=101, channel=0, denoise_method="none", rot_freq=10, order_analysis={}))
            session.commit()

    def tearDown(self):
        self.engine.dispose()
        self.directory.cleanup()

    def test_all_methods_uses_only_selected_denoise(self):
        profile = load_profile("cqu")
        for selected in ("none", "wavelet", "ceemdan"):
            for scope in ("balanced", "exhaustive"):
                config = _profile_config(scope, selected, profile)
                self.assertEqual(config["denoise"], [selected])
        exhaustive = _profile_config("exhaustive", "none", profile)
        self.assertEqual(len(exhaustive["bearing"]), 13)
        self.assertEqual(len(exhaustive["gear"]), 2)

    def test_reference_speed_is_converted_once_and_explicit_shaft_speed_wins(self):
        record = SimpleNamespace(data={"motor_rpm": 600})
        device = SimpleNamespace(bearing_params={"diagnosis_profile": "cqu"}, gear_teeth={})
        for channel, expected in ((1, 10), (2, 10), (3, 20), (4, 20)):
            frequency, evidence = speed_parameters_for_channel(record, device, channel)
            self.assertEqual(frequency, expected)
            self.assertEqual(evidence["source"], "record_motor_rpm")
        self.assertEqual(speed_parameters_for_channel(record, device, 3, shaft_frequency=7)[0], 7)
        self.assertEqual(speed_parameters_for_channel(record, device, 3, reference_frequency=7)[0], 14)
        with self.assertRaises(ValueError):
            speed_parameters_for_channel(record, device, 3, shaft_frequency=7, reference_frequency=7)

    def test_order_uses_record_speed_and_keeps_batch_reference_axis(self):
        with TestClient(self.app) as client:
            response = client.get("/api/data/RUNTIME/101/3/order")
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()["data"]
            self.assertEqual(data["rot_freq"], 20)
            self.assertEqual(data["reference_rot_freq_hz"], 10)
            self.assertEqual(data["speed_reference"]["source"], "record_motor_rpm")
            orders = np.asarray(data["orders"])
            spectrum = np.asarray(data["spectrum"])
            # 线性等角插值在800Hz/4096Hz处衰减，独立预期为sinc²频响。
            self.assertTrue(np.isclose(spectrum[np.argmin(abs(orders - 40))], 5000 * np.sinc(800 / self.rate) ** 2, rtol=0.05))
        with self.factory() as session:
            self.assertEqual(session.query(Diagnosis).filter(Diagnosis.channel == 0).one().rot_freq, 10)

    def test_neural_runs_full_selected_channel_and_rejects_changed_preprocessing(self):
        def predict(channels, sample_rate, summary):
            self.assertEqual(list(channels), ["ch3"])
            self.assertEqual(summary, "ch3")
            self.assertEqual(len(channels["ch3"]), self.rate * 6)
            self.assertEqual(sample_rate, self.rate)
            local = {"evaluation_status": "evaluated", "prediction": "Normal", "prediction_zh": "正常", "window_count": 12}
            return {**local, "channels": {"ch3": local}}

        with TestClient(self.app) as client, patch("app.services.nn_predictor.predict", side_effect=predict) as inference:
            response = client.get("/api/data/RUNTIME/101/3/method-analysis", params={"method": "neural"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["data"]["channel_prediction"]["prediction"], "Normal")
            inference.assert_called_once()
            invalid = client.get("/api/data/RUNTIME/101/3/method-analysis", params={"method": "neural", "denoise": "wavelet"})
            self.assertEqual(invalid.status_code, 400)

    def test_estimated_speed_does_not_become_a_known_batch_reference(self):
        with self.factory() as session:
            record = session.query(SensorData).one()
            record.data = {key: value for key, value in record.data.items() if key != "motor_rpm"}
            session.query(Device).one().bearing_params = {"n": 8, "d": 6, "D": 25.26, "alpha": 0}
            session.query(Diagnosis).filter(Diagnosis.channel == 0).one().rot_freq = 777
            session.commit()
        with TestClient(self.app) as client:
            response = client.get("/api/data/RUNTIME/101/3/order", params={"freq_min": 15, "freq_max": 25})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["data"]["speed_reference"]["source"], "signal_estimation")
        with self.factory() as session:
            self.assertEqual(session.query(Diagnosis).filter(Diagnosis.channel == 0).one().rot_freq, 777)

    def test_cqu_without_reference_speed_requests_explicit_input(self):
        with self.factory() as session:
            record = session.query(SensorData).one()
            record.data = {key: value for key, value in record.data.items() if key != "motor_rpm"}
            session.commit()
        with TestClient(self.app) as client:
            for suffix in ("order", "envelope", "gear", "full-analysis", "research-analysis", "method-analysis?method=envelope"):
                response = client.get(f"/api/data/RUNTIME/101/3/{suffix}")
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIn("电机参考转速", response.json()["detail"])
        result = DiagnosisEngine(bearing_params={"diagnosis_profile": "cqu"}).analyze_comprehensive(np.ones(4096), 4096)
        self.assertEqual(result["diagnosis_conclusion"], "unknown")
        self.assertIsNone(result["health_score"])
        self.assertEqual(result["bearing"]["reason"], "reference_speed_required_for_selected_source")

    def test_skipped_object_is_not_reintroduced_by_source_profile(self):
        engine = DiagnosisEngine(bearing_params={"diagnosis_profile": "cqu"})
        result = engine.analyze_all_methods(np.zeros(2048), 4096, 20, skip_bearing=True)
        self.assertEqual(result["bearing_results"], {})
        self.assertEqual(len(result["gear_results"]), 2)


if __name__ == "__main__":
    unittest.main()
