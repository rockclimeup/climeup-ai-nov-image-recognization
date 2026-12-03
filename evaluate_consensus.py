"""Evaluate final recognition routes on frozen crops and cached detector boxes.

The detector boxes are reused byte-for-byte from the baseline prediction file.
This avoids another detector pass. No thresholds or references are tuned here.
"""
import copy
import json
from pathlib import Path
import torch
from product_pipeline import analyze_image
from evaluate_real_photos import calculate_metrics

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'outputs/acceptance_audit/consensus_evaluation'

def main():
    torch.set_num_threads(4);OUT.mkdir(exist_ok=True)
    baseline=json.loads((ROOT/'outputs/acceptance_audit/test_evaluation/predictions.json').read_text(encoding='utf-8'))
    results=[]
    for raw in baseline:
        row=copy.deepcopy(raw);path=ROOT/row['path']
        row['crop_predictions']=[];row['detection_predictions']=[];row['recognition_evidence']=[]
        for target,objects in [('crop_predictions',row['objects']),('detection_predictions',row['detections'])]:
            for obj in objects:
                record=analyze_image(path,obj['box'])
                row[target].append(record['Predicted class'])
                row['recognition_evidence'].append({key:record.get(key) for key in [
                    'Region','Predicted class','Text-prompt prediction','Independent recognition self-check',
                    'Independent caption evidence','Gallery evidence','Recognition status']})
        results.append(row)
        (OUT/'predictions.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
        print(row['path'],row['crop_predictions'],flush=True)
    metrics=calculate_metrics(results)
    metrics.update({'scope':'Final reference-gallery/Florence consensus route plus CLIP fallback. Same frozen small test set as baseline; not a second independent test. Detection boxes reused from baseline without change.',
        'test_images':len(results),'recognition_calls':sum(len(r['recognition_evidence']) for r in results)})
    (OUT/'metrics.json').write_text(json.dumps(metrics,indent=2),encoding='utf-8')
    print(json.dumps(metrics,indent=2),flush=True)
if __name__=='__main__':main()
