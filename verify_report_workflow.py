"""Verify the public report using real models and an explicitly constructed duplicate fixture."""
import json
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageOps
import torch

from product_pipeline import ROOT, analyze_image, analyze_objects, export_report
from test_report_schema import EXPECTED_HEADERS

torch.set_num_threads(4)
folder = ROOT / "outputs" / "compact_report_update" / "report_verification"
folder.mkdir(parents=True, exist_ok=True)
source = ROOT / "evaluation_photos" / "Hex nut.JPG"
results = {}


def check_report(records, path, expected_quantities):
    original = ImageDraw.ImageDraw.text
    with patch("PIL.ImageDraw.ImageDraw.text", autospec=True, side_effect=original) as text_calls:
        export_report(records, path)
    book = load_workbook(path)
    try:
        sheet = book.active
        assert book.sheetnames == ["Product_Classification"]
        assert sheet.max_column == 8
        assert [cell.value for cell in sheet[1]] == EXPECTED_HEADERS
        assert [cell.value for cell in sheet[1]].count("BOM") == 0
        assert [int(sheet.cell(row, 1).value.rsplit("Quantity detected: ",1)[1]) for row in range(2, sheet.max_row + 1)] == expected_quantities
        numbers = [int(sheet.cell(row, 1).value.split("\n",1)[0]) for row in range(2, sheet.max_row + 1)]
        drawn_numbers = [int(call.args[2]) for call in text_calls.call_args_list]
        assert set(numbers) == set(drawn_numbers)
        assert drawn_numbers == [record["Report item number"] for record in records]
        for row in range(2, sheet.max_row + 1):
            cell = sheet.cell(row, 6)
            assert isinstance(cell.value, str) and cell.data_type == "s"
            assert "GST: Pending verification" in cell.value
        for record in records:
            assert Path(record["Report annotated image"]).is_file()
        return {
            "worksheet": sheet.title, "columns": sheet.max_column,
            "exact_header_order": True, "rows": sheet.max_row - 1,
            "quantities": expected_quantities, "drawn_item_numbers": drawn_numbers,
            "HSN_text": True, "no_extra_columns_or_sheets": True,
            "numbered_image": records[0]["Report annotated image"],
        }
    finally:
        book.close()


records = analyze_objects(source, threshold=0.4, output_dir=folder / "raw_detection")
results["live_detection_report"] = check_report(records, folder / "nut_report.xlsx", [1])
results["live_detection_report"]["predictions"] = [record["Predicted class"] for record in records]
# Controlled duplicate fixture: two exact copies of the supplied photo, not two independent photographs.
with Image.open(source) as image:
    tile = ImageOps.contain(image.convert("RGB"), (512, 384))
canvas = Image.new("RGB", (tile.width * 2 + 48, tile.height + 32), "white")
boxes = []
for x in (16, tile.width + 32):
    canvas.paste(tile, (x, 16))
    boxes.append((x, 16, x + tile.width, 16 + tile.height))
fixture = folder / "duplicate_nut_fixture.png"
canvas.save(fixture)
duplicates = [analyze_image(fixture, box) for box in boxes]
results["duplicate_fixture_report"] = check_report(duplicates, folder / "grouped_nuts.xlsx", [2])
results["duplicate_fixture_report"]["predictions"] = [record["Predicted class"] for record in duplicates]
results["scope"] = "Real Grounding DINO and CLIP inference; duplicate fixture consists of two exact copies of one source photograph. No HSN/GST verification claim."
(folder / "verification.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
print(json.dumps(results, indent=2), flush=True)
