"""Real external-folder input check: filename and paired CAD are not required."""
import json
from pathlib import Path
import shutil
import tempfile
import torch
from openpyxl import load_workbook
from product_pipeline import ROOT, REPORT_COLUMNS, analyze_objects, export_report

OUT=ROOT/'outputs/compact_report_update'
OUT.mkdir(exist_ok=True)
torch.set_num_threads(4)
with tempfile.TemporaryDirectory(prefix='steel_external_upload_') as directory:
    path=Path(directory)/'my_phone_photo_with_no_CAD.jpg'
    shutil.copyfile(ROOT/'public_photo_data/024_Bearing.jpg',path)
    records=analyze_objects(path,output_dir=OUT/'detections')
    report=export_report(records,OUT/'external_photo_report.xlsx')
    book=load_workbook(report)
    try:
        assert book.sheetnames==['Product_Classification']
        assert book.active.max_column==8
        assert [cell.value for cell in book.active[1]]==REPORT_COLUMNS
        assert all('BOM' not in str(cell.value) for cell in book.active[1])
        assert all(book.active.cell(row,6).data_type=='s' and book.active.cell(row,6).number_format=='@'
                   for row in range(2,book.active.max_row+1))
        assert all(path.name in book.active.cell(row,1).value for row in range(2,book.active.max_row+1))
        evidence={'external_path':str(path),'no_paired_CAD':not list(path.parent.glob('*.obj')),
            'eight_exact_columns':True,'headers':REPORT_COLUMNS,'rows':book.active.max_row-1,
            'predictions':[record['Predicted class'] for record in records],
            'annotated_images':list(dict.fromkeys(record['Report annotated image'] for record in records)),
            'report':str(report),'scope':'Existing real photograph copied byte-for-byte into an unrelated temporary folder with a new filename; proves arbitrary path input, NOT accuracy on a new unseen photograph.'}
        (OUT/'external_photo_evidence.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        print(json.dumps(evidence,indent=2),flush=True)
    finally:book.close()
