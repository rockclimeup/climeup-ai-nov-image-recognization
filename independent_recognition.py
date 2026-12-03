"""Independent Florence caption evidence. Missing evidence never counts as agreement."""
from functools import lru_cache
import re
from component_taxonomy import family_of, UNKNOWN
from prepare_independent_model import MODEL_ID, REVISION
from photo_classifier import CACHE

ALIASES = {
    "Hexagonal nut": ["hex nut", "hexagonal nut", "nut"], "Bolt": ["bolt"], "Screw": ["screw"],
    "Washer": ["washer"], "Bearing": ["ball bearing", "roller bearing", "bearing"],
    "Gear": ["gear"], "Shaft": ["shaft"], "Spring": ["coil spring", "spring"],
    "Bushing": ["bushing"], "Clamp": ["clamp"], "Connecting rod": ["connecting rod"],
    "Crankshaft": ["crankshaft"], "Yoke": ["yoke"], "Flange": ["flange"], "Hub": ["wheel hub"],
    "Bracket": ["bracket"], "Sheet-metal housing": ["sheet metal housing"],
    "Casting": ["casting"], "Pin": ["dowel pin"], "Sleeve": ["sleeve"], "Spacer": ["spacer"],
    "Pipe elbow": ["pipe elbow", "elbow"], "Pipe tee": ["pipe tee", "tee fitting"], "Pipe": ["pipe", "tube"],
    "Roller chain": ["roller chain", "chain"], "Sprocket": ["sprocket"], "Valve": ["valve"],
    "Pump impeller": ["impeller"], "Pump housing": ["pump housing", "volute"],
    "Coupling": ["coupling"], "Rivet": ["rivet"], "Leaf spring": ["leaf spring"],
}

def caption_label(caption):
    matches = []
    for label, aliases in ALIASES.items():
        for alias in aliases:
            for match in re.finditer(r"\b" + re.escape(alias) + r"s?\b", caption.lower()):
                matches.append((match.start(), match.end(), label))
    if not matches:
        return UNKNOWN
    # Suppress generic 'pipe' inside 'pipe elbow', but retain separate objects.
    labels = {label for start, end, label in matches if not any(
        a <= start and end <= b and (b-a) > (end-start) for a,b,_ in matches
    )}
    return labels.pop() if len(labels) == 1 else UNKNOWN

@lru_cache(maxsize=1)
def load_caption_model():
    import torch
    torch.set_num_threads(min(4, torch.get_num_threads()))
    from transformers import AutoProcessor, Florence2ForConditionalGeneration
    processor = AutoProcessor.from_pretrained(MODEL_ID, revision=REVISION, cache_dir=CACHE,
                                              local_files_only=True, trust_remote_code=False)
    model = Florence2ForConditionalGeneration.from_pretrained(MODEL_ID, revision=REVISION,
                            cache_dir=CACHE, local_files_only=True, trust_remote_code=False, dtype=torch.float32).eval()
    return processor, model

def describe(image):
    import torch
    try:
        processor, model = load_caption_model()
        inputs = processor(text="<CAPTION>", images=image.convert("RGB"), return_tensors="pt")
        with torch.inference_mode():
            generated = model.generate(**inputs, max_new_tokens=48, do_sample=False, num_beams=1)
        caption = processor.batch_decode(generated, skip_special_tokens=True)[0].strip()
        if len(generated[0]) >= 49 or int(generated[0, -1]) != model.generation_config.eos_token_id:
            return {"status": "unavailable: caption exceeded token limit", "caption": caption, "label": UNKNOWN}
        return {"status": "available", "caption": caption, "label": caption_label(caption),
                "model": MODEL_ID, "revision": REVISION}
    except (OSError, ValueError, RuntimeError, ImportError, AttributeError) as error:
        return {"status": "unavailable: " + str(error), "caption": "Not available", "label": UNKNOWN}

def compare_routes(gallery_label, caption_result):
    other = caption_result["label"]
    if gallery_label == UNKNOWN or other == UNKNOWN or caption_result["status"] != "available":
        return "Unresolved independent recognition; review required"
    if family_of(gallery_label) == family_of(other) and gallery_label == other:
        return "Independent routes agree on family and product type; subtype not independently verified"
    return "Independent routes disagree on family or product type; review required"
