"""Conservative fact-driven classification. Missing facts become review questions."""
import math
from reference_database import entry, rules, catalogue_rows
from catalogue_lookup import lookup_designation

FACT_NAMES={
 'material_group':'confirmed material (iron/steel, stainless, alloy steel or other)',
 'screw_kind':'screw type (self-tapping, wood/coach or other screw/bolt)',
 'washer_kind':'plain versus spring/lock washer', 'spring_kind':'helical versus leaf/other spring',
 'bearing_kind':'radial ball, thrust, adapter or roller bearing type',
 'adapter':'adapter versus other radial-bearing construction',
 'bore_mm':'documented bearing bore diameter in millimetres',
 'function':'component function and intended assembly',
 'presentation':'separate transmission wheel versus gearing/gearbox assembly',
 'chain_kind':'roller versus other chain construction',
 'connection':'threaded versus butt-weld/other connection',
 'manufacture':'confirmed casting versus forging/stamping/machining',
}

def technical_facts(record):
    facts={};provenance={}
    catalogue=record.get('Catalogue evidence')
    if catalogue and catalogue.get('label')==(record.get('Reviewed class') or record.get('Predicted class')):
        if catalogue.get('match_type')=='designation_reference':
            authoritative=lookup_designation(record.get('Image evidence',{}).get('markings',[]),'Bearing')
            if authoritative and authoritative['part']==catalogue.get('part'):
                facts.update(authoritative['facts']);provenance.update({key:'Conditional shared-designation reference: '+authoritative['source'] for key in authoritative['facts']})
        authoritative=next((row for row in catalogue_rows() if (row['brand'],row['part'])==(catalogue.get('brand'),catalogue.get('part'))),None)
        if authoritative:
            facts.update(authoritative['facts']);provenance.update({key:authoritative['source'] for key in authoritative['facts']})
            if authoritative['facts'].get('material')=='Bearing steel':facts['material_group']='iron_or_steel';provenance['material_group']=authoritative['source']
    if record.get('Product reviewed')=='Yes':
        supplied=record.get('Technical facts supplied')
        if isinstance(supplied,dict):
            for key,value in supplied.items():
                if key in FACT_NAMES:facts[key]=value;provenance[key]='User-reviewed technical specification; not independently authenticated'
        if record.get('Material supplied')=='Iron or steel':facts['material_group']='iron_or_steel';provenance['material_group']='User material confirmation'
        mapped={
          'Plain iron/steel washer':{'washer_kind':'plain'},
          'Iron/steel spring or lock washer':{'washer_kind':'spring_or_lock'},
          'Iron/steel self-tapping screw':{'screw_kind':'self_tapping'},
          'Other iron/steel screw or bolt':{'screw_kind':'other_screw_or_bolt'},
          'Iron/steel helical spring':{'spring_kind':'helical'},
          'Plain shaft bearing':{'function':'plain_shaft_bearing'},
          'Separate toothed transmission wheel':{'presentation':'separate_transmission_wheel'},
          'Gearing assembly':{'presentation':'gearing_assembly'},
        }.get(record.get('Technical subtype',''),{})
        facts.update(mapped);provenance.update({key:'User-reviewed technical subtype' for key in mapped})
    return facts,provenance

def satisfies(value,expected):
    if isinstance(expected,dict):
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):return False
        return all((value>limit if operator=='gt' else value<=limit if operator=='lte' else False) for operator,limit in expected.items())
    return type(value)==type(expected) and value==expected

def evaluate(record):
    label=record.get('Reviewed class') or record.get('Predicted class')
    facts,provenance=technical_facts(record)
    applicable=[rule for rule in rules() if rule['label']==label]
    matches=[];gaps=set()
    for rule in applicable:
        missing=[key for key in rule['requires'] if key not in facts];gaps.update(missing)
        if not missing and all(satisfies(facts[key],expected) for key,expected in rule['requires'].items()) and entry(rule['code']):matches.append(rule)
    codes={rule['code'] for rule in matches}
    return {'matched':matches if len(codes)==1 else [],'ambiguous':len(codes)>1,'facts':facts,'provenance':provenance,
            'missing_facts':sorted(gaps) if not matches else [],'candidate_codes':sorted({rule['code'] for rule in applicable}),
            'questions':[FACT_NAMES.get(key,key) for key in sorted(gaps)] if not matches else []}

def enrich_classification(record):
    from tariff_evidence import enrich_tariff
    result=evaluate(record);record['HSN rule evidence']=result
    if result['matched']:
        rule=result['matched'][0];reference=entry(rule['code'])
        attested=record.get('Reviewer confirmed HSN')
        if attested and attested!=rule['code']:
            record['Recognition status']=str(record.get('Recognition status',''))+'; Tariff rule and reviewer code disagree; review required'
            record['Requirements']=str(record.get('Requirements',''))+f" Rule suggests {rule['code']}; reviewer supplied {attested}. Resolve the disagreement."
            record['GST Rate']='Pending verification'
            return record
        record.update({'HSN candidate':rule['code'],'Tariff description':reference['description'],
            'Source URL':reference['source'],'Source page':reference['pdf_page'],
            'Product applicability':'Technical rule conditions matched; OCR identity/authenticity remains subject to confirmation',
            'Requirements':rule['reason']+' Nearest alternative: '+(rule.get('nearest_alternative') or 'Other entries require different technical conditions.'),
            'HSN rule matched':rule['id']})
        if record.get('Catalogue evidence',{}).get('match_type')=='designation_reference':
            record['Requirements']+=' Conditional on the visible designation following shared catalogue dimensions; manufacturer and actual dimensions remain unverified.'
        return enrich_tariff(record)
    if result['questions']:
        message='Required for exact HSN: '+ '; '.join(result['questions'])+'.'
        if message not in str(record.get('Requirements','')):record['Requirements']=str(record.get('Requirements',''))+' '+message
        if message not in str(record.get('Confidence Reason','')):record['Confidence Reason']=str(record.get('Confidence Reason',''))+' '+message
    if result['ambiguous']:record['Recognition status']=str(record.get('Recognition status',''))+'; Conflicting tariff rules; review required'
    return record
