"""Collect licensed CANDIDATES, not ground truth. Human review must freeze splits."""
import hashlib
import json
from pathlib import Path
import re
import time
import requests
from PIL import Image, ImageDraw, ImageOps

OUT = Path(__file__).resolve().parent / "public_photo_data"
QUERIES = {
    "Hexagonal nut": 'intitle:"hex nut" filetype:bitmap',
    "Bearing": 'intitle:"ball bearing" filetype:bitmap -intitle:balls -intitle:PSF -intitle:numbered',
    "Gear": 'intitle:"spur gear" filetype:bitmap',
    "Spring": 'intitle:"compression spring" filetype:bitmap',
    "Connecting rod": 'intitle:"connecting rod" filetype:bitmap',
    "Bracket": 'intitle:bracket metal filetype:bitmap',
    "Pipe elbow": 'intitle:"elbow" pipe filetype:bitmap',
    "Roller chain": 'intitle:"roller chain" filetype:bitmap',
    "Valve": 'intitle:"ball valve" filetype:bitmap',
    "Pin": 'intitle:"dowel pin" filetype:bitmap',
    "Casting": 'intitle:"steel casting" filetype:bitmap',
}
ALLOWED = {"CC BY-SA 4.0", "CC BY-SA 3.0", "CC BY-SA 2.5", "CC BY-SA 2.0",
           "CC BY 4.0", "CC BY 3.0", "CC BY 2.0", "CC0", "Public domain", "CC BY-SA 3.0 at"}

def main():
    OUT.mkdir(exist_ok=True)
    session = requests.Session()
    session.headers["User-Agent"] = "SteelProductAI-Evaluation/1.0 (local educational project)"
    records = json.loads((OUT / "candidates.json").read_text(encoding="utf-8")) if (OUT / "candidates.json").exists() else []
    errors, hashes = [], {entry["source_sha256"] for entry in records}
    for label, query in QUERIES.items():
        try:
            time.sleep(2)
            response = session.get("https://commons.wikimedia.org/w/api.php", params={
                "action": "query", "format": "json", "generator": "search", "gsrsearch": query,
                "gsrnamespace": 6, "gsrlimit": 8, "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 768,
            }, timeout=35)
            response.raise_for_status()
            pages = sorted(response.json().get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
            for page in pages:
                info = page.get("imageinfo", [{}])[0]
                meta = info.get("extmetadata", {})
                licence = meta.get("LicenseShortName", {}).get("value", "")
                if licence not in ALLOWED:
                    continue
                title = page["title"]
                # Diagrams/renders are not real-photo evaluation candidates.
                if re.search(r"diagram|drawing|render|animation|\.svg|\.gif|\.pdf", title, re.I):
                    continue
                try:
                    if any(entry["title"] == title for entry in records):
                        continue
                    # The upload host is more widely reachable than thumb.wikimedia.org.
                    time.sleep(2)
                    data = session.get(info.get("thumburl", info["url"]), timeout=25)
                    if data.status_code == 429:
                        errors.append({"title": title, "error": "HTTP 429; collection stopped to respect source rate limit", "retry_after": data.headers.get("Retry-After")})
                        (OUT / "candidates.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
                        (OUT / "fetch_errors.json").write_text(json.dumps(errors, indent=2), encoding="utf-8")
                        return
                    data.raise_for_status()
                    digest = hashlib.sha256(data.content).hexdigest()
                    if digest in hashes:
                        continue
                    name = f"{len(records):03d}_{label.replace(' ', '_')}.jpg"
                    raw = OUT / (name + ".download")
                    raw.write_bytes(data.content)
                    with Image.open(raw) as image:
                        ImageOps.exif_transpose(image).convert("RGB").save(OUT / name, quality=95)
                    raw.unlink()
                    hashes.add(digest)
                    records.append({"id": len(records), "file": name, "candidate_label": label,
                        "title": title, "source": info["descriptionurl"], "image_url": info["url"],
                        "author": meta.get("Artist", {}).get("value", ""), "license": licence,
                        "license_url": meta.get("LicenseUrl", {}).get("value", ""),
                        "source_sha256": digest, "sha256": hashlib.sha256((OUT/name).read_bytes()).hexdigest(),
                        "description": meta.get("ImageDescription", {}).get("value", ""),
                        "status": "candidate: NOT ground truth", "transformation": "Wikimedia thumbnail; RGB JPEG re-encode"})
                    print(name, title, flush=True)
                except Exception as error:
                    errors.append({"title": title, "error": str(error)})
        except Exception as error:
            errors.append({"query": query, "error": str(error)})
        (OUT / "candidates.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
        (OUT / "fetch_errors.json").write_text(json.dumps(errors, indent=2), encoding="utf-8")
    for offset in range(0, len(records), 20):
        batch = records[offset:offset+20]
        sheet = Image.new("RGB", (1000, ((len(batch)+3)//4)*220), "white")
        draw = ImageDraw.Draw(sheet)
        for index, entry in enumerate(batch):
            with Image.open(OUT/entry["file"]) as photo:
                photo.thumbnail((240,180))
                x,y = index%4*250,index//4*220
                sheet.paste(photo,(x,y))
                draw.text((x,y+182), f"{entry['id']}: {entry['candidate_label']}",fill="black")
        sheet.save(OUT/f"contact_{offset:03d}.jpg")

if __name__ == "__main__":
    main()
