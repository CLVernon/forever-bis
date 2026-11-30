#!/usr/bin/env python3
"""Build data/items.json and data/sources.json — the indexes the app loads.

Reads api/items.json, api/item_sources.json and api/meta.json as published by
the community WoW Forever database (https://github.com/gBlaku/wow-forever-kb,
built daily from the game client's own data tables) and keeps only what the
app needs:

  items.json   — search index: id, name, quality, slot, source summary
  sources.json — planner index (equippable items only): item id, kind
                 (drop/quest/vendor/object/crafted/container), source name,
                 zone, drop chance, extra (boss/elite, faction, …)

Usage: build_itemdb.py <kb_dir> <out_dir>
  where <kb_dir> holds api/items.json, api/item_sources.json, api/meta.json
"""
import json
import os
import sys

# Items in these "slots" are not equipment and never appear in the planner.
NON_GEAR = {"", "Non-equippable", "Bag", "Shirt", "Tabard", "Ammo"}

# The community database places creatures by their spawn records, so bosses
# that are summoned or event-spawned (Ragnaros, Nefarian, Arlokk, Ramstein,
# Ouro, ...) come through with no zone. Curated locations, by NPC id; NPCs
# whose location is uncertain are deliberately left out ("Location unknown"
# beats a wrong answer).
MC, BWL, ZG, NAXX = "Molten Core (raid)", "Blackwing Lair (raid)", "Zul'Gurub (raid)", "Naxxramas (raid)"
AQ40, BRD, STRAT, SCHOLO = "Ahn'Qiraj Temple (raid)", "Blackrock Depths", "Stratholme", "Scholomance"
LBRS, UBRS, ST, ZF = "Lower Blackrock Spire", "Upper Blackrock Spire", "Sunken Temple", "Zul'Farrak"
RFD, AV, SIL, SCOURGE = "Razorfen Downs", "Alterac Valley", "Silithus", "Scourge Invasion"
ZONE_OVERRIDES = {
    11502: MC,                                   # Ragnaros
    11583: BWL,                                  # Nefarian
    14515: ZG, 15082: ZG, 15083: ZG, 15084: ZG, 15085: ZG,  # Arlokk, Edge of Madness
    15989: NAXX, 16783: NAXX, 16784: NAXX, 16785: NAXX,      # Sapphiron, Plague Slimes
    15517: AQ40,                                 # Ouro
    10439: STRAT, 10813: STRAT, 11143: STRAT, 10808: STRAT,  # Ramstein, Balnazzar, Malown, Timmy
    1853: SCHOLO, 10506: SCHOLO, 14516: SCHOLO, 11284: SCHOLO,  # Gandling, Kirtonos, Darkreaver, Dark Shade
    9027: BRD, 9028: BRD, 9029: BRD, 9030: BRD, 9031: BRD, 9032: BRD,  # Ring of Law
    9537: BRD, 9476: BRD, 10076: BRD,            # Hurley, Doomgrip, High Priestess of Thaurissan
    10264: UBRS, 10339: UBRS, 10258: UBRS, 10683: UBRS, 10680: UBRS,  # Solakar, Gyth, Rookery, Dreadweaver
    10584: LBRS, 10268: LBRS, 10263: LBRS,       # Urok Doomhowl, Gizrul, Burning Felguard
    8443: ST, 8438: ST, 8497: ST,                # Avatar of Hakkar, Bloodkeeper, Nightmare Suppressor
    7275: ZF, 7273: ZF, 7796: ZF, 7789: ZF, 7286: ZF,  # Sezz'ziz, Gahz'rilla, Nekrum, trash
    7351: RFD, 7355: RFD, 7356: RFD,             # Tomb Reaver, Tuten'kash, Plaguemaw
    3654: "Wailing Caverns", 13456: "Maraudon", 643: "Deadmines", 7361: "Gnomeregan",
    14693: "Scarlet Monastery", 14506: "Dire Maul",  # Scorn, Lord Hel'nurath
    13256: AV, 13419: AV,                        # Lokholar, Ivus
    15203: SIL, 15204: SIL, 15205: SIL, 15305: SIL,  # Abyssal Council lords
    15206: SIL, 15207: SIL, 15208: SIL, 15220: SIL,  # Abyssal Council dukes
    15209: SIL, 15211: SIL, 15212: SIL, 15307: SIL,  # Abyssal Council templars
    16143: SCOURGE, 16379: SCOURGE, 16380: SCOURGE, 14697: SCOURGE,
    1494: "Stranglethorn Vale", 412: "Duskwood", 12976: "Desolace",
    10819: "Eastern Plaguelands",                # Baron Bloodbane
}

# Same, keyed by name, for sources whose id varies between data builds.
NAME_OVERRIDES = {"Zul'Farrak Dead Hero": ZF, "Arugal's Voidwalker": "Shadowfang Keep"}

# Lower vs Upper Blackrock Spire (the source data files both as one instance).
# Sources found in both halves (chests, Bloodaxe orcs, ...) stay "Blackrock Spire".
BRS_SPLIT = {name: LBRS for name in (
    "Highlord Omokk", "Shadow Hunter Vosh'gajin", "War Master Voone", "Mother Smolderweb",
    "Quartermaster Zigris", "Halycon", "Overlord Wyrmthalak", "Bannok Grimaxe", "Crystal Fang",
    "Ghok Bashguud", "Mor Grayhoof", "Roughshod Pike", "Spire Spider", "Spire Spiderling",
    "Spire Scarab", "Spire Scorpid")}
BRS_SPLIT.update({name: UBRS for name in (
    "Pyroguard Emberseer", "Warchief Rend Blackhand", "The Beast", "General Drakkisath",
    "Goraluk Anvilcrack", "Jed Runewatcher", "Lord Valthalak", "Chromatic Elite Guard",
    "Unfired Plate Gauntlets")})
BRS_PREFIX = (("Spirestone ", LBRS), ("Smolderthorn ", LBRS), ("Firebrand ", LBRS),
              ("Scarshield ", LBRS), ("Blackhand ", UBRS), ("Rage Talon ", UBRS))


def place(src):
    """Best known zone for a source row ('' when unknown)."""
    zone = src.get("zone") or ""
    sid = src.get("source_id")
    if not zone:
        zone = ZONE_OVERRIDES.get(sid) or NAME_OVERRIDES.get(src.get("name"), "")
    if zone == "Blackrock Spire":
        name = src.get("name") or ""
        zone = BRS_SPLIT.get(name) or next((z for p, z in BRS_PREFIX if name.startswith(p)), zone)
    if not zone and src.get("kind") == "drop" and not sid:
        zone = "World drops"  # the database's summary row for widely-dropped items
    return zone


def main(kb_dir, out_dir):
    api = os.path.join(kb_dir, "api")
    with open(os.path.join(api, "items.json"), encoding="utf-8") as f:
        items = json.load(f)
    with open(os.path.join(api, "item_sources.json"), encoding="utf-8") as f:
        sources = json.load(f)
    with open(os.path.join(api, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)

    build = meta.get("client_build", "unknown")
    stamp = {
        "build": build,
        "generated": meta.get("generated_utc", ""),
        "credit": "https://github.com/gBlaku/wow-forever-kb",
    }

    rows = []
    gear_ids = set()
    for i in items:
        if i.get("id") is None or not i.get("name"):
            continue
        slot = i.get("slot") or ""
        if slot not in NON_GEAR:
            gear_ids.add(i["id"])
        rows.append([
            i["id"],
            i["name"],
            i.get("quality"),
            slot,
            (i.get("source_summary") or "")[:160],
        ])
    rows.sort(key=lambda r: r[0])

    src_rows = []
    for s in sources:
        if s.get("item_id") not in gear_ids or not s.get("name"):
            continue
        chance = s.get("chance")
        src_rows.append([
            s["item_id"],
            s.get("kind") or "",
            s["name"][:60],
            place(s)[:40],
            round(chance, 2) if isinstance(chance, (int, float)) else None,
            (s.get("extra") or "")[:40],
        ])
    src_rows.sort(key=lambda r: (r[0], r[1], -(r[4] or 0)))

    os.makedirs(out_dir, exist_ok=True)

    def dump(name, payload):
        path = os.path.join(out_dir, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        print(f"Wrote {path}: {os.path.getsize(path) / 1e6:.2f} MB")

    dump("items.json", {**stamp, "fields": ["id", "name", "quality", "slot", "source"], "items": rows})
    dump("sources.json", {**stamp, "fields": ["item", "kind", "name", "zone", "chance", "extra"], "rows": src_rows})
    print(f"{len(rows)} items ({len(gear_ids)} equippable), {len(src_rows)} sources, build {build}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
