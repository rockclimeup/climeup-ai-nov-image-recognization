"""Exact cosine nearest-neighbour reference route, using the existing CLIP encoder.

No FAISS dependency is needed for a small gallery. References must be labelled,
licensed and explicitly assigned to the reference split before indexing.
"""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from component_taxonomy import UNKNOWN
from photo_classifier import load_model

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "public_photo_data" / "labels.json"

def image_embedding(image):
    import torch
    processor, model = load_model()
    with torch.inference_mode():
        features = model.get_image_features(**processor(images=image.convert("RGB"), return_tensors="pt"))
        if not isinstance(features, torch.Tensor):
            features = features.pooler_output
    return torch.nn.functional.normalize(features, dim=-1)[0]

@lru_cache(maxsize=1)
def load_gallery():
    import torch
    from PIL import Image, ImageOps
    if not MANIFEST.is_file():
        return [], None
    entries, features = [], []
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    holdout_hashes = {row["sha256"] for row in manifest if row["split"] == "test"}
    for row in manifest:
        if row["split"] != "reference":
            continue
        if row["sha256"] in holdout_hashes:
            raise ValueError("Reference/test image leakage detected.")
        if not row.get("source") or not row.get("license") or not row.get("objects"):
            raise ValueError("Gallery image lacks labels or licence provenance.")
        path = ROOT / row["path"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError("Reference image changed after labelling.")
        with Image.open(path) as raw:
            image = ImageOps.exif_transpose(raw).convert("RGB")
            for obj in row["objects"]:
                features.append(image_embedding(image.crop(obj["box"])))
                entries.append({"label": obj["label"], "source": row["source"], "license": row["license"]})
    return entries, torch.stack(features) if features else None

def match_reference(image):
    entries, matrix = load_gallery()
    if matrix is None:
        return {"label": UNKNOWN, "status": "Reference gallery unavailable"}
    scores = matrix @ image_embedding(image)
    index = int(scores.argmax())
    score = float(scores[index])
    # Deliberately uncalibrated conservative rejection, documented in evaluation.
    if score < 0.65:
        return {"label": UNKNOWN, "status": "Reference similarity below heuristic threshold", "cosine": score}
    return {**entries[index], "status": "available", "cosine": score}
