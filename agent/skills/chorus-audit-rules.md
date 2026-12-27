# Skill — chorus-audit-rules

> Trigger: `chorus-audit-rules <sandbox-name> [--agent <slug>] [--fix] [--report]`
> Agent: `code`
>
> `<sandbox-name>` : sandbox containing a KB produced by `chorus-feed`
> `--agent <slug>` : restrict audit to one agent (default: all agents)
> `--fix`          : auto-correct purely syntactic pitfalls (Phase 3 subset only)
> `--report`       : write `$SANDBOX/workspace/reports/audit-rules-<NNN>.md`

**Single responsibility:** verify that every YAML rule's implementation matches
its definition in the agent's `.org` file (header, Catalogue de règles, Contraintes & Pitfalls).

> ⚠️ **This skill is read-only by default.** With `--fix`, only syntactic corrections
> (Phase 3 subset) are applied automatically. Semantic findings (Phases 1, 2, 4)
> are always report-only — they require human decision before any change.

> **Relation to other skills:**
> - `chorus-kb-maintenance` : structural pitfalls + `.org` ↔ YAML bijection → Phase 3 overlap
> - `chorus-check` Phase 1.5 : mechanical fixups during run audit → runtime, not definition
> - `chorus-audit-rules` : **semantic** conformance of implementation vs definition — pre-run

---

## Prerequisites

**Before Phase 0**, load the authoritative engine YAML reference:

```
eca__read_file("$ENGINE/agent/skills/chorus-engine-yaml.md")
eca__read_file("$ENGINE/agent/skills/chorus-engine-yaml-pitfalls.md")
```

This ensures Phase 3 pitfall checks are always aligned with the latest engine
conventions — CONDITION vs EXCEPTION semantics, `filtre` string rule, `fmatch`
limitations, `do{}` wrapping requirement, etc.

> Phase 3 of this skill inlines the pitfall patterns for standalone execution,
> but `chorus-engine-yaml-pitfalls.md` is now the **authoritative checklist source**
> (extracted from `chorus-engine-yaml.md` § Checklist). If the two diverge,
> `chorus-engine-yaml-pitfalls.md` takes precedence. Any new pitfall added there must
> be reflected in Phase 3 of this skill in the same commit.

---

## Phase 0 — Sandbox inventory

**Before any file read**, call `eca__directory_tree($SANDBOX/rules/)` and
`eca__directory_tree($SANDBOX/agent/chorus/)`.

Collect:
- Agent slugs: list of `rules/<slug>/` directories
- Rule files per agent: `rules/<slug>/R*.yml` (sorted by name)
- Org files: `agent/chorus/<slug>.org` for each agent

**ENG-093 — Pré-chargement MCP (remplace lecture .org pour données tabulaires) :**
```
# 1 appel MCP par agent — données tabulaires uniquement
# Header ENG-097 : X-Chorus-Client: eca-skill-chorus-audit-rules
kb_cache[slug]       = chorus_kb_agent_slots(sandbox, agent=slug)
catalog_cache[slug]  = chorus_kb_rule_catalog(sandbox, agent=slug)
# Fallback : eca__read_file(<slug>.org) si MCP indisponible
```
Ces résultats sont réutilisés dans Phases 1, 2.1, 2.3 sans nouvel appel MCP.

If `--agent <slug>` present: restrict to that agent only.

Print:
```
[chorus-audit-rules] sandbox: <name>
  Agents : <N>  (<slug1>, <slug2>, ...)
  Rules  : <total> across <N> agents
  Mode   : <audit-only | audit+fix>
```

---

## Phase 1 — Header slots vs EFFET

> **Purpose:** verify that every slot declared in the rule header comment
> is actually read/written in the EFFET, and vice versa.

For each rule file `R<NN>-<slug>.yml`:

### 1.1 — Parse rule header

Extract from the `##` comment block:

```
INPUTS / ENTRÉES   → list of slot names declared as inputs
OUTPUTS / SORTIES  → list of slot names declared as outputs
HELPERS            → list of helper function names declared
```

Heuristic: each line matching `#   <slot_name>` or `#   <slot_name>  :` contributes
one slot name. Ignore lines starting with `#   #` (sub-comments) and system slots
(`_rule_trace`, `_DEFAULT`, `_NEEDED`).

### 1.2 — Parse EFFET body

Scan the EFFET Perl code for:
- **Reads** : `$<var>->get('<slot>')` or `$<var>->{<slot>}` patterns → extract slot names
- **Writes** : `$<var>->set('<slot>',` patterns → extract slot names
- **Helper imports** : `qw(<name1> <name2>...)` after `use ...::Helpers` → extract names

> ⚠️ Use text heuristics only — do not attempt full Perl parsing.
> A slot appearing in a string literal or comment is a false positive; apply
> minimum context filtering (preceded by `->get('` or `->set('`).

### 1.3 — Cross-checks

**ENG-093 — Validation noms de slots via MCP :**
```
# Pour chaque slot dans ENTRÉES/SORTIES du header
kb = kb_cache[slug]   # chorus_kb_agent_slots (Phase 0)
for slot in header_inputs + header_outputs:
    if slot not in kb.slots and not slot.startswith('_') and slot != 'type_element':
        → ⚠️ UNDOCUMENTED-HEADER-SLOT : slot déclaré en header absent du Dictionnaire KB
```

| Check | Classification |
|---|---|
| Input slot declared in header but `->get(...)` absent from EFFET | ⚠️ MISSING-READ |
| Output slot declared in header but `->set(...)` absent from EFFET | ⚠️ MISSING-WRITE |
| Helper declared in header but absent from `qw(...)` import | ⚠️ MISSING-IMPORT |
| Slot written in EFFET (`->set(...)`) but absent from header SORTIES | 📝 UNDECLARED-WRITE |
| Slot read in EFFET (`->get(...)`) but absent from header ENTRÉES | 📝 UNDECLARED-READ |

> **UNDECLARED** findings are informational only — the header may legitimately omit
> `_rule_trace` or intermediate computed variables. Flag but do not block.

> **MISSING** findings are ⚠️ warnings — a declared slot that is never actually
> used is likely a header documentation error or a silently dropped implementation.

---

## Phase 2 — .org Catalogue conformance

> **Purpose:** verify that documented constraints from the agent `.org` are
> reflected in the rule's CONDITION, filtre, or EFFET.

For each agent, read `agent/chorus/<slug>.org` and extract:

### 2.1 — Catalogue de règles entry

**ENG-093 — via MCP :**
```
catalog = catalog_cache[slug]   # chorus_kb_rule_catalog (Phase 0)
catalog_files = {r.file for r in catalog.rules}

for yml_file in rules_yaml_files[slug]:
    if yml_file not in catalog_files:
        → ❌ ORPHAN-RULE : règle YAML sans entrée au Catalogue de règles
    else:
        rule_entry = next(r for r in catalog.rules if r.file == yml_file)
        # rule_entry.{id, frame, corpus_ref, verdict} disponibles pour cross-checks
```
Fallback : lire `* Catalogue de règles` via `eca__read_file(<slug>.org)` si MCP indisponible.

### 2.2 — Contraintes & Pitfalls scan

**ENG-096 — Pré-chargement de l'index (additif, jamais filtre) :**
```
# Index structurel : titres + règles + slots concernés par pitfall
# Header ENG-097 : X-Chorus-Client: eca-skill-chorus-audit-rules
pitfalls_idx = chorus_kb_pitfalls_index(sandbox, agent=slug)
# Fallback si MCP indisponible : pitfalls_idx = {pitfalls: [], parse_coverage: 0}

# ⛔ Contrainte architecturale : l'index annote les findings, ne décide JAMAIS
#    si eca__read_file est nécessaire. La section narrative est toujours chargée.
```

**Lecture narrative — toujours obligatoire :**

Read the `* Contraintes & Pitfalls` section of the `.org` via `eca__read_file`.
For each documented constraint, apply heuristic keyword matching.
**Annoter chaque finding** avec le pitfall ID correspondant depuis `pitfalls_idx`
quand `rule_id` apparaît dans `pitfall.rules_concerned` :
```
# Exemple d'annotation dans le finding :
⚠️ R03 — CONDITION guard manquant pour type_travaux=agrandissement
   → Pitfall P3 : "Art. 10 — agrandissement : seul Art. 7 s'applique"
     Slots concernés : type_travaux
```
Si `pitfalls_idx.parse_coverage < 0.5` → mentionner dans le rapport que l'index
est partiel sur cet agent (ne bloque pas l'analyse).

| .org keyword pattern | Expected YAML element | Check |
|---|---|---|
| *"non applicable.*agrandissement"* or *"type_travaux.*agrandissement"* | `CONDITION` containing `type_travaux` | ⚠️ if absent |
| *"local_exclus"* (exception documented) | EFFET branch `$e->get('local_exclus')` | ⚠️ if absent |
| *"`_DEFAULT` = `<val>`"* for slot `<s>` | `$e->get('<s>') // <val>` in EFFET | 📝 if absent |
| *"agrandissement : seul Art. 7"* | R02/R03: `CONDITION type_travaux`; R05: no restriction | ⚠️ if R02/R03 missing |
| *"jamais déduire.*automatiquement"* | No auto-assignment of that slot in EFFET | 📝 advisory |

> These are **heuristic** checks based on keyword patterns in the `.org` text.
> They cannot cover all constraints — only the most common, high-impact ones
> (exclusion conditions, _DEFAULT values, type guards).
> Always display the matched `.org` text alongside the finding so the operator
> can judge relevance.

### 2.3 — Dictionnaire des slots cross-check

**ENG-093 — via MCP :**
```
kb = kb_cache[slug]   # chorus_kb_agent_slots (Phase 0)

For each slot written by the rule (from Phase 1.2 EFFET writes):
    if slot not in kb.slots and not slot.startswith('_'):
        → ⚠️ UNDOCUMENTED-SLOT (rule writes a slot not in the KB dictionary)
```
Fallback : `eca__read_file(<slug>.org)` § Dictionnaire des slots si MCP indisponible.

### 2.5 — Références hors corpus dans `non_conformity_motif` (ENG-124)

> **Purpose:** detect normative references in `non_conformity_motif` / `ACTION` verdict
> blocks that are not traceable to any `CORPUS:` header in the sandbox's KB org files.
> Such references make the report non-auditable: a reviewer cannot verify the normative
> source of the requirement.

For each rule with a `non_conformity_motif` write in its EFFET/ACTION:

**Step 1 — Extract references.**
Scan `non_conformity_motif` values (and inline EFFET comments near them) for reference patterns:
```
FIPS \d+(\.\d+)*        (e.g. "FIPS 203", "FIPS 140-3")
RFC \d+                  (e.g. "RFC 8017", "RFC 9106")
ISO \d+(\-\d+)*         (e.g. "ISO 29192-2")
§\d+(\.\d+)*            (e.g. "§4.5", "§2.1.1")
Art\.\s*\d+             (e.g. "Art. 10")
NIST SP \d+(\-\d+)*     (e.g. "NIST SP 800-57")
```

**Step 2 — Traceability check.**
For each extracted reference, search the sandbox's org KB files (`agent/chorus/<slug>.org`)
for a matching `CORPUS:` header or `# CORPUS:` annotation:
```
# Via MCP (ENG-088/ENG-096) — preferred:
corpus_hit = chorus_kb_rule_catalog(sandbox, agent=slug)
# Check whether the reference string appears in any corpus_ref of the catalog
# Fallback: grep for the reference pattern in $SANDBOX/agent/chorus/<slug>.org

grep -r "CORPUS:.*<ref>" $SANDBOX/agent/chorus/
grep -r "corpus_ref.*<ref>" $SANDBOX/agent/chorus/
grep -r "<ref>" $SANDBOX/corpus/*.md   # direct corpus file scan
```

**Step 3 — Classify finding.**
| Situation | Level |
|---|---|
| Reference traced in `CORPUS:` headers or corpus files | ✅ OK — no finding |
| Reference absent from CORPUS headers BUT present in `agent/chorus/<slug>.org` KB narrative | ⚠️ W-EXT-REF-WARN — `"Référence citée non tracée au Catalogue de règles : <ref>"` |
| Reference absent from CORPUS headers AND absent from KB narrative | ❌ W-EXT-REF-ERROR — `"Référence externe non tracée dans le corpus : <ref> dans règle <rule_id>"` |
| RFC/document non endorsed by the corpus authority (e.g. FIPS 203 in ANSSI sandbox) | ⚠️ W-EXT-REF-AUTH — `"RFC/FIPS non endossé par le corpus — autorité externe : <ref>"` |

> **Règle d'autorité (non-endorsed):** a reference is flagged W-EXT-REF-AUTH when it
> names a normative source from an authority different from the sandbox's reference corpus
> (e.g. FIPS 203/204/205 in a sandbox whose corpus is ANSSI-only). The verdict is still
> technically correct — the flag is an auditability warning, not a rule error.

**Step 4 — `--fix` action.**
For each W-EXT-REF finding, `--fix` adds a trailing comment to the `non_conformity_motif`
write line in the YAML ACTION:
```yaml
  $f->set('non_conformity_motif', "... FIPS 203 §8 ...");  # [EXT-REF] Source : hors corpus — vérification manuelle requise
```
Never modifies the motif text itself — only adds an auditing comment.

**Step 5 — Report in Phase 5 summary.**
```
W-EXT-REF-ERROR : <N>  (références introuvables dans le corpus)
W-EXT-REF-WARN  : <N>  (références citées mais non tracées au Catalogue)
W-EXT-REF-AUTH  : <N>  (documents non endossés par l'autorité corpus)
```

---

## Phase 3 — Pitfalls moteur

> **Purpose:** detect known engine pitfalls, including those covered by
> `chorus-kb-maintenance` (reproduced here for a single-command audit entry point)
> and ENG-047 (new).

**Ciblage d'une règle individuelle — MCP-first (WEB-039) :**
```
# X-Chorus-Client: eca-skill-chorus-audit-rules
rule = chorus_rule_content(sandbox, agent=slug, rule_id="R01")
# rule.content_raw   → texte YAML brut (remplace eca__read_file)
# rule.blocks{}      → REGLE/CHERCHER/CONDITION/EFFET/PREMISSES pré-parsés
# Fallback si NOT_FOUND → eca__read_file($SANDBOX/rules/<slug>/R<NN>-*.yml)
```
Pour les grep multi-règles (patterns 3.1–3.14) : continuer à utiliser les grep shell.

For each rule, scan the raw YAML text:

### 3.1 — PREMISSES with Perl expressions (ENG-047) — 🔴 CRITICAL

```
Pattern: PREMISSES: block containing any of:
  $  →  Perl variable
  ->  →  method call
  do {  →  do block
  CODE:  →  YAML sub-key with Perl code
  \b(ne|eq|lt|gt|le|ge)\b  →  Perl comparison operator
  //  →  defined-or operator
  &&  →  boolean operator
```

Finding: `🔴 PREMISSES-PERL-EXPR — expression Perl inerte, déplacer dans CONDITION`

If `--fix`: **remove the PREMISSES block entirely** and emit a manual correction
recommendation (do not auto-generate CONDITION — semantic decision required).

### 3.2 — `filtre:` as YAML structure (not string) — 🔴 CRITICAL

```
Pattern: filtre: followed by a YAML mapping (key: value) or sequence (- item)
  instead of a quoted/block Perl string
```

Finding: `🔴 FILTRE-NOT-STRING — filtre parsed as YAML structure → constant truthy, matches ALL Frames`

### 3.3 — Unconditional `return 1` / `1` without conditional writes — 🔴 CRITICAL

```
Pattern: EFFET body ends with bare `1` or `return 1` but contains no
  `if (...) { ... return 1 }` or `$e->set(...)` before the final `1`
```

Finding: `🔴 UNCONDITIONAL-RETURN-1 — règle retourne toujours 1 sans écrire de slot → boucle infinie potentielle`

> This check is intentionally conservative — a rule with any `$e->set(...)` call
> is assumed to be productive. Only flag if EFFET appears to do nothing but return 1.

### 3.4 — `$f->{slot}` for domain reads outside EXCEPTION — 🟠 SIGNIFICANT

```
Pattern: in EFFET body: $<var>->{<slot>} where <slot> is not a system slot
  (_KEY, _VALUE, _DEFAULT, _NEEDED, _ISA, _PARENT_KEY, _BEFORE, _AFTER, _REQUIRE)
  AND the occurrence is not in the EXCEPTION: line
```

Finding: `🟠 HASH-READ-DOMAIN — $f->{slot} contourne ->get(), ignore _DEFAULT/_ISA`

### 3.5 — Multi-statement CONDITION/EXCEPTION without `do{}` — 🟠 SIGNIFICANT

**Sub-check 3.5a — block scalar (`|`) with `;` and no `do {`**

```
Pattern: CONDITION/EXCEPTION is a block scalar (|)
  AND its content contains ';' (after stripping trailing ';')
  AND does not start with 'do {'
```

```bash
# Detect block-scalar CONDITION/EXCEPTION with ';' but no 'do {'
perl -0777 -ne '
  while (/^(CONDITION|EXCEPTION):\s*\|\n((?:  .+\n)*)/mg) {
    my ($key, $body) = ($1, $2);
    next if $body =~ /^\s*do\s*\{/;
    if ($body =~ /;/) {
      print "$ARGV — $key: block scalar with ; but no do{}\n";
    }
  }
' $SANDBOX/rules/*/*.yml
```

Finding: `🟠 MULTISTATEMENT-GUARD — CONDITION block-scalar multi-instruction sans do{} → seule la première expression est gardée`

**Sub-check 3.5b — flow scalar (`'...'` or `"..."`) with `&&`, `||`, or `;`** *(gap découvert 2026-11-22)*

```
Pattern: CONDITION or EXCEPTION is a YAML flow scalar (single-quoted '...'
  or double-quoted "...") AND its value contains && or || or ;
  → multi-operator expression in a single-line string NOT wrapped in do{}
  → Chorus::Engine warns "CONDITION spans multiple Perl statements
    but is not wrapped in do { ... }" at runtime
  → invisible to check 3.5a (no | marker) and to check 3.19 (not unquoted)
```

```bash
# Detect flow-scalar CONDITION/EXCEPTION with multi-operator content
grep -rnE "^(CONDITION|EXCEPTION):\s*['\"].*(\&\&|\|\||;).*['\"]" \
  $SANDBOX/rules/*/*.yml
```

Finding: `🟠 MULTISTATEMENT-GUARD-FLOW — CONDITION flow scalar avec && / || / ; sans do{} → warning runtime Chorus::Engine`

If `--fix`: rewrite the CONDITION/EXCEPTION as a block scalar wrapped in `do {}`:
```
Before: CONDITION: 'expr1 && expr2'
After:  CONDITION: |
          do {
            expr1
            && expr2
          }
```
Auto-fixable. Strip outer quotes, split on `&&`/`||`, wrap in `do { }` block scalar.

> **Incident:** sandbox `02c-FR-copyright`, `rules/agent-eligibilite/R04-oeuvre-orpheline.yml`
> — Mode A Pass 1 (commit `b5c257e`) — `CONDITION: 'defined $e->get("est_divulguee") && ...'`
> déclenché le warning à l'exécution dans la webapp mais non détecté par `chorus-audit-rules`
> ni par les passes `--enrich` ultérieures. Corrigé commit `<next>` (2026-11-22).

### 3.6 — `non_conformity_motif` absent on NON_CONFORME branch — 🟡 MINOR

```
Pattern: EFFET contains `'NON_CONFORME'` but no `->set('non_conformity_motif',`
```

Finding: `🟡 MISSING-MOTIF — branche NON_CONFORME sans non_conformity_motif → webapp affiche motif vide`

If `--fix`: call `chorus_non_conformity_motif_add(sandbox, agent, rule_id, motif)` with a
placeholder motif derived from the rule's `# OBJECTIF` comment (first meaningful line) or the
`RULE` name slug. Header `X-Chorus-Client: eca-skill-chorus-audit-rules`. Fallback: `eca__edit_file`
on `rules/<agent>/<rule>.yml` if the MCP service is unavailable.
Print: `[audit-rules] ✅ FIXED 3.6 — non_conformity_motif ajouté → <file_path>`

### 3.7 — `_rule_trace` absent from EFFET — 🟡 MINOR

```
Pattern: EFFET does not contain 'push @$trace,' or '_rule_trace'
```

Finding: `🟡 MISSING-RULE-TRACE — pas de _rule_trace → rapport sans traçabilité article corpus`

If `--fix`: call `chorus_rule_trace_add(sandbox, agent, rule_id, value)` where `value` is
the rule's short ID (e.g. `"R07"` or `"R07-largeur-passage"`). Header
`X-Chorus-Client: eca-skill-chorus-audit-rules`. Fallback: `eca__edit_file` on the YAML file if
the MCP service is unavailable (add `  $f->set('_rule_trace', '<rule_id>');` before the closing
`}` of the EFFET block).
Print: `[audit-rules] ✅ FIXED 3.7 — _rule_trace ajouté → <file_path>`

### 3.8 — `fmatch(value =>)` — unsupported parameter — 🟠 SIGNIFICANT

```
Pattern: fmatch(slot => '...', value => ...)
```

Finding: `🟠 FMATCH-VALUE-UNSUPPORTED — paramètre value => ignoré par Chorus::Frame::fmatch (non implémenté)`

### 3.9 — Unfiltered `fmatch` in `EXCEPTION`/`CONDITION` — 🔴 CRITICAL

```
Pattern: EXCEPTION or CONDITION contains fmatch(slot => 'X')
  AND no grep { $_->{type_element} =~ /.../ } filter immediately precedes
  the domain-slot test in the same expression.
```

```bash
grep -rnE "(EXCEPTION|CONDITION):.*fmatch\(" $SANDBOX/rules/*/*.yml \
  | grep -v "grep[^)]*type_element"
```

Finding: `🔴 FMATCH-UNFILTERED-GUARD — fmatch() dans EXCEPTION/CONDITION sans filtre famille → rule dormante ou multi-Frame erreur`

If `--fix`: **cannot auto-fix** — family filter depends on the agent's own `FIND.filtre`. Report with the agent's existing filter pattern as a suggestion. Operator must apply manually.

### 3.10 — `$agent->` misuse in YAML rule — 🔴 CRITICAL

```
Pattern: any .yml file contains $agent->
  ($agent is valid in addrule() Perl closures but always out-of-scope
   inside a .yml EFFET/ACTION/EXCEPTION — only $SELF is bound there)
```

```bash
grep -rn '\$agent->' $SANDBOX/rules/
```

Finding: `🔴 AGENT-MISUSE — $agent-> utilisé dans une règle YAML (hors scope → crash silencieux au premier déclenchement)`

If `--fix`: replace every `$agent->` with `$SELF->` (identical semantics inside a rule ACTION). Re-run grep to confirm zero matches.

### 3.11 — Cross-agent targeting-slot BOARD vs Frame-local wiring — 🔴 CRITICAL

```
Pattern: a slot S appears in CONDITION/EXCEPTION via $e->{S} or $w->{S}
  (Frame-local read) in agent B, but S is ONLY written as
  $SELF->BOARD->{S} (BOARD write) in agent A.
  → Frame-local read of a BOARD-only slot → always undef → rule dormant.
```

```bash
# Step 1: collect cross-agent candidate slots
grep -rhoE "(CONDITION|EXCEPTION):.*\\\$\w+->\{(\w+)\}" $SANDBOX/rules/*/*.yml \
  | grep -oE '\{(\w+)\}' | tr -d '{}' | sort | uniq -c | sort -rn
# Step 2: for each candidate slot S in N>1 agents, check if it is BOARD-only
grep -rn "set('<S>'" $SANDBOX/rules/*/*.yml       # Frame-local writers
grep -rn "BOARD->{'<S>'}" $SANDBOX/rules/*/*.yml  # BOARD writers
```

Finding: `🔴 CROSS-AGENT-WIRING — slot S lu Frame-local ($e->{S}) mais jamais écrit Frame-local → toujours undef`

If `--fix`: **cannot auto-fix** (semantic decision: Frame-local propagation rule vs BOARD promotion). Report affected rules with suggested fix pattern.

### 3.12 — Unbounded aggregate wait (`fmatch`/`return 0` forever) — 🔴 CRITICAL

```
Pattern: ACTION splits a comma-joined expected-id slot, resolves each via fmatch(),
  AND uses `return 0` if any lookup misses, with no retry counter (_decl_wait_cycles)
  and no MAX_WAIT fallback.
```

```bash
grep -rlP 'split\(/,/.*elements' $SANDBOX/rules/*/*.yml 2>/dev/null \
  | xargs -I{} sh -c 'grep -q "_decl_wait_cycles\|MAX_WAIT" {} || echo {}'
```

Finding: `🔴 UNBOUNDED-AGGREGATE — aggregate rule attend indéfiniment des sous-éléments → pipeline TIMEOUT`

If `--fix`: **cannot auto-fix** (MAX_WAIT value is domain-specific). Report with the bounded-wait pattern from `chorus-engine-yaml.md § Aggregate rule bounded-wait`.

### 3.13 — Duplicate `TERMINAL: solved`/`failed` — 🔴 CRITICAL

```
Pattern: more than one .yml file in the sandbox contains the literal
  `^TERMINAL: solved` or `^TERMINAL: failed` on its own line.
  (Only the pipeline's final aggregation agent may carry this key.)
```

```bash
grep -rl "^TERMINAL: solved$\|^TERMINAL: failed$" $SANDBOX/rules/*/*.yml
```

Finding: `🔴 DUPLICATE-TERMINAL — plusieurs règles TERMINAL: solved → pipeline s'arrête avant que tous les agents aient tourné`

If `--fix`: remove the `TERMINAL: solved`/`failed` line from every file except the legitimate final aggregation agent's rule. The surrounding rule content (BOARD phase-done flag, etc.) must be preserved.

### 3.14 — `FIND.attribut` slot-existence — 🟠 SIGNIFICANT

```
Pattern: a FIND.attribut value that is not `type_element`, not written by any
  rule's ACTION ($x->set('<attribut>', ...)), and not a literal key in any
  project JSON fixture in the sandbox.
```

```bash
grep -rhA1 "^FIND:" $SANDBOX/rules/*/*.yml | grep "attribut:" \
  | sed 's/.*attribut:\s*//' | sort -u > /tmp/find_attributs.txt
while read -r attr; do
  [ "$attr" = "type_element" ] && continue
  grep -rq "set('$attr'" "$SANDBOX/rules/"*/*.yml && continue
  grep -rlq "\"$attr\"" "$SANDBOX/"*.json "$SANDBOX/workspace/"*/*.json 2>/dev/null && continue
  echo "⚠️  FIND.attribut '$attr' — jamais écrit par une règle, jamais clé JSON projet"
done < /tmp/find_attributs.txt
```

Finding: `🟠 FIND-ATTRIBUT-DANGLING — FIND.attribut pointe un slot inconnu → règle dormante (zéro Frame candidate)`

If `--fix`: **cannot auto-fix** (requires domain knowledge to determine correct slot name). Report with candidate replacements from KB org Slot dictionary.

### 3.15 — BOARD-flag self-refiring rule — 🔴 CRITICAL

```
Pattern: a rule whose ACTION publishes a BOARD flag ($SELF->BOARD->{X} = ...)
  BUT whose EXCEPTION/CONDITION never guards on that same flag already being set
  (defined $SELF->BOARD->{X} absent from guards).
  → rule re-fires every engine cycle once its aggregation condition is met.
```

```bash
for f in $SANDBOX/rules/*/*.yml; do
  flag=$(grep -oP "BOARD->\{?\K\w+(?=\}?\s*=|'\s*,)" "$f" | head -1)
  [ -z "$flag" ] && continue
  grep -qE "EXCEPTION:.*defined \\\$SELF->BOARD->\{?$flag\}?|CONDITION:.*defined \\\$SELF->BOARD->\{?$flag\}?" "$f" \
    || echo "⚠️  $f — publie BOARD->{$flag} sans guard self sur ce flag"
done
```

Finding: `🔴 BOARD-SELF-REFIRING — règle BOARD sans guard idempotent → re-fire chaque cycle → CPU burn jusqu'à _MAX_CYCLES`

If `--fix`: add `defined $SELF->BOARD->{<flag>}` to the EXCEPTION as a short-circuit guard. Pattern: `EXCEPTION: "defined $SELF->BOARD->{<flag>} || (<original condition>)"`.

### 3.16 — Unguarded `_rule_trace` push on fmatch-based EXCEPTION — 🟡 MINOR

```
Pattern: ACTION pushes to _rule_trace (push @$trace, {...})
  AND EXCEPTION is an fmatch()-based aggregate check
  AND no `unless (grep { ... rule_id ... } @$trace)` guard wraps the push.
  → push fires every cycle → flooded _rule_trace array → inflated run-report JSON.
```

```bash
for f in $SANDBOX/rules/*/*.yml; do
  grep -q "push @\$trace" "$f" || continue
  grep -q "unless (grep" "$f" && continue
  exc=$(awk '/^EXCEPTION:/{flag=1} flag{print} /^ACTION:/{exit}' "$f")
  echo "$exc" | grep -q "fmatch" || continue
  echo "$exc" | grep -q "BOARD->{" && continue
  echo "🟡  $f — push _rule_trace non gardé sur EXCEPTION fmatch"
done
```

Finding: `🟡 UNGUARDED-TRACE-PUSH — _rule_trace push sans guard unless-grep → doublons massifs dans run-report JSON`

If `--fix`: wrap the push in `unless (grep { ($_->{rule_id} // '') eq '<rule-id>' } @$trace)`.

### 3.17 — `return 0` on `!@elements` fixpoint trap — 🔴 CRITICAL

```
Pattern: a bounded-wait aggregate rule (uses _decl_wait_cycles / MAX_WAIT_CYCLES)
  AND its !@elements branch uses `return 0`
  (correct for @pending, ALWAYS WRONG for !@elements — prevents fixpoint completion).
```

```bash
for f in $SANDBOX/rules/*/*.yml; do
  grep -q "MAX_WAIT_CYCLES\|_decl_wait_cycles" "$f" || continue
  perl -0777 -ne '
    if (/if\s*\(!\@elements\).*?return\s+0/s) { print "⚠️  FIXPOINT TRAP: '"$f"'\n" }
  ' "$f"
done
```

Finding: `🔴 FIXPOINT-TRAP-ELEMENTS — return 0 sur !@elements dans un aggregate borné → élément jamais traité si sous-éléments absents`

If `--fix`: remove the `return 0` branch inside `!@elements` — replace with immediate set of the aggregate slot using the domain's "not applicable" or zero-count variant. See `chorus-engine-yaml.md § Bounded-wait !@elements`.

### 3.18 — Multi-BOARD gate rule missing `CONDITION` — 🔴 CRITICAL

```
Pattern: a rule whose ACTION reads ≥ 2 distinct BOARD flags
  (BOARD->{flagA} && BOARD->{flagB}) but has NO `CONDITION:` line.
  → fires on first cycle before any upstream agent publishes those flags
  → gate slot set to 0/false permanently.
```

```bash
for f in $SANDBOX/rules/*/*.yml; do
  grep -qE "BOARD->\{[a-z_]+\}" "$f" || continue
  board_count=$(grep -oE "BOARD->\{[a-z_]+\}" "$f" | sort -u | wc -l)
  [ "$board_count" -lt 2 ] && continue
  grep -q "^CONDITION:" "$f" || echo "⚠️  $f — lit $board_count BOARD flags sans CONDITION gate"
done
```

Finding: `🔴 MULTI-BOARD-NO-CONDITION — gate multi-BOARD sans CONDITION → s'exécute cycle 1, verrouille le slot à 0 définitivement`

If `--fix`: add `CONDITION:` clause checking `defined $SELF->BOARD->{flagA} && defined $SELF->BOARD->{flagB}` for each flag read. See `chorus-engine-yaml.md § Multi-BOARD gate rule must have CONDITION`.

### 3.19 — `CONDITION`/`EXCEPTION` plain scalar tronqué (ENG-051) — 🔴 CRITICAL

```
Pattern: CONDITION: or EXCEPTION: value that starts with an unquoted,
  non-| token (e.g. `do {` without `|`) → YAML parser truncates the
  value at the first } at zero indent → Perl block incomplete →
  codeRule() returns undef → rule never fires.
```

```bash
grep -rnE "^(CONDITION|EXCEPTION): [^|'\"0-9]" $SANDBOX/rules/*/*.yml \
  | grep -vE ":(CONDITION|EXCEPTION): '.*'$"
```

Finding: `🔴 PLAIN-SCALAR-TRUNCATED — CONDITION/EXCEPTION sans | → bloc Perl tronqué → règle ne se déclenche jamais`

If `--fix`: prepend `|` to the CONDITION/EXCEPTION line and indent its body by 2 spaces. Auto-fixable for the `do {` pattern; other cases require manual review.

### 3.20 — Worst-verdict BOARD init `// 'CONFORME'` (ENG-053) — 🟠 SIGNIFICANT

```
Pattern: BOARD->{slot} // 'CONFORME' used in a worst-verdict comparison
  → when all verdicts are CONFORME the BOARD slot is never written
  → TERMINAL rule waits on that slot → pipeline TIMEOUT.
```

```bash
grep -rn "BOARD->{[a-z_]*} // 'CONFORME'\|BOARD->{[a-z_]*} // \"CONFORME\"" \
  $SANDBOX/rules/*/*.yml
```

Finding: `🟠 WORST-VERDICT-INIT — BOARD init via // 'CONFORME' bloque l'écriture → pipeline TIMEOUT sur projet 100% conforme`

If `--fix`: replace with the canonical `!defined $SELF->BOARD->{slot} || (prio{v} > prio{...})` pattern. See `chorus-engine-yaml.md § Pitfall — Worst-verdict BOARD` (ENG-053).

### 3.21 — Helper qualified-name collision (ENG-032) — 🔴 CRITICAL

```
Pattern: two or more Helpers.pm files across different agents define a sub
  with the same name. Chorus::Engine uses a single shared typeglob namespace
  → second agent's build() silently overwrites the first's closure.
```

```bash
for pm in $SANDBOX/lib/*/Agent/*/Helpers.pm $SANDBOX/lib/*/Agent/*/*/Helpers.pm 2>/dev/null; do
  slug=$(basename $(dirname "$pm"))
  grep -oP '^sub \K\w+' "$pm" | while read fn; do echo "$fn $slug $pm"; done
done | sort > /tmp/helper-names.txt
awk '{print $1}' /tmp/helper-names.txt | sort | uniq -d | while read dup; do
  echo "🔴 HELPER-COLLISION '$dup':"
  grep "^$dup " /tmp/helper-names.txt | awk '{print "    " $2 " → " $3}'
done
```

Finding: `🔴 HELPER-COLLISION — même nom de Helper dans ≥ 2 agents → écrasement silencieux → verdicts incorrects`

If `--fix`: rename to `<slug>_<name>` in the Helpers.pm declaration **and** typeglob line, and update every YAML ACTION calling it. See ENG-032.

### 3.22 — `use utf8;` manquant dans Helpers.pm (ENG-052) — 🟠 SIGNIFICANT

```
Pattern: a Helpers.pm contains non-ASCII characters (accented French)
  but does not declare `use utf8;`.
  → Perl stores literals as byte strings while YAML rules produce Unicode strings
  → eq comparisons silently fail → Helper returns undef → _a_confirmer verdicts.
```

```bash
for pm in $SANDBOX/lib/*/Agent/*/Helpers.pm \
          $SANDBOX/lib/*/Agent/*/*/Helpers.pm 2>/dev/null; do
  [ -f "$pm" ] || continue
  grep -qP '[^\x00-\x7F]' "$pm" || continue
  grep -q "^use utf8" "$pm" || \
    echo "🟠 USE-UTF8-MISSING: $pm — chaînes non-ASCII sans 'use utf8;'"
done
```

Finding: `🟠 USE-UTF8-MISSING — Helpers.pm non-ASCII sans use utf8 → comparaisons eq silencieusement fausses (ENG-052)`

If `--fix`: add `use utf8;` immediately after `use warnings;` in the Helpers.pm. Run `perl -c` to confirm syntax.

### 3.23 — Motif absent pour CONFORME sur règle numérique (ENG-063) — 🟡 MINOR

```
Pattern: EFFET contains a numeric comparison (>= $seuil or <= $seuil) AND writes
  verdict_X = 'CONFORME' AND does NOT write motif_X in the same CONFORME branch.
  → rapport de pipeline : colonne MOTIF vide pour les éléments conformes
  → instructeur ne peut pas vérifier la valeur prise en compte ni le seuil appliqué
```

```bash
# Pour chaque fichier YAML de l'agent :
for f in $SANDBOX/rules/$AGENT_SLUG/*.yml; do
  # Heuristique : EFFET contient >= ou <= ET 'CONFORME' mais pas set('motif dans la branche CONFORME
  perl -0777 -ne '
    next unless /EFFET|ACTION/;
    next unless />=\s*\$|<=\s*\$/;      # comparaison numérique présente
    next unless /CONFORME/;             # verdict CONFORME présent
    # Vérifier si motif_* ou motif est écrit quelque part dans le bloc CONFORME
    if (/set\(['"'"'"][^'"'"'"]*motif/) {
      # motif présent → OK
    } else {
      print "MISSING-CONFORME-MOTIF: $ARGV\n";
    }
  ' "$f"
done
```

> **Note :** cette heuristique est conservative. Elle peut produire des faux positifs
> sur des règles de lookup ou d'agrégation (voir exceptions légitimes dans
> `chorus-engine-yaml.md § Convention — Motif pour CONFORME`). Toujours valider
> manuellement les findings.

Finding: `🟡 MISSING-CONFORME-MOTIF — règle numérique sans motif_* sur branche CONFORME → colonne MOTIF vide pour les éléments conformes (ENG-063)`

> **Pas de `--fix` automatique** : la valeur et le format du motif CONFORME sont
> sémantiques — ils doivent être déterminés par révision humaine en s'appuyant sur
> le pattern de référence `chorus-engine-yaml.md § Convention — Motif pour CONFORME`.

### 3.24 — PREMISES declared — informative note only (ADR-001)

If a rule declares `PREMISES:` / `PREMISSES:`:

→ **Do NOT emit a warning or ❌.** `PREMISES` is a boolean tag system for `reorder()` — intentional behaviour documented in ADR-001.
→ Emit an informative note only:

Finding: `ℹ️  PREMISES declared — boolean tag for reorder() by design (ADR-001). Valid. Check separately: no Perl expressions inside? (ENG-047)`

> If the PREMISES list contains Perl expressions (e.g. `defined $f->{x}`, `->get(`, `do {`):
> escalate to ENG-047 pitfall — expressions compile silently but are ignored at runtime.
> Finding: `⚠️  PREMISES-PERL-EXPR — Perl expression in PREMISES: ignored silently (ENG-047)`

### 3.25 — CONDITION list or filtre list — informative note only (ADR-002)

If a rule's `CONDITION:` or `filtre:` is a YAML list:

→ **Do NOT emit a warning or ❌.** The asymmetry (CONDITION → implicit OR, filtre → implicit AND) is intentional, documented in ADR-002.
→ Verify only that each list item is a valid Perl expression (not a bare identifier — that is the ENG-050 / FILTRE-SEQUENCE-LITERAL pitfall).

Finding: `ℹ️  CONDITION/filtre list — OR/AND asymmetry intentional (ADR-002). Items are valid Perl expressions — OK.`

### 3.26 — `eq 'OUI'` / `eq 'NON'` without regex guard (ENG-080) — 🟡 MINOR

```
Pattern: EFFET/ACTION/CONDITION/EXCEPTION contains  eq 'OUI'  or  eq 'NON'
  (or double-quote variants "OUI" / "NON")
  AND is NOT immediately preceded or surrounded by  =~ /^(1|oui|true|yes)$/i
  (i.e. no generic boolean regex guard on the same slot test)
```

```bash
grep -rnE "(eq|ne) '(OUI|NON)'|(eq|ne) \"(OUI|NON)\"" $SANDBOX/rules/*/*.yml
```

**Root cause:** `JSON->decode()` transforms a JSON native `true`/`false` into a
`JSON::PP::Boolean` object that stringifies as `"1"` / `""`, not `"OUI"`. A strict
`eq 'OUI'` silently produces NON_CONFORME on:
- `project-scale.json` (uses native JSON booleans, generated by `chorus-create-project`)
- English sandboxes (slot value `"YES"` instead of `"OUI"`)
- Project files with integer `1` for boolean fields

| Source JSON | Perl value | `eq 'OUI'` | regex guard |
|---|---|---|---|
| `true` (JSON native) | `JSON::PP::Boolean` → `"1"` | ❌ | ✅ |
| `"YES"` (English sandbox) | `"YES"` | ❌ | ✅ |
| `1` (integer) | `"1"` | ❌ | ✅ |
| `"OUI"` (French sandbox) | `"OUI"` | ✅ | ✅ |

For each occurrence:
- Verify the slot is boolean-semantic (a flag, yes/no field, presence indicator)
- If yes: report and suggest replacement by `=~ /^(1|oui|true|yes)$/i`

Finding: `🟡 BOOLEAN-EQ-STRING — eq 'OUI'/eq 'NON' sans guard regex → faux-positifs NON_CONFORME sur project-scale.json et sandboxes anglais (ENG-080)`

If `--fix`: replace `$val eq 'OUI'` → `($val // '') =~ /^(1|oui|true|yes)$/i` and
`$val eq 'NON'` → `($val // '') !~ /^(1|oui|true|yes)$/i`. Only safe to auto-fix
when the slot name is confirmed boolean-semantic (not a string enum that happens
to include `'OUI'` as one of several values). Flag ambiguous cases for human review.

---

## Phase 4 — CHERCHER / CONDITION / EFFET coherence

> **Purpose:** detect mismatches between how scope variables are bound in
> CHERCHER and how they are used in CONDITION/EFFET.

### 4.1 — Scope variable consistency

For each scope variable declared in CHERCHER (e.g., `e:`, `p:`, `facade:`):
- Verify the same variable name appears in CONDITION and EFFET
- If CONDITION uses `$logement` but CHERCHER bound `$e:` → ⚠️ SCOPE-MISMATCH

### 4.2 — `fmatch` in EFFET without type filter (multi-agent sandboxes)

```
Pattern: EFFET contains fmatch(slot => 'type_element')
  AND the sandbox has > 1 agent
  AND no grep { ... type_element ... } filter immediately follows
```

Finding: `📝 FMATCH-UNFILTERED — fmatch(type_element) sans filtre sur sandbox multi-agent → collecte toutes les Frames (PMR, acoustique, façades...)`

> This is informational (📝) — often benign due to implicit filtering via
> `if defined $v` on verdict slots. Flag for human review.

### 4.3 — CONDITION references slot not in CHERCHER scope

```
Pattern: CONDITION contains $<X>->get(...) where $<X> is not a declared
  CHERCHER scope variable and not $SELF
```

Finding: `⚠️ CONDITION-UNDEFINED-VAR — variable $X dans CONDITION non déclarée dans CHERCHER`

---

## Output format

### Console summary (always)

```
[chorus-audit-rules] sandbox: <name>  agent(s): <slug1>, <slug2>

PHASE 1 — Header ↔ EFFET
  agent-acoustique/R02-isolement-aerien :
    ⚠️ MISSING-READ  : slot 'type_emission' in ENTRÉES — no ->get('type_emission') in EFFET

PHASE 2 — .org Catalogue conformance
  agent-acoustique/R02-isolement-aerien :
    ⚠️ CONSTRAINT-MISSING : Pitfall n°3 "type_travaux ne agrandissement"
       .org text: "R02 et R03 incluent une PREMISSE type_travaux ne 'agrandissement'"
       CONDITION: type_travaux absent from CONDITION

PHASE 3 — Pitfalls moteur
  agent-acoustique/R02-isolement-aerien :
    🔴 PREMISSES-PERL-EXPR  : "defined $e->get('type_emission')" — inert (ENG-047)
  agent-accessibilite-pmr/R08-publication-verdict-access :
    🔴 FILTRE-NOT-STRING    : filtre: is a YAML sequence, not a Perl string
    🟠 FMATCH-VALUE-UNSUPPORTED : fmatch(slot => 'type_element', value => $t)

PHASE 4 — CHERCHER/EFFET coherence
  (none found)

──────────────────────────────────────────────
Summary: 7 findings (2 🔴  2 🟠  1 ⚠️  2 📝)
  🔴 2 critical  — fix before running chorus-check
  🟠 2 significant — review recommended
  ⚠️ 1 warning   — human decision required
  📝 2 info      — informational
  W-EXT-REF-ERROR: <N>  (ENG-124 — références hors corpus introuvables)
  W-EXT-REF-WARN:  <N>  (ENG-124 — références non tracées au Catalogue)
  W-EXT-REF-AUTH:  <N>  (ENG-124 — documents non endossés par l'autorité corpus)

Report: workspace/reports/audit-rules-001.md  (--report flag)
```

### Report file (`--report`)

Markdown file `$SANDBOX/workspace/reports/audit-rules-<NNN>.md` containing:
- Full console output above
- For each finding: the matched `.org` text and the actual YAML snippet side by side
- For Phase 3 `--fix` corrections: before/after diff per rule

---

## Gate status file — `.audit-rules-status`

> **ENG-068 / ENG-057:** `chorus-check` Phase 1.5 no longer re-runs the 14 pitfall
> scans itself — it verifies this file instead. `chorus-audit-rules` **must** write it
> at the end of every run.

After producing the console summary (and report file if `--report`), always write:

```bash
# Format: <ISO-8601-timestamp> kb=<first-8-chars-of-kb-hash> red=<N> orange=<N>
# N = count of 🔴 / 🟠 findings from Phase 3 (ENG-068 gate uses red= only)
TIMESTAMP=$(date -Iseconds)
KB_PREFIX=$(head -1 $SANDBOX/agent/.kb-hash 2>/dev/null | cut -c1-8 || echo "none")
RED_COUNT=$(grep -c "^🔴" /tmp/audit-rules-findings 2>/dev/null || echo "0")
ORANGE_COUNT=$(grep -c "^🟠" /tmp/audit-rules-findings 2>/dev/null || echo "0")
echo "$TIMESTAMP kb=$KB_PREFIX red=$RED_COUNT orange=$ORANGE_COUNT" \
  > $SANDBOX/agent/.audit-rules-status
```

> **Implementation note for ECA:** collect the 🔴/🟠 findings during Phases 1–4
> (accumulate counts in working variables `$red_count` and `$orange_count`), then
> write the status file verbatim at the end. Do not compute counts by grep-ing a
> temporary file — derive them from the console summary directly.

**`.audit-rules-status` conventions:**
- Always written, even when `red=0` (clean run writes `red=0 orange=0`)
- Always written **last** — after report file if `--report` was requested
- **Never committed** (transient gate marker — add to `.gitignore` alongside `.kb-hash`)
- Invalidated automatically: `chorus-feed` deletes `agent/.kb-hash` → stale check
  in `chorus-check` detects mismatch → gates will block → user re-runs audit

---

## Pitfall checklist integration

> This skill's Phase 3 overlaps partially with `chorus-kb-maintenance`.
> When both are run on the same sandbox, findings may duplicate.
> Recommended workflow:
> 1. `chorus-audit-rules` first (pre-run, definition conformance) — writes `.audit-rules-status`
> 2. `chorus-check --all` (run, verdict quality) — reads `.audit-rules-status` gate
> 3. `chorus-kb-maintenance` (post-run, structural drift)
