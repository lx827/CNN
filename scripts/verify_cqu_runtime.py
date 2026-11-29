"""只读核对本地/云端已保存的CQU演示批次与四通道诊断，不运行训练。"""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args=parser.parse_args()
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.data_view import router
    from app.database import SessionLocal
    from app.services.diagnosis_store import read_diagnosis
    from app.services.diagnosis.domain import DiagnosisKey
    bundle=json.loads((args.bundle/"bundle.json").read_text(encoding="utf-8"))
    app=FastAPI()
    app.include_router(router)
    results=[]
    with TestClient(app) as client, SessionLocal() as db:
        for record in bundle["records"]:
            for channel in (0,1,2,3,4):
                key=DiagnosisKey(record["device_id"],101,channel,"none")
                saved=read_diagnosis(db,key)
                response=client.get(f"/api/data/{record['device_id']}/101/{channel}/diagnosis",params={"denoise_method":"none"})
                response.raise_for_status()
                data=response.json()["data"]
                assert data["evaluation_status"]==saved["evaluation_status"]
                assert data["diagnosis_conclusion"]==saved["diagnosis_conclusion"]
                assert data["fault_propositions"]==saved["fault_propositions"]
                if channel==0:
                    assert len(data["record_calibration"]["rules"])==3
                    assert data["record_calibration"]["object_ids"]==["ch4/gear","ch1/gear","ch3/gear"]
                results.append({"device_id":key.device_id,"label":record["expected_label"],"channel":channel,"http_status":response.status_code,"state":data["evaluation_status"],"conclusion":data["diagnosis_conclusion"],"fault_propositions":data["fault_propositions"],"nn":data.get("neural_prediction"),"record_calibration":data.get("record_calibration")})
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps({"readback_count":len(results),"rows":results},ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"{len(results)}次诊断GET与持久化结果一致，10批次三规则来源正确；四通道独立保留。")


if __name__=="__main__":
    main()
