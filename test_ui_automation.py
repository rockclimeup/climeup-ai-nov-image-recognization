"""Hidden desktop tests of the automatic upload-to-report path."""
from pathlib import Path
import tempfile
import time
import gc
import tkinter as tk
import unittest
from unittest.mock import patch

from openpyxl import load_workbook
from PIL import Image

from product_pipeline import NoDetectionsError, analyze_image
from steel_product_app import Application


class AutomaticUITests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.photo = self.root / "nut.png"
        Image.new("RGB", (60, 40), "white").save(self.photo)
        with patch("product_pipeline.predict_photo", return_value=("Hexagonal nut", 0.8)), patch("product_pipeline.enrich_image", side_effect=lambda record, image: record):
            self.record = analyze_image(self.photo)
        self.window = tk.Tk()
        self.window.withdraw()
        self.root_patch = patch("steel_product_app.ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        self.app = Application(self.window)
        self.addCleanup(self.close_app)

    def close_app(self):
        self.app.executor.shutdown(wait=True, cancel_futures=True)
        self.app.close()
        self.app = None
        self.window = None
        gc.collect()

    def wait_for_completion(self):
        deadline = time.monotonic() + 8
        while self.app.busy and time.monotonic() < deadline:
            self.window.update()
            self.app.poll()
            time.sleep(0.01)
        self.assertFalse(self.app.busy, "Background processing did not complete")

    def upload(self, paths=None):
        with patch("steel_product_app.filedialog.askopenfilenames", return_value=paths or [str(self.photo)]):
            self.app.choose()

    def test_upload_automatically_processes_and_exports(self):
        with patch("steel_product_app.analyze_objects", return_value=[dict(self.record)]) as detector:
            self.upload()
            self.wait_for_completion()
        detector.assert_called_once()
        self.assertTrue(self.app.report_path.is_file())
        self.assertFalse(self.app.open_button.instate(["disabled"]))
        self.assertFalse(self.app.review_panel.winfo_manager())
        book = load_workbook(self.app.report_path)
        self.assertEqual(book.sheetnames, ["Product_Classification"])
        self.assertEqual(book.active.max_column, 6)
        book.close()
        with patch("steel_product_app.os.startfile") as opener:
            self.app.open_report()
        opener.assert_called_once_with(str(self.app.report_path))

    def test_empty_detection_falls_back_with_explicit_review_status(self):
        with patch("steel_product_app.analyze_objects", side_effect=NoDetectionsError("no parts")), patch("steel_product_app.analyze_image", return_value=dict(self.record)):
            self.upload()
            self.wait_for_completion()
        self.assertTrue(self.app.report_path.is_file())
        self.assertEqual(self.app.records[0]["Detector"], "Whole-image fallback")
        self.assertIn("requires review", self.app.records[0]["Recognition status"])

    def test_open_report_falls_back_when_windows_association_fails(self):
        with patch('steel_product_app.analyze_objects',return_value=[dict(self.record)]):
            self.upload();self.wait_for_completion()
        with patch('steel_product_app.os.startfile',side_effect=OSError('endpoint mapper unavailable')),patch('steel_product_app.launch_excel_direct') as direct:
            self.app.open_report()
        direct.assert_called_once_with(self.app.report_path)
        self.assertIn('Opened report directly',self.app.status.get())

    def test_detector_failures_are_not_hidden_as_fallback_predictions(self):
        with patch("steel_product_app.analyze_objects", side_effect=RuntimeError("weights missing")), patch("steel_product_app.analyze_image") as classifier:
            self.upload()
            self.wait_for_completion()
        classifier.assert_not_called()
        self.assertEqual(self.app.records, [])
        self.assertTrue(self.app.open_button.instate(["disabled"]))
        self.assertIn("weights missing", self.app.errors[0])

    def test_partial_batch_saves_successful_photos_without_error_dialogs(self):
        missing = self.root / "missing.png"
        with patch("steel_product_app.analyze_objects", side_effect=[[dict(self.record)], OSError("unreadable file")]), patch("steel_product_app.messagebox.showerror") as popup:
            self.upload([str(self.photo), str(missing)])
            self.wait_for_completion()
        popup.assert_not_called()
        self.assertTrue(self.app.report_path.is_file())
        self.assertEqual(len(self.app.records), 1)
        self.assertEqual(len(self.app.errors), 1)

    def test_review_changes_are_saved_automatically(self):
        with patch("steel_product_app.analyze_objects", return_value=[dict(self.record)]):
            self.upload()
            self.wait_for_completion()
        self.app.table.selection_set("0")
        self.app.label.set("Washer")
        self.app.reviewed.set(True)
        self.app.save_review()
        book = load_workbook(self.app.report_path)
        self.assertIn("Washer", book.active["B2"].value)
        book.close()

    def test_save_failure_keeps_open_excel_disabled_and_can_retry(self):
        with patch("steel_product_app.analyze_objects", return_value=[dict(self.record)]), patch("steel_product_app.export_report", side_effect=PermissionError("file locked")):
            self.upload()
            self.wait_for_completion()
        self.assertTrue(self.app.open_button.instate(["disabled"]))
        self.assertIn("file locked", self.app.errors[0])
        self.app.save_automatic_report()
        self.assertTrue(self.app.report_path.is_file())
        self.assertFalse(self.app.open_button.instate(["disabled"]))

    def test_locked_excel_persists_results_and_retries_automatically(self):
        from shared_report import load_records,pending_export
        with patch('steel_product_app.analyze_objects',return_value=[dict(self.record)]), patch('steel_product_app.export_report',side_effect=PermissionError('workbook open')):
            self.upload()
            self.wait_for_completion()
        report=self.app.report_path
        self.assertEqual(len(load_records(report)),1)
        self.assertTrue(pending_export(report))
        self.assertIsNotNone(self.app.report_retry_handle)
        self.assertIn('Close the workbook',self.app.status.get())
        # Simulate the scheduled callback once the external lock is released.
        self.window.after_cancel(self.app.report_retry_handle)
        self.app.retry_report()
        self.assertTrue(report.is_file())
        self.assertFalse(pending_export(report))
        self.assertFalse(self.app.open_button.instate(['disabled']))

    def test_cancel_upload_preserves_current_results(self):
        with patch("steel_product_app.analyze_objects", return_value=[dict(self.record)]):
            self.upload()
            self.wait_for_completion()
        report = self.app.report_path
        with patch("steel_product_app.filedialog.askopenfilenames", return_value=[]):
            self.app.choose()
        self.assertEqual(self.app.report_path, report)
        self.assertEqual(len(self.app.records), 1)

    def test_visible_save_excel_works_without_excel_installed(self):
        with patch("steel_product_app.analyze_objects", return_value=[dict(self.record)]):
            self.upload()
            self.wait_for_completion()
        self.assertFalse(self.app.save_button.instate(["disabled"]))
        target = self.root / "chosen folder" / "saved report.xlsx"
        with patch("steel_product_app.filedialog.asksaveasfilename", return_value=str(target)), patch("steel_product_app.os.startfile") as opener:
            self.app.save_button.invoke()
        opener.assert_not_called()
        book = load_workbook(target)
        self.assertEqual(book.sheetnames, ["Product_Classification"])
        self.assertEqual(book.active.max_column, 6)
        self.assertTrue((target.parent / book.active['A2'].hyperlink.target).is_file())
        book.close()

    def test_separate_uploads_append_to_the_same_workbook(self):
        second_photo = self.root / 'second_component.png'
        Image.new('RGB', (70, 50), 'grey').save(second_photo)
        second_record = dict(self.record, Image=second_photo.name, **{'Input path':str(second_photo.resolve())})
        with patch('steel_product_app.analyze_objects', side_effect=[[dict(self.record)],[second_record]]) as detector:
            self.upload()
            self.wait_for_completion()
            first_report = self.app.report_path
            self.upload([str(second_photo)])
            self.wait_for_completion()
        self.assertEqual(self.app.report_path,first_report)
        self.assertEqual(len(self.app.records),2)
        self.assertEqual(len(self.app.table.get_children()),2)
        self.assertEqual(len(self.app.paths),2)
        self.assertEqual(detector.call_count,2)
        self.assertEqual(detector.call_args.args[0],second_photo)
        self.assertEqual(list(self.root.rglob('*.xlsx')),[first_report])
        book=load_workbook(first_report)
        try:
            self.assertEqual(book.sheetnames,['Product_Classification'])
            self.assertEqual(book.active.max_column,6)
            self.assertEqual(book.active.max_row,3)
            self.assertIn(self.photo.name,book.active['A2'].value)
            self.assertIn(second_photo.name,book.active['A3'].value)
            for row in (2,3):
                self.assertTrue((first_report.parent/book.active.cell(row,1).hyperlink.target).is_file())
            self.assertEqual([r['Report item number'] for r in self.app.records],[1,2])
        finally:book.close()

    def test_reprocessing_retains_the_combined_workbook_path(self):
        with patch('steel_product_app.analyze_objects',return_value=[dict(self.record)]):
            self.upload()
            self.wait_for_completion()
            report=self.app.report_path
            self.app.reprocess()
            self.wait_for_completion()
        self.assertEqual(self.app.report_path,report)
        self.assertEqual(len(self.app.records),1)

    def test_restart_restores_first_upload_and_appends_second_image(self):
        with patch('steel_product_app.analyze_objects',return_value=[dict(self.record)]):
            self.upload()
            self.wait_for_completion()
        report=self.app.report_path
        self.close_app()
        self.window=tk.Tk();self.window.withdraw()
        self.app=Application(self.window)
        self.assertEqual(len(self.app.records),1)
        self.assertEqual(self.app.report_path,report)
        second=self.root/'second.png';Image.new('RGB',(80,50),'white').save(second)
        record=dict(self.record,Image=second.name,**{'Input path':str(second.resolve())})
        with patch('steel_product_app.analyze_objects',return_value=[record]):
            self.upload([str(second)])
            self.wait_for_completion()
        book=load_workbook(report)
        self.assertEqual(book.active.max_row,3)
        self.assertEqual(book.active.max_column,6)
        book.close()
        self.assertEqual(len(self.app.records),2)

    def test_failed_later_upload_preserves_previous_product_rows(self):
        with patch('steel_product_app.analyze_objects',side_effect=[[dict(self.record)],RuntimeError('unreadable new photo')]):
            self.upload()
            self.wait_for_completion()
            report=self.app.report_path
            self.upload()
            self.wait_for_completion()
        self.assertEqual(self.app.report_path,report)
        self.assertEqual(len(self.app.records),1)
        book=load_workbook(report)
        self.assertEqual(book.active.max_row,2)
        book.close()

    def test_failed_copy_preserves_saved_report_and_explains_lock(self):
        with patch("steel_product_app.analyze_objects", return_value=[dict(self.record)]):
            self.upload()
            self.wait_for_completion()
        previous = self.app.report_path
        with patch("steel_product_app.filedialog.asksaveasfilename", return_value=str(self.root / 'locked.xlsx')), patch("steel_product_app.export_report", side_effect=PermissionError('file locked')), patch("steel_product_app.messagebox.showerror") as popup:
            self.app.export()
        self.assertEqual(self.app.report_path, previous)
        self.assertTrue(previous.is_file())
        self.assertIn('Close that workbook', popup.call_args.args[1])

    def test_copy_available_after_automatic_save_failure(self):
        with patch("steel_product_app.analyze_objects", return_value=[dict(self.record)]), patch("steel_product_app.export_report", side_effect=PermissionError('locked')):
            self.upload()
            self.wait_for_completion()
        self.assertFalse(self.app.save_button.instate(["disabled"]))
        target = self.root / 'recovered.xlsx'
        with patch("steel_product_app.filedialog.asksaveasfilename", return_value=str(target)):
            self.app.export()
        self.assertTrue(target.is_file())

    def test_removal_clears_current_report_action_and_preserves_saved_file(self):
        with patch("steel_product_app.analyze_objects", return_value=[dict(self.record)]):
            self.upload()
            self.wait_for_completion()
        previous = self.app.report_path
        self.app.table.selection_set("0")
        self.app.remove_result()
        self.assertIsNone(self.app.report_path)
        self.assertTrue(self.app.open_button.instate(["disabled"]))
        self.assertTrue(previous.is_file())


if __name__ == "__main__":
    unittest.main()
