#!/usr/bin/env python3
"""
t/test-ENG-118-bb-naming.py — Vérification chorus_bb_* → bb_* dans Phase 0-bis

T01 — chorus-feed    : bb_set + bb_lock présents, chorus_bb_* absent des Phase 0-bis/libérations
T02 — chorus-check   : bb_set + bb_lock présents, chorus_bb_* absent
T03 — chorus-import  : bb_set présent, chorus_bb_* absent
T04 — Les 3 skills   : aucun chorus_bb_ dans les blocs Phase 0-bis ou release
"""

import sys, os, re

SKILLS = os.path.join(os.path.dirname(__file__), "..", "agent", "skills")

passed = failed = skipped = 0

def ok(n):   global passed;  print(f"  ✅ {n}"); passed += 1
def fail(n, m): global failed; print(f"  ❌ {n}\n     {m}"); failed += 1
def skip(n, r): global skipped; print(f"  ⏭  {n} — {r}"); skipped += 1

def read(name):
    with open(os.path.join(SKILLS, name), encoding="utf-8") as f:
        return f.read()

def phase0bis_blocks(src):
    """Extrait les sections Phase 0-bis + libérations (Blackboard release/update)."""
    blocks = re.findall(
        r'(?:Phase 0-bis|Blackboard release|Blackboard update).*?(?=\n##|\Z)',
        src, re.DOTALL
    )
    return "\n".join(blocks)

print("\n[ENG-118] Renommage chorus_bb_* → bb_* dans les 3 skills\n")

feed   = read("chorus-feed.md")
check  = read("chorus-check.md")
imp    = read("chorus-import-project.md")

# T01 — chorus-feed
blk = phase0bis_blocks(feed)
name = "T01 — chorus-feed : bb_set/bb_lock présents, chorus_bb_* absent des blocs BB"
if "bb_set(" in blk and "bb_lock(" in blk and "chorus_bb_" not in blk:
    ok(name)
else:
    missing = []
    if "bb_set(" not in blk:   missing.append("bb_set manquant")
    if "bb_lock(" not in blk:  missing.append("bb_lock manquant")
    if "chorus_bb_" in blk:    missing.append("chorus_bb_ encore présent")
    fail(name, " · ".join(missing))

# T02 — chorus-check
blk = phase0bis_blocks(check)
name = "T02 — chorus-check : bb_set/bb_lock présents, chorus_bb_* absent des blocs BB"
if "bb_set(" in blk and "bb_lock(" in blk and "chorus_bb_" not in blk:
    ok(name)
else:
    missing = []
    if "bb_set(" not in blk:   missing.append("bb_set manquant")
    if "bb_lock(" not in blk:  missing.append("bb_lock manquant")
    if "chorus_bb_" in blk:    missing.append("chorus_bb_ encore présent")
    fail(name, " · ".join(missing))

# T03 — chorus-import-project
blk = phase0bis_blocks(imp)
name = "T03 — chorus-import-project : bb_set présent, chorus_bb_* absent des blocs BB"
if "bb_set(" in blk and "chorus_bb_" not in blk:
    ok(name)
else:
    missing = []
    if "bb_set(" not in blk:  missing.append("bb_set manquant")
    if "chorus_bb_" in blk:   missing.append("chorus_bb_ encore présent")
    fail(name, " · ".join(missing))

# T04 — aucun chorus_bb_ dans AUCUN des 3 blocs BB (toutes sections confondues)
name = "T04 — Les 3 skills : chorus_bb_ absent de tous les blocs Phase 0-bis/release"
errors = []
for skill_name, src in [("chorus-feed.md", feed),
                         ("chorus-check.md", check),
                         ("chorus-import-project.md", imp)]:
    blk = phase0bis_blocks(src)
    if "chorus_bb_" in blk:
        errors.append(skill_name)
if not errors:
    ok(name)
else:
    fail(name, f"chorus_bb_ encore présent dans : {', '.join(errors)}")

print(f"\n[ENG-118] Résultat : {passed} ✅  {failed} ❌  {skipped} ⏭")
sys.exit(1 if failed > 0 else 0)
