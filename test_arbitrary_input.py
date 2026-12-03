"""Decode ordinary external uploads independently of filenames and CAD pairs."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image, features
from product_pipeline import analyze_image
from hsn_review import resolve_review
from tariff_evidence import tariff_entry

class ArbitraryInputTests(unittest.TestCase):
    def test_external_formats_and_unrecognised_filenames(self):
        with tempfile.TemporaryDirectory() as directory:
            for index,fmt in enumerate(['PNG','JPEG','BMP','TIFF','GIF','WEBP']):
                with self.subTest(format=fmt):
                    # No image cache entry, manifest label, filename hint or OBJ exists.
                    path=Path(directory)/f'unrelated_upload_{index}.dat'
                    Image.new('RGB',(61,43),'grey').save(path,format=fmt)
                    with patch('product_pipeline.predict_photo',return_value=('Unknown / unsupported',0.3)) as predict, \
                         patch('product_pipeline.enrich_image',side_effect=lambda record,image:record):
                        result=analyze_image(path)
                    self.assertEqual(result['Input path'],str(path.resolve()))
                    self.assertEqual(predict.call_args.args[0].mode,'RGB')
                    self.assertEqual(predict.call_args.args[0].size,(61,43))
                    self.assertEqual(result['Image'],path.name)

    def test_rivet_and_separate_gear_candidates_have_reference_entries(self):
        for name,code in [('Rivet','73182300'),('Gear','84839000')]:
            with self.subTest(name=name):
                record=resolve_review(name,'Unknown',False)
                self.assertEqual(record['HSN candidate'],code)
                self.assertIsNotNone(tariff_entry(code))
                self.assertIn('pending',record['HSN Verification Status'].lower())
                self.assertEqual(record['GST Rate'],'Pending verification')

    def test_bearing_dimension_requirement_does_not_become_guessed_code(self):
        self.assertEqual(resolve_review('Bearing','Unknown',False)['HSN candidate'],'')

if __name__=='__main__':unittest.main()
