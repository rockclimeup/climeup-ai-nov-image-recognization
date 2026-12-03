"""Offline evidence checks. Entry existence is distinct from current applicability."""
import hashlib
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parent
TABLE = ROOT / "reference_data" / "tariff_entries.json"
from reference_database import DATABASE, entry as database_entry, gst_reference, metadata

def tariff_entry(code):
    if DATABASE.is_file():
        return database_entry(code,DATABASE)
    if not TABLE.is_file():
        return None
    data = json.loads(TABLE.read_text(encoding="utf-8"))
    source = ROOT / data["local_document"]
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != data["document_sha256"]:
        return None
    return data["entries"].get(str(code))

def enrich_tariff(record):
    code = str(record.get("HSN candidate", ""))
    entry = tariff_entry(code)
    if not entry:
        record["HSN Verification Status"] = "Pending verification: code not validated against the loaded official reference"
        record["GST Rate"] = "Pending verification"
        return record
    record["Tariff description"] = entry["description"]
    if 'source_record' in entry:
        record['Source URL']=entry['source']
        record['Source page']=entry['pdf_page']
        record['HSN reference status']='Entry checked against saved CBIC chapter document and source hash'
        record['Current tariff status']=entry['edition_scope']
        record['HSN Verification Status']='Entry exists in CBIC published tariff; product applicability and complete current tariff amendment coverage pending verification'
        gst=gst_reference(code)
        record['GST Rate']='Pending verification'
        if gst:
            record['GST candidate evidence']=dict(gst)
            sources=list(dict.fromkeys(filter(None,[record.get('Additional official source',''),*gst.get('sources',[])])))
            record['Additional official source']='\n'.join(sources)
            if record.get('HSN rule matched'):
                record['GST Rate']=gst['igst_rate']+' IGST standard reference; applicability/exemptions Pending verification'
            record['Requirements']=record.get('Requirements','')+' Standard heading IGST reference: '+gst['igst_rate']+'; checked through '+gst['checked_through']+'. Product-specific exemptions and applicability require review.'
        return record
    record["HSN Verification Status"] = (
        "Eight-digit entry exists in cited government-hosted edition; product applicability and current amendments pending verification"
    )
    record["GST Rate"] = "Pending verification"
    record["GST candidate evidence"] = entry.get("gst_evidence", {})
    gst = entry.get("gst_evidence")
    if gst:
        record["Additional official source"] = "\n".join(filter(None, [record.get("Additional official source"), gst["source"]]))
        record["Requirements"] += (
            f" The cited 17 September 2025 notification lists heading {code[:4]} at 18% IGST; "
            "applicability, exemptions and subsequent amendments are not exhaustively verified. "
            "This rate is reference evidence, not a verified rate for the photographed product."
        )
    if code.startswith("73"):
        record["Requirements"] += " Check general-use provisions before vehicle-parts headings; automotive use alone does not establish 8708."
    elif code.startswith("848"):
        record["Requirements"] += " Check the specific machinery/component heading before residual vehicle-parts or steel-article headings; function and subtype need evidence."
    return record
