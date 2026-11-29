"""固定现场阈值后独立评估CQU编号3，不改变规则或重新选择参数。"""

import argparse
import json
from pathlib import Path

from calibrate_cqu import ROOT, binary_metrics, extract

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--manifest", type=Path, required=True)
parser.add_argument(
    "--profile",
    type=Path,
    default=ROOT / "server/models/o9_cqu/traditional_calibration.json",
)
args = parser.parse_args()
profile = json.loads(args.profile.read_text(encoding="utf-8"))
manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
rows = extract(manifest, profile["config"], splits=("test",))
summary = {}
for channel in profile["config"]["channels"]:
    selected = [row for row in rows if row["channel"] == channel]
    result = {}
    for obj in ("bearing", "gear"):
        rule = profile["profiles"][f"cqu_ch{channel}"][obj]
        values = [row[obj][rule["metric"]][rule["field"]] for row in selected]
        truth = [
            row["label"].startswith("Bearing_" if obj == "bearing" else "Gear_")
            for row in selected
        ]
        predicted = [
            v > rule["threshold"]
            if rule["direction"] == "above"
            else v < rule["threshold"]
            for v in values
        ]
        result[obj] = binary_metrics(truth, predicted)
    summary[channel] = result
output = ROOT / "server/tests/output/cqu_traditional_test.json"
output.write_text(
    json.dumps(
        {
            "protocol": "rules frozen before reading repeat3; no test tuning",
            "by_channel": summary,
        },
        ensure_ascii=False,
        indent=2,
    ),
    encoding="utf-8",
)
print(json.dumps(summary, ensure_ascii=False, indent=2))
