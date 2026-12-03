"""Fine-subtype evaluation on visibly labelled crops; uncertainty counts incorrect."""
import json
from pathlib import Path
import torch
from PIL import Image
from image_enrichment import predict_subtype

ROOT=Path(__file__).resolve().parent
# Labels fixed from visual inspection, before reading family-evaluation predictions.
LABELS=[(1,2,"hexagonal nut"),(24,0,"ball bearing"),(16,0,"spur gear"),
        (21,0,"helical compression spring"),(22,0,"helical compression spring"),(15,0,"ball valve")]

def main():
    torch.set_num_threads(4)
    manifest=json.loads((ROOT/'public_photo_data/labels.json').read_text(encoding='utf-8'))
    rows=[]
    for image_id,index,expected in LABELS:
        entry=next(r for r in manifest if r.get('id')==image_id and r['split']=='test')
        obj=entry['objects'][index]
        with Image.open(ROOT/entry['path']) as image: crop=image.convert('RGB').crop(obj['box'])
        try:
            prediction=predict_subtype(crop,obj['label'])
            normalized=prediction.lower().replace('candidate: ','').replace(' (visual estimate)','').replace(' (visual classification)','')
            correct=normalized==expected
            error=None
        except Exception as exception:
            prediction='Not determinable';correct=False;error=str(exception)
        rows.append({'image_id':image_id,'object_index':index,'expected':expected,'prediction':prediction,'correct':correct,'error':error})
    result={'samples':len(rows),'correct':sum(r['correct'] for r in rows),'accuracy':sum(r['correct'] for r in rows)/len(rows),
        'scope':'Fine subtype on ground-truth crops WITH ground-truth parent type supplied; conditional result, not end-to-end subtype accuracy. Uncertain predictions counted incorrect. Six visually labelled crops, not representative of all subtypes.','results':rows}
    (ROOT/'outputs/acceptance_audit/subtype_evaluation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2),flush=True)
if __name__=='__main__':main()
