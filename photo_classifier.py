"""Direct image inference using the notebook's pretrained CLIP base model."""
from functools import lru_cache
from pathlib import Path
from component_taxonomy import DESCRIPTIONS, UNKNOWN

MODEL_ID = "openai/clip-vit-base-patch32"
MODEL_REVISION = "3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268"
CACHE = Path(__file__).resolve().parent / '.model_cache' / 'hub'
PROMPTS = {
    "Hexagonal nut": "a photo of a six-sided metal hex nut with a threaded hole",
    "Bushing": "a photo of a cylindrical metal sleeve bushing",
    "Clamp": "a photo of a metal band clamp with a fastening screw",
    "Bolt": "a photo of a long threaded metal bolt with a hexagonal head",
    "Washer": "a photo of a thin flat circular metal washer with a central hole",
    "Screw": "a photo of a pointed threaded metal screw",
    "Bearing": "a photo of a circular metal ball bearing",
    "Gear": "a photo of a toothed metal gear wheel",
    "Spring": "a photo of a helical metal coil spring",
    "Shaft": "a photo of a long cylindrical metal shaft",
}
PROMPTS.update({name: "a photograph of " + description for name, description in DESCRIPTIONS.items()})
# These compete with engineering labels; rejection is heuristic until calibrated.
NEGATIVE_PROMPTS = ["a photograph of a person", "a photograph of food", "an empty background",
                    "a photograph of an electronic device", "a photograph of a plastic toy"]

@lru_cache(maxsize=1)
def text_features():
    import torch
    processor, model = load_model()
    inputs = processor(text=list(PROMPTS.values()) + NEGATIVE_PROMPTS, return_tensors="pt", padding=True)
    with torch.inference_mode():
        features = model.get_text_features(**inputs)
        if not isinstance(features, torch.Tensor):
            features = features.pooler_output
    return torch.nn.functional.normalize(features, dim=-1)


@lru_cache(maxsize=1)
def load_model():
    from transformers import CLIPModel, CLIPProcessor

    return CLIPProcessor.from_pretrained(MODEL_ID, revision=MODEL_REVISION, cache_dir=CACHE, local_files_only=True), CLIPModel.from_pretrained(MODEL_ID, revision=MODEL_REVISION, cache_dir=CACHE, local_files_only=True).eval()


def predict_photo(image):
    import torch

    processor, model = load_model()
    inputs = processor(images=image.convert("RGB"), return_tensors="pt")
    with torch.inference_mode():
        features = model.get_image_features(**inputs)
        if not isinstance(features, torch.Tensor):
            features = features.pooler_output
        similarities = torch.nn.functional.normalize(features, dim=-1) @ text_features().T
        scores = (similarities[0] * model.logit_scale.exp()).softmax(dim=0)
    best = scores.argmax().item()
    if best >= len(PROMPTS) or similarities[0, best].item() < 0.20 or scores[best].item() < 0.25:
        return UNKNOWN, scores[best].item()
    return list(PROMPTS)[best], scores[best].item()


