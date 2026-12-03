"""Explicit public-source refresh; inference remains offline. TLS stays verified."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import requests
import truststore

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'reference_data/sources'
PDF_SOURCES={
 'tariff_baseline_2023': 'https://www.indiacode.nic.in/bitstream/123456789/8774/1/a197551.pdf',
 'finance_act_2026': 'https://egazette.gov.in/WriteReadData/2026/271439.pdf',
 'budget_2026_changes':'https://www.indiabudget.gov.in/doc/cen/dojstru1.pdf',
 'igst_principal_09_2025':'https://gst.karnataka.gov.in/Documents/General/ITR0918925.pdf',
 'igst_corrigendum_09_2025':'https://gst.karnataka.gov.in/Documents/General/ITRcorr091992025.pdf',
 'igst_amendment_19_2025':'https://gst.karnataka.gov.in/Documents/General/ITR1902012026.pdf',
 'igst_amendment_01_2026':'https://gst.karnataka.gov.in/Documents/General/ITR014426.pdf',
 'igst_corrigendum_01_2026':'https://egazette.gov.in/WriteReadData/2026/272279.pdf',
 'igst_amendment_02_2026':'https://gst.karnataka.gov.in/Documents/General/ITR0231126.pdf',
 'igst_exemptions_10_2025':'https://gst.karnataka.gov.in/Documents/General/ITR1018925.pdf',
 'igst_exemptions_amendment_03_2026':'https://gst.karnataka.gov.in/Documents/General/ITR0331126.pdf',
}
for chapter in [72,73,84,86,87]:
    PDF_SOURCES[f'cbic_chapter_{chapter}_2025']='https://www.cbic.gov.in/content/pdf/CONTENTREPO/Customs/Tariff/Tariff(ason30.06.2024)/CUSTOMS_TARIFF_VOL-I/chap-'+str(chapter)+'.pdf'
PDF_SOURCES['cbic_general_notes_2025']='https://www.cbic.gov.in/content/pdf/CONTENTREPO/Customs/Tariff/Tariff(ason30.06.2025)/CUSTOMS_TARIFF_VOL-I/General-Notes.pdf'

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh',action='store_true',help='Re-fetch instead of reusing saved evidence')
    args=parser.parse_args()
    truststore.inject_into_ssl()
    OUT.mkdir(parents=True,exist_ok=True)
    ledger_path=ROOT/'reference_data/source_ledger.json'
    ledger=json.loads(ledger_path.read_text(encoding='utf-8')) if ledger_path.exists() else {}
    session=requests.Session();session.headers['User-Agent']='SteelProductAI-ReferenceAudit/1.0'
    for name,url in PDF_SOURCES.items():
        target=OUT/(name+'.pdf')
        try:
            fetched=False
            if not target.exists() or args.refresh:
                response=session.get(url,timeout=35)
                response.raise_for_status()
                content=response.content
                if 'json' in response.headers.get('Content-Type',''):
                    value=response.json()
                    if isinstance(value,dict) and isinstance(value.get('data'),str):
                        content=base64.b64decode(value['data'],validate=True)
                if not content.startswith(b'%PDF'):
                    raise ValueError('Official endpoint returned HTML/non-PDF; not accepted as evidence')
                temporary=target.with_suffix('.download');temporary.write_bytes(content);temporary.replace(target)
                fetched=True
                time.sleep(.5)
            ledger[name]={'id':name,'url':url,'path':str(target.relative_to(ROOT)).replace('\\','/'),
                'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
                'retrieved_at':datetime.now(timezone.utc).isoformat() if fetched else ledger.get(name,{}).get('retrieved_at',datetime.fromtimestamp(target.stat().st_mtime,timezone.utc).isoformat()),
                'local_hash_checked_at':datetime.now(timezone.utc).isoformat(),
                'status':'downloaded; semantic review recorded separately','tls_verification':True}
            print(name,target.stat().st_size,flush=True)
        except Exception as error:
            previous=ledger.get(name)
            ledger[name]={'id':name,'url':url,'status':'refresh failed','error':str(error),'previous':previous}
            print(name,'FAILED',str(error),flush=True)
        ledger_path.write_text(json.dumps(ledger,indent=2),encoding='utf-8')

if __name__=='__main__':main()
