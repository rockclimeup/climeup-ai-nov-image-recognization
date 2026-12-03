"""Targeted photo collection after metadata review; stop on any source rate limit."""
import hashlib
import json
import time
from pathlib import Path
import requests
from PIL import Image, ImageDraw, ImageOps
from collect_public_photos import ALLOWED, OUT

SELECTED = {
    "Bearing": ["Second half of 20th century ball bearing 6203 C3 M7 by RKW.jpg"],
    "Gear": ["Engrenages 2.jpg", "Behelfsmäßige Zahnweitenmessung.JPG"],
    "Spring": ["20150223 1936 WMAT Spring 0965.jpg", "20150223 1937 WMAT Spring 0967.jpg"],
    "Connecting rod": ["Pleuel.JPG", "Bielle.jpg", "ForgedConrodShowingEtchedSection-s.jpg"],
    "Roller chain": ["Bicycle chain.png", "Chain 22062016.jpg"],
    "Valve": ["Ball Valve.jpg", "Ball-valve--The-Alloy-Valve-Stockist-A105N.JPG"],
}

def main():
    session = requests.Session()
    session.headers["User-Agent"] = "SteelProductAI-Evaluation/1.0 (local educational project)"
    path = OUT / "candidates.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    errors = []
    lookup = {"File:"+title: label for label, titles in SELECTED.items() for title in titles}
    result = session.get("https://commons.wikimedia.org/w/api.php", params={"action": "query", "format": "json",
        "titles": "|".join(lookup), "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 768}, timeout=30)
    result.raise_for_status()
    pages = result.json()["query"]["pages"]
    (OUT / "selected_metadata.json").write_text(json.dumps(pages, indent=2), encoding="utf-8")
    for page in pages.values():
        title = page["title"]
        if "imageinfo" not in page or any(row["title"] == title for row in rows):
            continue
        info = page["imageinfo"][0]
        meta = info.get("extmetadata", {})
        licence = meta.get("LicenseShortName", {}).get("value", "")
        if licence not in ALLOWED:
            errors.append({"title": title, "error": "Licence needs review: " + licence})
            continue
        time.sleep(6)
        try:
            response = session.get(info.get("thumburl", info["url"]), timeout=30)
            if response.status_code == 429:
                errors.append({"title": title, "error": "HTTP 429: stopped; no automatic rate-limit retry", "retry_after": response.headers.get("Retry-After")})
                break
            response.raise_for_status()
            label = lookup[title]
            filename = f"{len(rows):03d}_{label.replace(' ', '_')}.jpg"
            raw = OUT / "photo.download"
            raw.write_bytes(response.content)
            with Image.open(raw) as image:
                ImageOps.exif_transpose(image).convert("RGB").save(OUT/filename, quality=95)
            raw.unlink()
            rows.append({"id": len(rows), "file": filename, "candidate_label": label, "title": title,
                "source": info["descriptionurl"], "image_url": info["url"],
                "author": meta.get("Artist", {}).get("value", ""), "license": licence,
                "license_url": meta.get("LicenseUrl", {}).get("value", ""),
                "source_sha256": hashlib.sha256(response.content).hexdigest(),
                "sha256": hashlib.sha256((OUT/filename).read_bytes()).hexdigest(),
                "description": meta.get("ImageDescription", {}).get("value", ""),
                "status": "candidate: NOT ground truth", "transformation": "Wikimedia thumbnail; RGB JPEG re-encode"})
            path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
            print(filename, title, flush=True)
        except Exception as error:
            errors.append({"title": title, "error": str(error)})
    (OUT / "selected_errors.json").write_text(json.dumps(errors, indent=2), encoding="utf-8")

if __name__ == "__main__":
    main()
