"""Persistence, stale-session merging and save rollback for the shared report."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from shared_report import save_report,load_records,pending_export

class SharedReportTests(unittest.TestCase):
    def test_separate_sessions_merge_and_same_occurrence_does_not_duplicate(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'report.xlsx'
            exporter=Mock(return_value=path)
            one={'Input path':str(Path(directory)/'one.jpg'),'Region':'Whole image','value':1}
            two={'Input path':str(Path(directory)/'two.jpg'),'Region':'Whole image','value':2}
            save_report([one],path,exporter)
            save_report([two],path,exporter)
            self.assertEqual(len(load_records(path)),2)
            one['value']=3
            save_report([one],path,exporter)
            records=load_records(path)
            self.assertEqual(len(records),2)
            self.assertEqual(records[0]['value'],3)
            self.assertEqual(records[1]['value'],2)
    def test_failed_save_retains_new_records_for_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'report.xlsx'
            one={'Input path':str(Path(directory)/'one.jpg'),'Region':'Whole image'}
            two={'Input path':str(Path(directory)/'two.jpg'),'Region':'Whole image'}
            save_report([one],path,Mock(return_value=path))
            with self.assertRaises(PermissionError):
                save_report([two],path,Mock(side_effect=PermissionError('locked')))
            self.assertEqual(load_records(path),[one,two])
            self.assertTrue(pending_export(path))
            save_report([],path,Mock(return_value=path))
            self.assertEqual(load_records(path),[one,two])
            self.assertFalse(pending_export(path))
    def test_explicit_removal_replaces_stored_history(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'report.xlsx'
            one={'Input path':str(Path(directory)/'one.jpg')}
            save_report([one],path,Mock(return_value=path))
            save_report([],path,Mock(),replace=True)
            self.assertEqual(load_records(path),[])

if __name__=='__main__':unittest.main()
