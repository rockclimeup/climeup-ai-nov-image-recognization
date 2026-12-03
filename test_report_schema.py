"""Independent assertions for the requested public report contract."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw
from openpyxl import load_workbook

from product_pipeline import export_report

EXPECTED_HEADERS = [
    "Item No. and Image Location", "Product Family and Name", "Description",
    "Raw Material", "HSN Code", "Confidence",
]


class ReportSchemaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.photo = self.root / "parts.png"
        image = Image.new("RGB", (100, 40), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 19, 19), fill="red")
        draw.rectangle((30, 0, 49, 19), fill="red")
        draw.rectangle((60, 0, 79, 19), fill="blue")
        image.save(self.photo)

    def record(self, box, **fields):
        return {
            "Image": self.photo.name, "Input path": str(self.photo), "Region": box,
            "Predicted class": "Hexagonal nut", "Reviewed class": "Hexagonal nut",
            "CLIP score": 0.8, "HSN candidate": "01234567",
            "GST Rate": "Pending verification", "Source URL": "Not available",
            "Elapsed seconds": 99, **fields,
        }

    def test_exact_schema_grouping_annotations_and_text_codes(self):
        records = [self.record("0,0,20,20"), self.record("30,0,50,20", **{"CLIP score": 0.7}),
                   self.record("60,0,80,20")]
        original_text = ImageDraw.ImageDraw.text
        with patch("PIL.ImageDraw.ImageDraw.text", autospec=True, side_effect=original_text) as drawn:
            path = export_report(records, self.root / "report.xlsx")
        self.assertEqual([call.args[2] for call in drawn.call_args_list], ["1", "1", "2"])
        book = load_workbook(path)
        self.addCleanup(book.close)
        self.assertEqual(book.sheetnames, ["Product_Classification"])
        sheet = book.active
        self.assertEqual(sheet.max_column, 6)
        self.assertEqual([cell.value for cell in sheet[1]], EXPECTED_HEADERS)
        self.assertEqual(sheet.max_row, 3)
        self.assertIn("Quantity detected: 2",sheet["A2"].value)
        self.assertIn("Quantity detected: 1",sheet["A3"].value)
        self.assertTrue(sheet["E2"].value.startswith("Candidate: 01234567\n"))
        self.assertEqual(sheet["E2"].data_type, "s")
        self.assertEqual(sheet["E2"].number_format, "@")
        self.assertTrue(sheet["F2"].value.startswith("Medium\n"))
        self.assertEqual(sheet.freeze_panes, "A2")
        self.assertEqual(sheet.auto_filter.ref, "A1:F3")
        self.assertTrue(all(cell.font.bold for cell in sheet[1]))
        self.assertTrue(sheet["A2"].hyperlink)
        self.assertTrue(Path(records[0]["Report annotated image"]).is_file())
        with Image.open(records[0]["Report annotated image"]) as annotated:
            self.assertEqual(annotated.size, (100, 40))
        self.assertEqual([record["Report item number"] for record in records], [1, 1, 2])

    def test_distinct_subtypes_and_dimensions_remain_separate(self):
        records = [self.record("0,0,20,20", **{"Product identity": "part"}),
                   self.record("30,0,50,20", **{"Product identity": "part", "Size": "M12"})]
        path = export_report(records, self.root / "distinct.xlsx")
        book = load_workbook(path)
        self.addCleanup(book.close)
        self.assertEqual(book.active.max_row, 3)

    def test_legacy_and_current_imported_rows_use_only_six_columns(self):
        legacy = ['7\nSaved image location', 'Nut', 'Description', 'REMOVED ROUTE',
                  'Assumed steel', 'Candidate: 01234567', 'Low\nOriginal reason', 'REMOVED SOURCE']
        expected = ['1\nSaved image location', 'Nut', 'Description', 'Assumed steel',
                    'Candidate: 01234567', 'Low\nOriginal reason']
        for original in (legacy, [legacy[index] for index in (0, 1, 2, 4, 5, 6)]):
            record = self.record('0,0,20,20', **{'Imported compact row': original})
            book = load_workbook(export_report([record], self.root / 'imported.xlsx'))
            try:
                self.assertEqual(book.active.max_column, 6)
                self.assertEqual(list(next(book.active.iter_rows(min_row=2, values_only=True))), expected)
                self.assertEqual(record['Report item number'], 1)
            finally:
                book.close()

    def test_repeated_analysis_is_not_another_physical_component(self):
        record = self.record("0,0,20,20")
        path = export_report([record, dict(record)], self.root / "repeat.xlsx")
        book = load_workbook(path)
        self.addCleanup(book.close)
        self.assertEqual(book.active.max_row, 2)
        self.assertIn("Quantity detected: 1", book.active["A2"].value)

    def test_explicit_product_identity_groups_different_views(self):
        records = [self.record("0,0,20,20", **{"Part Number": "PN-123"}),
                   self.record("60,0,80,20", **{"Part Number": "PN-123"})]
        path = export_report(records, self.root / "identified.xlsx")
        book = load_workbook(path)
        self.addCleanup(book.close)
        self.assertEqual(book.active.max_row, 2)
        self.assertIn("Quantity detected: 2", book.active["A2"].value)

    def test_unknown_part_numbers_do_not_establish_identity(self):
        records = [{"Image": "first", "Part Number": "Not available", "Predicted class": "Spring"},
                   {"Image": "second", "Part Number": "Not available", "Predicted class": "Spring"}]
        path = export_report(records, self.root / "unknown.xlsx")
        book = load_workbook(path)
        self.addCleanup(book.close)
        self.assertEqual(book.active.max_row, 3)

    def test_existing_product_fields_survive_and_internal_fields_are_filtered(self):
        record = self.record("0,0,20,20", **{
            "Visible Markings": "TEST MARK", "Manufacturing Route": "Supplied test value",
            "Raw Material Assumption": "Supplied test assumption", "Heat / Surface Treatment": "Supplied treatment",
            "raw_features": [1, 2], "embedding": [3, 4], "Processed UTC": "internal",
        })
        path = export_report([record], self.root / "fields.xlsx")
        book = load_workbook(path)
        self.addCleanup(book.close)
        row = dict(zip(EXPECTED_HEADERS, [cell.value for cell in book.active[2]]))
        self.assertIn("TEST MARK", row["Description"])
        self.assertNotIn("Manufacturing Route", row)
        self.assertNotIn("Supplied test value", str(row))
        self.assertEqual(record["Manufacturing Route"], "Supplied test value")
        self.assertNotIn("Supplied treatment", str(row))
        self.assertNotIn("Source", row)
        self.assertIn("GST: Pending verification",row["HSN Code"])
        self.assertTrue(row["Raw Material"].startswith("Not determinable"))
        self.assertIn("Supplied test assumption", row["Raw Material"])
        self.assertEqual(set(row), set(EXPECTED_HEADERS))

    def test_bom_is_ignored_even_if_present_in_internal_record(self):
        record = self.record("0,0,20,20", **{"BOM": "SECRET ASSEMBLY", "Quantity Detected": 3})
        book = load_workbook(export_report([record], self.root / "no_bom.xlsx"))
        self.addCleanup(book.close)
        self.assertIn("Quantity detected: 3", book.active["A2"].value)
        self.assertNotIn("SECRET ASSEMBLY", str(list(book.active.values)))
        self.assertFalse(any("BOM" in str(cell.value) for cell in book.active[1]))

    def test_confidence_is_qualitative_and_flags_incomplete_evidence(self):
        record = self.record("0,0,20,20", **{"CLIP score": 0.99})
        path = export_report([record], self.root / "confidence.xlsx")
        book = load_workbook(path)
        self.addCleanup(book.close)
        confidence = book.active["F2"].value
        self.assertTrue(confidence.startswith("Medium\n"))
        self.assertIn("require verification", book.active["F2"].value)
        record["Recognition status"] = "Detector/classifier disagree; review required"
        path = export_report([record], self.root / "low.xlsx")
        low = load_workbook(path)
        self.addCleanup(low.close)
        self.assertTrue(low.active["F2"].value.startswith("Low\n"))

    def test_reviewer_attestation_alone_does_not_make_high_confidence(self):
        record = self.record("0,0,20,20", **{
            "CLIP score": 0.99, "Raw Material": "Supplied steel specification",
            "Raw Material Assumption": "Supplier-certified specification",
            "Input form": "Bar", "Manufacturing Route": "Forged",
            "Heat / Surface Treatment": "Supplied heat treatment",
            "Reviewer confirmed HSN": "01234567", "HSN Tariff Description": "Synthetic test description",
            "HSN Classification Justification": "Synthetic test justification", "GST Rate": "Supplied test rate",
            "BOM": [{"component": "Test component", "quantity": 1}],
            "Source URL": "https://example.test/fixture",
        })
        path = export_report([record], self.root / "high.xlsx")
        book = load_workbook(path)
        self.addCleanup(book.close)
        self.assertTrue(book.active["F2"].value.startswith("Medium\n"))

    def test_ignored_bom_does_not_prevent_identical_product_grouping(self):
        records = [self.record("0,0,20,20", **{"Part Number": "PN-1", "BOM": "Ring: 1 per piece"}),
                   self.record("30,0,50,20", **{"Part Number": "PN-1", "BOM": "Ring: 2 per piece"})]
        path = export_report(records, self.root / "ignored_bom.xlsx")
        book = load_workbook(path)
        self.addCleanup(book.close)
        self.assertEqual(book.active.max_row, 2)

    def test_failed_export_cleans_its_images_and_preserves_existing_report(self):
        target = self.root / "existing.xlsx"
        target.write_bytes(b"previous")
        with patch("openpyxl.workbook.workbook.Workbook.save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                export_report([self.record("0,0,20,20")], target)
        self.assertEqual(target.read_bytes(), b"previous")
        self.assertEqual(list(self.root.glob("existing_annotations_*")), [])
        self.assertNotIn("Report item number", self.record("0,0,20,20"))


if __name__ == "__main__":
    unittest.main()
