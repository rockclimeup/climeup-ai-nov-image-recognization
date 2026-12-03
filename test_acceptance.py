"""Acceptance logic tests; real-model evidence is produced separately."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from component_taxonomy import FAMILIES, family_of, UNKNOWN
from independent_recognition import caption_label, compare_routes
from tariff_evidence import tariff_entry, enrich_tariff
from catalogue_lookup import lookup_markings
from PIL import Image
from image_enrichment import enrich_image

class AcceptanceTests(unittest.TestCase):
    def enrichment_case(self, gallery_label, caption_label_value):
        caption={"label":caption_label_value,"status":"available","caption":"A metal component.","model":"test fixture","revision":"fixture"}
        record={"Predicted class":"Bearing","Reviewed class":"Bearing","CLIP score":0.8,"Recognition status":"Unreviewed prediction"}
        with patch("independent_recognition.describe", return_value=caption), \
             patch("reference_gallery.match_reference",return_value={"label":gallery_label,"status":"available"}), \
             patch("image_enrichment.read_markings",return_value=([],"Fixture OCR")), \
             patch("image_enrichment.observe_colour",return_value="silvery-grey"), \
             patch("image_enrichment.predict_subtype",return_value="Not determinable"):
            return enrich_image(record,Image.new("RGB",(20,20)))

    def test_two_route_consensus_selects_identity_and_recomputes_tariff_candidate(self):
        record=self.enrichment_case("Bolt","Bolt")
        self.assertEqual(record["Predicted class"],"Bolt")
        self.assertEqual(record["HSN candidate"],"73181500")
        # Agreement on identity does not confirm material or tariff applicability
        # when the image has no readable markings.
        self.assertEqual(record["Confidence Level"],"Low")
        self.assertIn('No visible markings were read',record['Confidence Reason'])
        self.assertEqual(record["Text-prompt prediction"],"Bearing")

    def test_route_conflict_is_preserved_for_review(self):
        record=self.enrichment_case("Bolt","Screw")
        self.assertEqual(record["Predicted class"],"Bearing")
        self.assertIn("disagree",record["Recognition status"])

    def test_missing_gallery_never_counts_as_agreement(self):
        record=self.enrichment_case(UNKNOWN,"Bolt")
        self.assertIn("review required",record["Recognition status"])

    def test_catalogue_requires_both_manufacturer_and_part_number(self):
        self.assertIsNone(lookup_markings([{"text":"RKW 6203","score":0.99}]))
        self.assertIsNone(lookup_markings([{"text":"SKF 6203","score":0.8}]))
        self.assertIsNone(lookup_markings([{"text":"SKF 6203-2Z","score":0.99}]))
        self.assertEqual(lookup_markings([{"text":"SKF 6203","score":0.99}])["label"],"Bearing")

    def test_taxonomy_covers_required_families_without_duplicate_labels(self):
        self.assertEqual(len(FAMILIES), 11)
        labels = [x for group in FAMILIES.values() for x in group]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertEqual(family_of("not in taxonomy"), UNKNOWN)

    def test_independent_routes_require_actual_evidence(self):
        self.assertIn("review required", compare_routes("Bolt", {"label": "Bolt", "status": "unavailable"}))
        self.assertIn("agree on family", compare_routes("Bolt", {"label": "Bolt", "status": "available"}))
        self.assertIn("disagree", compare_routes("Bolt", {"label": "Screw", "status": "available"}))
        self.assertIn("review required", compare_routes(UNKNOWN, {"label": UNKNOWN, "status": "available"}))

    def test_caption_parsing_requires_component_evidence(self):
        self.assertEqual(caption_label("A metal connecting rod on a table"), "Connecting rod")
        self.assertEqual(caption_label("A person standing outdoors"), UNKNOWN)
        self.assertEqual(caption_label("A sprocket next to a roller chain"), UNKNOWN)
        self.assertEqual(caption_label("A pipe elbow on a table"), "Pipe elbow")

    def test_official_entry_membership_is_not_digit_format_alone(self):
        self.assertIsNotNone(tariff_entry("73181600"))
        self.assertIsNone(tariff_entry("00000000"))
        self.assertIsNone(tariff_entry("7318160"))

    def test_missing_or_changed_tariff_source_stays_unverified(self):
        with patch("tariff_evidence.TABLE", Path("absent-tariff-data.json")), patch("tariff_evidence.DATABASE",Path("absent-tariff-database.sqlite3")):
            record = enrich_tariff({"HSN candidate": "73181600"})
        self.assertIn("Pending verification", record["HSN Verification Status"])
        self.assertEqual(record["GST Rate"], "Pending verification")

    def test_reference_gst_is_not_presented_as_current_product_verification(self):
        record = enrich_tariff({"HSN candidate": "73181600", "Requirements": "Confirm steel."})
        self.assertEqual(record["GST candidate evidence"]["igst_rate"], "18%")
        self.assertEqual(record["GST Rate"], "Pending verification")
        self.assertIn("pending verification", record["HSN Verification Status"].lower())

if __name__ == "__main__":
    unittest.main()
