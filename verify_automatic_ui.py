"""Exercise the actual automatic desktop workflow with cached models."""
import json
from pathlib import Path
import time
import sys
import tkinter as tk
from unittest.mock import patch

from openpyxl import load_workbook
from steel_product_app import Application
from product_pipeline import ROOT, REPORT_COLUMNS

window = tk.Tk()
window.withdraw()
app = Application(window)
try:
    photo = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT / "evaluation_photos" / "Hex nut.JPG"
    with patch("steel_product_app.filedialog.askopenfilenames", return_value=[str(photo)]):
        app.choose()
    deadline = time.monotonic() + 600
    while app.busy and time.monotonic() < deadline:
        window.update()
        time.sleep(0.02)
    if app.busy:
        raise TimeoutError("Automatic processing did not finish within ten minutes.")
    assert app.report_path and app.report_path.is_file(), app.errors
    book = load_workbook(app.report_path)
    sheet = book.active
    assert book.sheetnames == ["Product_Classification"]
    assert sheet.max_column == 8
    assert [cell.value for cell in sheet[1]] == REPORT_COLUMNS
    assert not app.open_button.instate(["disabled"])
    assert not app.review_panel.winfo_manager()
    result = {
        "workflow": "Upload photos automatically triggered real detection, classification, grouping and report export",
        "report": str(app.report_path), "worksheet": sheet.title,
        "columns": sheet.max_column, "product_rows": sheet.max_row - 1,
        "predictions": [record["Predicted class"] for record in app.records],
        "errors": app.errors, "open_excel_enabled": True,
        "manual_review_hidden_by_default": True,
    }
    book.close()
    log = ROOT / "outputs" / "compact_report_update" / "automatic_ui_verification.json"
    log.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2), flush=True)
finally:
    app.close()
