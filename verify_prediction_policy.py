"""Actual photo inference with explicit threshold outcome and saved evidence."""
import json
import torch
from product_pipeline import ROOT, analyze_image, accepted_prediction, export_report
from openpyxl import load_workbook

torch.set_num_threads(4)
out=ROOT/'outputs/prediction_policy';out.mkdir(parents=True,exist_ok=True)
record=analyze_image(ROOT/'public_photo_data/000_Hexagonal_nut.jpg')
accepted=accepted_prediction(record)
result={'image':record['Input path'],'class':record['Predicted class'],
        'scored_class':record.get('Scored class'),'score':record['CLIP score'],
        'accepted':accepted,'material':record['Raw Material'],
        'material_assumptions':record['Raw Material Assumption'],
        'policy':'Classifier and detector scores must each be strictly greater than 0.50; not calibrated accuracy.'}
if accepted:
    path=export_report([record],out/'nut_report.xlsx')
    book=load_workbook(path)
    assert book.sheetnames==['Product_Classification'] and book.active.max_column==8
    book.close();result['report']=str(path)
else:
    result['report']=None
    result['reason']='No product row or Excel export: actual model prediction did not pass the output score policy.'
(out/'actual_photo.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result,indent=2))
