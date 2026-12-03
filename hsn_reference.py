"""HSN reference data checked against a government-hosted tariff schedule.

A reference match verifies an entry in the cited document. Product applicability
and current amendments require separate review.
"""
SOURCE = "https://www.thc.nic.in/Central%20Governmental%20Acts/Customs%20Tariff%20Act,%201975.pdf"
CHECKED = "2026-11-23"
# code, short description, PDF page, applicability requirement
ENTRIES = {
    "Hexagonal nut": ("73181600", "Nuts", 830, "Confirm iron or steel construction."),
    "Bolt": ("73181500", "Other screws and bolts", 830, "Confirm iron or steel; exclude special screw categories."),
    "Washer": ("73182200", "Other washers", 830, "Confirm iron or steel and a plain washer; exclude spring/lock washers."),
    "Spring": ("73202000", "Helical springs", 831, "Confirm iron or steel and helical construction."),
    "Bushing": ("84833000", "Plain shaft bearings", 963, "Confirm function as a plain shaft bearing."),
    "Rivet": ("73182300", "Rivets", 830, "Confirm iron or steel, riveted fastening function and product identity; exclude threaded fasteners."),
    "Gear": ("84839000", "Toothed wheels, chain sprockets and other transmission elements presented separately; parts", 963,
             "Confirm a separately presented toothed transmission wheel; gearing/gearbox assemblies belong to a different subheading, and dedicated-use exclusions require review."),
}
REVIEW = {
    "Screw": "Thread type and use distinguish wood, self-tapping and other screws.",
    "Bearing": "Specify ball/roller type, construction and dimensions.",
    "Gear": "Specify a separate toothed wheel versus a gearing assembly.",
    "Shaft": "Specify transmission function and shaft type.",
    "Clamp": "Specify construction, fastening mechanism and intended use.",
}


def lookup_hsn(label, material="Unknown", reviewed=False):
    entry = ENTRIES.get(label)
    result = {
        "HSN candidate": "", "Tariff description": "", "HSN reference status": "Unresolved",
        "Product applicability": "Pending review", "Requirements": REVIEW.get(label, "Confirm product identity and technical specification."),
        "Source URL": "", "Source page": "", "Reference checked": "",
        "Current tariff status": "Current amendments and product applicability require verification",
        "Material supplied": material, "Product reviewed": "Yes" if reviewed else "No",
    }
    if entry:
        code, description, page, requirements = entry
        result.update({
            "HSN candidate": code, "Tariff description": description,
            "HSN reference status": "Entry checked in cited government document",
            "Requirements": requirements, "Source URL": SOURCE, "Source page": page,
            "Reference checked": CHECKED,
        })
        if label in ("Hexagonal nut", "Bolt", "Washer", "Spring", "Rivet") and material != "Iron or steel":
            result["Product applicability"] = "Material confirmation required"
        if reviewed and (label == "Bushing" or material == "Iron or steel"):
            result["Product applicability"] = "User reviewed; current tariff verification pending"
    return result
