"""Fetch a bounded set of manufacturer product facts; no scraping of images."""
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
import requests
import truststore

ROOT=Path(__file__).resolve().parent
PRODUCTS=[('SKF',part,f'https://www.emarketplace.in.skf.com/deep-groove-ball-bearing/{part}')
          for part in ['6203','6204','6205','6212','6020','6021','6000','6001','6002','6003','6303']]
PRODUCTS += [('NSK',part,'https://www.nsk.com/my-en/engineering/'+part+'-apn.html') for part in ['6203','6204','6205']]
PRODUCTS += [('SNR',part,f'https://eshop.ntn-snr.com/en/product/{part}-SNR/{part}') for part in ['6203','6204','6205','6021']]

class TextExtractor(HTMLParser):
    def __init__(self):super().__init__();self.parts=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'):self.hidden+=1
    def handle_endtag(self,tag):
        if tag in ('script','style'):self.hidden=max(0,self.hidden-1)
    def handle_data(self,data):
        if not self.hidden and data.strip():self.parts.append(data.strip())

def page_text(html):
    parser=TextExtractor();parser.feed(html)
    return re.sub(r'\s+',' ',' '.join(parser.parts))

def main():
    truststore.inject_into_ssl()
    directory=ROOT/'reference_data/catalogue_sources';directory.mkdir(exist_ok=True)
    store=ROOT/'reference_data/manufacturer_catalogue.json'
    previous=json.loads(store.read_text(encoding='utf-8'))['products'] if store.exists() else []
    rows=[];errors=[]
    for brand,part,url in PRODUCTS:
        try:
            response=requests.get(url,timeout=25);response.raise_for_status()
            text=page_text(response.text)
            if part not in text or not re.search('groove|Bore diameter|Internal diameter',text,re.I):
                raise ValueError('Product specifications not present in response; not accepted')
            if brand=='SKF':
                patterns=[r'Bore diameter\s+(\d+(?:[.,]\d+)?)\s*mm',r'Outside diameter\s+(\d+(?:[.,]\d+)?)\s*mm',r'\bWidth\s+(\d+(?:[.,]\d+)?)\s*mm']
            elif brand=='NSK':
                patterns=[r'\bd\s+(\d+(?:[.,]\d+)?)\s*mm\s+Bore diameter',r'\bD\s+(\d+(?:[.,]\d+)?)\s*mm\s+Outside diameter',r'\bB\s+(\d+(?:[.,]\d+)?)\s*mm\s+Width']
            else:
                patterns=[r'Internal diameter\s+(\d+(?:[.,]\d+)?)\s*mm',r'External diameter\s+(\d+(?:[.,]\d+)?)\s*mm',r'(?:Bearing/Inner ring width|\bwidth)\s+(\d+(?:[.,]\d+)?)\s*mm']
            found=[re.search(pattern,text) for pattern in patterns]
            if not all(found):raise ValueError('Incomplete dimensional evidence; not imported')
            dimensions=dict(zip(['bore_mm','outside_diameter_mm','width_mm'],[float(m.group(1).replace(',','.')) for m in found]))
            # Save only the retrieved product page, not unrelated site image assets.
            path=directory/f'{brand}_{part}.html';path.write_bytes(response.content)
            rows.append({'brand':brand,'part':part,'label':'Bearing','subtype':'Single-row deep groove ball bearing',
                'facts':{'bearing_kind':'radial_ball','rows':1,**dimensions,**({'material':'Bearing steel'} if brand=='SKF' and 'Bearing material Bearing steel' in text else {})},
                'source':url,'source_path':str(path.relative_to(ROOT)).replace('\\','/'),
                'source_sha256':hashlib.sha256(response.content).hexdigest(),'checked_at':datetime.now(timezone.utc).isoformat(),
                'scope':'Exact manufacturer designation reference; photograph authenticity and tariff applicability require checks',
                'licence':'Manufacturer facts cited with attribution; no rights to republish product images or full catalogue asserted'})
            print(brand,part,dimensions,flush=True)
        except Exception as error:
            errors.append({'brand':brand,'part':part,'source':url,'error':str(error)})
            cached=next((row for row in previous if row['brand']==brand and row['part']==part),None)
            if cached:
                source_path=ROOT/cached['source_path']
                if source_path.exists() and hashlib.sha256(source_path.read_bytes()).hexdigest()==cached['source_sha256']:
                    rows.append({**cached,'refresh_error':str(error),'last_refresh_attempt':datetime.now(timezone.utc).isoformat()})
            print(brand,part,'NOT REFRESHED',str(error)[:120],flush=True)
        time.sleep(.5)
    (ROOT/'reference_data/manufacturer_catalogue.json').write_text(json.dumps({'version':1,'products':rows,'fetch_errors':errors},indent=2),encoding='utf-8')

if __name__=='__main__':main()
