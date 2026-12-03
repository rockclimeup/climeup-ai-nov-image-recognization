"""Recover the latest two distinct image reports, preserving their public cells."""
import json
from pathlib import Path
import re
from PIL import Image,ImageOps
from openpyxl import load_workbook
from product_pipeline import ROOT,REPORT_COLUMNS,export_report
from shared_report import report_path,save_report,load_records

LEGACY_COLUMNS = REPORT_COLUMNS[:3] + ['Manufacturing Route'] + REPORT_COLUMNS[3:] + ['Source']

def recover(root=ROOT):
    output=report_path(root)
    if load_records(output):
        raise ValueError('Shared history already exists; refusing to re-import older snapshots.')
    selected=[];seen=set()
    for source in sorted((Path(root)/'outputs/automatic_reports').rglob('*.xlsx'),key=lambda p:p.stat().st_mtime,reverse=True):
        book=load_workbook(source)
        try:
            sheet=book.active
            if book.sheetnames!=['Product_Classification']:continue
            headers=[c.value for c in sheet[1]]
            if headers not in (REPORT_COLUMNS, LEGACY_COLUMNS):continue
            for values in sheet.iter_rows(min_row=2,values_only=True):
                if headers == REPORT_COLUMNS:
                    values = (*values[:3], 'Not available', *values[3:], 'Not available')
                matches=re.findall(r'(?m)^(.+): (\d+,\d+,\d+,\d+)$',str(values[0]))
                if len(matches)!=1:continue
                path=Path(matches[0][0]);box=tuple(map(int,matches[0][1].split(',')))
                if str(path.resolve()).casefold() in seen or not path.is_file():continue
                with Image.open(path) as image:size=ImageOps.exif_transpose(image).size
                family,name=str(values[1]).split('\n',1)[0].split(' — ',1)
                def section(value,title,default='Not available'):
                    text=str(value)
                    return text.split(title,1)[1].split('\n',1)[0].strip() if title in text else default
                record={'Input path':str(path.resolve()),'Image':path.name,
                        'Region':'Whole image' if box==(0,0,*size) else ','.join(map(str,box)),
                        'Predicted class':name,'Reviewed class':name,'Product Family':family,
                        'Material supplied':'Unknown','Product reviewed':'No',
                        'Recognition status':'Recovered saved report; original model score unavailable, not re-inferred',
                        'Confidence Level':str(values[6]).split('\n',1)[0],
                        'Product Description':str(values[2]).split('\nVisible markings:',1)[0],
                        'Visible Markings':section(values[2],'Visible markings:'),
                        'Likely Application':section(values[2],'Likely application:'),
                        'Product Subtype':section(values[1],'Subtype:'),
                        'Standard / Part Number':section(values[1],'Standard / part number:'),
                        'Part identity reliable':False,
                        'Manufacturing Route':str(values[3]).split('\nHeat / surface treatment:',1)[0],
                        'Heat / Surface Treatment':section(values[3],'Heat / surface treatment:'),
                        'Raw Material':str(values[4]).split('\n',1)[0],
                        'Raw Material Assumption':section(values[4],'Assumptions:'),
                        'Source / Reference':str(values[7]),
                        'HSN candidate':(re.search(r'^(?:Candidate: )?(\d{8})\b',str(values[5])).group(1) if re.search(r'^(?:Candidate: )?(\d{8})\b',str(values[5])) else ''),
                        'Tariff description':section(values[5],'Tariff description:'),
                        'GST Rate':section(values[5],'GST:'),
                        'Requirements':section(values[5],'Reason:'),
                        'HSN Verification Status':section(values[5],'Verification:'),
                        'Product applicability':'Recovered saved result; applicability remains unverified',
                        'Imported compact row':list(values),'Recovered from report':str(source)}
                selected.append(record);seen.add(str(path.resolve()).casefold())
                if len(selected)==2:break
        finally:book.close()
        if len(selected)==2:break
    if len(selected)!=2:raise ValueError('Could not identify two distinct, readable recent image reports.')
    saved,records=save_report(list(reversed(selected)),output,export_report)
    book=load_workbook(saved)
    try:
        assert book.sheetnames==['Product_Classification'] and book.active.max_column==6
        assert book.active.max_row==3
        for index,record in enumerate(records,2):
            assert [book.active.cell(index,j+1).value for j in range(1,6)]==[record['Imported compact row'][j] for j in (1,2,4,5,6)]
            assert (saved.parent/book.active.cell(index,1).hyperlink.target).is_file()
        result={'report':str(saved),'recovered_images':[r['Input path'] for r in records],
                'original_reports':[r['Recovered from report'] for r in records],
                'rows':2,'columns':6,'original_public_details_preserved':True,
                'scope':'Recovered previous saved results; original scores are unavailable and are not fabricated. No model inference was run.'}
    finally:book.close()
    (Path(root)/'outputs/shared_report_recovery.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result

if __name__=='__main__':print(json.dumps(recover(),indent=2))
