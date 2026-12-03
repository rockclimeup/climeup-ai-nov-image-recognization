"""Small development-only GrabCut ablation; does not tune the frozen test set."""
import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageOps
import torch
from photo_classifier import predict_photo

ROOT=Path(__file__).resolve().parent
manifest=json.loads((ROOT/'evaluation_photos/sources.json').read_text(encoding='utf-8'))
torch.set_num_threads(4)
rows=[]
for entry in manifest:
    expected=entry['expected_class']
    if not expected:continue
    with Image.open(ROOT/'evaluation_photos'/entry['file']) as raw:image=ImageOps.exif_transpose(raw).convert('RGB')
    image.thumbnail((768,768));rgb=np.asarray(image).copy();h,w=rgb.shape[:2]
    mask=np.zeros((h,w),np.uint8);bg=np.zeros((1,65),np.float64);fg=np.zeros((1,65),np.float64)
    cv2.setRNGSeed(0)
    cv2.grabCut(rgb,mask,(max(1,w//40),max(1,h//40),w-max(2,w//20),h-max(2,h//20)),bg,fg,5,cv2.GC_INIT_WITH_RECT)
    foreground=(mask==cv2.GC_FGD)|(mask==cv2.GC_PR_FGD)
    processed=rgb.copy();processed[~foreground]=255
    baseline,score=predict_photo(image);segmented,masked_score=predict_photo(Image.fromarray(processed))
    rows.append({'file':entry['file'],'expected':expected,'baseline':baseline,'masked':segmented,
                 'baseline_correct':baseline==expected,'masked_correct':segmented==expected,'foreground_fraction':float(foreground.mean())})
result={'scope':'Five existing development/reference photographs only. Classical GrabCut white-background ablation, no SAM2 weights. No ground-truth segmentation masks; does not establish mask accuracy, detector improvement or unseen-test gains.',
        'samples':len(rows),'baseline_correct':sum(r['baseline_correct'] for r in rows),'masked_correct':sum(r['masked_correct'] for r in rows),'results':rows}
(ROOT/'outputs/acceptance_audit/segmentation_ablation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result,indent=2),flush=True)
