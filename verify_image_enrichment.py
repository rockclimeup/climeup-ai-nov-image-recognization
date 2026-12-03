"""Real detector/classifier/OCR/material-rule/Excel integration verification."""
import json
from pathlib import Path
import torch
from openpyxl import load_workbook

from product_pipeline import ROOT, REPORT_COLUMNS, NoDetectionsError, analyze_image, analyze_objects, export_report

torch.set_num_threads(4)
folder=ROOT/"outputs"/"compact_report_update"/"material_marking"
folder.mkdir(exist_ok=True)
photo=ROOT/"outputs"/"image_enrichment_verification"/"photos"/"a2_marked_bolt.jpeg"
try:
    records=analyze_objects(photo,threshold=0.3,output_dir=folder/"raw_detected")
except NoDetectionsError:
    record=analyze_image(photo)
    record["Detector"]="Whole-image fallback"
    record["Recognition status"]="No objects detected; whole-image candidate requires review"
    from image_enrichment import apply_evidence
    apply_evidence(record,record["Image evidence"])
    records=[record]
report=export_report(records,folder/"real_marked_bolt_report.xlsx")
book=load_workbook(report)
assert book.sheetnames==["Product_Classification"]
assert book.active.max_column==8
assert [cell.value for cell in book.active[1]]==REPORT_COLUMNS
rows=list(book.active.values)[1:]
automatic_material_candidate = any("A2-group" in str(row[4]) for row in rows)
assert all("GST: Pending verification" in row[5] for row in rows)
assert all(record["Reviewer confirmed HSN"]=="" for record in records)
result={
    "report":str(report),
    "source_photo":"https://tomitarashi.com/a2-70bolt-hontai.html",
    "records":[{key:record.get(key) for key in [
        "Predicted class","Visible Markings","Product Subtype","Raw Material","Raw Material Assumption",
        "Likely Application","Manufacturing Route","Heat / Surface Treatment",
        "Standard / Part Number","Report annotated image"
    ]} for record in records],
    "exact_8_column_schema":True,"gst_not_invented":True,
    "material_scope":"Marking-based candidate, not chemical composition verification.",
    "automatic_material_candidate_check":automatic_material_candidate,
    "automatic_material_check_status":"PASS" if automatic_material_candidate else "FAIL: detected crops did not yield a reliable A2 candidate; unknown retained",
}
book.close()
whole=analyze_image(photo)
result["whole_image_material_check"]={key:whole.get(key) for key in ["Predicted class","Visible Markings","Raw Material","Raw Material Assumption","Recognition status"]}
result["ocr_crop_evidence"]=[record.get("Image evidence",{}).get("markings",[]) for record in records]
result["licence_scope"]="Existing supplier copyright photograph used for local functional testing only; not part of licensed public test/reference data."
(folder/"integration_results.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
print(json.dumps(result,indent=2),flush=True)
raise SystemExit(0 if automatic_material_candidate else 1)
