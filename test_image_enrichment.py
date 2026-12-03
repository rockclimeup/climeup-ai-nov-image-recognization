"""Regressions for marking interpretation, colour ambiguity and review precedence."""
import unittest
from PIL import Image

from image_enrichment import material_from_markings, apply_evidence, observe_colour
from hsn_review import resolve_review


class ImageEvidenceTests(unittest.TestCase):
    def line(self, text, score=0.99):
        return {"text": text, "score": score}

    def evidence(self, text="", score=0.99, label="Bolt"):
        return {"markings": [self.line(text, score)] if text else [],
                "ocr_status": "OCR completed", "colour": "silvery-grey",
                "subtype": "Candidate: hexagon-head bolt (visual estimate)", "class_label": label}

    def record(self, label="Bolt"):
        return {"Predicted class": label, "Reviewed class": label,
                "Recognition status": "Unreviewed prediction", **resolve_review(label, "Unknown", False)}

    def test_stainless_group_does_not_assert_exact_304_or_316(self):
        value = material_from_markings("Bolt", [self.line("A2-70")])[0]
        self.assertIn("A2-group", value)
        self.assertNotIn("304", value)
        self.assertIn("candidate", value)

    def test_metric_grade_is_not_exact_alloy_and_depends_on_component_type(self):
        self.assertIn("Carbon or alloy steel", material_from_markings("Bolt", [self.line("8.8")])[0])
        self.assertEqual(material_from_markings("Hexagonal nut", [self.line("8.8")])[0], "Not determinable")

    def test_low_confidence_and_part_numbers_do_not_identify_material(self):
        self.assertEqual(material_from_markings("Bolt", [self.line("A4-80", 0.7)])[0], "Not determinable")
        self.assertEqual(material_from_markings("Bolt", [self.line("P/N 8.8")])[0], "Not determinable")
        self.assertEqual(material_from_markings("Bolt", [self.line("304")])[0], "Not determinable")

    def test_conflicting_material_codes_require_verification(self):
        value = material_from_markings("Bolt", [self.line("A2-70 A4-80")])
        self.assertEqual(value[0], "Not determinable")
        self.assertIn("Conflicting", value[1])

    def test_colour_alone_leaves_material_unknown(self):
        record = apply_evidence(self.record(), self.evidence())
        self.assertTrue(record["Raw Material"].startswith("Assumed:"))
        self.assertIn("Colour alone", record["Raw Material Assumption"])
        self.assertIn("not determinable", record["Heat / Surface Treatment"])

    def test_known_grade_and_standard_are_recorded_without_hsn_verification(self):
        record = apply_evidence(self.record(), self.evidence("A4-80 DIN933"))
        self.assertIn("A4-group", record["Raw Material"])
        self.assertEqual(record["Standard / Part Number"], "DIN 933")
        self.assertEqual(record["Reviewer confirmed HSN"], "")
        self.assertEqual(record["Product applicability"], "Material confirmation required")

    def test_reviewed_material_wins_and_old_visual_subtype_is_not_reused(self):
        record = self.record("Washer")
        record["Material supplied"] = "Other"
        record = apply_evidence(record, self.evidence("A2-70", label="Bolt"))
        self.assertEqual(record["Raw Material"], "Other (user supplied)")
        self.assertTrue(record["Product Subtype"].startswith("Not identified; options:"))
        self.assertNotIn("bolt", record["Product Subtype"].lower())

    def test_colours_remain_observations(self):
        self.assertEqual(observe_colour(Image.new("RGB", (60, 40), (130, 130, 130))), "silvery-grey")
        self.assertEqual(observe_colour(Image.new("RGB", (60, 40), (20, 20, 20))), "dark/black")

    def test_explicit_en_and_bearing_grades(self):
        for marking, material in [('EN 1.4301', '304'), ('EN 1.4404', '316L'), ('100Cr6', 'Chromium bearing steel'), ('SAE 52100', 'Chromium bearing steel')]:
            with self.subTest(marking=marking):
                result = apply_evidence(self.record(), self.evidence(marking))
                self.assertIn(material, result['Raw Material'])
                self.assertIn('candidate', result['Raw Material'])
        for marking in ['P/N 100Cr6', 'P/N 52100', '52100', '1.4301']:
            self.assertEqual(material_from_markings('Bearing', [self.line(marking)])[0], 'Not determinable')

    def test_shared_designation_material_is_only_a_candidate(self):
        from catalogue_lookup import lookup_designation
        evidence = self.evidence('RKW 6203', label='Bearing')
        record = self.record('Bearing')
        record['Catalogue evidence'] = lookup_designation(evidence['markings'], 'Bearing')
        result = apply_evidence(record, evidence)
        self.assertIn('Candidate:', result['Raw Material'])
        self.assertIn('unverified', result['Raw Material'])
        self.assertNotIn('material_group', result['HSN rule evidence']['facts'])


if __name__ == "__main__":
    unittest.main()
