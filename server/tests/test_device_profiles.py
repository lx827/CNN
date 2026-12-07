"""隔离 SQLite 上验证来源选择持久化、配置隔离与诊断缓存失效。"""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.api.devices.config import router
from app.api.data_view.bearing_options import get_bearing_options
from app.api.data_view.channel_parameters import bearing_config_for_channel, calibration_parameters_for_request
from app.database import Base, get_db
from app.models import Device, Diagnosis, SensorData, Alarm


class DeviceProfileTests(unittest.TestCase):
    def test_http_selection_isolated_and_invalidates_only_changed_device(self):
        engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        app = FastAPI()
        app.include_router(router, prefix='/api/devices')
        @app.get('/bearing-options')
        def explicit_options(options=Depends(get_bearing_options)):
            return options
        def database():
            with Session(engine) as session:
                yield session
        app.dependency_overrides[get_db] = database
        with Session(engine) as db:
            db.add_all([
                Device(device_id='A', sample_rate=48000, bearing_params={'diagnosis_profile': 'cqu', '1': {'n': 8}}),
                Device(device_id='B', bearing_params={}),
                Diagnosis(device_id='A', batch_index=1, channel=1),
                Diagnosis(device_id='B', batch_index=1, channel=1),
                SensorData(device_id='A', batch_index=1, channel=1, sample_rate=48000, data=[1, 2]),
                Alarm(device_id='A', batch_index=1, title='历史告警'),
            ])
            db.commit()
        client = TestClient(app)
        self.assertEqual(client.get('/bearing-options').json(), {})
        self.assertEqual(client.get('/bearing-options', params={'comb_is_stable': 'false', 'target_fault': 'BPFO'}).json(), {'comb_is_stable': False, 'target_fault': 'BPFO'})
        profiles = client.get('/api/devices/diagnosis-profiles')
        self.assertEqual(profiles.status_code, 200, profiles.text)
        self.assertIn('ottawa', [item['id'] for item in profiles.json()['data']])
        unchanged = client.put('/api/devices/A/config', json={'bearing_params': {'diagnosis_profile': 'cqu', '1': {'n': 8}}})
        self.assertFalse(unchanged.json()['data']['requires_reanalysis'])
        bad = client.put('/api/devices/A/config', json={'bearing_params': {'diagnosis_profile': 'missing-source'}})
        self.assertEqual(bad.status_code, 422)
        changed = client.put('/api/devices/A/config', json={'bearing_params': {'diagnosis_profile': 'ottawa', '1': {'reference_axis': 'input'}}})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()['data']['diagnosis_cache_cleared'], 1)
        result = client.get('/api/devices/A/config').json()['data']
        self.assertEqual(result['bearing_params']['diagnosis_profile'], 'ottawa')
        self.assertEqual(result['resolved_diagnosis_profile']['id'], 'ottawa')
        self.assertEqual(result['sample_rate'], 48000)
        self.assertEqual(result['channel_ids'], [1])
        self.assertEqual(len(result['resolved_channels']), 1)
        self.assertIsNone(result['resolved_channels']['1']['bearing_params']['alpha'])
        with Session(engine) as db:
            self.assertEqual(db.query(Diagnosis).filter_by(device_id='A').count(), 0)
            self.assertEqual(db.query(Diagnosis).filter_by(device_id='B').count(), 1)
            self.assertEqual(db.query(SensorData).count(), 1)
            self.assertEqual(db.query(Alarm).count(), 1)
            self.assertIsNone(db.query(Device).filter_by(device_id='A').one().health_score)
        engine.dispose()

    def test_config_readback_resolves_four_cqu_channels_and_gear_only_source(self):
        engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        app = FastAPI()
        app.include_router(router, prefix='/api/devices')
        def database():
            with Session(engine) as session:
                yield session
        app.dependency_overrides[get_db] = database
        with Session(engine) as db:
            db.add(Device(device_id='CQU', channel_count=4, sample_rate=10000,
                          gear_teeth={'diagnosis_profile': 'cqu'}, bearing_params={}))
            db.add(Device(device_id='SPARSE', channel_count=1, sample_rate=10000,
                          channel_names={'4': '测点6-4'}, bearing_params={'diagnosis_profile': 'cqu'}))
            db.add(SensorData(device_id='SPARSE', batch_index=101, channel=4, sample_rate=10000, data=[1, 2]))
            db.commit()
        with TestClient(app) as client:
            response = client.get('/api/devices/CQU/config')
            self.assertEqual(response.status_code, 200, response.text)
            config = response.json()['data']
            sparse = client.get('/api/devices/SPARSE/config').json()['data']
        self.assertEqual(config['resolved_diagnosis_profile']['id'], 'cqu')
        self.assertEqual(set(config['resolved_channels']), {'1', '2', '3', '4'})
        self.assertEqual(sparse['channel_ids'], [4])
        self.assertEqual(set(sparse['resolved_channels']), {'4'})
        self.assertEqual(sparse['resolved_channels']['4']['gear_teeth']['input'], 40)
        for channel, ratio, teeth in [('1', 1, 80), ('2', 1, 80), ('3', 2, 40), ('4', 2, 40)]:
            resolved = config['resolved_channels'][channel]
            self.assertEqual(resolved['bearing_params']['D'], 25.26)
            self.assertEqual(resolved['bearing_params']['reference_speed_ratio'], ratio)
            self.assertEqual(resolved['gear_teeth']['input'], teeth)
        engine.dispose()

    def test_channel_inherits_selected_source_and_detrend_disables_profile_calibration(self):
        config = {'diagnosis_profile': 'cqu', '1': {'n': 8}, '2': {'diagnosis_profile': 'ottawa'}}
        self.assertEqual(bearing_config_for_channel(config, 1), {'diagnosis_profile': 'cqu', 'n': 8})
        self.assertEqual(bearing_config_for_channel(config, 2), {'diagnosis_profile': 'ottawa'})
        request = calibration_parameters_for_request({'diagnosis_profile': 'cqu', 'calibration_profile': 'old'}, True)
        self.assertTrue(request['calibration_disabled'])
        self.assertNotIn('calibration_profile', request)


if __name__ == '__main__':
    unittest.main(verbosity=2)
