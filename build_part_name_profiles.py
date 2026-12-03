"""Build project-authored category profiles, without copying catalogue assets."""
import json
from pathlib import Path
from component_taxonomy import PRODUCT_FAMILIES
from image_enrichment import APPLICATIONS, SUBTYPES

# These are bounded tariff search scopes, never name-to-code legal mappings.
SCOPES={
 'Hexagonal nut':['731816'],'Bolt':['731815','731813'],'Screw':['731812','731814','731815'],
 'Washer':['731821','731822'],'Rivet':['731823'],'Bearing':['848210','848220','848230','848240','848250'],
 'Bearing ring':['848299'],'Bearing cage':['848299'],'Bushing':['848330'],
 'Gear':['848340','848390'],'Shaft':['848310'],'Coupling':['848360'],
 'Spring':['732020','732010','732090'],'Leaf spring':['732010'],
 'Pipe':['7304','7306'],'Pipe elbow':['7307'],'Pipe tee':['7307'],'Pipe fitting':['7307'],
 'Roller chain':['731511'],'Sprocket':['848390'],'Valve':['8481'],
 'Pump impeller':['841391'],'Pump housing':['841391'],
}
OPTIONS={
 'Hexagonal nut':['regular hexagon nut','thin or jam nut','lock nut'],
 'Bearing ring':['inner ring','outer ring'],'Bearing cage':['pressed cage','machined cage','polymer cage'],
 'Coupling':['rigid coupling','flexible coupling'],'Leaf spring':['single-leaf spring','multi-leaf spring'],
 'Connecting rod':['engine connecting rod','other linkage rod'],'Crankshaft':['engine crankshaft','other crank mechanism'],
 'Yoke':['universal-joint yoke','other fork linkage'],'Flange':['pipe flange','shaft or machine flange'],
 'Hub':['wheel hub','shaft or machine hub'],'Bracket':['bent-sheet bracket','cast or machined bracket'],
 'Sheet-metal housing':['formed enclosure','assembled sheet housing'],'Casting':['steel casting','cast-iron article'],
 'Pin':['dowel pin','clevis pin','retaining pin'],'Sleeve':['plain sleeve','flanged sleeve'],
 'Spacer':['tubular spacer','solid spacer'],'Pipe':['seamless pipe','welded pipe'],
 'Pipe elbow':['threaded elbow','butt-weld elbow'],'Pipe tee':['threaded tee','welded tee'],
 'Pipe fitting':['union','reducer','other connector'],'Roller chain':['single-strand chain','multi-strand chain'],
 'Sprocket':['chain sprocket','other toothed transmission wheel'],'Valve':['check valve','control valve','shut-off valve'],
 'Pump impeller':['open impeller','closed impeller'],'Pump housing':['volute housing','other pump casing'],
}
USES={
 'Bearing ring':'Providing bearing raceways','Bearing cage':'Separating and guiding rolling elements',
 'Coupling':'Connecting rotating shafts','Leaf spring':'Supporting loads in suspension or other elastic mechanisms',
 'Connecting rod':'Transmitting force through a crank or linkage','Crankshaft':'Converting reciprocating and rotary motion',
 'Yoke':'Connecting a forked linkage or universal joint','Flange':'Connecting pipework or mechanical assemblies',
 'Hub':'Mounting a wheel or rotating component','Bracket':'Supporting or attaching another component',
 'Sheet-metal housing':'Enclosing or protecting an assembly','Casting':'Structural or machine component, depending on finished function',
 'Pin':'Locating, pivoting or retaining components','Sleeve':'Spacing, guiding or protecting mating components',
 'Spacer':'Maintaining separation between components','Pipe':'Conveying fluid or providing tubular structure',
 'Pipe elbow':'Changing direction of pipework','Pipe tee':'Branching pipework','Pipe fitting':'Joining or adapting pipework',
 'Roller chain':'Transmitting motion between sprockets','Sprocket':'Engaging a chain to transmit motion',
 'Valve':'Controlling fluid flow','Pump impeller':'Transferring energy to fluid','Pump housing':'Containing fluid around a pump mechanism',
 'Rivet':'Permanently joining components',
}
ALIASES={'Hexagonal nut':['hex nut','hexagon nut','hex nuts','hexagonal nuts'],
         'Bearing':['ball bearing','bearings'],'Pipe elbow':['pipe elbows'],'Bushing':['bush','bushes']}

def main():
    profiles=[]
    for name,family in PRODUCT_FAMILIES.items():
        profiles.append({'name':name,'family':family,'aliases':ALIASES.get(name,[name+'s']),
                         'subtypes':OPTIONS.get(name,SUBTYPES.get(name,[name+' — precise subtype requires review'])),
                         'application':USES.get(name,APPLICATIONS.get(name,'Application requires technical review')),
                         'tariff_search_prefixes':SCOPES.get(name,[]),
                         'sources':['https://www.trfastenings.com/knowledge-base/materials'] if family=='Fasteners' else []})
    data={'schema_version':1,'checked_on':'2026-11-24',
          'provenance':'Project-authored category options, aliases, application estimates and bounded search scopes. Not a manufacturer product dataset. No copied images or paid standards. Official tariff candidates are retrieved and source-hash-checked at runtime.',
          'limitations':'No universal automotive coverage. Material, manufacture and application estimates are not verified product specifications. Locally loaded tariff database currentness remains partial.',
          'profiles':profiles}
    path=Path(__file__).resolve().parent/'reference_data/part_name_profiles.json'
    path.write_text(json.dumps(data,indent=2),encoding='utf-8')
    print(f'Built {len(profiles)} category profiles')

if __name__=='__main__':main()
