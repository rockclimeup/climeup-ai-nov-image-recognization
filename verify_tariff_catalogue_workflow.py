"""Genuine OCR-to-reference-to-HSN-to-compact-Excel integration evidence."""
import json
from pathlib import Path
import time
import torch
from openpyxl import load_workbook
from product_pipeline import ROOT,REPORT_COLUMNS,analyze_image,export_report
from reference_database import metadata

OUT=ROOT/'outputs/tariff_catalogue_update';OUT.mkdir(exist_ok=True)
torch.set_num_threads(4)
start=time.perf_counter()
record=analyze_image(ROOT/'public_photo_data/024_Bearing.jpg')
report=export_report([record],OUT/'catalogue_hsn_report.xlsx')
book=load_workbook(report)
try:
    assert book.sheetnames==['Product_Classification']
    assert book.active.max_column==8
    assert [cell.value for cell in book.active[1]]==REPORT_COLUMNS
    assert all('BOM' not in str(cell.value) for cell in book.active[1])
    assert book.active['F2'].data_type=='s' and book.active['F2'].number_format=='@'
    result={'elapsed_seconds':time.perf_counter()-start,'database':metadata(),'report':str(report),
        'schema_pass':True,'actual_image':str(ROOT/'public_photo_data/024_Bearing.jpg'),
        'ocr':record.get('Image evidence',{}).get('markings'),
        'catalogue_evidence':record.get('Catalogue evidence'),
        'prediction':record['Predicted class'],'hsn_candidate':record.get('HSN candidate'),
        'hsn_rule':record.get('HSN rule matched'),'hsn_status':record.get('HSN Verification Status'),
        'gst':record.get('GST Rate'),'technical_facts':record.get('HSN rule evidence'),
        'annotation':record.get('Report annotated image'),
        'conditional_designation_check':record.get('HSN candidate')=='84821020' and record.get('Catalogue evidence',{}).get('brand')=='Manufacturer unconfirmed',
        'scope':'Actual RKW-marked photograph, actual CLIP/Florence and RapidOCR. Shared 6203 dimensions are a conditional reference; no SKF/NSK manufacturer identity or physical bore measurement is claimed.'}
    (OUT/'real_workflow.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2),flush=True)
finally:book.close()
