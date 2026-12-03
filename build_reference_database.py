"""Build an atomic SQLite reference database from saved official-source extracts.

Run extract_reference_pdfs.py first with pypdf installed. No web access here.
"""
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import os

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'reference_data'

def parse_tariff(text):
    """Retain raw source blocks and page provenance; never confuse duty with GST."""
    rows=[]
    segments=re.split(r'PDF PAGE (\d+)\n',text)
    for index in range(1,len(segments),2):
        page=int(segments[index]);body=segments[index+1]
        matches=list(re.finditer(r'^\s*[“"]?(\d{4})\s+(\d{2})\s+(\d{2})\s+([^\n]*)',body,re.M))
        for n,match in enumerate(matches):
            code=''.join(match.group(i) for i in (1,2,3))
            block=body[match.start():matches[n+1].start() if n+1<len(matches) else len(body)].strip()
            # Keep the first item's own description, stopping before the next heading/subheading.
            lines=block.splitlines();description=[]
            first=re.sub(r'^\s*[“"]?\d{4}\s+\d{2}\s+\d{2}\s*[-–]*\s*','',lines[0])
            for line in [first,*lines[1:]]:
                if re.match(r'^\s*(?:\d{4}\b|_{4,}|PDF PAGE|SECTION|CHAPTER)',line):break
                if description and re.match(r'^\s*(?:-{1,4}\s|\d+\.\s)',line):break
                line=re.sub(r'\s+(?:kg\.|kg|u|m2|m3|m|l|t)\s+.*$','',line).strip()
                if line:description.append(line)
            rows.append({'code':code,'description':' '.join(description).strip(),'page':page,'raw_text':block})
    return rows

def main():
    ledger=json.loads((DATA/'source_ledger.json').read_text(encoding='utf-8'))
    rules=json.loads((DATA/'classification_rules.json').read_text(encoding='utf-8'))
    catalogue=json.loads((DATA/'manufacturer_catalogue.json').read_text(encoding='utf-8'))['products']
    with tempfile.NamedTemporaryFile(dir=DATA,suffix='.sqlite3',delete=False) as handle:temporary=Path(handle.name)
    connection=sqlite3.connect(temporary)
    try:
        connection.executescript('''
        CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE sources(id TEXT PRIMARY KEY,url TEXT NOT NULL,path TEXT NOT NULL,sha256 TEXT NOT NULL,checked_at TEXT,scope TEXT);
        CREATE TABLE tariff_entries(code TEXT PRIMARY KEY,heading TEXT,description TEXT,source_id TEXT,page INTEGER,raw_text TEXT,currency_status TEXT);
        CREATE TABLE rules(id TEXT PRIMARY KEY,priority INTEGER,data TEXT NOT NULL);
        CREATE TABLE catalogue(brand TEXT,part TEXT,data TEXT NOT NULL,PRIMARY KEY(brand,part));
        CREATE TABLE gst_entries(heading TEXT PRIMARY KEY,igst_rate TEXT,schedule TEXT,source_ids TEXT,effective_from TEXT,checked_through TEXT,scope TEXT);
        CREATE TABLE tariff_history(code TEXT,action TEXT,effective_from TEXT,source_id TEXT,old_data TEXT);
        CREATE TABLE legal_notes(id TEXT PRIMARY KEY,title TEXT,source_id TEXT,page INTEGER,raw_text TEXT);
        ''')
        for name,source in ledger.items():
            if not source.get('path') or not source.get('sha256'):continue
            path=ROOT/source['path']
            if hashlib.sha256(path.read_bytes()).hexdigest()!=source['sha256']:raise ValueError('Source changed: '+name)
            connection.execute('INSERT INTO sources VALUES(?,?,?,?,?,?)',(name,source['url'],source['path'],source['sha256'],source['retrieved_at'],'Saved official document; individual edition and amendment scope must be considered'))
        notes=[('gri1','General interpretation rules, including GRI 1','cbic_general_notes_2025',30),
               ('gri6','Subheading interpretation, GRI 6','cbic_general_notes_2025',31),
               ('xv2','Section XV parts of general use','cbic_chapter_72_2025',1),
               ('xvi2','Section XVI specific machinery parts priority','cbic_chapter_84_2025',2),
               ('xvii2','Section XVII vehicle-parts exclusions','cbic_chapter_86_2025',1)]
        for id,title,source_id,page in notes:
            text=(ROOT/ledger[source_id]['path']).with_suffix('.txt').read_text(encoding='utf-8')
            match=re.search(r'PDF PAGE '+str(page)+r'\n(.*?)(?=PDF PAGE \d+\n|\Z)',text,re.S)
            if not match:raise ValueError('Missing legal-note page '+id)
            connection.execute('INSERT INTO legal_notes VALUES(?,?,?,?,?)',(id,title,source_id,page,match.group(1)))
        total=0
        for chapter in [73,84,87]:
            source_id=f'cbic_chapter_{chapter}_2025'
            path=ROOT/ledger[source_id]['path'];text=path.with_suffix('.txt').read_text(encoding='utf-8')
            if 'CHAPTER' not in text or str(chapter) not in text:raise ValueError('Wrong chapter content')
            for row in parse_tariff(text):
                if not row['code'].startswith(str(chapter)):continue
                connection.execute('INSERT OR REPLACE INTO tariff_entries VALUES(?,?,?,?,?,?,?)',
                    (row['code'],row['code'][:4],row['description'],source_id,row['page'],row['raw_text'],
                     'CBIC index as on 2025-06-30; linked file path 2024-06-30. Selected Finance Act 2026 replacements applied; complete later tariff consolidation not established'))
                total+=1
        amendments_applied=0
        if date.today()>=date(2026,5,1):
            act=(DATA/'sources/finance_act_2026.txt').read_text(encoding='utf-8')
            if 'THE FINANCE ACT, 2026' not in act:raise ValueError('Wrong Finance Act source')
            segments=re.split(r'PDF PAGE (\d+)\n',act)
            selected=''.join('PDF PAGE '+segments[i]+'\n'+segments[i+1] for i in range(1,len(segments),2) if int(segments[i]) in [115,116])
            replacements=[row for row in parse_tariff(selected) if row['code'].startswith(('73','84'))]
            required_new={'73053111','73053911','84159010','84219990'}
            if not required_new.issubset({row['code'] for row in replacements}):raise ValueError('Finance 2026 amendment extraction incomplete')
            ranges=[('73051119','73051129'),('73051219','73051229'),('73051919','73051929'),('73053110','73053190'),('73053910','73053990'),('73061919','73061929'),('84159000','84159000'),('84219900','84219900')]
            for low,high in ranges:
                old=connection.execute('SELECT * FROM tariff_entries WHERE code>=? AND code<=?',(low,high)).fetchall()
                for row in old:connection.execute('INSERT INTO tariff_history VALUES(?,?,?,?,?)',(row[0],'replaced','2026-05-01','finance_act_2026',json.dumps(row)))
                connection.execute('DELETE FROM tariff_entries WHERE code>=? AND code<=?',(low,high))
            for row in replacements:
                connection.execute('INSERT OR REPLACE INTO tariff_entries VALUES(?,?,?,?,?,?,?)',(row['code'],row['code'][:4],row['description'],'finance_act_2026',row['page'],row['raw_text'],
                    'Finance Act 2026 Fourth Schedule, effective 2026-05-01; broader consolidation and subsequent legal changes not exhaustively established'))
            amendments_applied=len(replacements)
        for rule in rules['rules']:connection.execute('INSERT INTO rules VALUES(?,?,?)',(rule['id'],rule['priority'],json.dumps(rule)))
        for product in catalogue:
            path=ROOT/product['source_path']
            if hashlib.sha256(path.read_bytes()).hexdigest()!=product['source_sha256']:raise ValueError('Catalogue source changed')
            connection.execute('INSERT INTO catalogue VALUES(?,?,?)',(product['brand'],product['part'],json.dumps(product)))
        # Only bounded headings individually reviewed in the official goods-rate documents.
        required=['igst_principal_09_2025','igst_corrigendum_09_2025','igst_amendment_19_2025','igst_amendment_01_2026','igst_corrigendum_01_2026','igst_amendment_02_2026']
        gst_text=(DATA/'sources/igst_principal_09_2025.txt').read_text(encoding='utf-8')
        for heading in ['7307','7318','7320','8481','8482','8483']:
            if not re.search(r'\b'+heading+r'\b',gst_text):raise ValueError('GST heading missing '+heading)
            connection.execute('INSERT INTO gst_entries VALUES(?,?,?,?,?,?,?)',(heading,'18%','II',json.dumps(required),'2025-09-22',date.today().isoformat(),
                'Standard IGST heading reference reviewed with listed amendments through November 2026; conditional product applicability and exemptions require checks. Not CGST alone or customs basic duty.'))
        total=connection.execute('SELECT count(*) FROM tariff_entries').fetchone()[0]
        meta={'schema_version':1,'checked_on':date.today().isoformat(),'tariff_rows_imported':total,'catalogue_rows':len(catalogue),
            'finance_2026_replacement_rows':amendments_applied,
            'coverage_chapters':[73,84,87],'rules_count':len(rules['rules']),
            'currency_status':'GST standard heading references updated through 2026-11; tariff consolidation completeness remains partial',
            'rules_source_scope':rules['source_scope']}
        for key,value in meta.items():connection.execute('INSERT INTO metadata VALUES(?,?)',(key,json.dumps(value)))
        connection.commit();assert connection.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    except Exception:
        connection.close();temporary.unlink(missing_ok=True);raise
    connection.close();os.replace(temporary,DATA/'classification.sqlite3')
    (ROOT/'outputs/tariff_catalogue_update/database_build.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
    print(json.dumps(meta,indent=2),flush=True)

if __name__=='__main__':main()
