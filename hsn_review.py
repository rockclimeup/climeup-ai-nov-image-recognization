"""Technical subtype selection and auditable human HSN confirmation."""
from datetime import date
from urllib.parse import urlparse

from hsn_reference import ENTRIES, SOURCE, CHECKED, lookup_hsn
from tariff_evidence import enrich_tariff

# Each option refers to an entry verified in the cited government tariff document.
# These options are selected from technical product data by the reviewer.
OPTIONS = {
    "Hexagonal nut": {"Iron/steel threaded nut": ("73181600", 830)},
    "Bolt": {"Other iron/steel screw or bolt": ("73181500", 830)},
    "Washer": {"Plain iron/steel washer": ("73182200", 830), "Iron/steel spring or lock washer": ("73182100", 830)},
    "Spring": {"Iron/steel helical spring": ("73202000", 831)},
    "Bushing": {"Plain shaft bearing": ("84833000", 963)},
    "Screw": {"Iron/steel self-tapping screw": ("73181400", 830), "Other iron/steel screw or bolt": ("73181500", 830)},
    "Gear": {"Separate toothed transmission wheel": ("84839000", 963), "Gearing assembly": ("84834000", 963)},
    "Shaft": {"Other transmission shaft; exclude specified crankshafts": ("84831099", 963)},
    "Bearing": {"Other radial ball bearing, bore <=50mm": ("84821020", 961)},
    "Clamp": {},
}
DESCRIPTIONS = {
    "Hexagonal nut": "Internally threaded fastener",
    "Bolt": "Threaded fastener with a head",
    "Washer": "Ring-shaped fastening accessory",
    "Spring": "Elastic coiled component",
    "Bushing": "Sleeve-shaped mechanical component",
    "Screw": "Threaded fastening component",
    "Gear": "Toothed mechanical transmission component",
    "Shaft": "Cylindrical mechanical component",
    "Bearing": "Mechanical bearing component",
    "Clamp": "Mechanical fastening or holding component",
}


def resolve_review(label, material, reviewed, subtype="", reviewer="", evidence_url="", evidence_date="", notes="", manual_code=""):
    result = lookup_hsn(label, material, reviewed)
    # Current official corroboration confirms these codes are discussed in Budget 2026.
    # It does not prove complete amendment coverage or applicability to an individual item.
    result["Additional official source"] = ""
    result["Additional source scope"] = ""
    if label in ("Hexagonal nut", "Bolt"):
        result["Additional official source"] = "https://www.indiabudget.gov.in/doc/cen/dojstru1.pdf"
        result["Additional source scope"] = "Budget 2026, PDF page 16: corroborates nuts 73181600 and other screws/bolts 73181500; later amendments not exhaustively checked"
    result.update({
        "Technical subtype": subtype, "Product description": DESCRIPTIONS.get(label, ""),
        "Description basis": "Category template; verify against product specification",
        "Reviewer": reviewer.strip(), "Verification evidence URL": evidence_url.strip(),
        "Verification evidence date": evidence_date.strip(), "Review notes": notes.strip(),
        "Reviewer confirmed HSN": "", "Reviewer supplied HSN": manual_code.strip(),
    })
    option = OPTIONS.get(label, {}).get(subtype)
    if subtype and option is None:
        raise ValueError("Choose a supported technical subtype for this class.")
    if option:
        result.update({
            "HSN candidate": option[0], "Tariff description": subtype,
            "HSN reference status": "Entry checked in cited government document",
            "Source URL": SOURCE, "Source page": option[1], "Reference checked": CHECKED,
        })
    manual_code = manual_code.strip()
    if manual_code:
        if not (len(manual_code) == 8 and manual_code.isascii() and manual_code.isdecimal()):
            raise ValueError("A reviewer-supplied HSN must contain eight digits.")
        if not (evidence_url and evidence_date):
            raise ValueError("A reviewer-supplied HSN requires an official reference URL and verification date.")
        option = (manual_code, "")
        result.update({
            "HSN candidate": manual_code, "Tariff description": "Reviewer-supplied classification; see review notes",
            "HSN reference status": "User-supplied code; application has not validated the official source contents",
            "Source URL": evidence_url, "Source page": "", "Reference checked": "",
        })
    requires_steel = (manual_code.startswith("73") if manual_code else label in ("Hexagonal nut", "Bolt", "Washer", "Spring", "Screw"))
    if requires_steel and material != "Iron or steel":
        result["Product applicability"] = "Material confirmation required"
    elif reviewed and option:
        result["Product applicability"] = "Technical subtype and identity reviewed by user"
    if evidence_url or evidence_date:
        host = urlparse(evidence_url).hostname or ""
        if not (host.endswith(".gov.in") or host.endswith(".nic.in")) or urlparse(evidence_url).scheme != "https":
            raise ValueError("Use an HTTPS official Indian government source URL for HSN evidence.")
        try:
            checked = date.fromisoformat(evidence_date)
        except ValueError as error:
            raise ValueError("Enter the evidence date as YYYY-MM-DD.") from error
        if checked > date.today():
            raise ValueError("Verification date cannot be in the future.")
        if not (reviewed and option and reviewer.strip() and notes.strip()):
            raise ValueError("HSN confirmation requires a reviewed subtype, reviewer name and verification notes.")
        if requires_steel and material != "Iron or steel":
            raise ValueError("Confirm iron/steel material before confirming this HSN.")
        result["Reviewer confirmed HSN"] = option[0]
        result["Current tariff status"] = "User-attested verification against supplied source; application has not validated source contents"
    return enrich_tariff(result)
