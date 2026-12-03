"""Run real-photo material/Excel checks and the existing regression suite."""
import json
from pathlib import Path
import subprocess
import sys
import time
import torch
from openpyxl import load_workbook
from product_pipeline import ROOT, REPORT_COLUMNS, analyze_image, export_report

out = ROOT / 'outputs/material_export_fix'
out.mkdir(parents=True, exist_ok=True)
modules = ['test_product_pipeline', 'test_detection_pipeline', 'test_report_schema',
           'test_image_enrichment', 'test_ui_automation', 'test_acceptance',
           'test_evaluation_metrics', 'test_arbitrary_input', 'test_tariff_catalogue']
tests = subprocess.run([sys.executable, '-m', 'unittest', *modules], capture_output=True, text=True)
(out/'tests.json').write_text(json.dumps({'exit_code':tests.returncode,'stdout':tests.stdout,'stderr':tests.stderr},indent=2), encoding='utf-8')
if tests.returncode:
    raise RuntimeError(tests.stdout + tests.stderr)
torch.set_num_threads(4)
start = time.perf_counter()
record = analyze_image(ROOT/'public_photo_data/024_Bearing.jpg')
assert record['Raw Material'].startswith('Candidate:'), record['Raw Material']
assert 'unverified' in record['Raw Material']
assert 'material_group' not in record['HSN rule evidence']['facts']
report = export_report([record], out/'material_report.xlsx')
book = load_workbook(report)
try:
    assert book.sheetnames == ['Product_Classification']
    assert book.active.max_column == 8
    assert [c.value for c in book.active[1]] == REPORT_COLUMNS
    assert record['Raw Material'] in book.active['E2'].value
    assert book.active['F2'].data_type == 's'
    annotation = (report.parent/book.active['A2'].hyperlink.target).resolve()
    assert annotation.is_file()
finally:
    book.close()
result = {'elapsed_seconds':time.perf_counter()-start,'image':record['Input path'],
          'material':record['Raw Material'],'assumptions':record['Raw Material Assumption'],
          'markings':record['Visible Markings'],'report':str(report),
          'annotation':str(annotation),'schema_pass':True,
          'material_not_used_as_confirmed_hsn_fact':True}
(out/'real_photo.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result,indent=2))
print(tests.stderr)
