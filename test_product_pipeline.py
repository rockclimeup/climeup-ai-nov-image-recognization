"""Regression checks for image input, HSN review, and report contents."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import load_workbook
from PIL import Image

from hsn_reference import lookup_hsn
from product_pipeline import analyze_image, apply_review, export_report


class PipelineTests(unittest.TestCase):
    def setUp(self):
        enrichment = patch("product_pipeline.enrich_image", side_effect=lambda record, image: record)
        enrichment.start()
        self.addCleanup(enrichment.stop)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.image = self.root / "part.png"
        Image.new("RGB", (60, 40), "white").save(self.image)

    @patch("product_pipeline.predict_photo", return_value=("Hexagonal nut", 0.8))
    def test_crop_and_excel_round_trip(self, predict):
        record = analyze_image(self.image, (1, 2, 40, 30))
        self.assertEqual(predict.call_args.args[0].size, (39, 28))
        record["Image"] = "=HYPERLINK(1)"
        output = export_report([record], self.root / "report.xlsx")
        book = load_workbook(output)
        self.addCleanup(book.close)
        self.assertEqual(book.sheetnames, ["Product_Classification"])
        headers = [cell.value for cell in book.active[1]]
        self.assertEqual(headers.count("BOM"), 0)
        self.assertEqual(book.active["B2"].data_type, "s")
        self.assertTrue(book.active.cell(2, headers.index("HSN Code") + 1).value.startswith("Candidate: 73181600\n"))
        self.assertIn("=HYPERLINK(1)", book.active["A2"].value)

    def test_invalid_crop_fails_before_model(self):
        with self.assertRaises(ValueError):
            analyze_image(self.image, (0, 0, 100, 100))

    def test_material_and_ambiguous_class_stay_pending(self):
        self.assertEqual(lookup_hsn("Hexagonal nut", reviewed=True)["Product applicability"], "Material confirmation required")
        self.assertEqual(lookup_hsn("Clamp")["HSN candidate"], "")
        self.assertIn("pending", lookup_hsn("Hexagonal nut", "Iron or steel", True)["Product applicability"])

    def test_review_can_be_retracted(self):
        record = {"CLIP score": 0.8, "Recognition status": "User reviewed"}
        updated = apply_review(record, "Washer", "Unknown", False)
        self.assertEqual(updated["Recognition status"], "Unreviewed prediction")

    def test_empty_export_and_prohibited_schema(self):
        with self.assertRaises(ValueError):
            export_report([], self.root / "empty.xlsx")
        path = export_report([{"Image": "part.png", "BOM": 1}], self.root / "filtered.xlsx")
        book = load_workbook(path)
        self.assertEqual(sum(cell.value == "BOM" for cell in book.active[1]), 0)
        book.close()

    def test_failed_save_preserves_previous_report(self):
        path = self.root / "report.xlsx"
        path.write_bytes(b"previous report")
        with patch("openpyxl.workbook.workbook.Workbook.save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                export_report([{"Image": "part.png"}], path)
        self.assertEqual(path.read_bytes(), b"previous report")
        self.assertEqual(len(list(self.root.glob("*.xlsx"))), 1)


if __name__ == "__main__":
    unittest.main()
