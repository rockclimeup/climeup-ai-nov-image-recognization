"""Prepare the small OCR models explicitly; normal application calls use local paths."""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import numpy as np
from rapidocr import RapidOCR

root = Path(__file__).resolve().parent / ".model_cache" / "ocr"
root.mkdir(parents=True, exist_ok=True)
engine = RapidOCR(params={
    "Global.model_root_dir": str(root),
    "EngineConfig.onnxruntime.intra_op_num_threads": 2,
    "EngineConfig.onnxruntime.inter_op_num_threads": 1,
})
image = Image.new("RGB", (800, 180), "white")
draw = ImageDraw.Draw(image)
font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 70)
draw.text((25, 35), "A2-70  DIN 933", fill="black", font=font)
result = engine(np.asarray(image)[:, :, ::-1].copy())
print("Preparation OCR:", result.txts, result.scores, flush=True)
files = list(root.glob("*.onnx"))
manifest = {}
for stage, token in [("Det", "_det_"), ("Cls", "_cls_"), ("Rec", "_rec_")]:
    matches = [path for path in files if token in path.name]
    if len(matches) != 1:
        raise RuntimeError(f"Expected one {stage} model, found {matches}")
    manifest[stage] = matches[0].name
(root / "models.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
print("OCR cache ready:", root, flush=True)
