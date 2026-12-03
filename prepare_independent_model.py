"""Explicit optional download for the independent MIT-licensed caption route."""
from pathlib import Path
from huggingface_hub import snapshot_download
from photo_classifier import CACHE
MODEL_ID = "florence-community/Florence-2-base"
REVISION = "00921df66db728a9ceb750f5eca43e5c203a2051"
if __name__ == "__main__":
    print(snapshot_download(MODEL_ID, revision=REVISION, cache_dir=CACHE,
          allow_patterns=["*.json", "merges.txt", "model.safetensors", "LICENSE", "README.md"], max_workers=2))
