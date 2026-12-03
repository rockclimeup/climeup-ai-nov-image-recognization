"""Launch installed Excel directly when Windows file association/RPC fails."""
import os
from pathlib import Path
import subprocess
import winreg

def excel_candidates():
    paths=[]
    for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive,r'Software\Microsoft\Windows\CurrentVersion\App Paths\excel.exe',0,winreg.KEY_READ|view) as key:
                    paths.append(Path(os.path.expandvars(winreg.QueryValueEx(key,None)[0].strip('"'))))
            except OSError:pass
    for variable in ('ProgramFiles','ProgramFiles(x86)'):
        base=os.environ.get(variable)
        if base:
            for suffix in ('Microsoft Office/root/Office16/EXCEL.EXE','Microsoft Office/Office16/EXCEL.EXE','Microsoft Office/Office15/EXCEL.EXE'):
                paths.append(Path(base)/suffix)
    return list(dict.fromkeys(path for path in paths if path.is_file()))

def launch_excel_direct(workbook):
    workbook=Path(workbook).resolve(strict=True)
    failures=[]
    for executable in excel_candidates():
        try:
            return subprocess.Popen([str(executable),'/x',str(workbook)],shell=False)
        except OSError as error:failures.append(str(error))
    raise OSError('Could not launch installed Excel directly. '+('; '.join(failures) or 'Excel executable not found.'))
