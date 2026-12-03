"""Check application dependencies and cached model files without network access."""
import importlib
import importlib.metadata
import json
from pathlib import Path
import sys

from huggingface_hub import try_to_load_from_cache
from photo_classifier import CACHE, MODEL_ID as PHOTO_MODEL, MODEL_REVISION as PHOTO_REVISION
from object_detector import MODEL_ID as DETECTOR_MODEL, MODEL_REVISION as DETECTOR_REVISION
from prepare_independent_model import MODEL_ID as CAPTION_MODEL, REVISION as CAPTION_REVISION

dependencies = ["torch", "torchvision", "transformers", "Pillow", "openpyxl", "rapidocr", "onnxruntime", "opencv-python-headless"]
results = {"python": sys.version, "dependencies": {}, "models": {}, "errors": []}
for dependency in dependencies:
    try:
        results["dependencies"][dependency] = importlib.metadata.version(dependency)
    except importlib.metadata.PackageNotFoundError:
        results["errors"].append(f"Missing dependency: {dependency}")
try:
    import tkinter
    tkinter.Tcl()
    results["tkinter"] = "Tcl initialized"
except Exception as error:
    results["errors"].append(f"Tkinter unavailable: {error}")
for model, revision in [(PHOTO_MODEL, PHOTO_REVISION), (DETECTOR_MODEL, DETECTOR_REVISION), (CAPTION_MODEL, CAPTION_REVISION)]:
    files = {}
    for filename in ["config.json", "preprocessor_config.json", "tokenizer_config.json", "tokenizer.json"]:
        cached = try_to_load_from_cache(model, filename, cache_dir=CACHE, revision=revision)
        valid = isinstance(cached, str) and Path(cached).is_file() and Path(cached).stat().st_size > 0
        files[filename] = "Ready" if valid else "Missing"
        if not valid:
            results["errors"].append(f"{model}: missing {filename}")
    weight_files = [try_to_load_from_cache(model, name, cache_dir=CACHE, revision=revision) for name in ("model.safetensors", "pytorch_model.bin")]
    weights_ready = any(isinstance(path, str) and Path(path).is_file() and Path(path).stat().st_size > 0 for path in weight_files)
    files["weights"] = "Ready" if weights_ready else "Missing"
    if not weights_ready:
        results["errors"].append(f"{model}: missing model weights")
    results["models"][model] = files
try:
    import cv2
    from image_enrichment import OCR_ROOT
    manifest = json.loads((OCR_ROOT / "models.json").read_text(encoding="utf-8"))
    results["OCR cache"] = {stage: "Ready" if (OCR_ROOT / filename).is_file() else "Missing" for stage, filename in manifest.items()}
    if any(value != "Ready" for value in results["OCR cache"].values()):
        results["errors"].append("OCR models are missing; run prepare_ocr.py.")
except Exception as error:
    results["errors"].append(f"OCR preparation required: {error}")
try:
    from reference_database import metadata,entry
    results['Tariff/catalogue database']=metadata()
    if not results['Tariff/catalogue database'] or entry('73181600') is None:
        results['errors'].append('Tariff/catalogue database or verified source files missing. Keep reference_data with the project; see REFERENCE_DATABASE_SETUP.txt.')
except Exception as error:
    results['errors'].append('Reference database check failed: '+str(error))
try:
    from part_name_lookup import profiles
    from component_taxonomy import PRODUCT_FAMILIES
    loaded=profiles()
    results['Part-name lookup']={'profiles':len(loaded),'expected':len(PRODUCT_FAMILIES)}
    if {row['name'] for row in loaded}!=set(PRODUCT_FAMILIES):
        results['errors'].append('Part-name category profiles are incomplete; run build_part_name_profiles.py.')
except Exception as error:
    results['errors'].append('Part-name lookup check failed: '+str(error))
print(json.dumps(results, indent=2))
raise SystemExit(bool(results["errors"]))
