"""Small external-photo benchmark and automatic detection integration run."""
import json
from pathlib import Path
import torch
from PIL import Image
from product_pipeline import analyze_image, analyze_objects, export_report, ROOT

torch.set_num_threads(4)
source = ROOT / "evaluation_photos"
out = ROOT / "outputs" / "external_photo_evaluation_v2"
out.mkdir(parents=True, exist_ok=True)
manifest=json.loads((source/"sources.json").read_text(encoding="utf-8"))
records, rows, failures=[],[],[]
for entry in manifest:
    path=source/entry["file"]
    try:
        if entry["expected_class"]:
            record=analyze_image(path)
            correct=record["Predicted class"] == entry["expected_class"]
            record.update({"Expected class":entry["expected_class"],"Correct":correct, "Evaluation source":entry["source"]})
            records.append(record)
            rows.append({"file":entry["file"],"expected":entry["expected_class"],"prediction":record["Predicted class"],"score":record["CLIP score"],"correct":correct})
            print(rows[-1],flush=True)
        detected=analyze_objects(path,output_dir=out/"annotated")
        export_report(detected,out/(path.stem+".xlsx"))
        print(f"DETECTIONS {path.name}: {len(detected)}",flush=True)
    except Exception as error:
        failures.append({"file":entry["file"],"error":str(error)})
        print("FAILED",path.name,str(error),flush=True)
if records:
    export_report(records,out/"photo_classification.xlsx")
result={"scope":"Fixed new-to-project Wikimedia photo set; whole-image labels fixed before classification; detection outputs used for development checks. Web photos may occur in model pretraining. Small convenience sample.",
        "classification_samples":len(rows),"correct":sum(row["correct"] for row in rows),
        "classification_accuracy":sum(row["correct"] for row in rows)/max(len(rows),1),
        "classification_results":rows,"errors":failures,
        "detection_evaluation":"Integration outputs only; bounding boxes require separate human annotations for precision/recall."}
(out/"results.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
print(json.dumps(result,indent=2),flush=True)
