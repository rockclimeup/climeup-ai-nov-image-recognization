"""Checks for detection integration, review evidence and mixed report schemas."""
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import load_workbook
from PIL import Image

from hsn_review import resolve_review
from object_detector import duplicate_detection, intersection_over_union
from product_pipeline import analyze_objects, export_report, detector_agrees


class DetectionTests(unittest.TestCase):
    def setUp(self):
        enrichment = patch("product_pipeline.enrich_image", side_effect=lambda record, image: record)
        enrichment.start()
        self.addCleanup(enrichment.stop)

    def test_detector_classifier_disagreement(self):
        self.assertTrue(detector_agrees("Spring", "coil spring"))
        self.assertFalse(detector_agrees("Screw", "coil spring"))
        self.assertFalse(detector_agrees("Bolt", "bolting"))

    def test_overlap_and_contained_duplicate(self):
        large = {"box": (0, 0, 100, 100), "label": "nut"}
        small = {"box": (30, 30, 40, 40), "label": "nut"}
        self.assertTrue(duplicate_detection(small, large))
        self.assertFalse(duplicate_detection({**small, "label": "bolt"}, large))
        self.assertEqual(intersection_over_union(large["box"], large["box"]), 1)

    def test_multiple_regions_and_annotation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            photo = root / "products.png"
            Image.new("RGB", (120, 80), "white").save(photo)
            boxes = [{"box": (0, 0, 40, 40), "score": 0.7, "label": "nut"},
                     {"box": (60, 0, 110, 70), "score": 0.8, "label": "bolt"}]
            with patch("object_detector.detect_objects", return_value=boxes), patch("product_pipeline.predict_photo", return_value=("Hexagonal nut", 0.8)):
                records = analyze_objects(photo, output_dir=root / "annotated")
            self.assertEqual(len(records), 2)
            self.assertTrue(Path(records[0]["Annotated image"]).is_file())
            self.assertEqual(records[1]["Region"], "60,0,110,70")

    def test_no_detections_stays_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "blank.png"
            Image.new("RGB", (40, 40), "white").save(path)
            with patch("object_detector.detect_objects", return_value=[]):
                with self.assertRaisesRegex(ValueError, "No components"):
                    analyze_objects(path)

    def test_subtype_changes_candidate_and_requires_evidence(self):
        result = resolve_review("Washer", "Iron or steel", True, subtype="Iron/steel spring or lock washer")
        self.assertEqual(result["HSN candidate"], "73182100")
        self.assertEqual(result["Reviewer confirmed HSN"], "")
        options = dict(subtype="Iron/steel spring or lock washer", reviewer="Test reviewer",
                       evidence_url="https://www.icegate.gov.in/Webappl/index_imp.jsp",
                       evidence_date=date.today().isoformat(), notes="Test attestation only")
        result = resolve_review("Washer", "Iron or steel", True, **options)
        self.assertEqual(result["Reviewer confirmed HSN"], "73182100")
        with self.assertRaises(ValueError):
            resolve_review("Washer", "Unknown", True, **options)
        with self.assertRaises(ValueError):
            resolve_review("Washer", "Iron or steel", True, **{**options, "evidence_url": "https://example.com/hsn"})
        with self.assertRaises(ValueError):
            resolve_review("Washer", "Iron or steel", False, **options)

    def test_expert_override_requires_evidence_and_material(self):
        kwargs = dict(manual_code="73269099", reviewer="Test reviewer",
                      evidence_url="https://www.icegate.gov.in/Webappl/index_imp.jsp",
                      evidence_date=date.today().isoformat(), notes="Test only")
        result = resolve_review("Clamp", "Iron or steel", True, **kwargs)
        self.assertEqual(result["Reviewer confirmed HSN"], "73269099")
        self.assertIn("Entry checked", result["HSN reference status"])
        self.assertIn("pending verification", result["HSN Verification Status"].lower())
        with self.assertRaises(ValueError):
            resolve_review("Clamp", "Unknown", True, **kwargs)
        with self.assertRaises(ValueError):
            resolve_review("Clamp", "Iron or steel", True, manual_code="73269099")

    def test_extra_fields_are_preserved_in_later_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = export_report([{"Image": "first"}, {"Image": "second", "Technical subtype": "plain"}], Path(directory) / "mixed.xlsx")
            book = load_workbook(path)
            self.assertIn("plain", book.active["B3"].value)
            self.assertEqual(book.active.max_column, 6)
            book.close()


if __name__ == "__main__":
    unittest.main()
