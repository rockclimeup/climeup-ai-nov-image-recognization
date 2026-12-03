"""Offline prompt-based detection using the approved Grounding DINO model."""
from functools import lru_cache
import math

from photo_classifier import CACHE

MODEL_ID = "IDEA-Research/grounding-dino-tiny"
MODEL_REVISION = "a2bb814dd30d776dcf7e30523b00659f4f141c71"
PROMPT = "a metal nut. a bolt. a screw. a washer. a bearing. a gear. a spring. a shaft. a bushing. a clamp. a connecting rod. a crankshaft. a coupling. a bracket. a pipe. a pipe fitting. a chain. a sprocket. a valve. a pump impeller. a pin. a flange. a hub. a metal casting."


@lru_cache(maxsize=1)
def load_detector():
    import torch
    from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

    torch.set_num_threads(min(4, torch.get_num_threads()))
    processor = AutoProcessor.from_pretrained(MODEL_ID, revision=MODEL_REVISION, cache_dir=CACHE, local_files_only=True)
    model = AutoModelForZeroShotObjectDetection.from_pretrained(
        MODEL_ID, revision=MODEL_REVISION, cache_dir=CACHE, local_files_only=True,
    ).eval()
    return processor, model


def intersection_over_union(first, second):
    left, top = max(first[0], second[0]), max(first[1], second[1])
    right, bottom = min(first[2], second[2]), min(first[3], second[3])
    intersection = max(0, right - left) * max(0, bottom - top)
    first_area = (first[2] - first[0]) * (first[3] - first[1])
    second_area = (second[2] - second[0]) * (second[3] - second[1])
    return intersection / max(first_area + second_area - intersection, 1)


def duplicate_detection(candidate, existing):
    first, second = candidate["box"], existing["box"]
    overlap = intersection_over_union(first, second)
    same_label = candidate["label"] == existing["label"]
    contained = first[0] >= second[0] and first[1] >= second[1] and first[2] <= second[2] and first[3] <= second[3]
    return overlap >= 0.5 or (same_label and contained)


def detect_objects(image, threshold=0.3, max_objects=30, prompt=PROMPT):
    import torch

    if max_objects < 1:
        raise ValueError("Maximum object count must be positive.")
    if not 0 < threshold < 1:
        raise ValueError("Detection threshold must be between 0 and 1.")
    prompt = prompt.strip().lower()
    if not prompt or len(prompt) > 1000:
        raise ValueError("Supply a detection prompt with 1 to 1000 characters.")
    if not prompt.endswith("."):
        prompt += "."
    processor, model = load_detector()
    inputs = processor(images=image, text=prompt, return_tensors="pt")
    with torch.inference_mode():
        outputs = model(**inputs)
    result = processor.post_process_grounded_object_detection(
        outputs, inputs.input_ids, threshold=threshold, text_threshold=0.25,
        target_sizes=[(image.height, image.width)],
    )[0]
    detections = []
    for box, score, label in zip(result["boxes"].tolist(), result["scores"].tolist(), result["text_labels"]):
        left = max(0, math.floor(box[0]))
        top = max(0, math.floor(box[1]))
        right = min(image.width, math.ceil(box[2]))
        bottom = min(image.height, math.ceil(box[3]))
        if right > left and bottom > top:
            detections.append({"box": (left, top, right, bottom), "score": float(score), "label": label})
    selected = []
    for detection in sorted(detections, key=lambda item: item["score"], reverse=True):
        if all(not duplicate_detection(detection, item) for item in selected):
            selected.append(detection)
        if len(selected) == max_objects:
            break
    return sorted(selected, key=lambda item: (item["box"][1], item["box"][0]))
