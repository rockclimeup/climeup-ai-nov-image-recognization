"""Read-only, offline tariff/catalogue evidence database."""
from contextlib import closing
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sqlite3
from datetime import date

ROOT=Path(__file__).resolve().parent
DATABASE=ROOT/'reference_data/classification.sqlite3'

@lru_cache(maxsize=128)
def _hash_matches(path,mtime,size,digest):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle,'sha256').hexdigest()==digest

def source_valid(source):
    try:
        path=(ROOT/source['path']).resolve()
        if not path.is_relative_to(ROOT):return False
        stat=path.stat()
        return _hash_matches(str(path),stat.st_mtime_ns,stat.st_size,source['sha256'])
    except (OSError,KeyError,TypeError):return False

def connect(path=None):
    path=Path(path or DATABASE)
    connection=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
    connection.row_factory=sqlite3.Row
    return connection

def entry(code,path=None):
    try:
        with closing(connect(path)) as connection:
            row=connection.execute('SELECT * FROM tariff_entries WHERE code=?',(str(code),)).fetchone()
            if row is None:return None
            source=connection.execute('SELECT * FROM sources WHERE id=?',(row['source_id'],)).fetchone()
            if source is None or not source_valid(source):return None
            return {**dict(row),'source':source['url'],'source_record':dict(source),'pdf_page':row['page'],
                    'edition_scope':row['currency_status']}
    except (OSError,sqlite3.Error):return None

def metadata(path=None):
    try:
        with closing(connect(path)) as connection:
            return {row['key']:json.loads(row['value']) for row in connection.execute('SELECT * FROM metadata')}
    except (OSError,sqlite3.Error):return {}

def catalogue_rows(path=None):
    try:
        with closing(connect(path)) as connection:
            rows=[]
            for row in connection.execute('SELECT data FROM catalogue ORDER BY brand,part'):
                product=json.loads(row['data'])
                if source_valid({'path':product['source_path'],'sha256':product['source_sha256']}):rows.append(product)
            return rows
    except (OSError,sqlite3.Error,ValueError):return []

def rules(path=None):
    try:
        with closing(connect(path)) as connection:
            return [json.loads(row['data']) for row in connection.execute('SELECT data FROM rules ORDER BY priority,id')]
    except (OSError,sqlite3.Error,ValueError):return []

def gst_reference(code,path=None):
    try:
        with closing(connect(path)) as connection:
            row=connection.execute('SELECT * FROM gst_entries WHERE heading=?',(str(code)[:4],)).fetchone()
            if not row:return None
            value=dict(row)
            if (date.today()-date.fromisoformat(value['checked_through'])).days>30:return None
            value['sources']=[]
            for source_id in json.loads(value['source_ids']):
                source=connection.execute('SELECT * FROM sources WHERE id=?',(source_id,)).fetchone()
                if not source or not source_valid(source):return None
                value['sources'].append(source['url'])
            return value
    except (OSError,sqlite3.Error,ValueError):return None
