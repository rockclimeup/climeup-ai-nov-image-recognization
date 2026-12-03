"""References for unmarked parts must not manufacture technical evidence."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from openpyxl import load_workbook
from component_taxonomy import PRODUCT_FAMILIES
from hsn_review import resolve_review
from image_enrichment import apply_evidence
from part_name_lookup import lookup_name, profiles, apply_name_reference
from product_pipeline import REPORT_COLUMNS, export_report
from reference_database import entry

class PartNameLookupTests(unittest.TestCase):
    def record(self,label='Hexagonal nut'):
        return {'Predicted class':label,'Reviewed class':label,'Recognition status':'Unreviewed prediction',
                'CLIP score':.8,**resolve_review(label,'Unknown',False)}
    def evidence(self,label='Hexagonal nut'):
        return {'markings':[],'colour':'silvery-grey','ocr_status':'No legible markings found','class_label':label}
    def test_all_categories_have_profiles_and_no_fuzzy_identity(self):
        self.assertEqual({p['name'] for p in profiles()},set(PRODUCT_FAMILIES))
        self.assertEqual(lookup_name('  HEX-NUT  ')['name'],'Hexagonal nut')
        self.assertIsNone(lookup_name('nut wrench'))
        self.assertIsNone(lookup_name('unknown component'))
    def test_unmarked_nut_has_references_not_new_facts(self):
        record=apply_evidence(self.record(),self.evidence())
        self.assertIn('73181600',[row['code'] for row in record['Part name reference']['candidates']])
        self.assertEqual(record['Standard / Part Number'],'Not available')
        self.assertNotIn('material_group',record['HSN rule evidence']['facts'])
        self.assertIn('Assumed:',record['Raw Material'])
        self.assertIn('Name-based HSN candidates',record['Requirements'])
        self.assertNotEqual(record.get('HSN Verification Status'),'Verified')
    def test_candidates_are_real_and_unsupported_codes_not_invented(self):
        for label in ['Screw','Bearing','Pipe elbow','Pump housing']:
            reference=lookup_name(label)
            for row in reference['candidates']:
                self.assertIsNotNone(entry(row['code']))
                self.assertTrue(row['source'].startswith('https://'))
        self.assertEqual(lookup_name('Bracket')['candidates'],[])
    def test_missing_database_is_explained_without_crashing_pipeline(self):
        import sqlite3
        with patch('part_name_lookup.connect',side_effect=sqlite3.OperationalError('missing database')):
            record=apply_name_reference(self.record())
        self.assertIn('unavailable',record['Name lookup status'])
        self.assertNotIn('Part name reference',record)
    def test_source_integrity_failure_excludes_all_candidates(self):
        with patch('part_name_lookup.entry',return_value=None):
            self.assertEqual(lookup_name('hex nut')['candidates'],[])
    def test_manual_review_and_matched_rule_are_preserved(self):
        record=self.record('Washer')
        record.update({'HSN rule matched':'steel_plain_washer','HSN candidate':'73182200',
                       'Reviewer confirmed HSN':'73182200','Requirements':'Reviewed technical evidence',
                       'Product Subtype':'Plain iron/steel washer','Raw Material':'Iron or steel (user supplied)'})
        result=apply_name_reference(record)
        self.assertEqual(result['Requirements'],'Reviewed technical evidence')
        self.assertEqual(result['HSN candidate'],'73182200')
        self.assertEqual(result['Product Subtype'],'Plain iron/steel washer')
    def test_repeat_does_not_duplicate_reference_text(self):
        record=apply_evidence(self.record(),self.evidence())
        text=record['Requirements']
        apply_name_reference(record)
        self.assertEqual(record['Requirements'],text)
    def test_six_column_export_with_numbered_image_and_reference_details(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);photo=root/'unmarked.png';Image.new('RGB',(60,60),'grey').save(photo)
            record=apply_evidence(self.record(),self.evidence())
            record.update({'Input path':str(photo),'Image':photo.name,'Region':'Whole image'})
            path=export_report([record],root/'report.xlsx');book=load_workbook(path)
            try:
                self.assertEqual(book.sheetnames,['Product_Classification'])
                self.assertEqual([c.value for c in book.active[1]],REPORT_COLUMNS)
                self.assertIn('Name-based HSN candidates',book.active['E2'].value)
                self.assertIn('Assumed:',book.active['D2'].value)
                self.assertIn('Category references only', record['Name reference sources'])
                self.assertNotIn('Source', [c.value for c in book.active[1]])
                self.assertTrue((path.parent/book.active['A2'].hyperlink.target).is_file())
                self.assertEqual(record['Report item number'],1)
            finally:book.close()

if __name__=='__main__':unittest.main()
