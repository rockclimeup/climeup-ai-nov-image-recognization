"""Extract saved PDF evidence with page numbers, without changing originals."""
import json
from pathlib import Path
from pypdf import PdfReader
ROOT=Path(__file__).resolve().parent
ledger=json.loads((ROOT/'reference_data/source_ledger.json').read_text(encoding='utf-8'))
for source in ledger.values():
    if not source.get('path'):continue
    path=ROOT/source['path']
    if path.suffix!='.pdf':continue
    output=path.with_suffix('.txt')
    if output.exists() and output.stat().st_mtime>=path.stat().st_mtime:continue
    reader=PdfReader(path)
    output.write_text('\n'.join(f'PDF PAGE {i+1}\n'+page.extract_text() for i,page in enumerate(reader.pages)),encoding='utf-8')
    print(path.name,len(reader.pages),flush=True)
