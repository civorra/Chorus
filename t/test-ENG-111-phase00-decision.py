#!/usr/bin/env python3
"""ENG-111 — Tests unitaires Phase 0.0.2 : table de décision mode auto-sélection.

Vérifie que la table corrigée (7 conditions, ENG-111) sélectionne le bon mode
pour chaque profil PDF sans avoir besoin d'un vrai PDF ni d'ECA.
"""

import sys

# ── Implémentation de la table Phase 0.0.2 corrigée (ENG-100/ENG-107/ENG-111) ──

def select_mode(profile):
    """Reproduit la table de décision Phase 0.0.2 de chorus-pdf.md (fix ENG-111).

    Parameters
    ----------
    profile : dict avec clés rast, vec, fig, txt (fractions 0.0–1.0)

    Returns
    -------
    str : '--images' | '--auto' | '--eca-vision' | 'text'
    """
    rast = profile.get('rast', 0.0)
    vec  = profile.get('vec',  0.0)
    fig  = profile.get('fig',  0.0)

    if rast > 0.30:
        return '--images'
    if rast > 0.10:
        return '--auto'
    if vec > 0.20 and fig > 0.10:
        return '--eca-vision'
    if vec > 0.20 and fig <= 0.10:        # ENG-111 : LTCurve seul = décoration
        return 'text'
    if fig > 0.20:
        return '--auto'
    if fig > 0.05:
        return '--eca-vision'
    return 'text'                          # ENG-111 : sinon = PDF purement textuel


# ── Tests ─────────────────────────────────────────────────────────────────────

TESTS = [
    {
        "id":      "T01",
        "desc":    "PDF législatif typesetté — vec élevé (LTCurve décoratifs), fig=0",
        "profile": dict(rast=0.00, vec=0.60, fig=0.00, txt=1.00),
        "expect":  "text",
        "rationale": "vec > 0.20 ET fig <= 0.10 → décoration seule, text mode suffisant",
    },
    {
        "id":      "T02",
        "desc":    "PDF technique — vec élevé + vraies figures embarquées",
        "profile": dict(rast=0.00, vec=0.30, fig=0.15, txt=0.90),
        "expect":  "--eca-vision",
        "rationale": "vec > 0.20 ET fig > 0.10 → contenu visuel réel, eca-vision justifié",
    },
    {
        "id":      "T03",
        "desc":    "PDF pur texte — aucun élément vectoriel ni figure",
        "profile": dict(rast=0.00, vec=0.00, fig=0.00, txt=1.00),
        "expect":  "text",
        "rationale": "sinon → aucun contenu visuel réel, text mode",
    },
    {
        "id":      "T04",
        "desc":    "PDF avec nombreuses figures mais sans vec",
        "profile": dict(rast=0.00, vec=0.00, fig=0.25, txt=0.80),
        "expect":  "--auto",
        "rationale": "fig > 0.20 → nombreuses figures, auto classe page par page",
    },
    {
        "id":      "T05",
        "desc":    "PDF avec quelques figures (fig modéré, vec faible)",
        "profile": dict(rast=0.00, vec=0.05, fig=0.08, txt=0.95),
        "expect":  "--eca-vision",
        "rationale": "fig > 0.05 → quelques figures ciblées, eca-vision",
    },
]

# ── Anciens comportements bugués (ENG-111 — régression) ───────────────────────
# Ces profils déclenchaient --eca-vision à tort avant le fix.
REGRESSIONS = [
    {
        "id":      "R01",
        "desc":    "RÉGRESSION — vec seul ne doit plus → --eca-vision",
        "profile": dict(rast=0.00, vec=0.60, fig=0.00, txt=1.00),
        "must_not": "--eca-vision",
    },
    {
        "id":      "R02",
        "desc":    "RÉGRESSION — PDF pur texte ne doit plus → --eca-vision (sinon)",
        "profile": dict(rast=0.00, vec=0.00, fig=0.00, txt=1.00),
        "must_not": "--eca-vision",
    },
]

# ── Runner ────────────────────────────────────────────────────────────────────

def run():
    ok = 0; ko = 0

    print("=" * 60)
    print("ENG-111 — Phase 0.0.2 decision table (unit tests)")
    print("=" * 60)

    for t in TESTS:
        result = select_mode(t["profile"])
        passed = (result == t["expect"])
        status = "✅" if passed else "❌"
        print(f"\n{status} {t['id']} — {t['desc']}")
        print(f"   profil  : rast={t['profile']['rast']:.0%}  "
              f"vec={t['profile']['vec']:.0%}  "
              f"fig={t['profile']['fig']:.0%}")
        print(f"   attendu : {t['expect']}")
        print(f"   obtenu  : {result}")
        print(f"   raison  : {t['rationale']}")
        if passed:
            ok += 1
        else:
            ko += 1

    print("\n" + "─" * 60)
    print("Vérifications de régression (comportements bugués ENG-111)")
    print("─" * 60)

    for r in REGRESSIONS:
        result   = select_mode(r["profile"])
        passed   = (result != r["must_not"])
        status   = "✅" if passed else "❌"
        print(f"\n{status} {r['id']} — {r['desc']}")
        print(f"   profil    : rast={r['profile']['rast']:.0%}  "
              f"vec={r['profile']['vec']:.0%}  "
              f"fig={r['profile']['fig']:.0%}")
        print(f"   ne doit pas produire : {r['must_not']}")
        print(f"   obtenu               : {result}  "
              f"{'→ régression absente ✅' if passed else '→ RÉGRESSION ❌'}")
        if passed:
            ok += 1
        else:
            ko += 1

    total = ok + ko
    print("\n" + "=" * 60)
    print(f"Résultat : {ok}/{total} ✅" + (" — tous les tests passent" if ko == 0 else f"  {ko} ❌"))
    print("=" * 60)

    return 0 if ko == 0 else 1


if __name__ == "__main__":
    sys.exit(run())
