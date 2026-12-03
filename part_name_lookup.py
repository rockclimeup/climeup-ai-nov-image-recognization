"""Offline category references for unmarked parts; never exact product identity."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from reference_database import connect, entry, rules

DATA = Path(__file__).resolve().parent/'reference_data/part_name_profiles.json'

def profiles():
    return json.loads(DATA.read_text(encoding='utf-8'))['profiles']

def normalize(name):
    return re.sub(r'[^a-z0-9]+', ' ', str(name).casefold()).strip()

def lookup_name(name):
    """Exact curated aliases only; do not turn an arbitrary substring into identity."""
    key=normalize(name)
    matches=[p for p in profiles() if key in {normalize(p['name']),*(normalize(a) for a in p['aliases'])}]
    if len(matches)!=1:return None
    profile=matches[0]
    applicable=[r for r in rules() if r['label']==profile['name']]
    selected={r['code'] for r in applicable}
    # Prefixes are reviewed search scopes, not tariff decisions. Each result is
    # checked against the existing source-hashed official tariff database.
    with closing(connect()) as db:
        for prefix in profile['tariff_search_prefixes']:
            selected.update(row['code'] for row in db.execute('SELECT code FROM tariff_entries WHERE code LIKE ? ORDER BY code',(prefix+'%',)))
    candidates=[]
    for code in sorted(selected):
        reference=entry(code)
        if not reference:continue
        conditions=[r['reason'] for r in applicable if r['code']==code]
        candidates.append({'code':code,'description':reference['description'],
                           'conditions':' '.join(conditions) or 'Search alternative only: establish material, construction, dimensions and function before classification.',
                           'source':reference['source'],'page':reference['pdf_page'],
                           'currentness':reference['edition_scope']})
    rule_codes={r['code'] for r in applicable}
    candidates.sort(key=lambda row:(row['code'] not in rule_codes,row['code']))
    return {**profile,'candidates':candidates[:6],'candidate_count':len(candidates),
            'scope':'Name/category reference only; not an exact product or manufacturer match. Candidate list is limited to the locally loaded tariff chapters and does not establish current legal applicability.'}

def apply_name_reference(record):
    label=record.get('Reviewed class') or record.get('Predicted class')
    try:
        reference=lookup_name(label)
    except (OSError,ValueError,sqlite3.Error) as error:
        record['Name lookup status']='Reference unavailable: '+str(error)
        record.pop('Part name reference',None)
        record.pop('Name reference sources',None)
        return record
    if reference is None:
        record['Name lookup status']='No supported category reference'
        record.pop('Part name reference',None)
        record.pop('Name reference sources',None)
        return record
    record['Part name reference']=reference
    record['Name lookup status']='Category reference found; exact part identity unverified'
    if record.get('Likely Application') in (None,'','Not determinable'):
        record['Likely Application']=reference['application']+' (category-based estimate; actual assembly unverified)'
    options='Possible subcategories (not identified): '+ '; '.join(reference['subtypes'])+'.'
    if options not in record.get('Product Description',''):
        record['Product Description']=record.get('Product Description',label)+'. '+options
    if record.get('Product Subtype') in (None,'','Not determinable'):
        record['Product Subtype']='Not identified; options: '+ '; '.join(reference['subtypes'])
    # Existing model/OCR/reviewer facts and the matched technical rule take
    # precedence. Merely looking up a name cannot satisfy missing rule facts.
    if not record.get('HSN rule matched') and not record.get('Reviewer confirmed HSN'):
        alternatives='Name-based HSN candidates (not verified): '+('; '.join(row['code']+' — '+row['description'] for row in reference['candidates']) or 'No supported eight-digit candidate in the loaded reference; technical review required.')
        alternatives+=' Confirm material, construction, dimensions and intended function before selecting a code.'
        if reference['candidate_count']>len(reference['candidates']):
            alternatives+=f" Showing {len(reference['candidates'])} of {reference['candidate_count']} scoped candidates; not exhaustive."
        if alternatives not in record.get('Requirements',''):
            record['Requirements']=record.get('Requirements','')+' '+alternatives
    sources=list(dict.fromkeys([*reference['sources'],*(row['source'] for row in reference['candidates'])]))
    if sources:
        record['Name reference sources']='Category references only, not product identity:\n'+'\n'.join(sources)
    else:
        record.pop('Name reference sources',None)
    if not record.get('Standard / Part Number') or record['Standard / Part Number']=='Not available':
        reason='No exact part number; category lookup supplies alternatives and assumptions only.'
        if reason not in record.get('Confidence Reason',''):
            record['Confidence Reason']=record.get('Confidence Reason','')+' '+reason
    return record
