"""Record actual application dependency closure and licences without extra packages."""
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import platform
from packaging.requirements import Requirement
from packaging.markers import default_environment

ROOT = Path(__file__).resolve().parent
SEEDS = ["Pillow", "torch", "torchvision", "transformers", "openpyxl", "requests", "rapidocr",
         "onnxruntime", "opencv-python-headless", "numpy"]
pending, packages = list(SEEDS), {}
environment = default_environment()
environment["extra"] = ""
while pending:
    name = pending.pop()
    dist = metadata.distribution(name)
    canonical = dist.metadata["Name"].lower().replace("_", "-")
    if canonical in packages:
        continue
    packages[canonical] = {"version": dist.version, "license": dist.metadata.get("License-Expression") or dist.metadata.get("License") or "Not declared; inspect distribution licence",
                           "home_page": dist.metadata.get("Home-page", ""), "project_urls": dist.metadata.get_all("Project-URL") or []}
    for raw in dist.requires or []:
        requirement = Requirement(raw)
        if requirement.marker is None or requirement.marker.evaluate(environment):
            pending.append(requirement.name)
out = ROOT / "outputs" / "acceptance_audit"
(out / "package_licences.json").write_text(json.dumps({"python": platform.python_version(), "packages": packages}, indent=2), encoding="utf-8")
lines = ["# Captured Windows Python " + platform.python_version() + "; Python 3.11 not tested.",
         "--extra-index-url https://download.pytorch.org/whl/cpu"]
lines += [f"{name}=={info['version']}" for name, info in sorted(packages.items())]
(ROOT / "requirements_application.lock.txt").write_text("\n".join(lines)+"\n", encoding="utf-8")
files = []
for path in sorted((ROOT / ".model_cache").rglob("*")):
    if path.is_file() and (path.suffix == ".onnx" or path.name in {"model.safetensors", "pytorch_model.bin"}):
        digest = hashlib.file_digest(path.open("rb"), "sha256").hexdigest()
        files.append({"path": str(path.relative_to(ROOT)), "bytes": path.stat().st_size, "sha256": digest})
(out / "model_weight_hashes.json").write_text(json.dumps(files, indent=2), encoding="utf-8")
print(f"Captured {len(packages)} dependency versions and {len(files)} model weight hashes.", flush=True)
