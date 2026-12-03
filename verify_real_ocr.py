"""Real OCR evidence on varied held-out surfaces, without invented transcripts."""
import json
from pathlib import Path
from PIL import Image
from image_enrichment import read_markings, material_from_markings, observe_colour

ROOT=Path(__file__).resolve().parent
manifest=json.loads((ROOT/'public_photo_data/labels.json').read_text(encoding='utf-8'))
cases=[(24,0,'curved engraved bearing', ['6203','RKW']),
       (17,1,'stamped/raised connecting-rod markings', []),
       (21,0,'thin curved wire; no reliable markings ground truth', []),
       (15,0,'reflective valve cutaway', [])]
rows=[]
for image_id,index,case,expected in cases:
    entry=next(row for row in manifest if row.get('id')==image_id and row['split']=='test')
    obj=entry['objects'][index]
    with Image.open(ROOT/entry['path']) as raw: image=raw.convert('RGB').crop(obj['box'])
    markings,status=read_markings(image)
    text=' '.join(row['text'].upper() for row in markings)
    material,basis,source,heat=material_from_markings(obj['label'],markings)
    rows.append({'image_id':image_id,'case':case,'ocr_status':status,'observed_ocr':markings,
        'visually_legible_expected_tokens':expected,'expected_tokens_found':{token:token in text for token in expected},
        'material_candidate':material,'material_basis':basis,'colour_observation':observe_colour(image),
        'scope':'Unknown or ambiguous transcripts are not scored. No exact alloy or manufacturing-process ground truth is available for these photographs.'})
result={'cases':rows,'coverage':'Curved engraving, stamped/raised markings, thin wire and reflective surfaces; not a complete OCR benchmark. Faint/small/brand/part-number catalogue verification remains incomplete.'}
(ROOT/'outputs/acceptance_audit/real_ocr_evidence.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result,indent=2),flush=True)
