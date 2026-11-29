"""只读核对本地/云端已保存的CQU演示批次与四通道诊断，不运行训练。"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from experiment_config import load_experiment, resolution, limited, require_cqu


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=ROOT/"configs/experiments/closeout_demo.yaml")
    parser.add_argument("--dataset-profile")
    parser.add_argument("--limit", type=int)
    args=parser.parse_args()
    cfg=load_experiment(args.config, args.dataset_profile)
    require_cqu(cfg)
    if args.limit is not None:
        cfg["limit_records"] = args.limit
    batch=cfg["demo_batch_index"]
    denoise=cfg["_resolved_profile"]["analysis"]["denoise_method"]
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.data_view import router
    from app.database import SessionLocal
    from app.services.diagnosis_store import read_diagnosis
    from app.services.diagnosis.domain import DiagnosisKey
    from app.models import Device
    bundle=json.loads((args.bundle/"bundle.json").read_text(encoding="utf-8"))
    app=FastAPI()
    app.include_router(router)
    results=[]
    with TestClient(app) as client, SessionLocal() as db:
        for record in limited(bundle["records"], cfg):
            device = db.query(Device).filter(Device.device_id == record["device_id"]).one()
            if device.bearing_params.get("diagnosis_profile") != cfg["dataset_profile"]:
                raise ValueError(f"{record['device_id']}保存的来源profile与所选YAML不一致")
            for channel in cfg["verify"]["channels"]:
                key=DiagnosisKey(record["device_id"],batch,channel,denoise)
                saved=read_diagnosis(db,key)
                response=client.get(f"/api/data/{record['device_id']}/{batch}/{channel}/diagnosis",params={"denoise_method":denoise})
                response.raise_for_status()
                data=response.json()["data"]
                assert data["evaluation_status"]==saved["evaluation_status"]
                assert data["diagnosis_conclusion"]==saved["diagnosis_conclusion"]
                assert data["fault_propositions"]==saved["fault_propositions"]
                if channel==0:
                    assert len(data["record_calibration"]["rules"])==cfg["verify"]["expected_rule_count"]
                    assert data["record_calibration"]["object_ids"]==cfg["verify"]["expected_object_ids"]
                results.append({"device_id":key.device_id,"label":record["expected_label"],"channel":channel,"http_status":response.status_code,"state":data["evaluation_status"],"conclusion":data["diagnosis_conclusion"],"fault_propositions":data["fault_propositions"],"nn":data.get("neural_prediction"),"record_calibration":data.get("record_calibration")})
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps({"configuration":resolution(cfg),"readback_count":len(results),"rows":results},ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"{len(results)}次诊断GET与持久化结果一致，记录规则数量及来源符合所选YAML配置。")


if __name__=="__main__":
    main()
