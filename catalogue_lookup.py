"""Offline exact manufacturer lookup. No fuzzy or cross-brand identity guesses."""
import re
from reference_database import catalogue_rows

BRANDS={'SKF':['SKF'],'NSK':['NSK'],'SNR':['SNR']}
QUALIFIERS={'W','WBB1','NU','NJ','NUP','C2','C3','C4','C5','ZZ','2Z','Z','2RS','2RSH','DDU','LLU','NR','N'}

def lookup_candidates(lines):
    text=' '.join(str(line['text']).upper() for line in lines if line['score']>=0.9)
    seen_brands={brand for brand,aliases in BRANDS.items() if any(re.search(r'\b'+re.escape(alias)+r'\b',text) for alias in aliases)}
    if len(seen_brands)!=1:
        return {'status':'Manufacturer missing or ambiguous; no catalogue identity assigned','matches':[]}
    matches=[]
    for item in catalogue_rows():
        if item['brand'] not in seen_brands:continue
        for found in re.finditer(r'(?<![\w/-])'+re.escape(item['part'])+r'(?![\w/-])',text):
            before=text[:found.start()].split();after=text[found.end():].split()
            if (before and before[-1] in QUALIFIERS) or (after and after[0] in QUALIFIERS):continue
            matches.append(item);break
    unique={(item['brand'],item['part']):item for item in matches}
    if len(unique)!=1:return {'status':'Part number missing, unlisted, qualified or ambiguous; exact reference required','matches':list(unique.values())}
    return {'status':'Exact manufacturer and designation match; photograph authenticity not verified','matches':list(unique.values())}

def lookup_markings(lines):
    result=lookup_candidates(lines)
    return result['matches'][0] if len(result['matches'])==1 and result['status'].startswith('Exact ') else None

def lookup_designation(lines,label):
    """Shared dimensions are a conditional reference, never a manufacturer identity."""
    if label!='Bearing':return None
    text=' '.join(str(line['text']).upper() for line in lines if line['score']>=0.9)
    references={}
    for row in catalogue_rows():
        match=re.search(r'(?<![\w/-])'+re.escape(row['part'])+r'(?![\w/-])',text)
        if not match:continue
        before=text[:match.start()].split();after=text[match.end():].split()
        if (before and before[-1] in QUALIFIERS) or (after and after[0] in QUALIFIERS):continue
        references.setdefault(row['part'],[]).append(row)
    choices=[]
    for part,rows in references.items():
        if len({row['brand'] for row in rows})<2:continue
        keys=['bearing_kind','adapter','bore_mm','outside_diameter_mm','width_mm']
        if not all(all(row['facts'].get(key)==rows[0]['facts'].get(key) for row in rows) for key in keys):continue
        choices.append({'brand':'Manufacturer unconfirmed','part':part,'label':'Bearing',
            'subtype':'Single-row deep groove ball bearing (designation hypothesis)',
            'match_type':'designation_reference','facts':{key:rows[0]['facts'][key] for key in keys},
            'source':'\n'.join(row['source'] for row in rows),'reference_brands':[row['brand'] for row in rows],
            'scope':'Visible designation shares these dimensions in independent manufacturer references; actual product and manufacturer are NOT verified'})
    return choices[0] if len(choices)==1 else None
