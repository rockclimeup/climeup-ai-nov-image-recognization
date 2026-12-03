"""Frozen human-labelled photo evaluation; separates crop and end-to-end results.

Run only after public_photo_data/labels.json has been reviewed and frozen.
No reference updates or threshold tuning occurs here. Every inference failure
counts as a miss/incorrect prediction, with denominators retained.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from time import perf_counter
import torch
from PIL import Image, ImageOps
from component_taxonomy import family_of, UNKNOWN
from photo_classifier import predict_photo
from object_detector import detect_objects, intersection_over_union

ROOT = Path(__file__).resolve().parent

def match_boxes(expected, detections, threshold=0.5):
    """One-to-one maximum-IoU greedy matching, class agnostic, IoU >= 0.5."""
    candidates = sorted([(intersection_over_union(obj["box"], det["box"]), i, j)
                         for i,obj in enumerate(expected) for j,det in enumerate(detections)], reverse=True)
    matches, used_expected, used_detected = [], set(), set()
    for overlap,i,j in candidates:
        if overlap >= threshold and i not in used_expected and j not in used_detected:
            matches.append((i,j,overlap)); used_expected.add(i); used_detected.add(j)
    return matches

def calculate_metrics(samples):
    tp=sum(len(row["matches"]) for row in samples)
    expected=sum(len(row["objects"]) for row in samples)
    detected=sum(len(row["detections"]) for row in samples)
    pairs=[(obj.get("family", family_of(obj["label"])), family_of(pred)) for row in samples for obj,pred in zip(row["objects"],row["crop_predictions"])]
    confusion=defaultdict(Counter)
    for actual,predicted in pairs: confusion[actual][predicted]+=1
    families=sorted({a for a,b in pairs})
    per_family={}
    for family in families:
        correct=sum(a==family and b==family for a,b in pairs)
        count=sum(a==family for a,b in pairs); predicted=sum(b==family for a,b in pairs)
        precision=correct/predicted if predicted else 0; recall=correct/count if count else 0
        per_family[family]={"support":count,"precision":precision,"recall":recall,"f1":2*precision*recall/(precision+recall) if precision+recall else 0}
    subtype_pairs=[(obj["label"],pred) for row in samples for obj,pred in zip(row["objects"],row["crop_predictions"]) if obj.get("type_verified")]
    end_correct=sum(row["objects"][i].get("family", family_of(row["objects"][i]["label"]))==family_of(row["detection_predictions"][j]) for row in samples for i,j,_ in row["matches"])
    return {"images":len(samples),"ground_truth_objects":expected,"families":families,
        "family_crop_accuracy":sum(a==b for a,b in pairs)/len(pairs) if pairs else None,
        "product_type_crop_accuracy":sum(a==b for a,b in subtype_pairs)/len(subtype_pairs) if subtype_pairs else None,
        "product_type_denominator":len(subtype_pairs),
        "fine_subtype_accuracy":None,"fine_subtype_status":"Not evaluated: fine subtype ground truth insufficient",
        "detection_true_positives":tp,"false_positives":detected-tp,"false_negatives":expected-tp,
        "detection_precision":tp/detected if detected else 0,"detection_recall":tp/expected if expected else 0,
        "end_to_end_correct_family_recall":end_correct/expected if expected else 0,
        "per_family":per_family,"confusion_matrix":{a:dict(b) for a,b in confusion.items()}}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split",choices=["development","test"],default="test")
    args=parser.parse_args()
    torch.set_num_threads(4)
    manifest=ROOT/"public_photo_data/labels.json"
    rows=json.loads(manifest.read_text(encoding="utf-8"))
    out=ROOT/"outputs/acceptance_audit"/(args.split+"_evaluation")
    out.mkdir(exist_ok=True)
    selected=[row for row in rows if row["split"]==args.split]
    ref_hashes={row["sha256"] for row in rows if row["split"]=="reference"}
    results=[]
    for row in selected:
        if row["sha256"] in ref_hashes: raise ValueError("Reference/test leakage")
        path=ROOT/row["path"]
        if hashlib.sha256(path.read_bytes()).hexdigest()!=row["sha256"]: raise ValueError("Frozen photograph changed")
        start=perf_counter()
        result={**row,"crop_predictions":[],"detections":[],"detection_predictions":[],"errors":[]}
        with Image.open(path) as raw: image=ImageOps.exif_transpose(raw).convert("RGB")
        for obj in row["objects"]:
            try: label,score=predict_photo(image.crop(obj["box"]));result["crop_predictions"].append(label)
            except Exception as error: result["crop_predictions"].append(UNKNOWN);result["errors"].append(str(error))
        try:
            result["detections"]=detect_objects(image,threshold=0.3)
            for det in result["detections"]:
                label,score=predict_photo(image.crop(det["box"]));result["detection_predictions"].append(label)
        except Exception as error: result["errors"].append(str(error))
        result["matches"]=match_boxes(row["objects"],result["detections"])
        result["elapsed_seconds"]=perf_counter()-start
        results.append(result)
        print(row["path"],result["crop_predictions"],len(result["detections"]),flush=True)
        (out/"predictions.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
    metrics=calculate_metrics(results)
    metrics.update({"split":args.split,"manifest_sha256":hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "detector_threshold":0.3,"iou_threshold":0.5,"scope":"Convenience photographs; agent visual annotations, not independent expert labels; may occur in foundation-model pretraining. No performance-driven selection or tuning on this split.",
        "target_met_on_sample":bool(metrics["family_crop_accuracy"] is not None and metrics["family_crop_accuracy"]>=0.9 and len(metrics["families"])>=6)})
    (out/"metrics.json").write_text(json.dumps(metrics,indent=2),encoding="utf-8")
    print(json.dumps(metrics,indent=2),flush=True)

if __name__=="__main__":main()
