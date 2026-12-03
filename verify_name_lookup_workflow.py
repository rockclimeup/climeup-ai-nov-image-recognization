"""Record an actual photo run plus an explicit unmarked-input export fixture."""
import json
from pathlib import Path
import subprocess
import sys
import torch
from PIL import Image,ImageOps
from openpyxl import load_workbook
from photo_classifier import predict_photo
from product_pipeline import ROOT, analyze_image, accepted_prediction, export_report, REPORT_COLUMNS
from image_enrichment import apply_evidence
from hsn_review import resolve_review

out=ROOT/'outputs/part_name_lookup';out.mkdir(parents=True,exist_ok=True)
modules=['test_product_pipeline','test_detection_pipeline','test_report_schema','test_image_enrichment',
         'test_ui_automation','test_acceptance','test_evaluation_metrics','test_arbitrary_input',
         'test_tariff_catalogue','test_prediction_policy','test_part_name_lookup']
tests=subprocess.run([sys.executable,'-m','unittest',*modules],capture_output=True,text=True)
(out/'tests.json').write_text(json.dumps({'exit_code':tests.returncode,'output':tests.stdout+tests.stderr},indent=2),encoding='utf-8')
if tests.returncode:raise RuntimeError(tests.stdout+tests.stderr)

def verify(path):
    book=load_workbook(path)
    try:
        assert book.sheetnames==['Product_Classification']
        assert [c.value for c in book.active[1]]==REPORT_COLUMNS
        assert book.active.max_column==8 and book.active['F2'].data_type=='s'
        assert 'Name-based HSN candidates' in book.active['F2'].value
        assert 'Assumed:' in book.active['E2'].value
        assert (path.parent/book.active['A2'].hyperlink.target).is_file()
    finally:book.close()

# This fixture tests absence of OCR/part identity explicitly, not AI accuracy.
path=ROOT/'public_photo_data/001_Hexagonal_nut.jpg'
fixture={'Predicted class':'Hexagonal nut','Reviewed class':'Hexagonal nut','CLIP score':.8,
         'Recognition status':'Integration fixture: supplied category/score; not an actual model result',
         'Image':path.name,'Input path':str(path),'Region':'Whole image',**resolve_review('Hexagonal nut','Unknown',False)}
apply_evidence(fixture,{'markings':[],'colour':'silvery-grey','ocr_status':'Fixture: no markings supplied','class_label':'Hexagonal nut'})
report=export_report([fixture],out/'unmarked_fixture.xlsx');verify(report)
result={'fixture':{'scope':'Supplied category and score; no OCR or part number; not an accuracy result',
                   'report':str(report),'material':fixture['Raw Material'],
                   'candidates':[r['code'] for r in fixture['Part name reference']['candidates']],
                   'confirmed_material_fact':fixture['HSN rule evidence']['facts'].get('material_group'),
                   'schema_pass':True}}
torch.set_num_threads(4)
screen=[];chosen=None
for path in sorted((ROOT/'public_photo_data').glob('*Hexagonal_nut.jpg'))[:8]:
    with Image.open(path) as source:label,score=predict_photo(ImageOps.exif_transpose(source).convert('RGB'))
    screen.append({'path':str(path),'label':label,'score':score})
    if label=='Hexagonal nut' and score>.5:chosen=path;break
if chosen is None:chosen=ROOT/'public_photo_data/000_Hexagonal_nut.jpg'
actual=analyze_image(chosen)
actual_result={'path':str(chosen),'predicted':actual['Predicted class'],'score':actual['CLIP score'],
               'accepted':accepted_prediction(actual),'ocr':actual.get('Visible Markings'),
               'part_number':actual.get('Standard / Part Number'),'material':actual['Raw Material'],
               'lookup':actual.get('Name lookup status'),
               'candidates':[r['code'] for r in actual.get('Part name reference',{}).get('candidates',[])]}
if accepted_prediction(actual):
    actual_path=export_report([actual],out/'actual_photo.xlsx')
    book=load_workbook(actual_path)
    assert book.active.max_column==8;book.close()
    actual_result['report']=str(actual_path)
else:actual_result['report']='Not exported: strict >50% policy rejected the actual prediction'
result.update({'screening':screen,'actual':actual_result})
(out/'workflow.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result,indent=2))
