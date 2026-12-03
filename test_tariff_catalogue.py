"""Evidence, ambiguity and tariff decision boundary regression tests."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
from catalogue_lookup import lookup_markings,lookup_designation
from reference_database import ROOT,DATABASE,entry,metadata,source_valid,catalogue_rows
import hashlib
from tariff_rules import evaluate,enrich_classification
from product_pipeline import export_report
from openpyxl import load_workbook

class ReferenceTests(unittest.TestCase):
    def lines(self,text,score=.99):return [{'text':text,'score':score}]
    def record(self,part):
        return {'Predicted class':'Bearing','Reviewed class':'Bearing','Catalogue evidence':lookup_markings(self.lines('SKF '+part)),
                'Requirements':'','Recognition status':'Unreviewed prediction','CLIP score':.8}

    def test_database_has_source_backed_scope(self):
        self.assertGreater(metadata()['tariff_rows_imported'],1000)
        self.assertEqual(metadata()['coverage_chapters'],[73,84,87])
        self.assertEqual(len(catalogue_rows()),14)
        self.assertEqual(entry('73181600')['description'],'Nuts')

    def test_enacted_2026_replacements_are_applied_not_just_archived(self):
        self.assertIsNone(entry('84159000'))
        self.assertIsNone(entry('84219900'))
        self.assertEqual(entry('84159010')['source_record']['id'],'finance_act_2026')
        self.assertEqual(entry('73053111')['source_record']['id'],'finance_act_2026')

    def test_exact_catalogue_facts_for_three_manufacturers(self):
        for text,bore in [('SKF 6203',17),('NSK 6204',20),('SNR 6204',20)]:
            self.assertEqual(lookup_markings(self.lines(text))['facts']['bore_mm'],bore)

    def test_qualifiers_and_multiple_identifiers_do_not_become_bare_part(self):
        for text in ['SKF 6203-2Z','SKF 6203/C3','SKF W 6203','SKF 6203 C3','SKF 6203 6204','SKF NSK 6203','RKW 6203']:
            with self.subTest(text=text):self.assertIsNone(lookup_markings(self.lines(text)))
        self.assertIsNone(lookup_markings(self.lines('SKF 6203',.89)))

    def test_shared_designation_does_not_invent_manufacturer(self):
        evidence=lookup_designation(self.lines('RKW 6203'),'Bearing')
        self.assertEqual(evidence['brand'],'Manufacturer unconfirmed')
        self.assertEqual(evidence['facts']['bore_mm'],17)
        self.assertNotIn('material',evidence['facts'])
        self.assertIsNone(lookup_designation(self.lines('RKW 6203'),'Bolt'))
        self.assertIsNone(lookup_designation(self.lines('6203/C3'),'Bearing'))

    def test_actual_catalogue_sizes_choose_correct_tariff_interval(self):
        for part,code in [('6203','84821020'),('6212','84821030'),('6020','84821030'),('6021','84821040')]:
            with self.subTest(part=part):
                record=enrich_classification(self.record(part))
                self.assertEqual(record['HSN candidate'],code)
                self.assertIn('18% IGST standard reference',record['GST Rate'])
                self.assertIn('pending verification',record['HSN Verification Status'].lower())

    def test_missing_bore_is_a_question_not_a_guessed_code(self):
        result=evaluate({'Predicted class':'Bearing'})
        self.assertFalse(result['matched']);self.assertIn('bore_mm',result['missing_facts'])

    def test_caller_cannot_forge_catalogue_dimensions(self):
        record=self.record('6203');record['Catalogue evidence']['facts']['bore_mm']=1000
        self.assertEqual(enrich_classification(record)['HSN candidate'],'84821020')

    def test_plain_and_lock_washers_do_not_share_a_rule(self):
        for subtype,code in [('Plain iron/steel washer','73182200'),('Iron/steel spring or lock washer','73182100')]:
            record={'Predicted class':'Washer','Product reviewed':'Yes','Material supplied':'Iron or steel','Technical subtype':subtype}
            self.assertEqual(enrich_classification(record)['HSN candidate'],code)

    def test_colour_or_grade_candidate_does_not_confirm_material(self):
        result=evaluate({'Predicted class':'Hexagonal nut','Raw Material':'A2 stainless candidate','Observed colour':'silvery'})
        self.assertFalse(result['matched']);self.assertIn('material_group',result['missing_facts'])

    def test_review_conflict_is_visible_and_not_overwritten(self):
        record=self.record('6203');record['Reviewer confirmed HSN']='84821040'
        record=enrich_classification(record)
        self.assertIn('disagree',record['Recognition status'])
        self.assertEqual(record['Reviewer confirmed HSN'],'84821040')
        self.assertEqual(record['GST Rate'],'Pending verification')

    def test_modified_source_fails_validation(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'outputs') as directory:
            path=Path(directory)/'source.txt';path.write_text('original')
            source={'path':str(path.relative_to(ROOT)),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
            self.assertTrue(source_valid(source));path.write_text('changed')
            self.assertFalse(source_valid(source))

    def test_six_columns_keep_tariff_and_internal_catalogue_evidence(self):
        record=enrich_classification(self.record('6203'));record.update({'Image':'fixture.png','Product Description':'Manufacturer bore 17 mm','Source / Reference':record['Catalogue evidence']['source']})
        with tempfile.TemporaryDirectory() as directory:
            book=load_workbook(export_report([record],Path(directory)/'report.xlsx'))
            try:
                self.assertEqual(book.sheetnames,['Product_Classification']);self.assertEqual(book.active.max_column,6)
                self.assertTrue(book.active['E2'].value.startswith('Candidate: 84821020'))
                self.assertIn('18% IGST standard reference',book.active['E2'].value)
                self.assertEqual(book.active['E2'].number_format,'@')
                self.assertIn('skf.com', record['Source / Reference'])
                self.assertNotIn('Source', [c.value for c in book.active[1]])
            finally:book.close()

if __name__=='__main__':unittest.main()
