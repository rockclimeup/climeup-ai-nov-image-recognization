"""Offline component image recognition and auditable Excel reporting."""
import argparse
import math
from datetime import datetime, timezone
import json
import os
import re
import hashlib
import shutil
from pathlib import Path
import tempfile
from time import perf_counter

from PIL import Image, ImageOps, ImageDraw
from uuid import uuid4
from photo_classifier import predict_photo, MODEL_ID
from hsn_reference import lookup_hsn
from hsn_review import resolve_review
from image_enrichment import enrich_image, apply_evidence
from component_taxonomy import PRODUCT_FAMILIES
from tariff_evidence import tariff_entry

ROOT = Path(__file__).resolve().parent
MINIMUM_PREDICTION_SCORE = 0.50


class NoAcceptedPredictionsError(ValueError):
    """Predictions were made, but none passed the output score policy."""


def accepted_prediction(record):
    """Scores are uncalibrated; this is an output filter, not confirmation."""
    def above(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and MINIMUM_PREDICTION_SCORE < value <= 1
    if not above(record.get('CLIP score')):
        return False
    if record.get('Predicted class') == 'Unknown / unsupported':
        return False
    if record.get('Scored class') and record['Scored class'] != record.get('Predicted class'):
        return False
    detection = record.get('Detection score')
    return detection in (None, '') or above(detection)

DETAIL_COLUMNS = [
    "Item Number", "Image Filename", "Image Location / Bounding Box", "Product Family",
    "Product Name", "Product Subtype", "Standard / Part Number", "Product Description",
    "Visible Markings", "Likely Application", "Manufacturing Route", "Heat / Surface Treatment",
    "Raw Material", "Raw Material Assumption", "HSN 8-Digit Code", "HSN Tariff Description",
    "GST Rate", "HSN Classification Justification", "Confidence Level", "Confidence Reason",
    "Source / Reference", "HSN Verification Status", "Quantity Detected",
]

REPORT_COLUMNS = [
    "Item No. and Image Location", "Product Family and Name", "Description",
    "Raw Material", "HSN Code", "Confidence",
]


class NoDetectionsError(ValueError):
    """The detector ran successfully but did not find a component."""


def report_value(record, *names, default="Not determinable"):
    for name in names:
        value = record.get(name)
        if value is not None and str(value).strip().lower() not in {
            "", "unknown", "not available", "not determinable", "pending verification",
        }:
            return value
    return default


def product_report_fields(record):
    """Project existing results into the public schema without inferring absent facts."""
    name = report_value(record, "Product Name", "Reviewed class", "Predicted class")
    code = str(report_value(record, "Reviewer confirmed HSN", "HSN 8-Digit Code", "HSN candidate", default="")).strip()
    if not re.fullmatch(r"[0-9]{8}", code):
        code = "Pending verification"
    source = []
    for field in ("Source / Reference", "Source URL", "Additional official source", "Verification evidence URL", "Image evidence reference", "Name reference sources"):
        value = record.get(field)
        if value and str(value) not in source:
            source.append(str(value))
    status = report_value(record, "HSN Verification Status", default="Pending verification")
    if str(status).lower() == "verified" and tariff_entry(code) is None:
        status = "Pending verification: code absent from the loaded official reference"
    if "HSN Verification Status" not in record:
        details = [record.get(field) for field in ("HSN reference status", "Product applicability", "Current tariff status")]
        status = "\n".join(str(value) for value in details if value) or "Pending verification"
    return {
        "Product Family": report_value(record, "Product Family", default=PRODUCT_FAMILIES.get(name, "Not determinable")),
        "Product Name": name,
        "Product Subtype": report_value(record, "Product Subtype", "Technical subtype"),
        "Standard / Part Number": report_value(record, "Standard / Part Number", "Part Number", "Part number", "Standard", default="Not available"),
        "Product Description": report_value(record, "Product Description", "Product description"),
        "Visible Markings": report_value(record, "Visible Markings", "Visible markings", "OCR text", default="Not available"),
        "Likely Application": report_value(record, "Likely Application", "Likely application"),
        "Manufacturing Route": report_value(record, "Manufacturing Route", "Manufacturing route", "Manufacturing process"),
        "Heat / Surface Treatment": report_value(record, "Heat / Surface Treatment", "Surface treatment"),
        "Raw Material": report_value(record, "Raw Material", "Material supplied"),
        "Raw Material Assumption": report_value(record, "Raw Material Assumption", "Material assumption", default="Not available"),
        "HSN 8-Digit Code": code,
        "HSN Tariff Description": report_value(record, "HSN Tariff Description", "Tariff description", default="Pending verification"),
        "GST Rate": report_value(record, "GST Rate", default="Pending verification"),
        "HSN Classification Justification": report_value(record, "HSN Classification Justification", "Review notes", "Requirements", default="Pending verification"),
        "Source / Reference": "\n".join(source) or "Not available",
        "HSN Verification Status": status,
    }


def report_image(record, images):
    """Load the original image once and resolve an occurrence's oriented pixel box."""
    source = record.get("Input path")
    if not source:
        return None, None
    path = Path(source).resolve()
    if path not in images:
        with Image.open(path) as image:
            images[path] = ImageOps.exif_transpose(image).convert("RGB")
    image = images[path]
    region = record.get("Region", "Whole image")
    box = (0, 0, image.width, image.height) if region == "Whole image" else tuple(int(value) for value in str(region).split(","))
    if len(box) != 4 or not (0 <= box[0] < box[2] <= image.width and 0 <= box[1] < box[3] <= image.height):
        raise ValueError("A report bounding box is outside its source image.")
    return path, box


def report_confidence(fields, members):
    """Qualitative completeness/reliability tier, not a calibrated probability."""
    value = fields["Confidence Level"]
    numeric = isinstance(value, (float, int)) and not isinstance(value, bool)
    statuses = " ".join(str(member[1].get("Recognition status", "")) for member in members).lower()
    low = (numeric and value < 0.6) or str(value).lower() == "low" or any(
        token in statuses for token in ("disagree", "no objects detected", "requires review", "review required")
    )
    reasons = []
    if low:
        reasons.append("Visual identification is weak, disputed or flagged for review.")
    if not numeric and str(value).lower() not in ("high", "medium", "low"):
        reasons.append("No measured image confidence is available.")
    uncertain = ("not determinable", "not available", "pending", "candidate", "estimate", "possibilities", "unverified")
    for column, explanation in [
        ("Raw Material", "Material type is undetermined or remains a candidate."),
        ("Raw Material Assumption", "Material assumptions require confirmation."),
        ("Manufacturing Route", "The actual manufacturing route is not established."),
        ("Heat / Surface Treatment", "Actual heat/surface treatment is not established."),
    ]:
        if any(token in str(fields[column]).lower() for token in uncertain):
            reasons.append(explanation)
    verified_hsn = all(
        str(member[1].get("HSN Verification Status", "")).lower() == "verified"
        and tariff_entry(fields["HSN 8-Digit Code"]) is not None
        for member in members
    )
    if not verified_hsn or fields["HSN 8-Digit Code"] == "Pending verification" or any(
        str(fields[column]).lower() in ("pending verification", "not available", "not determinable")
        for column in ("GST Rate", "HSN Tariff Description", "HSN Classification Justification")
    ):
        reasons.append("HSN applicability and GST require verification.")
    if any(report_value(member[1], "Input form", "Raw Material Input Form", "Stock form") == "Not determinable" for member in members):
        reasons.append("Raw material input form is not established.")
    if fields["Source / Reference"] == "Not available":
        reasons.append("A supporting catalogue, standard or tariff reference is unavailable.")
    strong_match = (numeric and value >= 0.85) or str(value).lower() == "high"
    level = "Low" if low else "High" if strong_match and not reasons else "Medium"
    existing = fields["Confidence Reason"]
    if existing != "Not available":
        reasons.append(str(existing))
    basis = "Rule-based report confidence; not a calibrated probability."
    return "\n".join([level, basis, *dict.fromkeys(reasons)])


def compact_report_row(fields, members):
    """Project processing evidence into the six requested presentation fields."""
    imported=members[0][1].get('Imported compact row')
    if imported:
        if len(imported) == 8:
            row = [imported[index] for index in (0, 1, 2, 4, 5, 6)]
        elif len(imported) == len(REPORT_COLUMNS):
            row = list(imported)
        else:
            raise ValueError('Unsupported imported report column count.')
        location = str(row[0]).partition('\n')[2]
        row[0] = str(fields['Item Number']) + '\n' + location
        return row
    forms = list(dict.fromkeys(str(report_value(member[1], "Input form", "Raw Material Input Form", "Stock form")) for member in members))
    code = fields["HSN 8-Digit Code"]
    # A historical table match does not verify applicability to this photograph.
    code_display = code if str(fields["HSN Verification Status"]).lower() == "verified" else (
        f"Candidate: {code}" if code != "Pending verification" else code
    )
    return [
        f"{fields['Item Number']}\nImages: {fields['Image Filename']}\n{fields['Image Location / Bounding Box']}\nQuantity detected: {fields['Quantity Detected']}",
        f"{fields['Product Family']} — {fields['Product Name']}\nSubtype: {fields['Product Subtype']}\nStandard / part number: {fields['Standard / Part Number']}",
        f"{fields['Product Description']}\nVisible markings: {fields['Visible Markings']}\nLikely application: {fields['Likely Application']}",
        f"{fields['Raw Material']}\nInput form: {'; '.join(forms)}\nAssumptions: {fields['Raw Material Assumption']}",
        f"{code_display}\nTariff description: {fields['HSN Tariff Description']}\nGST: {fields['GST Rate']}\nReason: {fields['HSN Classification Justification']}\nVerification: {fields['HSN Verification Status']}",
        f"{fields['Confidence Level']}\n{fields['Confidence Reason']}",
    ]


def build_report_products(records):
    """Group supported product identities, keeping distinct locations and conservative confidence."""
    images, occurrences = {}, {}
    for index, record in enumerate(records):
        path, box = report_image(record, images)
        occurrence = (str(path), box) if path else ("record", index)
        # Re-analyzing the same location does not create another physical component.
        occurrences[occurrence] = (index, record, path, box)
    products = {}
    assignments = {}
    for index, record, path, box in occurrences.values():
        fields = product_report_fields(record)
        identity = report_value(record, "Product identity", "Product ID", "Part Number", "Part number", default="")
        combined_part = report_value(record, "Standard / Part Number", default="")
        if not identity and record.get('Part identity reliable') is not False and combined_part and not re.match(r"^(DIN|ISO|BS|ASTM|IS|EN)\b", str(combined_part), re.IGNORECASE):
            identity = combined_part
        if identity:
            identity = ("part", str(identity))
        elif path:
            crop = images[path].crop(box)
            identity = ("pixels", crop.size, hashlib.sha256(crop.tobytes()).hexdigest())
        else:
            identity = ("unresolved", index)
        facts = tuple(str(fields[column]) for column in DETAIL_COLUMNS[3:17])
        dimensions = tuple(str(record.get(field, "")) for field in ("Dimensions", "Size", "Diameter", "Length"))
        key = (identity, facts, dimensions)
        product = products.setdefault(key, {"fields": fields, "members": [], "quantity": 0})
        quantity = record.get("Quantity Detected", 1)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            raise ValueError("Quantity Detected must be a positive integer.")
        product["quantity"] += quantity
        product["members"].append((index, record, path, box))
    rows = []
    for item_number, product in enumerate(products.values(), 1):
        members = product["members"]
        fields = dict(product["fields"])
        names, locations, scores, reasons = [], [], [], []
        for index, record, path, box in members:
            assignments[index] = item_number
            name = str(report_value(record, "Image Filename", "Image", default=path.name if path else "Not available"))
            if name not in names:
                names.append(name)
            location = ",".join(map(str, box)) if box else str(report_value(record, "Image Location / Bounding Box", "Region", default="Not available"))
            locations.append(f"{path or name}: {location}")
            score = record.get("CLIP score")
            if isinstance(score, (int, float)) and math.isfinite(score) and 0 <= score <= 1:
                scores.append(float(score))
            reason = record.get("Confidence Reason") or record.get("Recognition status")
            if reason and str(reason) not in reasons:
                reasons.append(str(reason))
        # Keep all provenance and review limitations when product instances are grouped.
        for column in ("Source / Reference", "HSN Classification Justification", "HSN Verification Status"):
            values = list(dict.fromkeys(str(product_report_fields(member[1])[column]) for member in members))
            fields[column] = "\n".join(values)
        supplied_levels = [member[1].get("Confidence Level") for member in members]
        if all(value is not None for value in supplied_levels) and len(set(map(str, supplied_levels))) == 1:
            confidence = supplied_levels[0]
        elif len(scores) == len(members):
            confidence = min(scores)
            reasons.insert(0, "Measured image-classification similarity; uncalibrated. " + ("Lowest observed score among grouped components." if len(members) > 1 else "Applies to image classification only."))
        else:
            confidence = "Not available"
        fields.update({"Item Number": item_number, "Image Filename": "\n".join(names),
                       "Image Location / Bounding Box": "\n".join(locations),
                       "Confidence Level": confidence, "Confidence Reason": "\n".join(reasons) or "Not available",
                       "Quantity Detected": product["quantity"]})
        confidence_text = report_confidence(fields, members)
        fields["Confidence Level"], fields["Confidence Reason"] = confidence_text.split("\n", 1)
        rows.append(compact_report_row(fields, members))
    # Also map repeated analyses to their retained occurrence number.
    for index, record in enumerate(records):
        path, box = report_image(record, images)
        if path:
            retained = occurrences[(str(path), box)][0]
            assignments[index] = assignments[retained]
    return rows, assignments, images


def write_report_annotations(records, assignments, images, folder):
    """Number all boxes with their grouped Excel item number on fresh source images."""
    from PIL import ImageFont

    outputs = {}
    for path, source in images.items():
        image = source.copy()
        drawing = ImageDraw.Draw(image)
        size = max(14, image.width // 70)
        font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", size) if Path("C:/Windows/Fonts/segoeui.ttf").is_file() else ImageFont.load_default()
        drawn = set()
        for index, record in enumerate(records):
            source_path, box = report_image(record, images)
            if source_path != path or box in drawn:
                continue
            drawn.add(box)
            number = str(assignments[index])
            drawing.rectangle(box, outline="#EA580C", width=max(2, image.width // 400))
            left, top, right, bottom = drawing.textbbox(box[:2], number, font=font)
            drawing.rectangle((left, top, right + 6, bottom + 4), fill="#EA580C")
            drawing.text((left + 3, top), number, fill="white", font=font)
        filename = f"{path.stem}_{hashlib.sha256(str(path).encode()).hexdigest()[:8]}.png"
        target = folder / filename
        image.save(target)
        outputs[path] = target
    return outputs


def analyze_image(path, crop=None):
    path = Path(path).resolve()
    start = perf_counter()
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    if crop is not None:
        left, top, right, bottom = crop
        if not (0 <= left < right <= image.width and 0 <= top < bottom <= image.height):
            raise ValueError("Crop must be inside the oriented image and have positive width and height.")
        image = image.crop(crop)
    label, score = predict_photo(image)
    record = {
        "Image": path.name, "Input path": str(path),
        "Region": ",".join(map(str, crop)) if crop else "Whole image",
        "Predicted class": label, "Reviewed class": label, "Scored class": label, "CLIP score": float(score),
        "Recognition status": "Review required" if score < 0.6 else "Unreviewed prediction",
        "Detector": "Manual region" if crop else "Whole image",
        "Detection label": "", "Detection score": "", "Detection prompt": "", "Annotated image": "",
        "Model": MODEL_ID, "Elapsed seconds": round(perf_counter() - start, 3),
        "Processed UTC": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **resolve_review(label, "Unknown", False),
    }
    return enrich_image(record, image)


def detector_agrees(label, detector_label):
    terms = {
        "Hexagonal nut": ("nut",), "Bolt": ("bolt",), "Screw": ("screw",),
        "Washer": ("washer",), "Bearing": ("bearing",), "Gear": ("gear",),
        "Spring": ("spring",), "Shaft": ("shaft",), "Bushing": ("bushing",),
        "Clamp": ("clamp",),
    }
    return any(re.search(r"\b" + term + r"s?\b", detector_label.lower()) for term in terms.get(label, ()))



def analyze_objects(path, threshold=0.3, output_dir=None, prompt=None):
    from object_detector import detect_objects, MODEL_ID as DETECTOR_ID, PROMPT as DEFAULT_PROMPT

    path = Path(path).resolve()
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    prompt = prompt or DEFAULT_PROMPT
    detections = detect_objects(image, threshold, prompt=prompt)
    if not detections:
        raise NoDetectionsError("No components detected at this threshold. Try a manual region or a lower threshold.")
    records = []
    drawing = ImageDraw.Draw(image)
    for index, detection in enumerate(detections, 1):
        if not isinstance(detection.get('score'), (int, float)) or not MINIMUM_PREDICTION_SCORE < detection['score'] <= 1:
            continue
        record = analyze_image(path, detection["box"])
        record.update({
            "Detector": DETECTOR_ID, "Detection label": detection["label"],
            "Detection score": detection["score"], "Detection prompt": prompt,
        })
        if not accepted_prediction(record):
            continue
        if not detector_agrees(record["Predicted class"], detection["label"]):
            record["Recognition status"] += "; Detector/classifier disagree; review required"
            if "Image evidence" in record:
                apply_evidence(record, record["Image evidence"])
        records.append(record)
        drawing.rectangle(detection["box"], outline="#EA580C", width=max(2, image.width // 400))
        drawing.text(detection["box"][:2], f"{len(records)}. {record['Predicted class']}", fill="#B91C1C", stroke_width=1, stroke_fill="white")
    if not records:
        raise NoAcceptedPredictionsError('No products passed the >50% classifier and detector score filter. Try a clearer photograph or a manual crop.')
    output_dir = Path(output_dir or ROOT / "outputs" / "detections")
    output_dir.mkdir(parents=True, exist_ok=True)
    annotated = output_dir / f"{path.stem}_{uuid4().hex[:12]}.jpg"
    image.save(annotated, quality=92)
    for record in records:
        record["Annotated image"] = str(annotated.resolve())
    return records


def apply_review(record, label, material, reviewed, **details):
    updated = dict(record)
    updated["Reviewed class"] = label
    updated["Recognition status"] = "User reviewed" if reviewed else ("Review required" if record.get("CLIP score",0) < 0.6 else "Unreviewed prediction")
    if updated.pop('Imported compact row',None) is not None and material!='Unknown':
        updated['Raw Material']=material+' (user supplied)'
    if not reviewed and record.get("Detection label") and not detector_agrees(record.get("Predicted class", ""), record["Detection label"]):
        updated["Recognition status"] = "Detector/classifier disagree; review required"
    updated.update(resolve_review(label, material, reviewed, **details))
    independent_status = updated.get("Independent recognition self-check", "")
    if "review required" in independent_status.lower():
        updated["Recognition status"] += "; " + independent_status
    if "Image evidence" in updated:
        apply_evidence(updated, updated["Image evidence"])
    return updated


def export_report(records, output):
    # Preserve the existing standalone Python application's export entry point.
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    # Legacy explicit records without model scores remain supported. Every
    # model prediction must pass the same rule as the UI and numbered images.
    records = [record for record in records if 'CLIP score' not in record or accepted_prediction(record)]
    if not records:
        raise ValueError("Run at least one prediction before exporting.")
    output = Path(output).resolve()
    if output.suffix.lower() != ".xlsx":
        raise ValueError("Report output must use the .xlsx extension.")
    output.parent.mkdir(parents=True, exist_ok=True)
    rows, assignments, images = build_report_products(records)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Product_Classification"
    sheet.append(REPORT_COLUMNS)
    for row in rows:
        sheet.append(row)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(REPORT_COLUMNS))}{sheet.max_row}"
    sheet.row_dimensions[1].height = 42
    widths = [50, 42, 65, 58, 72, 68]
    for index, header in enumerate(REPORT_COLUMNS, 1):
        sheet.column_dimensions[get_column_letter(index)].width = widths[index - 1]
        cell = sheet.cell(1, index)
        cell.font = Font(bold=True, color="FFFFFF", size=11)
        cell.fill = PatternFill("solid", fgColor="17324D")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        for row_number in range(2, sheet.max_row + 1):
            cell = sheet.cell(row_number, index)
            if isinstance(cell.value, str):
                cell.data_type = "s"
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if row_number % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="EEF3F8")
            if header == "HSN Code":
                cell.number_format = "@"
    for row_number in range(2, sheet.max_row + 1):
        line_counts = []
        for index in range(1, len(REPORT_COLUMNS) + 1):
            width = sheet.column_dimensions[get_column_letter(index)].width
            value = str(sheet.cell(row_number, index).value or "")
            line_counts.append(sum(max(1, math.ceil(len(line) / (width * 0.85))) for line in value.split("\n")))
        sheet.row_dimensions[row_number].height = min(409, max(64, max(line_counts) * 15 + 6))
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.print_title_rows = "1:1"
    temporary = None
    annotation_folder = None
    committed = False
    annotated = {}
    try:
        if images:
            annotation_folder = Path(tempfile.mkdtemp(prefix=f"{output.stem}_annotations_", dir=output.parent))
            annotated = write_report_annotations(records, assignments, images, annotation_folder)
        # The combined item/location cell opens its numbered image.
        for row_number, row in enumerate(rows, 2):
            item_number = int(row[0].split("\n", 1)[0])
            member = next(index for index, item in assignments.items() if item == item_number)
            source = records[member].get("Input path")
            if source and Path(source).resolve() in annotated:
                target = annotated[Path(source).resolve()]
                cell = sheet.cell(row_number, 1)
                cell.hyperlink = os.path.relpath(target, output.parent)
                cell.hyperlink.tooltip = "Open image annotated with report item numbers"
                cell.font = Font(color="0563C1", underline="single")
        with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".xlsx", delete=False) as handle:
            temporary = Path(handle.name)
        workbook.save(temporary)
        os.replace(temporary, output)
        committed = True
        for index, record in enumerate(records):
            record["Report item number"] = assignments[index]
            source = record.get("Input path")
            if source and Path(source).resolve() in annotated:
                record["Report annotated image"] = str(annotated[Path(source).resolve()])
                record["Annotated image"] = record["Report annotated image"]
    finally:
        workbook.close()
        if temporary and temporary.exists():
            temporary.unlink()
        if not committed and annotation_folder is not None:
            # Only this export's newly allocated asset directory is cleaned up.
            shutil.rmtree(annotation_folder)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "outputs" / "image_report.xlsx")
    parser.add_argument("--detect", action="store_true", help="Detect and classify multiple components")
    parser.add_argument("--threshold", type=float, default=0.3)
    parser.add_argument("--prompt", help="Lowercase period-separated detection targets")
    parser.add_argument("--crop", type=int, nargs=4, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    args = parser.parse_args()
    if args.detect and args.crop:
        parser.error("--detect and --crop describe different input modes; choose one.")
    records, errors = [], []
    for path in args.images:
        try:
            results = analyze_objects(path, args.threshold, prompt=args.prompt) if args.detect else [analyze_image(path, args.crop)]
            records.extend(results)
            for result in results:
                print(f"{path.name}: {result['Predicted class']} ({result['CLIP score']:.1%})", flush=True)
        except Exception as error:
            errors.append({"Image": str(path), "Error": str(error)})
            print(f"{path}: FAILED: {error}", flush=True)
    if records:
        print(f"Report: {export_report(records, args.output)}")
    if errors:
        error_file = args.output.with_suffix(".errors.json")
        error_file.parent.mkdir(parents=True, exist_ok=True)
        error_file.write_text(json.dumps(errors, indent=2), encoding="utf-8")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
