"""Fetch a fixed, attributed external photo evaluation set before running models."""
import json
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "evaluation_photos"
FILES = [
    ("Hex nut.JPG", "Hexagonal nut"),
    ("Ball Bearing2.jpg", "Bearing"),
    ("CompressionSpring.jpg", "Spring"),
    ("Compression springs 20101109.jpg", "Spring"),
    ("Plain washer1.jpg", "Washer"),
    ("Bolt-with-nut.jpg", None),
    ("Bolt, Plain washer and Spring lock washer.jpg", None),
    ("Rondelle 07.jpg", None),
]
session = requests.Session()
session.headers["User-Agent"] = "SteelProductAI-Evaluation/1.0 (local educational project)"
OUT.mkdir(exist_ok=True)
manifest, failures = [], []
for title, label in FILES:
    try:
        response = session.get("https://commons.wikimedia.org/w/api.php", params={
            "action": "query", "format": "json", "titles": "File:" + title,
            "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 1024,
        }, timeout=40)
        response.raise_for_status()
        info = next(iter(response.json()["query"]["pages"].values()))["imageinfo"][0]
        image_response = session.get(info.get("thumburl", info["url"]), timeout=60)
        image_response.raise_for_status()
        target = OUT / title
        target.write_bytes(image_response.content)
        metadata = info.get("extmetadata", {})
        manifest.append({
            "file": title, "expected_class": label,
            "source": info["descriptionurl"], "image_url": info["url"],
            "author": metadata.get("Artist", {}).get("value", ""),
            "license": metadata.get("LicenseShortName", {}).get("value", ""),
            "license_url": metadata.get("LicenseUrl", {}).get("value", ""),
            "processing": "Wikimedia thumbnail requested at width 1024; API may return a larger standard size; aspect ratio retained",
        })
        print(f"Fetched {title}", flush=True)
    except Exception as error:
        failures.append({"file": title, "error": str(error)})
        print(f"FAILED {title}: {error}", flush=True)
(OUT / "sources.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
(OUT / "fetch_errors.json").write_text(json.dumps(failures, indent=2), encoding="utf-8")
