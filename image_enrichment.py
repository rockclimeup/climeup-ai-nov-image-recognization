"""Image evidence enrichment. Appearance and marking interpretations remain qualified."""
from functools import lru_cache
import json
from pathlib import Path
import re

import numpy as np
from PIL import Image

OCR_ROOT = Path(__file__).resolve().parent / ".model_cache" / "ocr"
STAINLESS_SOURCE = "https://bssa.org.uk/bssa_articles/stainless-steel-bs-en-iso-3506-fastener-grades-a1-a2-a3-a4-a5-3/"
METRIC_SOURCE = "https://www.trfastenings.com/knowledge-base/metric-screws/screws-and-bolts-material-properties"

APPLICATIONS = {
    "Hexagonal nut": "Likely use: securing threaded mechanical joints",
    "Bolt": "Likely use: fastening mechanical assemblies",
    "Screw": "Likely use: fastening components; mating material depends on screw type",
    "Washer": "Likely use: distributing fastener loads or providing spacing",
    "Bearing": "Likely use: supporting relative motion and reducing friction",
    "Bushing": "Likely use: guiding or supporting shafts; exact function requires specifications",
    "Gear": "Likely use: transmitting rotary motion and torque",
    "Spring": "Likely use: storing elastic energy, return force or load support",
    "Shaft": "Likely use: supporting rotating parts or transmitting torque",
    "Clamp": "Likely use: holding or securing components",
}
ROUTES = {
    "Hexagonal nut": "cold forming/forging or machining, followed by internal threading",
    "Bolt": "heading/forging or machining, followed by thread rolling or cutting",
    "Screw": "heading or machining, followed by thread forming or cutting",
    "Washer": "blanking/punching or machining",
    "Bearing": "forming/machining and precision finishing; treatment depends on bearing type",
    "Bushing": "machining, forming or powder metallurgy",
    "Gear": "forming/casting and machining, or gear cutting; finishing depends on specification",
    "Spring": "wire or strip forming/coiling; subsequent treatment depends on material",
    "Shaft": "turning/machining from stock or a forged blank",
    "Clamp": "forming, casting or machining, depending on construction",
}
ROUTES.update({
    "Connecting rod": "forging or casting followed by machining; process requires specification",
    "Crankshaft": "forging or casting followed by journal machining and finishing",
    "Yoke": "forging or casting followed by machining",
    "Flange": "forging, plate cutting or casting followed by machining",
    "Hub": "forging or casting followed by machining",
    "Bracket": "sheet cutting, punching and bending, or casting/machining",
    "Sheet-metal housing": "sheet blanking, stamping, bending and joining",
    "Casting": "casting followed by fettling and machining, if the casting identity is confirmed",
    "Pin": "turning, cutting and grinding from bar stock",
    "Sleeve": "turning/boring from bar or tube stock",
    "Spacer": "turning/cutting from bar or tube stock",
    "Pipe": "seamless tube forming or welded rolled strip; route not visually established",
    "Pipe elbow": "tube bending, forging or casting followed by finishing",
    "Pipe tee": "forming, forging, welding or casting followed by finishing",
    "Pipe fitting": "forming, forging or casting and machining",
    "Roller chain": "plate stamping, pin/roller forming, machining and assembly",
    "Sprocket": "blank forming and tooth cutting/machining",
    "Valve": "body casting/forging and machining; internal construction not determinable",
    "Pump impeller": "casting or machining and balancing",
    "Pump housing": "casting or fabrication and machining",
    "Coupling": "forging/casting or machining from bar stock",
    "Rivet": "cold heading or machining",
    "Leaf spring": "strip cutting and forming; treatment depends on material specification",
})
INPUT_FORMS = {
    "Fasteners": "bar or wire", "Bearings and bearing parts": "bar, tube or forged ring",
    "Gears, shafts and couplings": "bar or forged blank", "Springs": "wire or strip",
    "Forgings": "billet or bar", "Stampings and sheet-metal components": "rolled sheet or strip",
    "Steel castings": "molten metal charge", "Machined and turned components": "bar or tube",
    "Tubes, pipes and fittings": "tube, strip or forged/cast blank", "Chains and sprockets": "sheet, bar or forged blank",
    "Valve and pump parts": "cast/forged blank or bar",
}
MATERIAL_ASSUMPTIONS = {
    'Fasteners': 'Carbon steel; stainless steel is an alternative',
    'Bearings and bearing parts': 'Bearing steel; stainless steel is an alternative',
    'Gears, shafts and couplings': 'Carbon or alloy steel',
    'Springs': 'Spring steel; stainless spring steel is an alternative',
    'Forgings': 'Carbon or alloy steel',
    'Stampings and sheet-metal components': 'Low-carbon sheet steel; stainless steel is an alternative',
    'Steel castings': 'Cast steel; cast iron cannot be excluded from appearance',
    'Machined and turned components': 'Carbon steel; alloy steel, stainless steel and non-ferrous alloys are alternatives',
    'Tubes, pipes and fittings': 'Carbon steel; stainless steel is an alternative',
    'Chains and sprockets': 'Carbon or alloy steel',
    'Valve and pump parts': 'Steel or cast iron; stainless steel and non-ferrous alloys are alternatives',
}
SUBTYPES = {
    "Bolt": ["hexagon-head bolt", "socket-head bolt", "round-head carriage bolt"],
    "Screw": ["machine screw", "self-tapping screw", "wood screw"],
    "Washer": ["plain flat washer", "split spring washer", "toothed lock washer"],
    "Bearing": ["ball bearing", "tapered roller bearing", "plain sleeve bearing"],
    "Bushing": ["plain cylindrical sleeve bushing", "flanged sleeve bushing"],
    "Gear": ["spur gear", "helical gear", "bevel gear", "worm gear"],
    "Spring": ["helical compression spring", "helical extension spring", "torsion spring"],
    "Shaft": ["plain cylindrical shaft", "splined shaft"],
    "Clamp": ["band clamp", "C-clamp", "pipe clamp"],
}


@lru_cache(maxsize=1)
def load_ocr():
    from rapidocr import RapidOCR

    manifest = json.loads((OCR_ROOT / "models.json").read_text(encoding="utf-8"))
    params = {
        "Global.log_level": "error",
        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    }
    for stage in ("Det", "Cls", "Rec"):
        path = OCR_ROOT / manifest[stage]
        if not path.is_file():
            raise RuntimeError("OCR weights are missing. Run prepare_ocr.py.")
        params[f"{stage}.model_path"] = str(path)
    return RapidOCR(params=params)


def read_markings(image):
    try:
        import cv2
        engine = load_ocr()
        rgb = np.asarray(image.convert("RGB"))
        scale = min(3, max(1, 500 / max(min(image.size), 1)))
        if scale > 1:
            rgb = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        result = engine(rgb[:, :, ::-1].copy())
        lines = []
        if result.txts is not None:
            for text, score in zip(result.txts, result.scores):
                if float(score) >= 0.6:
                    lines.append({"text": str(text).strip(), "score": float(score)})
        return lines, "OCR completed" if lines else "No legible markings found"
    except Exception as error:
        return [], f"OCR unavailable: {error}"


def observe_colour(image):
    import cv2

    small = image.convert("RGB").copy()
    small.thumbnail((512, 512))
    pixels = np.asarray(small)
    height, width = pixels.shape[:2]
    mask = np.zeros((height, width), dtype=np.uint8)
    try:
        cv2.setRNGSeed(42)
        cv2.grabCut(pixels, mask, (1, 1, width - 2, height - 2),
                    np.zeros((1, 65)), np.zeros((1, 65)), 3, cv2.GC_INIT_WITH_RECT)
        foreground = (mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)
    except cv2.error:
        foreground = np.zeros_like(mask, dtype=bool)
    if foreground.mean() < 0.02:
        foreground = np.zeros_like(mask, dtype=bool)
        foreground[height // 5:height * 4 // 5, width // 5:width * 4 // 5] = True
    selected = cv2.cvtColor(pixels, cv2.COLOR_RGB2HSV)[foreground]
    if not len(selected):
        return "Not determinable"
    hue, saturation, value = np.median(selected, axis=0)
    if value < 75:
        return "dark/black"
    if saturation < 45:
        return "silvery-grey" if value < 230 else "bright neutral"
    if 15 <= hue <= 40 and value >= 140:
        return "yellow/gold-toned"
    if hue < 25:
        return "brown/copper-toned"
    if 85 <= hue <= 135:
        return "blue-toned"
    return "coloured"


def predict_subtype(image, label):
    choices = SUBTYPES.get(label)
    if label == "Hexagonal nut":
        return "Hexagonal nut (visual classification)"
    if not choices:
        return "Not determinable"
    import torch
    from photo_classifier import load_model

    processor, model = load_model()
    inputs = processor(text=[f"a photo of a metal {name}" for name in choices],
                       images=image, return_tensors="pt", padding=True)
    with torch.inference_mode():
        scores = model(**inputs).logits_per_image[0].softmax(dim=0)
    top = scores.argsort(descending=True)
    if scores[top[0]].item() >= 0.65 and (scores[top[0]] - scores[top[1]]).item() >= 0.15:
        return f"Candidate: {choices[top[0].item()]} (visual estimate)"
    return "Not determinable"


def material_from_markings(label, lines):
    high_confidence = "\n".join(line["text"].upper().replace("–", "-") for line in lines if line["score"] >= 0.9)
    high_confidence = re.sub(r"\b(?:P/N|PART\s*(?:NO\.?|NUMBER))\s*[:#]?\s*[A-Z0-9][A-Z0-9._-]*", "", high_confidence)
    stainless = set(re.findall(r"\bA([24])\s*[- ]\s*(50|70|80)\b", high_confidence))
    materials = []
    if label in ("Hexagonal nut", "Bolt", "Screw"):
        for group, strength in sorted(stainless):
            materials.append((f"A{group}-group austenitic stainless steel (marking-based candidate)",
                              f"OCR A{group}-{strength} interpreted using stainless fastener marking conventions; exact alloy and authenticity require verification.",
                              STAINLESS_SOURCE, ""))
    explicit = set(re.findall(r"\b(?:AISI|SUS)\s*[-:]?\s*(304L?|316L?)\b", high_confidence))
    for grade in sorted(explicit):
        materials.append((f"Stainless steel {grade} (marking-based candidate)",
                          f"OCR contains an explicit AISI/SUS {grade} designation; verify the original marking and material certificate.",
                          STAINLESS_SOURCE, ""))
    if label in ("Bolt", "Screw"):
        grades = set(re.findall(r"(?<![\w.])(8\.8|10\.9|12\.9)(?![\w.])", high_confidence))
        for grade in sorted(grades):
            family = "Alloy steel" if grade == "12.9" else "Carbon or alloy steel"
            materials.append((f"{family} (property-class marking candidate)",
                              f"OCR property class {grade} is a mechanical grade, not an exact alloy designation; verify the original marking.",
                              METRIC_SOURCE,
                              f"If the {grade} marking is valid, quenched-and-tempered condition is indicated by that property class; actual treatment and surface coating remain unverified."))
    # Explicit grade designations only: bare numbers and arbitrary part IDs are
    # deliberately excluded. These identify a marking candidate, not chemistry.
    bearing = re.search(r"\b(?:100\s*CR\s*6|(?:SAE|AISI)\s*[-:]?\s*52100)\b", high_confidence)
    if bearing:
        materials.append(("Chromium bearing steel 100Cr6 / SAE 52100 (marking-based candidate)",
                          "Explicit bearing-steel designation read by OCR; verify marking authenticity and material certificate.",
                          "https://steelnavigator.ovako.com/steel-grades/100cr6/", ""))
    for designation, grade in (("1.4301", "304"), ("1.4404", "316L")):
        if re.search(r"\bEN\s*[-:]?\s*" + re.escape(designation) + r"\b", high_confidence):
            if not any(f"steel {grade} (" in item[0] for item in materials):
                materials.append((f"Stainless steel {grade} (marking-based candidate)",
                                  f"Explicit EN {designation} marking; verify OCR and material certificate.",
                                  "https://www.outokumpu.com/en/expertise/2022/alternative-grades-deliver-nickel-alloyed-performance-without-the-volatile-pricing", ""))
    if len(materials) != 1:
        reason = "Conflicting or multiple grade markings; material requires verification." if materials else ""
        return "Not determinable", reason, "", ""
    return materials[0]


def apply_evidence(record, evidence):
    label = record.get("Reviewed class") or record["Predicted class"]
    lines = evidence["markings"]
    colour = evidence["colour"]
    material, basis, source, heat = material_from_markings(label, lines)
    supplied = record.get("Material supplied", "Unknown")
    if supplied != "Unknown":
        material = f"{supplied} (user supplied)"
        basis = "Material value supplied by reviewer; image appearance does not independently confirm it."
    if not basis:
        basis = f"Observed {colour} appearance. Colour alone does not establish steel type, alloy grade or coating chemistry."
    if material == 'Not determinable':
        record['Material evidence needed'] = 'Upload a close-up of grade markings, identify an exact manufacturer/part number, or supply a material certificate.'
        basis += ' Required evidence: ' + record['Material evidence needed']
    else:
        record.pop('Material evidence needed', None)
    from component_taxonomy import family_of
    form = INPUT_FORMS.get(family_of(label))
    record["Input form"] = f"Assumption from proposed category: {form}; not established from photograph" if form else "Not determinable"
    if form:
        basis += " " + record["Input form"] + "."
    subtype = record.get("Technical subtype") or (evidence.get("subtype", "Not determinable") if evidence.get("class_label") == label else "Not determinable")
    record.update({
        "Image evidence": evidence,
        "Visible Markings": "; ".join(line["text"] for line in lines) or "Not available",
        "Product Subtype": subtype,
        "Likely Application": APPLICATIONS.get(label, "Not determinable") + " (category-based estimate)" if label in APPLICATIONS else "Not determinable",
        "Manufacturing Route": f"Not determinable from image; category-based possibilities include {ROUTES[label]}." if label in ROUTES else "Not determinable",
        "Heat / Surface Treatment": heat or f"Observed {colour} finish; coating chemistry and heat treatment not determinable from image.",
        "Raw Material": material,
        "Raw Material Assumption": basis,
        "Image evidence reference": source,
        "Confidence Reason": f"{record['Recognition status']}. Material interpretation is evidence-based and unverified. {evidence['ocr_status']}. Visual subtype estimates are uncalibrated.",
    })
    standard = re.search(r"\b(DIN|ISO|ASTM|EN)\s*[-:]?\s*([A-Z]?\s*\d{2,5}(?:[-.]\d{1,3})?)\b",
                         " ".join(line["text"].upper() for line in lines if line["score"] >= 0.9))
    record["Standard / Part Number"] = (standard.group(1) + " " + standard.group(2).replace(" ", "")) if standard else "Not available"
    part = re.search(r"\b(?:P/N|PART\s*(?:NO\.?|NUMBER))\s*[:#]?\s*([A-Z0-9][A-Z0-9._-]{2,})\b",
                     " ".join(line["text"].upper() for line in lines if line["score"] >= 0.9))
    if part:
        record["Part Number"] = part.group(1)
        record["Standard / Part Number"] = part.group(1)
    catalogue = record.get("Catalogue evidence")
    if catalogue and catalogue.get('label')!=label:
        catalogue=None
    if catalogue:
        record["Standard / Part Number"] = (catalogue['part']+' (designation only; manufacturer unconfirmed)' if catalogue.get('match_type')=='designation_reference' else catalogue["brand"] + " " + catalogue["part"])
        record["Image evidence reference"] = source + "\n" + catalogue["source"] + "; " + catalogue["scope"]
        record['Product Subtype']=catalogue['subtype']+' (manufacturer reference; photo identity unverified)'
        facts=catalogue.get('facts',{})
        record['Product Description'] = record.get('Product Description','')
        record['Catalogue specification summary']='; '.join(f'{key}: {value}' for key,value in facts.items())
        if facts.get('material') and supplied=='Unknown':
            record['Raw Material']=facts['material']+' (manufacturer reference; photo identity unverified)'
            record['Raw Material Assumption']='Material stated for the exact catalogue designation; depends on correct OCR identity and authentic product. '+record.get('Raw Material Assumption','')
        elif catalogue.get('match_type')=='designation_reference' and supplied=='Unknown' and material=='Not determinable' and not basis.startswith('Conflicting'):
            # A shared designation does not establish manufacturer or alloy.
            # Present source-backed alternatives separately from the rule facts;
            # they must never satisfy confirmed-material requirements for HSN.
            from reference_database import catalogue_rows
            references = [row for row in catalogue_rows() if row['part']==catalogue['part'] and row['label']==label and row.get('facts',{}).get('material')]
            choices = sorted({row['facts']['material'] for row in references})
            if choices:
                record['Raw Material']='Candidate: '+' / '.join(choices)+' (catalogue-designation assumption; unverified)'
                record['Raw Material Assumption']='Material listed by reference manufacturers for this designation; the photographed manufacturer, alloy and authenticity are unconfirmed. '+record['Raw Material Assumption']
    if record['Raw Material'] != 'Not determinable':
        record.pop('Material evidence needed', None)
    elif not basis.startswith('Conflicting'):
        assumption = MATERIAL_ASSUMPTIONS.get(family_of(label))
        if label == 'Bushing':
            assumption = 'Steel or bronze; polymer and sintered-metal alternatives cannot be excluded'
        elif label == 'Bearing cage':
            assumption = 'Steel, brass or polymer; construction requires verification'
        # Product category, not colour, supplies the estimate. These words
        # never enter the confirmed-material facts used by the HSN rule engine.
        if assumption:
            record['Raw Material'] = 'Assumed: '+assumption+' (category-based estimate; unverified)'
            record['Raw Material Assumption'] = 'Assumes the predicted product category and a conventional steel-product application are correct; exact grade and chemistry are not identified. '+record['Raw Material Assumption']
            if family_of(label)=='Fasteners':
                record['Image evidence reference'] += '\nGeneral material options only, not product identity: https://www.trfastenings.com/knowledge-base/materials'
    description = record.get("Product description") or label
    record["Product Description"] = f"{description}. Observed surface appearance: {colour}."
    if catalogue:
        record['Product Description']+=' Manufacturer specifications: '+record.get('Catalogue specification summary','')+'.'
    independent = record.get("Independent caption evidence", {})
    gallery = record.get("Gallery evidence", {})
    if independent.get("status") == "available":
        record["Product Description"] += " Independent model description (unverified): " + independent["caption"]
        if gallery.get('label')==label and gallery.get('status')=='available' and gallery.get('source'):
            record["Image evidence reference"] = record.get("Image evidence reference", "") + "\nVisual reference only: " + gallery['source']
        if re.search(r"\b(brass|copper|aluminium|aluminum|plastic|rubber|cast iron)\b", independent["caption"], re.I):
            record["Raw Material Assumption"] += " Possible non-steel material mentioned by independent model; not established from appearance. Confirm before HSN classification."
    from tariff_rules import enrich_classification
    from part_name_lookup import apply_name_reference
    record=apply_name_reference(enrich_classification(record))
    if not lines and supplied=='Unknown' and not catalogue:
        note='No visible markings were read. Raw material and HSN alternatives are category-based assumptions and may be incorrect; confirm the material and product specification before use.'
        for field in ('Raw Material Assumption','Requirements','Confidence Reason'):
            if note not in str(record.get(field,'')):
                record[field]=str(record.get(field,''))+' '+note
        record['Confidence Level']='Low'
    return record


def enrich_image(record, image):
    from independent_recognition import describe, compare_routes
    from reference_gallery import match_reference
    # Caption route receives pixels only, never the CLIP label or its prompts.
    independent = describe(image)
    try:
        gallery = match_reference(image)
    except (OSError, ValueError, RuntimeError) as error:
        gallery = {"label": "Unknown / unsupported", "status": "Gallery unavailable: " + str(error)}
    status = compare_routes(gallery["label"], independent)
    record.update({"Independent caption evidence": independent, "Gallery evidence": gallery,
                   "Independent recognition self-check": status})
    if status.startswith("Independent routes agree"):
        from hsn_review import resolve_review
        chosen = gallery["label"]
        record["Text-prompt prediction"] = record["Predicted class"]
        record["Predicted class"] = record["Reviewed class"] = chosen
        record.update(resolve_review(chosen, "Unknown", False))
        record["Recognition status"] = status + "; independent evidence is unverified"
        # The old text softmax is not a confidence score for the consensus label.
        record["Confidence Level"] = "Medium"
    elif "review required" in status.lower():
        record["Recognition status"] += "; " + status
    lines, status = read_markings(image)
    from catalogue_lookup import lookup_markings,lookup_candidates,lookup_designation
    record['Catalogue lookup status']=lookup_candidates(lines)['status']
    catalogue = lookup_markings(lines)
    if catalogue is None:
        catalogue=lookup_designation(lines,record.get('Predicted class'))
        if catalogue:
            record['Catalogue evidence']=catalogue
            record['Part identity reliable']=False
            record['Recognition status']+='; Shared designation reference only; manufacturer and actual dimensions unverified'
    if catalogue and record.get("Product reviewed") != "Yes":
        from hsn_review import resolve_review
        record["Catalogue evidence"] = catalogue
        record["Predicted class"] = record["Reviewed class"] = catalogue["label"]
        record.update(resolve_review(catalogue["label"], "Unknown", False))
        record["Recognition status"] += ("; Shared catalogue dimensions are conditional" if catalogue.get('match_type')=='designation_reference' else "; Manufacturer and part number match the loaded catalogue; authenticity requires review")
    try:
        subtype = predict_subtype(image, record["Predicted class"])
    except Exception:
        subtype = "Not determinable"
    evidence = {"markings": lines, "ocr_status": status, "colour": observe_colour(image), "subtype": subtype, "class_label": record["Predicted class"]}
    return apply_evidence(record, evidence)
