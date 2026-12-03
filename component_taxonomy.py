"""Project taxonomy. Manufacturing-family names do not certify a process."""
FAMILIES = {
    "Fasteners": ["Hexagonal nut", "Bolt", "Screw", "Washer", "Rivet"],
    "Bearings and bearing parts": ["Bearing", "Bearing ring", "Bearing cage"],
    "Gears, shafts and couplings": ["Gear", "Shaft", "Coupling"],
    "Springs": ["Spring", "Leaf spring"],
    "Forgings": ["Connecting rod", "Crankshaft", "Yoke", "Flange", "Hub"],
    "Stampings and sheet-metal components": ["Clamp", "Bracket", "Sheet-metal housing"],
    "Steel castings": ["Casting"],
    "Machined and turned components": ["Bushing", "Pin", "Sleeve", "Spacer"],
    "Tubes, pipes and fittings": ["Pipe", "Pipe elbow", "Pipe tee", "Pipe fitting"],
    "Chains and sprockets": ["Roller chain", "Sprocket"],
    "Valve and pump parts": ["Valve", "Pump impeller", "Pump housing"],
}
PRODUCT_FAMILIES = {label: family for family, labels in FAMILIES.items() for label in labels}
UNKNOWN = "Unknown / unsupported"
DESCRIPTIONS = {
    "Bearing ring": "a bearing inner or outer steel race ring",
    "Bearing cage": "a perforated bearing ball separator cage",
    "Coupling": "a mechanical shaft coupling connecting two rotating shafts",
    "Leaf spring": "a curved stack of flat steel leaf springs for vehicle suspension",
    "Connecting rod": "an engine connecting rod with large and small circular end bores",
    "Crankshaft": "an engine crankshaft with offset crank journals and counterweights",
    "Yoke": "a fork-shaped universal joint yoke",
    "Flange": "a circular steel flange with bolt holes around a central opening",
    "Hub": "an automotive wheel hub with a central bore and wheel mounting studs",
    "Bracket": "a bent sheet metal mounting bracket with bolt holes",
    "Sheet-metal housing": "a stamped sheet metal enclosure housing",
    "Casting": "an unfinished rough steel casting with a parting line",
    "Pin": "a cylindrical steel dowel pin without threads",
    "Sleeve": "a cylindrical metal sleeve with a through bore",
    "Spacer": "a metal cylindrical spacer for separating mechanical parts",
    "Pipe": "a hollow cylindrical steel tube or pipe",
    "Pipe elbow": "a curved metal pipe elbow fitting",
    "Pipe tee": "a T-shaped metal pipe fitting with three openings",
    "Pipe fitting": "a threaded metal pipe union fitting",
    "Roller chain": "a metal roller chain with linked side plates and rollers",
    "Sprocket": "a toothed metal chain sprocket wheel",
    "Valve": "a mechanical fluid control valve with ports and a stem",
    "Pump impeller": "a centrifugal pump impeller with curved radial vanes",
    "Pump housing": "a centrifugal pump volute casing housing",
    "Rivet": "a smooth metal rivet fastener with a head and unthreaded shank",
}

def family_of(label):
    return PRODUCT_FAMILIES.get(label, UNKNOWN)
