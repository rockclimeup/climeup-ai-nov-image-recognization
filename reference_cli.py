"""Inspect the offline tariff database and catalogue without running AI models."""
import argparse
import json
from catalogue_lookup import lookup_markings
from reference_database import entry,metadata
from tariff_rules import enrich_classification

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('status')
    code=sub.add_parser('code');code.add_argument('code')
    part=sub.add_parser('part');part.add_argument('brand');part.add_argument('number')
    name=sub.add_parser('name');name.add_argument('name')
    args=parser.parse_args()
    if args.command=='status':result=metadata()
    elif args.command=='code':result=entry(args.code) or {'status':'Not found or source integrity check failed','code':args.code}
    elif args.command=='name':
        from part_name_lookup import lookup_name
        result=lookup_name(args.name) or {'status':'No supported category reference'}
    else:
        product=lookup_markings([{'text':args.brand+' '+args.number,'score':1.0}])
        if product:
            result=enrich_classification({'Predicted class':product['label'],'Reviewed class':product['label'],
                'Catalogue evidence':product,'Requirements':'','Recognition status':'Catalogue lookup only; photograph identity not checked'})
        else:result={'status':'No unique exact catalogue match; prefixes/suffixes are not silently removed'}
    print(json.dumps(result,indent=2),flush=True)

if __name__=='__main__':main()
