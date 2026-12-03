"""Persistent shared report records; internal SQLite is never an Excel worksheet."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3

def report_path(root):
    return Path(root)/'outputs/product_classification.xlsx'

def database_path(output):
    return Path(output).with_suffix('.records.sqlite3')

def occurrence_key(record):
    path=os.path.normcase(str(Path(record.get('Input path','')).resolve()))
    region=str(record.get('Region','Whole image')).strip()
    return hashlib.sha256((path+'\n'+region).encode()).hexdigest()

def connect(output):
    path=database_path(output);path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=30)
    db.execute('CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
    return db

def load_records(output):
    if not database_path(output).is_file():return []
    with closing(connect(output)) as db:
        return [json.loads(row[0]) for row in db.execute('SELECT payload FROM records ORDER BY rowid')]

def pending_export(output):
    if not database_path(output).is_file():return False
    with closing(connect(output)) as db:
        row=db.execute("SELECT value FROM state WHERE key='pending_export'").fetchone()
        return bool(row and row[0]=='1')

def save_report(records,output,exporter,replace=False):
    """Persist accepted results first; a locked workbook stays pending, not lost."""
    with closing(connect(output)) as db:
        try:
            db.execute('BEGIN IMMEDIATE')
            if replace:db.execute('DELETE FROM records')
            for record in records:
                db.execute('INSERT INTO records VALUES(?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
                           (occurrence_key(record),json.dumps(record,ensure_ascii=False)))
            db.execute("INSERT INTO state VALUES('pending_export','1') ON CONFLICT(key) DO UPDATE SET value='1'")
            db.commit()
            # Reacquire the write lock and read the latest combined snapshot so
            # another window cannot publish an older snapshot over a newer one.
            db.execute('BEGIN IMMEDIATE')
            combined=[json.loads(row[0]) for row in db.execute('SELECT payload FROM records ORDER BY rowid')]
            if combined:
                saved=exporter(combined,output)
                # Export assigns report item numbers and annotation paths.
                for record in combined:
                    db.execute('UPDATE records SET payload=? WHERE id=?',(json.dumps(record,ensure_ascii=False),occurrence_key(record)))
            else:saved=None
            db.execute("UPDATE state SET value='0' WHERE key='pending_export'")
            db.commit()
            return saved,combined
        except BaseException:
            db.rollback()
            raise
