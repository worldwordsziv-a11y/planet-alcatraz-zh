import os
import json

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'l10n', 'extracted', 'core_dedup.json'), encoding="utf-8") as f:
    cd = json.load(f)

# Save readable lists of monsters, locations, humans, items, quests, text so we can curate canonical glossary
for fn in ["skills.csv", "attacks.csv", "players.csv", "locations.csv", "monsters.csv"]:
    print(f"=== {fn} ({len(cd[fn])}) ===")
    for it in cd[fn]:
        print(f"  {it.get('strid', it.get('sample_strids',[''])[0]):<28} | {it.get('en_ref',''):<28} | {it['ru']}")
