# Skill — chorus-audit-import

> Trigger: `chorus-audit-import <sandbox-name> <project.json> [--patch] [--source <file.md>] [--kb]`
> Agent: `code`
>
> `<sandbox-name>`   : sandbox whose KB was used to produce the JSON
> `<project.json>`    : imported project JSON (result of `chorus-import-project`)
>                      Accepted as relative path inside the sandbox or absolute path.
> `--patch`          : apply ✅ comblable corrections directly into the JSON file
> `--source <file>`  : add an extra source document to search (beyond `_import.source`)
> `--kb`             : also cross-check slot values against active YAML rules (KB coherence)
>
> **Purpose:** audit the quality of a `chorus-import-project` output before running
> `chorus-check`. For each gap or flag in the JSON (`_incomplet`, `_a_confirmer`,
> missing Frame types), determine whether the information is available in the source
> document, structurally absent, or requires extraction of additional pages/files.
>
> ⛔ **Every invocation — with or without `--patch` — writes/updates the `_audit`
> block in `<project.json>` (Phase 3.5), unconditionally, even with all-zero counts.**
> The webapp reads only this JSON block (never `audit-import-NNN.md`) to render the
> audit badge and patch button — an audit without this block is invisible to the
> webapp regardless of how thorough the `.md` report is.
>
> Pipeline position:
> ```
> chorus-import-project → [chorus-audit-import] → (corrections) → chorus-check
> ```
>
> Prerequisites: `chorus-import-project` must have been run — a `<project.json>` with
> `_import` metadata block must exist.


## Phase 0 — Load Inputs

### 0.1 Resolve paths

```
SANDBOX = $SANDBOXES/<sandbox-name>/
JSON    = resolve <project.json> against SANDBOX if not absolute
```

Read `$SANDBOX/agent/chorus/index.org` → namespace, agent slugs, pipeline order.

### 0.2 Read the project JSON

Read `<project.json>` and extract:

| Field | Purpose |
|---|---|
| `_import.source` | Source document(s) used during import |
| `_import.gaps` | Slots explicitly flagged as absent |
| `_import.a_confirmer` | Mappings flagged as uncertain |
| `_import.hors_perimetre` | Items explicitly excluded during import |
| `_import.couverture_kb` | Import-time coverage indicator |
| Elements with `_incomplet: 1` | Frames with missing mandatory slots |
| Elements with `_a_confirmer: 1` | Frames with uncertain slot values |

Build two working lists:
- **GAP_LIST** : `{element_id, slot, reason}` — from `_import.gaps` + `_incomplet` flags
- **CONFIRM_LIST** : `{element_id, slot, current_value, note}` — from `_import.a_confirmer` + `_a_confirmer` flags

### 0.3 Collect source documents

```
sources = [_import.source]          # from JSON metadata
if --source <file> provided:
    sources.append(<file>)          # extra source

for each s in sources:
    Read s (full text) → store in SOURCE_TEXTS[s]
```

Print: `[audit] Sources loaded: <list of files>`
Print: `[audit] GAP_LIST: <N> entries — CONFIRM_LIST: <M> entries`


## Phase 1 — KB Frame Type Coverage

Identify which `type_element` values the KB supports vs. which are present in the JSON.

### 1.1 Expected Frame types (from KB)

**ENG-088 — via MCP (remplace la lecture de N `<slug>.org`) :**

```
# 1 appel MCP par agent (ou 1 appel chorus_slot_registry pour tous les agents)
# Header ENG-097 : X-Chorus-Client: eca-skill-chorus-audit-import
KB_TYPES = set()
for each agent_slug in agent_slugs:
    kb_data = chorus_kb_agent_slots(sandbox, agent=agent_slug)
    KB_TYPES.update(kb_data.type_elements)

# Fallback si MCP indisponible : lire les .org directement
# for each agent slug, read $SANDBOX/agent/chorus/<slug>.org → section Catalogue des Frames
```

Résultat : `KB_TYPES` = ensemble de tous les `type_element` déclarés dans la KB.

### 1.2 Present Frame types (from JSON)

```
JSON_TYPES = set(element["type_element"] for element in json["elements"])
```

### 1.3 Missing Frame types

```
MISSING_TYPES = KB_TYPES - JSON_TYPES
```

For each `type_element` in MISSING_TYPES:
- Search SOURCE_TEXTS for any mention of domain terms associated with that type
  (use KB ontology vocabulary from `<slug>.org` — section `Ontologie`)
- Classify:
  - **🚫 Frame manquante** if mentions found in the source → type present but not imported
  - **❌ Hors périmètre** if no mention found → source document does not cover this type


## Phase 2 — Slot-by-Slot Source Scan

For each entry in GAP_LIST `{element_id, slot, reason}`:

### 2.1 Build search terms

**ENG-088 — via MCP :**

```
# Charger le dictionnaire de slots via MCP (remplace eca__read_file(<slug>.org))
kb_data = chorus_kb_agent_slots(sandbox, agent=slug)
slot_info = kb_data.slots.get(slot_name, {})
  → slot_label   = slot_name  (nom canonique)
  → slot_type    = slot_info.type        # float / enum / bool / int / string
  → slot_desc    = slot_info.description # contient labels alternatifs, unité
  → threshold    = slot_info.threshold   # seuil numérique si présent
```

Extraire du `slot_info.description` les termes de recherche (labels alternatifs, unité).
Fallback : si MCP indisponible, lire `$SANDBOX/agent/chorus/<slug>.org` § Dictionnaire des slots.

### 2.2 Search the source documents

For each source in SOURCE_TEXTS:
```
search_result = search(SOURCE_TEXTS[source], terms=[slot_label, *aliases])
```

Classify the result:

| Result | Class | Label |
|---|---|---|
| Value found, unambiguous | Comblable | ✅ |
| Mentioned but ambiguous / partial | Extraction partielle | ⚠️ |
| Not found in any source | Structurellement absent | ❌ |

**Special case — extraction partielle:** if the source document contains page headers
indicating it covers only a subset of the original PDF (e.g. `PAGE 17 / 27` in a
2-page extracted file), flag ALL absent slots as ⚠️ Extraction partielle rather than
❌, and note the unextracted page range.

### 2.2.5 — Free-text detection (ENG-121)

> **Gate:** Only applies to slots initially classified `❌ Structurellement absent` in §2.2.
> Purpose: catch values present as free text in the source document that were not extracted
> as structured fields by `chorus-import-project`. These are reclassified `🔄 Mapping (texte libre)`
> rather than `❌` — the product is not necessarily deficient; extraction was incomplete.

For each `❌` entry, attempt free-text detection in the source document using three heuristics:

**H1 — Number + unit heuristic (quantitative slots):**
Search within a window of ≤ 15 words around the component name (or its `_labels` synonym)
for a numeric value + a known unit associated with the slot (from `slot_info.description`
or the sandbox thesaurus). Both number AND unit/context must be present.
- Example: `sel_bits` → look for `"128"` + `"bit"` + `"salt"` near the component name.
- Reject false positives: a bare number without unit/context does NOT trigger reclassification.

**H2 — Component description/comments field:**
If the source is a CBOM (CycloneDX), check the component's `description`, `externalReferences`,
`evidence`, or `notes` fields for a value matching the slot semantics.

**H3 — Thesaurus synonyms:**
If the sandbox has a thesaurus (`agent/thesaurus/global.org`), replace `slot_label` with
each known alias and repeat the search. Use `chorus_kb_aliases(sandbox, term=slot_label)` via MCP.

**Classification result:**
- At least one heuristic fires with number+unit+context → reclassify as **`🔄 Mapping (texte libre)`**
  with note: `"Valeur présente en texte libre dans la source — extraction manuelle requise. Slot: <slot_name>, Texte trouvé: <extrait>"`
- No heuristic fires → keep classification `❌ Structurellement absent`

> ⚠️ **Without `--source`:** if no source document is provided, skip step 2.2.5 entirely —
> never apply free-text detection without a source file. Behaviour unchanged from pre-ENG-121.

### 2.3 Confirm-list review

For each entry in CONFIRM_LIST `{element_id, slot, current_value, note}`:

Search SOURCE_TEXTS for the actual value used in the document:
- If the source confirms the current mapping → class **✅ Mapping confirmé**
- If the source uses a different term that maps to a different KB value → class **🔄 Mapping à corriger**
- If the source is silent on the point → class **⚠️ Non vérifiable dans le document**

### 2.4 --kb flag (optional)

If `--kb` is active, for each slot value found:
- Read the corresponding `$SANDBOX/rules/<slug>/R*.yml` files
- Check that the value is within the allowed domain declared in the YAML (`filtre`, `attribut`)
- Flag any mismatch as **🔴 Incohérence KB**


## Phase 2.5 — Mistyping Detection (C5)

> Detect elements whose `type_element` as assigned at import time likely conflicts
> with their actual nature as described in the source document.
> **Never auto-corrects** — produces a `🏷️ Mistyping suspecté` entry for engineer review only.

For each element `e` in the project JSON :

1. Build a **description text** : `e._labels.type_element` (source term) + any `_note`
   field on the element.
2. Build the **keyword fingerprint** for `e.type_element` via MCP :
   ```
   # ENG-088 — remplace lecture <slug>.org § ** Aliases + Catalogue des Frames
   alias_hit = chorus_kb_aliases(sandbox, agent=slug, term=e._labels.type_element)
   # alias_hit.all_types = types potentiels (fingerprint multi-types)
   # Fallback : si not found, utiliser les type_elements voisins de kb_data.frames
   kb_data = chorus_kb_agent_slots(sandbox, agent=slug)
   # kb_data.frames[e.type_element].required = slots caractéristiques du type
   ```
3. Load keyword fingerprints for all **other** `type_element` values via `chorus_kb_agent_slots`
   (déjà chargé en Phase 1.1 — réutiliser le résultat mis en cache).
4. If the description contains keywords from another type's fingerprint that are
   **absent** from the assigned type's fingerprint → record:
   ```
   MISTYPING_LIST.append({
     id:            e.id,
     assigned_type: e.type_element,
     candidate:     <type whose keywords matched>,
     evidence:      <keyword(s) found>,
     confidence:    "likely"    # exclusive keyword (not shared with assigned type)
                  | "possible"  # shared keyword, more characteristic of candidate
   })
   ```

> ⚠️ Heuristic only. Never report when description matches both types equally well —
> silence is preferable to a false positive. Only report when evidence clearly points
> away from the assigned type.

Build `MISTYPING_LIST` → used in Phase 3 Mistyping section and Phase 3.5 `_audit`.


## Phase 2.6 — Per-element Frame slot requirements (C6)

> For each element, list slots required by its Frame target that are absent from
> the project JSON, with the default value used (if any) and a "hypothèse" flag.
> This surfaces the data that triggers ⚠️ in `chorus-complete-report` Phase C1.5.

For each element `e` in the project JSON :

1. Lire la définition du Frame pour `e.type_element` via MCP :
   ```
   # ENG-088 — remplace lecture <slug>.org § Catalogue des Frames
   # kb_data chargé en Phase 1.1 et mis en cache — pas de nouvel appel MCP ici
   frame_def = kb_data_cache[slug].frames.get(e.type_element, {})
   required_slots = frame_def.get("required", [])
   # Fallback : si MCP indisponible, lire $SANDBOX/agent/chorus/<slug>.org
   ```
2. For each required slot `s`:
   - If `e[s]` is present and not `_a_confirmer` → skip.
   - If `e[s]` is absent → record `{id, slot, reason: "absent", default_used: null}`.
   - If `e[s]` is present but `e._note` or the import alignment file marks it
     "hypothèse", "inféré", "par défaut", or "assumed" → record
     `{id, slot, reason: "hypothèse", default_used: e[s]}`.
3. Build `HYPOTHESIS_LIST` → used in Phase 3 gap analysis column and Phase 3.5.

> This phase reads the consolidated alignment file
> (`$SANDBOX/agent/.import-alignment-<NNN>.org`) produced by `chorus-import-project`
> Phase 3, if present, to determine which values were marked as hypotheses during import.
> If the file is absent (standalone audit), derive from `_note` fields only.


## Phase 3 — Gap Classification Table

Assemble the full audit report. Produce one row per gap/confirm entry.

### Classification legend

| Class | Symbol | Meaning | Action |
|---|---|---|---|
| Comblable | ✅ | Value found in source — can be injected | Patch JSON |
| Extraction partielle | ⚠️ | Source is incomplete (pages/files missing) | Extract missing pages |
| Structurellement absent | ❌ | Document does not contain this information | Manual entry or out-of-scope |
| Mapping à confirmer | 🔄 | Uncertain mapping from import | Engineer decision required |
| Mapping (texte libre) | 🔄 | Value present as free text in source — structured extraction failed (ENG-121) | Manual extraction required |
| Frame manquante | 🚫 | Frame type documented in source but not imported | Create Frame / re-import |
| Incohérence KB | 🔴 | Value outside KB-allowed domain | Correct value or enrich KB |
| Mistyping suspecté | 🏷️ | `type_element` assigned likely wrong — description keywords point to a different type | Retype element (or re-import with corrected thesaurus mapping) |

### Output format

```markdown
## Audit — <project.json> vs <sandbox-name> KB
Date: <YYYY-MM-DD>
Source(s): <list>
Import coverage: <couverture_kb from JSON>

### Gap analysis

| Element | Slot | Class | Found value / Note | Hypothèse / défaut | Action |
|---|---|---|---|---|---|
| BAT-A | nb_niveaux | ❌ | Not mentioned in §5.1 (families only) | — | Manual entry |
| EL-01 | exposant_public | ✅ | 65537 — RFC 8017 §A.1.1 default | hypothèse | Confirm with project |
| FAC-3B-bois | C_plus_D_m | ⚠️ | §5.4.1.1: 130 cm = regulatory minimum, not measured | — | Extract full PDF |
| FAC-3B-bois | jonction_plancher_conforme | ⚠️ | IT249 slots absent — source covers pages 17-18 only | — | Extract pages 1-16 |
| ... | | | | | |

> **Colonne « Hypothèse / défaut » :** renseignée depuis `HYPOTHESIS_LIST` (Phase 2.6).
> Les lignes marquées `hypothèse` déclencheront la classe ⚠️ dans
> `chorus-complete-report` Phase C1.5. Les lignes sans hypothèse restent `—`.

### Mapping review

| Element | Slot | Current value | Source term | Class | Action |
|---|---|---|---|---|---|
| FAC-3B-bois | classement_europeen_facade | D-s3-d0 | "D-S2-d0" (§5.3.1) | 🔄 | Confirm: D-S2,d0 = regulatory minimum ≠ product classification |
| ... | | | | | |

### Mistyping suspects

> Generated from `MISTYPING_LIST` (Phase 2.5). Empty section → no mistyping detected.

| Element | type_element assigné | Candidat suggéré | Évidence | Confiance | Action |
|---|---|---|---|---|---|
| <id> | <type_assigné> | <candidat> | `"<keyword>"` exclusif au candidat | likely / possible | Retype + re-import si confirmé |
| ... | | | | | |

### Missing Frame types

| type_element | Source evidence | Class | Action |
|---|---|---|---|
| paroi_enveloppe_logement | §5.2.1: "EI30 à l'exclusion des façades" | 🚫 | Create Frame manually |
| escalier | Not mentioned | ❌ | Out of scope for this document |
| ... | | | |

### Priority actions

1. [⚠️] Extract missing PDF pages (pages 1–16) → re-run `chorus-import-project` for classification slots
2. [🚫] Add `paroi_enveloppe_logement` Frame manually to JSON (value: EI30, families 2 & 3)
3. [🔄] Confirm `classement_europeen_facade` mapping with engineer
4. [🏷️] Review mistyping suspects above — retype + re-import if confirmed
5. [❌] Accept as out-of-scope: escalier, paroi_separative, bloc_porte_paliere, cellier_cave

### Summary

| Class | Count |
|---|---|
| ✅ Comblable | N |
| ⚠️ Extraction partielle | N |
| ❌ Structurellement absent | N |
| 🔄 Mapping à confirmer | N |
| 🔄 Mapping (texte libre) | N |
| 🚫 Frame manquante | N |
| 🔴 Incohérence KB | N |
| 🏷️ Mistyping suspecté | N |
| ⚠️ Hypothèse / défaut utilisé | N |

Estimated coverage after corrections: <X>%
```

Write report to: `$WORKSPACE/audit-import-<NNN>.md` (`$WORKSPACE` =
`$SANDBOX/workspace/`, created if absent).
Print: `[audit] Report written → workspace/audit-import-<NNN>.md`


## Phase 3.5 — Write `_audit` metadata into the JSON (ALWAYS — never conditional on `--patch`)

> ⛔ **NON-OPTIONAL, unconditional.** This phase runs at the end of **every**
> `chorus-audit-import` invocation — with or without `--patch`, whether called
> standalone or chained automatically after `chorus-import-project`. The webapp
> (`chorus/scanner.js`) reads **only** `project.json._audit` to render the audit
> badge and the patch button — it never parses `audit-import-NNN.md`. **A report
> without this JSON block is invisible to the webapp**, even though the audit was
> genuinely performed. Skipping this step is the single most common cause of
> "I ran the audit but the webapp shows nothing" incidents.

From the Phase 3 classification counts (regardless of whether this is a first run
or a re-run over an existing `_audit` block), write/update the top-level `_audit`
block in `<project.json>`:

```json
"_audit": {
  "run":               true,
  "date":              "YYYY-MM-DD",
  "report":            "workspace/<...>/audit-import-NNN.md",
  "gaps_comblables":   N,
  "gaps_comblables_detail": [
    {
      "element":       "<element_id>",
      "slot":          "<slot_name> (Frame <frame_type_if_new>)",
      "valeur":        "<valeur extractible du document source>",
      "justification": "<pourquoi/où cette valeur a été trouvée dans la source>"
    }
  ],
  "gaps_partiels":     N,
  "gaps_absents":      N,
  "gaps_mapping":      N,
  "free_text_detected": N,
  "frames_manquantes": N,
  "mistyping_suspects": N,
  "hypothesis_count":  N,
  "patch_applied":     false
}
```

Field source (from Phase 3 classification table):
- `gaps_comblables`   = count of ✅ Comblable entries
- `gaps_comblables_detail` = **one array entry per ✅ Comblable row** from the Phase 3
  classification table — `element` (element_id), `slot` (slot name, with the target
  Frame type in parentheses when the correction requires creating a new Frame rather
  than filling an existing slot), `valeur` (the extractable value, as found in source),
  `justification` (short explanation of where/how the value was found). This array is
  what lets the webapp (`chorus-web.js`) render a per-project explanatory text next to
  the `✅ Patch (N)` button instead of a bare count — **always populate it**, even when
  `gaps_comblables` is 0 (empty array in that case). Never omit this field: a
  `gaps_comblables > 0` with no matching `gaps_comblables_detail` entries is the single
  most common cause of "the Patch button has no explanation" incidents.
- `gaps_partiels`     = count of ⚠️ Extraction partielle entries
- `gaps_absents`      = count of ❌ Structurellement absent entries (after ENG-121 reclassification)
- `free_text_detected` = count of 🔄 Mapping (texte libre) entries (ENG-121 — slots reclassified
                         from ❌ after free-text heuristic fired). 0 if `--source` absent.
- `gaps_mapping`      = count of 🔄 Mapping à confirmer entries **+** 🔄 Mapping (texte libre) **+** 🔴 Incohérence KB /
                        décision de périmètre entries not yet resolved (any residual
                        gap requiring an engineer decision, not mechanically patchable)
- `frames_manquantes` = count of 🚫 Frame manquante entries
- `mistyping_suspects`= count of 🏷️ Mistyping suspecté entries from Phase 2.5
                        (`MISTYPING_LIST`). 0 if no mistyping detected.
- `hypothesis_count`  = count of elements from Phase 2.6 (`HYPOTHESIS_LIST`) carrying
                        at least one slot marked "hypothèse" or "default" — these will
                        trigger class ⚠️ in `chorus-complete-report` Phase C1.5.
- `patch_applied`     = `false` on a report-only run (Phase 4 not executed).
  Only Phase 4.3 (actual `--patch` application) may set this to `true`.

**Rule:** this block must be written even when every count is zero (clean audit,
nothing to report) — an all-zero `_audit` block is what makes the webapp show
"✅ Audité · aucun gap actionnable" instead of nothing at all.

Write the `_audit` block into `<project.json>` using **MCP-first** (ENG-102):

```
chorus_audit_block_write(sandbox, entity, project_slug, audit_block)
  # Header: X-Chorus-Client: eca-skill-chorus-audit-import
  # atomic — write is POSIX-atomic (tmp → fsync → rename), no partial-write risk
  # Fallback: eca__edit_file on <project.json> if MCP unavailable
```

Where `entity` is the workspace subdirectory name (e.g. `KERNEACH`) and `project_slug`
is the numeric/slug portion of the filename (e.g. `1793620928162`).
The tool resolves `workspace/<entity>/project-import-<slug>.json` automatically.
Only the `_audit` key changes — all `elements` stay untouched.
Print: `[audit] _audit metadata written → <project.json>`


## Phase 4 — Patch Mode (--patch)

Only if `--patch` flag is active.

### 4.1 Collect patchable entries

From Phase 2, collect all entries classified ✅ (value found unambiguously in source).

For each patchable entry:
- Extract the exact value from the source text
- Map it to the correct KB slot type (integer, float, string, boolean)
- Prepare a JSON patch operation: `{element_id, slot, old_value: null, new_value: <value>}`

### 4.2 Confirm before applying

Print a summary of all patches:
```
[audit --patch] Ready to apply N corrections to <project.json>:
  BAT-A.nb_niveaux          : null → 4
  FAC-3B-bois.has_ouvertures: null → true
  ...
Apply? [yes / abort]
```

**Mode autonome (`--autonomous` ou contexte webapp) :** ne jamais appeler `eca__ask_user`.
Appliquer toutes les corrections ✅ silencieusement, logger la liste en sortie, continuer.
⛔ `--autonomous` est activé automatiquement quand le terminal est ouvert depuis la webapp
(directive `SKILL_CRITICAL_RULES` injectée par `terminal.js`).

**Mode interactif (défaut) :** demander confirmation via `eca__ask_user` avant d'écrire.

### 4.3 Apply patches

For each confirmed patch:
- Update the JSON element in place
- Remove `_incomplet: 1` flag if all mandatory slots are now filled
- Add `_patched_by: "chorus-audit-import"` and `_patched_date: "<YYYY-MM-DD>"` to the element

After applying all patches, **update the `_audit` block already written by
Phase 3.5** in the same JSON (never write it from scratch here — Phase 3.5 is
unconditional and has already run earlier in this same invocation):

```json
"_audit": {
  ...existing fields...,
  "gaps_comblables_detail":  [],
  "patch_applied":          true,
  "patches_applied":        N,
  "gaps_comblables_applied": N,
  "patch_date":             "YYYY-MM-DD"
}
```

Field rules:
- `patch_applied` **must be a boolean `true`** — the webapp scanner reads this field to update the badge state.
- `patches_applied` and `gaps_comblables_applied` are informational integer counts (same value N).
- `patch_date` is the date of this `--patch` run (not the original audit date).
- `gaps_comblables_detail` **must be cleared to `[]`** once all its entries have been
  applied — the entries it previously listed are no longer pending corrections, they
  are now part of the patched `elements`. If a future re-audit finds new comblable gaps,
  Phase 3.5 repopulates this array from scratch on that later run.
- All other existing `_audit` fields are **preserved unchanged** — never overwrite the original audit metadata.

Write the patched JSON back to `<project.json>` (overwrite).
Print: `[audit --patch] <N> corrections applied → <project.json>`

### 4.4 Update audit report

Add a `### Patches applied` section to the report listing all changes made.


## Output files

| File | Description |
|---|---|
| `$WORKSPACE/audit-import-<NNN>.md` | Full audit report (always produced) |
| `<project.json>` | `_audit` block written/updated (ALWAYS — see Phase 3.5, every run, even all-zero counts, even without `--patch`); `elements` additionally patched only with `--patch` after confirmation |

> **NNN** is a zero-padded 3-digit counter matching the source JSON number
> (e.g. `project-ZAC-Ferney-001.json` → `audit-import-001.md`).
> If the JSON filename contains no number, use the next available counter in
> `workspace/` (`$WORKSPACE`).

## Usage examples

```bash
# Basic audit — report only
chorus-audit-import test-04 projects/project-ZAC-Ferney—Lot-B32—Sortie-sécurité-incendie-1.json

# Audit with KB coherence check
chorus-audit-import test-04 projects/project-ZAC-Ferney—Lot-B32—Sortie-sécurité-incendie-1.json --kb

# Audit + apply comblable corrections
chorus-audit-import test-04 projects/project-ZAC-Ferney—Lot-B32—Sortie-sécurité-incendie-1.json --patch

# Audit with an additional source document
chorus-audit-import test-04 projects/project-ZAC-Ferney—Lot-B32—Sortie-sécurité-incendie-1.json \
  --source projects/004b-sortie-securite-incendie-1-pages1-16-vision.md
```
