from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from excel_launcher import launch_excel_direct

class ExcelLauncherTests(unittest.TestCase):
    def test_direct_launch_uses_separate_arguments_without_shell(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'report with spaces.xlsx';path.write_bytes(b'fixture')
            executable=Path(directory)/'Office Files/EXCEL.EXE'
            with patch('excel_launcher.excel_candidates',return_value=[executable]),patch('excel_launcher.subprocess.Popen') as launch:
                launch_excel_direct(path)
            launch.assert_called_once_with([str(executable),'/x',str(path.resolve())],shell=False)
    def test_missing_excel_is_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'report.xlsx';path.write_bytes(b'fixture')
            with patch('excel_launcher.excel_candidates',return_value=[]):
                with self.assertRaisesRegex(OSError,'not found'):launch_excel_direct(path)

if __name__=='__main__':unittest.main()
