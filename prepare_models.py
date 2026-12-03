"""Explicitly prepare model weights; application inference remains offline."""
import argparse
from pathlib import Path

from huggingface_hub import snapshot_download

ROOT = Path(__file__).resolve().parent
MODEL = "IDEA-Research/grounding-dino-tiny"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-detector", action="store_true")
    parser.add_argument("--download-photo", action="store_true")
    args = parser.parse_args()
    if not (args.download_detector or args.download_photo):
        parser.error("Select --download-detector or --download-photo.")
    selected = []
    if args.download_detector:
        selected.append((MODEL, "a2bb814dd30d776dcf7e30523b00659f4f141c71", "*.safetensors"))
    if args.download_photo:
        selected.append(("openai/clip-vit-base-patch32", "3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268", "pytorch_model.bin"))
    for model, revision, weights in selected:
        snapshot = snapshot_download(
            model, revision=revision, cache_dir=ROOT / ".model_cache" / "hub",
            allow_patterns=["*.json", "*.txt", weights, "tokenizer.model"],
            max_workers=3,
        )
        print(f"Cache ready: {snapshot}", flush=True)



if __name__ == "__main__":
    main()
