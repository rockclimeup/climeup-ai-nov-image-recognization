"""Smoke-check desktop callbacks with hidden windows and mocked file dialogs."""
import tempfile
from pathlib import Path
import tkinter as tk
from unittest.mock import patch

from openpyxl import load_workbook
from steel_product_app import Application
from product_pipeline import ROOT

window = tk.Tk()
window.withdraw()
app = Application(window, auto_process=False)
try:
    photo = ROOT / "live_detection_images" / "01_hex_nut_photo.png"
    with patch("steel_product_app.filedialog.askopenfilenames", return_value=[str(photo)]):
        app.choose()
    assert app.image is not None
    assert app.crop is None
    app.start_crop(type("Event", (), {"x": 20, "y": 20})())
    app.move_crop(type("Event", (), {"x": 200, "y": 200})())
    app.end_crop(type("Event", (), {"x": 200, "y": 200})())
    assert app.crop is not None
    from product_pipeline import analyze_image
    with patch("product_pipeline.predict_photo", return_value=("Hexagonal nut", 0.8)):
        app.events.put(("record", analyze_image(photo)))
    from product_pipeline import apply_review
    app.events.put(("done", None))
    app.poll()
    assert len(app.records) == 1
    app.material.set("Iron or steel")
    app.reviewed.set(True)
    app.save_review()
    assert app.records[0]["Product reviewed"] == "Yes"
    app.hsn_dialog()
    popup = next(child for child in window.winfo_children() if isinstance(child, tk.Toplevel))
    popup.destroy()
    assert app.records[0]["Reviewer confirmed HSN"] == ""
    original = app.records[0]
    app.records.append(dict(original))
    app.table.insert("", "end", iid="1", values=("second", "Hexagonal nut", "80%"))
    app.table.selection_set("1")
    app.remove_result()
    assert len(app.records) == 1
    app.table.selection_set("0")
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "gui_report.xlsx"
        with patch("steel_product_app.filedialog.asksaveasfilename", return_value=str(output)):
            app.export()
        book = load_workbook(output)
        assert photo.name in book.active["A2"].value
        book.close()
    print("Desktop callbacks passed: HSN dialog, removal, upload, preview, region selection, result display, review, Excel export.")
finally:
    app.close()
