#!/usr/bin/env bash
# test-harvest.sh — Suite de tests unitaires pour harvest-enrich-suggestions.py v2
#
# Tests T01-T09 : sandbox synthétique dans /tmp
# T09 : test statique (grep sur chorus-complete-report.md)
#
# Usage : bash scripts/test-harvest.sh [<engine-root>]
#
# Sortie : PASS / FAIL par test, compteur global en fin.
# Exit code : 0 si tous PASS, 1 sinon.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENGINE_ROOT="${1:-"$SCRIPT_DIR/.."}"
HARVEST="$SCRIPT_DIR/harvest-enrich-suggestions.py"
COMPLETE_REPORT="$ENGINE_ROOT/agent/skills/chorus-complete-report.md"

PASS=0
FAIL=0

# ── helpers ───────────────────────────────────────────────────────────────────

pass() { echo "  ✅ PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  ❌ FAIL: $1"; FAIL=$((FAIL + 1)); }

mk_sandbox() {
    local dir
    dir="$(mktemp -d /tmp/test-harvest-XXXXX)"
    mkdir -p "$dir/agent" "$dir/workspace/eviden/reports"
    echo "$dir"
}

# ── T01 — source:existing seul ───────────────────────────────────────────────
T01() {
    local sb; sb="$(mk_sandbox)"
    cat > "$sb/agent/explain-test.md" <<'EOF'
# Rapport test

> 🌱 **ENRICH-SUGGESTED** `source:existing` — corpus/test.md §7
> Contenu normatif existant.
EOF

    python3 "$HARVEST" "$sb" > /dev/null 2>&1

    if [[ -f "$sb/corpus-correctif-harvested-001.txt" ]]; then
        if grep -q "\[Gap #1" "$sb/corpus-correctif-harvested-001.txt"; then
            if [[ ! -f "$sb/missing-sources-001.md" ]]; then
                pass "T01 — source:existing → corpus-correctif-harvested-001.txt créé, aucun missing-sources"
            else
                fail "T01 — missing-sources-001.md ne devrait pas exister pour source:existing seul"
            fi
        else
            fail "T01 — [Gap #1 absent de corpus-correctif-harvested-001.txt"
        fi
    else
        fail "T01 — corpus-correctif-harvested-001.txt non créé"
    fi
    rm -rf "$sb"
}

# ── T02 — source:missing seul ────────────────────────────────────────────────
T02() {
    local sb; sb="$(mk_sandbox)"
    cat > "$sb/agent/explain-test.md" <<'EOF'
# Rapport test

> 🌱 **ENRICH-SUGGESTED** `source:missing` — NIST SP 800-186
> url: https://example.com/nist-sp-800-186.pdf
> Contenu visé : courbes Edwards.
EOF

    python3 "$HARVEST" "$sb" > /dev/null 2>&1

    if [[ -f "$sb/missing-sources-001.md" ]]; then
        if grep -q "Source #1" "$sb/missing-sources-001.md"; then
            if [[ ! -f "$sb/corpus-correctif-harvested-001.txt" ]]; then
                pass "T02 — source:missing → missing-sources-001.md créé, aucun corpus-correctif"
            else
                fail "T02 — corpus-correctif-harvested-001.txt ne devrait pas exister pour source:missing seul"
            fi
        else
            fail "T02 — 'Source #1' absent de missing-sources-001.md"
        fi
    else
        fail "T02 — missing-sources-001.md non créé"
    fi
    rm -rf "$sb"
}

# ── T03 — mixte (existing + missing dans le même .md) ───────────────────────
T03() {
    local sb; sb="$(mk_sandbox)"
    cat > "$sb/agent/explain-test.md" <<'EOF'
# Rapport test

> 🌱 **ENRICH-SUGGESTED** `source:existing` — corpus/doc.md §3
> Texte normatif pour existing.

Autre paragraphe.

> 🌱 **ENRICH-SUGGESTED** `source:missing` — ISO 27001:2022
> url: https://example.com/iso27001.pdf
> Contenu visé : contrôles A.5.
EOF

    python3 "$HARVEST" "$sb" > /dev/null 2>&1

    local ok=1
    [[ -f "$sb/corpus-correctif-harvested-001.txt" ]] || { fail "T03 — corpus-correctif absent"; ok=0; }
    [[ -f "$sb/missing-sources-001.md" ]] || { fail "T03 — missing-sources absent"; ok=0; }

    if [[ $ok -eq 1 ]]; then
        grep -q "\[Gap #1" "$sb/corpus-correctif-harvested-001.txt" \
            || { fail "T03 — [Gap #1 absent du corpus-correctif"; ok=0; }
        grep -q "Source #1" "$sb/missing-sources-001.md" \
            || { fail "T03 — Source #1 absent du missing-sources"; ok=0; }
    fi

    [[ $ok -eq 1 ]] && pass "T03 — mixte → les deux fichiers créés avec entrées dans le bon fichier"
    rm -rf "$sb"
}

# ── T04 — qualificatif absent → warning + source:unknown dans les deux fichiers ──
T04() {
    local sb; sb="$(mk_sandbox)"
    cat > "$sb/agent/explain-test.md" <<'EOF'
# Rapport test

> 🌱 **ENRICH-SUGGESTED** — sans qualificatif
> Texte de suggestion.
EOF

    local warn_output
    warn_output="$(python3 "$HARVEST" "$sb" 2>&1 || true)"

    local ok=1
    echo "$warn_output" | grep -q "WARN" || { fail "T04 — aucun [WARN] émis"; ok=0; }

    if [[ $ok -eq 1 ]]; then
        # source:unknown → apparaît dans les deux fichiers
        [[ -f "$sb/corpus-correctif-harvested-001.txt" ]] \
            || { fail "T04 — corpus-correctif absent pour source:unknown"; ok=0; }
        [[ -f "$sb/missing-sources-001.md" ]] \
            || { fail "T04 — missing-sources absent pour source:unknown"; ok=0; }
    fi

    if [[ $ok -eq 1 ]]; then
        grep -q "source:unknown\|unknown" "$sb/corpus-correctif-harvested-001.txt" \
            || { fail "T04 — source:unknown non signalé dans corpus-correctif"; ok=0; }
        grep -q "source:unknown\|unknown" "$sb/missing-sources-001.md" \
            || { fail "T04 — source:unknown non signalé dans missing-sources"; ok=0; }
    fi

    [[ $ok -eq 1 ]] && pass "T04 — qualificatif absent → [WARN] + source:unknown dans les deux fichiers"
    rm -rf "$sb"
}

# ── T05 — sandbox vide (aucun marqueur) ──────────────────────────────────────
T05() {
    local sb; sb="$(mk_sandbox)"
    cat > "$sb/agent/explain-test.md" <<'EOF'
# Rapport de test — sans annotation d'enrichissement

Aucune suggestion ici. Contenu purement descriptif.
EOF

    python3 "$HARVEST" "$sb" > /dev/null 2>&1
    local exit_code=$?

    if [[ $exit_code -eq 0 ]]; then
        if [[ ! -f "$sb/corpus-correctif-harvested-001.txt" && ! -f "$sb/missing-sources-001.md" ]]; then
            pass "T05 — sandbox vide → aucun fichier créé, exit 0"
        else
            fail "T05 — des fichiers ont été créés malgré l'absence de marqueur"
        fi
    else
        fail "T05 — exit non-zéro sur sandbox vide (attendu: 0)"
    fi
    rm -rf "$sb"
}

# ── T06 — --dry-run ──────────────────────────────────────────────────────────
T06() {
    local sb; sb="$(mk_sandbox)"
    cat > "$sb/agent/explain-test.md" <<'EOF'
# Rapport test

> 🌱 **ENRICH-SUGGESTED** `source:existing` — corpus/doc.md §1
> Texte normatif.
EOF

    python3 "$HARVEST" "$sb" --dry-run > /dev/null 2>&1

    if [[ ! -f "$sb/corpus-correctif-harvested-001.txt" && ! -f "$sb/missing-sources-001.md" ]]; then
        pass "T06 — --dry-run → aucun fichier écrit"
    else
        fail "T06 — --dry-run a quand même créé des fichiers"
    fi
    rm -rf "$sb"
}

# ── T07 — idempotence / numérotation ─────────────────────────────────────────
T07() {
    local sb; sb="$(mk_sandbox)"
    cat > "$sb/agent/explain-test.md" <<'EOF'
> 🌱 **ENRICH-SUGGESTED** `source:existing` — corpus/doc.md §1
> Texte normatif.
EOF

    python3 "$HARVEST" "$sb" > /dev/null 2>&1
    python3 "$HARVEST" "$sb" > /dev/null 2>&1
    python3 "$HARVEST" "$sb" > /dev/null 2>&1

    local ok=1
    [[ -f "$sb/corpus-correctif-harvested-001.txt" ]] || { fail "T07 — -001.txt manquant"; ok=0; }
    [[ -f "$sb/corpus-correctif-harvested-002.txt" ]] || { fail "T07 — -002.txt manquant"; ok=0; }
    [[ -f "$sb/corpus-correctif-harvested-003.txt" ]] || { fail "T07 — -003.txt manquant"; ok=0; }
    # Vérifier que -001 n'a pas été écrasé (taille identique à -002, -003)
    local s1 s2 s3
    s1="$(wc -c < "$sb/corpus-correctif-harvested-001.txt")"
    s2="$(wc -c < "$sb/corpus-correctif-harvested-002.txt")"
    [[ "$s1" -eq "$s2" ]] || { fail "T07 — tailles -001 et -002 différentes (écrasement ?)"; ok=0; }

    [[ $ok -eq 1 ]] && pass "T07 — 3 exécutions → -001, -002, -003 créés sans écraser le précédent"
    rm -rf "$sb"
}

# ── T08 — marqueur multi-lignes (bloc blockquote 4+ lignes) ──────────────────
T08() {
    local sb; sb="$(mk_sandbox)"
    cat > "$sb/agent/explain-test.md" <<'EOF'
# Rapport test

> 🌱 **ENRICH-SUGGESTED** `source:existing` — corpus/long.md §12
> Ligne 2 du bloc.
> Ligne 3 du bloc.
> Ligne 4 du bloc (dernière).

Paragraphe hors bloc.
EOF

    python3 "$HARVEST" "$sb" > /dev/null 2>&1

    if [[ -f "$sb/corpus-correctif-harvested-001.txt" ]]; then
        # Vérifier que les 4 lignes sont agrégées en une seule entrée [Gap #1]
        local gap_count
        gap_count="$(grep -c "^\[Gap" "$sb/corpus-correctif-harvested-001.txt" || true)"
        if [[ "$gap_count" -eq 1 ]]; then
            if grep -q "Ligne 4" "$sb/corpus-correctif-harvested-001.txt"; then
                pass "T08 — bloc 4 lignes → 1 seule entrée Gap, contenu entier présent"
            else
                fail "T08 — Ligne 4 manquante dans le corpus-correctif (troncature)"
            fi
        else
            fail "T08 — $gap_count entrées Gap au lieu de 1 (bloc multi-lignes mal parsé)"
        fi
    else
        fail "T08 — corpus-correctif-harvested-001.txt non créé"
    fi
    rm -rf "$sb"
}

# ── T09 — test statique : convention v2 documentée dans chorus-complete-report.md ──
T09() {
    local ok=1
    grep -q "source:existing" "$COMPLETE_REPORT" \
        || { fail "T09 — 'source:existing' absent de chorus-complete-report.md"; ok=0; }
    grep -q "source:missing" "$COMPLETE_REPORT" \
        || { fail "T09 — 'source:missing' absent de chorus-complete-report.md"; ok=0; }
    grep -q "ENRICH-SUGGESTED" "$COMPLETE_REPORT" \
        || { fail "T09 — 'ENRICH-SUGGESTED' absent de chorus-complete-report.md"; ok=0; }

    [[ $ok -eq 1 ]] && pass "T09 — convention v2 (source:existing, source:missing, ENRICH-SUGGESTED) documentée"
}

# ── Run all tests ─────────────────────────────────────────────────────────────

echo ""
echo "=== test-harvest.sh — harvest-enrich-suggestions.py v2 ==="
echo ""

T01
T02
T03
T04
T05
T06
T07
T08
T09

echo ""
echo "=== Résultats : $PASS PASS · $FAIL FAIL ==="
echo ""

[[ $FAIL -eq 0 ]] && exit 0 || exit 1
