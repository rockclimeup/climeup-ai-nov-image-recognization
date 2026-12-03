"""Real new-photo acceptance run with evidence retained outside the public Excel."""
import ctypes
import json
from pathlib import Path
from time import perf_counter
import torch
from openpyxl import load_workbook
from product_pipeline import analyze_objects, export_report, REPORT_COLUMNS

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'outputs/compact_report_update/new_photo_workflow'

class MemoryCounters(ctypes.Structure):
    _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong),
              ('PeakWorkingSetSize',ctypes.c_size_t),('WorkingSetSize',ctypes.c_size_t),
              ('QuotaPeakPagedPoolUsage',ctypes.c_size_t),('QuotaPagedPoolUsage',ctypes.c_size_t),
              ('QuotaPeakNonPagedPoolUsage',ctypes.c_size_t),('QuotaNonPagedPoolUsage',ctypes.c_size_t),
              ('PagefileUsage',ctypes.c_size_t),('PeakPagefileUsage',ctypes.c_size_t)]

def main():
    torch.set_num_threads(4);OUT.mkdir(exist_ok=True)
    photo=ROOT/'public_photo_data/024_Bearing.jpg'
    start=perf_counter()
    records=analyze_objects(photo,output_dir=OUT/'detections')
    path=export_report(records,OUT/'product_classification.xlsx')
    (OUT/'records.json').write_text(json.dumps(records,indent=2,default=str),encoding='utf-8')
    elapsed=perf_counter()-start
    book = load_workbook(path)
    try:
        assert book.sheetnames==['Product_Classification']
        assert book.active.max_column==8
        assert [c.value for c in book.active[1]]==REPORT_COLUMNS
        assert not any('bom' in str(c.value).lower() for c in book.active[1])
        for row in range(2,book.active.max_row+1):
            assert book.active.cell(row,6).data_type=='s'
            assert book.active.cell(row,6).number_format=='@'
    finally:
        book.close()
    counters=MemoryCounters();counters.cb=ctypes.sizeof(counters)
    ctypes.windll.kernel32.GetCurrentProcess.restype=ctypes.c_void_p
    ctypes.windll.psapi.GetProcessMemoryInfo.argtypes=[ctypes.c_void_p,ctypes.POINTER(MemoryCounters),ctypes.c_ulong]
    handle=ctypes.windll.kernel32.GetCurrentProcess()
    measured=ctypes.windll.psapi.GetProcessMemoryInfo(handle,ctypes.byref(counters),ctypes.sizeof(counters))
    result={'photo':str(photo),'elapsed_seconds':elapsed,'peak_working_set_mb':counters.PeakWorkingSetSize/1024**2 if measured else None,
        'report':str(path),'exact_8_column_schema':True,'records':records,
        'scope':'Real detection, CLIP, reference matching, independent Florence caption, OCR and Excel. Ground truth bearing photo is held out from reference gallery; a workflow run is not an accuracy claim.'}
    (OUT/'evidence.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='records'},indent=2),flush=True)
if __name__=='__main__':main()
