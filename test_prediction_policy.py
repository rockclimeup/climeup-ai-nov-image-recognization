"""Threshold boundaries, annotation/export filtering and unmarked estimates."""
from pathlib import Path
from queue import Queue
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from openpyxl import load_workbook
from product_pipeline import accepted_prediction, analyze_objects, NoAcceptedPredictionsError, export_report
from steel_product_app import Application
from image_enrichment import apply_evidence
from hsn_review import resolve_review

class PredictionPolicyTests(unittest.TestCase):
    def record(self, label='Hexagonal nut', score=.8):
        return {'Predicted class':label,'Reviewed class':label,'CLIP score':score,
                'Recognition status':'Unreviewed prediction', **resolve_review(label,'Unknown',False)}

    def test_strict_boundary_and_invalid_scores(self):
        for score in [.292,.499,.5,float('nan'),float('inf'),True,None,'0.9',1.1]:
            self.assertFalse(accepted_prediction(self.record(score=score)),str(score))
        self.assertTrue(accepted_prediction(self.record(score=.5001)))
        self.assertFalse(accepted_prediction({**self.record(),'Detection score':.292}))
        self.assertFalse(accepted_prediction({**self.record(),'Scored class':'Spring'}))

    def test_thread_inside_nut_is_excluded_and_not_numbered(self):
        with tempfile.TemporaryDirectory() as directory:
            photo=Path(directory)/'nut.png';Image.new('RGB',(100,100),'grey').save(photo)
            detections=[{'box':(0,0,100,100),'label':'nut','score':.8},
                        {'box':(20,20,70,70),'label':'spring','score':.292}]
            with patch('object_detector.detect_objects',return_value=detections), patch('product_pipeline.analyze_image',return_value=self.record()) as analyze:
                records=analyze_objects(photo,output_dir=Path(directory)/'annotations')
            self.assertEqual(len(records),1)
            analyze.assert_called_once()

    def test_low_classifier_score_does_not_fall_back_to_whole_image(self):
        with tempfile.TemporaryDirectory() as directory:
            photo=Path(directory)/'nut.png';Image.new('RGB',(100,100)).save(photo)
            with patch('object_detector.detect_objects',return_value=[{'box':(0,0,80,80),'label':'spring','score':.9}]), patch('product_pipeline.analyze_image',return_value=self.record('Spring',.292)):
                with self.assertRaises(NoAcceptedPredictionsError):analyze_objects(photo)

    def test_ui_and_excel_both_drop_low_predictions(self):
        events=Queue()
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'report.xlsx'
            low=self.record('Spring',.292);high=self.record()
            with patch('steel_product_app.analyze_objects',return_value=[low,high]):
                Application.worker(events,[(Path('nut.jpg'),None)],detect=True,report_path=path)
            messages=[]
            while not events.empty():messages.append(events.get())
            self.assertEqual(len([m for m in messages if m[0]=='record']),1)
            book=load_workbook(path)
            self.assertEqual(book.active.max_row,2);self.assertEqual(book.active.max_column,6)
            self.assertIn('Hexagonal nut',book.active['B2'].value);book.close()
            with self.assertRaises(ValueError):export_report([low],Path(directory)/'low.xlsx')

    def test_unmarked_nut_material_is_estimated_not_confirmed(self):
        evidence={'markings':[],'colour':'silvery-grey','ocr_status':'No legible markings found','class_label':'Hexagonal nut'}
        result=apply_evidence(self.record(),evidence)
        self.assertIn('Assumed: Carbon steel',result['Raw Material'])
        self.assertIn('stainless',result['Raw Material'])
        self.assertNotIn('material_group',result['HSN rule evidence']['facts'])
        self.assertNotEqual(result.get('HSN Verification Status'),'Verified')
        self.assertIn('No visible markings were read',result['Raw Material Assumption'])
        self.assertIn('may be incorrect',result['Requirements'])
        self.assertEqual(result['Confidence Level'],'Low')

if __name__=='__main__':unittest.main()
