#!/usr/bin/env python3
"""
t/test-ENG-116-bb-skills.py — Tests ENG-116 : intégration chorus_bb_* dans les skills

T01 — chorus-feed    Phase 0-bis : chorus_bb_set + chorus_bb_lock présents
T02 — chorus-feed    fin Phase 6.5 : chorus_bb_unlock + slot phase:done présents
T03 — chorus-check   Phase 0-bis : chorus_bb_set + chorus_bb_lock branch présents
T04 — chorus-check   Phase 7     : chorus_bb_unlock présent
T05 — chorus-import-project Phase 0-bis : chorus_bb_set import_status présent
T06 — Propriété conditionnelle : "skip on error" / "skip entirely on MCP error" dans les 3 skills
T07 — [E2E] skippé  — nécessite run réel chorus-feed + MCP actif
"""

import sys
import os
import re

ENGINE = os.path.join(os.path.dirname(__file__), "..")
SKILLS = os.path.join(ENGINE, "agent", "skills")

passed = 0
failed = 0
skipped = 0


def ok(name):
    global passed
    print(f"  ✅ {name}")
    passed += 1


def fail(name, msg):
    global failed
    print(f"  ❌ {name}")
    print(f"     {msg}")
    failed += 1


def skip(name, reason):
    global skipped
    print(f"  ⏭  {name} — {reason}")
    skipped += 1


def read_skill(name):
    path = os.path.join(SKILLS, name)
    with open(path, encoding="utf-8") as f:
        return f.read()


print("\n[ENG-116] Intégration chorus_bb_* dans les skills\n")

# ── T01 — chorus-feed Phase 0-bis ────────────────────────────────────────────

feed = read_skill("chorus-feed.md")
name = "T01 — chorus-feed Phase 0-bis : chorus_bb_set + chorus_bb_lock sandbox"
if "Phase 0-bis" in feed and "chorus_bb_set" in feed and 'chorus_bb_lock' in feed \
        and '"sandbox/<sandbox>"' in feed and 'ttl_minutes: 180' in feed:
    ok(name)
else:
    fail(name, "Phase 0-bis manquante ou incomplète dans chorus-feed.md")

# ── T02 — chorus-feed fin Phase 6.5 ──────────────────────────────────────────

name = "T02 — chorus-feed Phase 6.5 : chorus_bb_unlock + slot phase:done"
if "chorus_bb_unlock" in feed and "phase: \"done\"" in feed \
        and "sp:" in feed and "SP1|SP2|not_reached" in feed:
    ok(name)
else:
    fail(name, "Libération Phase 6.5 manquante ou incomplète dans chorus-feed.md")

# ── T03 — chorus-check Phase 0-bis ───────────────────────────────────────────

check = read_skill("chorus-check.md")
name = "T03 — chorus-check Phase 0-bis : chorus_bb_set + chorus_bb_lock branch"
if "Phase 0-bis" in check and "chorus_bb_set" in check and "chorus_bb_lock" in check \
        and '"branch/<branch>"' in check and 'ttl_minutes: 60' in check:
    ok(name)
else:
    fail(name, "Phase 0-bis manquante ou incomplète dans chorus-check.md")

# ── T04 — chorus-check Phase 7 libération ────────────────────────────────────

name = "T04 — chorus-check Phase 7 : chorus_bb_unlock branch"
if "chorus_bb_unlock" in check and "Phase 7" in check:
    # Vérifier que chorus_bb_unlock apparaît après Phase 7
    phase7_idx = check.index("## Phase 7")
    unlock_idx = check.index("chorus_bb_unlock")
    if unlock_idx > phase7_idx:
        ok(name)
    else:
        fail(name, "chorus_bb_unlock apparaît avant Phase 7 dans chorus-check.md")
else:
    fail(name, "chorus_bb_unlock absent de la Phase 7 dans chorus-check.md")

# ── T05 — chorus-import-project Phase 0-bis ──────────────────────────────────

imp = read_skill("chorus-import-project.md")
name = "T05 — chorus-import-project Phase 0-bis : chorus_bb_set import_status"
if "Phase 0-bis" in imp and "import_status" in imp and "chorus_bb_set" in imp \
        and "phase: \"active\"" in imp:
    ok(name)
else:
    fail(name, "Phase 0-bis manquante ou incomplète dans chorus-import-project.md")

# ── T06 — Propriété conditionnelle dans les 3 skills ─────────────────────────

name = "T06 — Graceful degradation : skip-on-error documenté dans les 3 skills"
errors = []
for skill_name, content in [("chorus-feed.md", feed),
                              ("chorus-check.md", check),
                              ("chorus-import-project.md", imp)]:
    if "skip" not in content.lower() or "mcp error" not in content.lower():
        errors.append(skill_name)
if not errors:
    ok(name)
else:
    fail(name, f"Propriété conditionnelle absente dans : {', '.join(errors)}")

# ── T07 — E2E ─────────────────────────────────────────────────────────────────

skip("T07 — E2E chorus-feed run réel → snapshot BB actif",
     "nécessite run réel chorus-feed + container MCP actif")

# ── Bilan ─────────────────────────────────────────────────────────────────────

print(f"\n[ENG-116] Résultat : {passed} ✅  {failed} ❌  {skipped} ⏭")
sys.exit(1 if failed > 0 else 0)
