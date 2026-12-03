"""Reproducible local evaluation of the supplied image set and Dataset B."""
import gc
import json
from pathlib import Path

import joblib
import numpy as np
import torch
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score
from openpyxl import load_workbook

from product_pipeline import ROOT, REPORT_COLUMNS, analyze_image, export_report

torch.set_num_threads(4)
out = ROOT / "outputs" / "verified_run"
out.mkdir(parents=True, exist_ok=True)
records = []
for path in sorted((ROOT / "live_detection_images").glob("*.png")):
    record = analyze_image(path)
    expected = "Hexagonal nut" if "nut" in path.stem else "Bushing" if "bush" in path.stem else "Clamp"
    record["Expected label"] = expected
    record["Correct"] = record["Predicted class"] == expected
    records.append(record)
    print(path.name, record["Predicted class"], record["Correct"], flush=True)
report = export_report(records, out / "sample_image_report.xlsx")
book = load_workbook(report, read_only=True)
assert book.sheetnames == ["Product_Classification"]
assert [cell.value for cell in list(book.active.rows)[0]] == REPORT_COLUMNS
assert book.active.max_row == len(records) + 1
book.close()
summary = {
    "images": len(records), "correct": sum(r["Correct"] for r in records),
    "sample_accuracy": sum(r["Correct"] for r in records) / len(records),
    "image_evaluation_scope": "Previously selected local demonstration images: one photo crop and nine CAD renders. Not an independent photo benchmark.",
    "report_round_trip": "Passed; 10 rows, one Product_Classification sheet, no prohibited schema fields.",
}
# Release CLIP before loading the geometry checkpoint.
from photo_classifier import load_model
load_model.cache_clear()
gc.collect()
data = joblib.load(ROOT / "trained_models" / "purdue_b_test_features.joblib")
model = joblib.load(ROOT / "trained_models" / "purdue_b_extra_trees_validation.joblib")
model.n_jobs = 1
pred = model.predict(data["X"])
summary["dataset_b_heldout"] = {
    "checkpoint": "purdue_b_extra_trees_validation.joblib",
    "samples": len(data["y"]), "classes": len(np.unique(data["y"])),
    "accuracy": accuracy_score(data["y"], pred),
    "balanced_accuracy": balanced_accuracy_score(data["y"], pred),
    "macro_f1": f1_score(data["y"], pred, average="macro", zero_division=0),
    "scope": "Existing validation checkpoint evaluated on existing held-out feature cache; no retraining. Dataset provenance/split disjointness not independently audited.",
}
(out / "evaluation.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps(summary, indent=2), flush=True)
