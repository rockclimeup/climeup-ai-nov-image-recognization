"""Recheck the two screenshot uploads with actual models and record save errors."""
import json
from pathlib import Path
from queue import Queue
import time
from unittest.mock import patch
import torch
from steel_product_app import Application
from product_pipeline import ROOT
from photo_classifier import predict_photo
from shared_report import load_records,report_path,pending_export

torch.set_num_threads(4)
paths=[Path('C:/Users/bmkar/Desktop/pc.jpeg'),Path('C:/Users/bmkar/Desktop/15-u-clamp-chilli-clamp-2-inch-5pcs-implemental-original-imahd62et5nhq8v7.webp')]
scores=[]
def logged(image):
    label,score=predict_photo(image)
    scores.append({'class':label,'score':score})
    return label,score
events=Queue();start=time.perf_counter();target=report_path(ROOT)
with patch('product_pipeline.predict_photo',side_effect=logged):
    Application.worker(events,[(p,None) for p in paths],detect=True,threshold=.5,
                       existing=load_records(target),report_path=target)
messages=[];done=None
while not events.empty():
    kind,value=events.get()
    if kind=='done':done=value
    elif kind=='record':messages.append({'kind':kind,'image':value['Image'],'class':value['Predicted class'],'score':value['CLIP score']})
    else:messages.append({'kind':kind,'message':value})
result={'elapsed_seconds':time.perf_counter()-start,'report':str(target),
        'saved':bool(done and done['report']),'pending_export':pending_export(target),
        'stored_records':len(load_records(target)),'events':messages,'classifier_scores':scores}
folder=ROOT/'outputs/excel_lock_fix';folder.mkdir(exist_ok=True)
(folder/'actual_uploads.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
with (ROOT/'outputs/processing_issues.jsonl').open('a',encoding='utf-8') as log:
    for message in messages:
        if message['kind'] in ('error','report_locked'):log.write(json.dumps(message)+'\n')
print(json.dumps(result,indent=2),flush=True)
