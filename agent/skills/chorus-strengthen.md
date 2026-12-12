# Skill — chorus-strengthen

> Trigger: `chorus-strengthen <sandbox-name>`
> Agent: `architect`
>
> `<sandbox-name>`: sandbox with a KB, YAML rules, and a coverage suite (`project-*.json`)
>
> **Single responsibility: identify rule gaps and produce an enrichment roadmap.**
> This skill runs the full project suite, analyses every discordance and unprocessed
> element, produces a structured gap report, and recommends the enrichment corpus
> to pass to `chorus-feed --enrich`.
>
> It does NOT modify any KB, YAML, or Perl file — it only reads and reports.
>
> Prerequisites:
> - `chorus-feed <sandbox-name>` must have been run (KB + YAML present)
> - `chorus-check <sandbox-name> <any-project>` must have been run at least once (infra present)
> - At least one `project-*.json` file must exist in `$SANDBOX/`
>   (ideally the full batch from `chorus-create-project <sandbox-name> --batch`)

---

## Phase 0-bis — Task planning + checkpoint detection

> **Run this before Phase 0.** Two steps : checkpoint detection first, then task planning.

### Step 0-bis.1 — Checkpoint detection (resume guard)

**Before planning tasks**, check whether a previous session was interrupted mid-serialization:

```bash
ls $SANDBOX/.strengthen-checkpoint.json
```

| Result | Action |
|---|---|
| **Absent** | Proceed to task planning normally — fresh run. |
| **Present** | Display the checkpoint summary (see below), then ask the operator. |

If the checkpoint file is present, read it and check the `checkpoint_validated` field:

**Case A — `checkpoint_validated: false`** (session expired during or before Phase 4-checkpoint)

```
⚠️  Interrupted strengthen session detected — $SANDBOX/.strengthen-checkpoint.json

  Sandbox   : <sandbox>
  Started   : <timestamp>
  Gaps      : <total_gaps> gap(s) classified (Bucket B: N · C: N · A: N)
  Status    : Session expired before or during hypothesis validation (Phase 4-checkpoint).
              Gap data is intact — validation was not completed.

  Options:
    [default] Resume  — re-display gaps and re-run Phase 4-checkpoint → Phase 4.5
    Restart   — delete checkpoint and run from Phase 0 (full re-analysis)
```

Call `eca__ask_user` with options `["Reprendre depuis Phase 4-checkpoint", "Recommencer depuis Phase 0"]`.
> ⚠️ Sub-agent context: if `AUTONOMOUS_MODE = true`, skip this call and apply default (Resume). See ADR-017.

- **Reprendre** → read the checkpoint JSON into memory as the `gaps[]` array and all
  metadata fields, re-display the Phase 4 gap report, then proceed to Phase 4-checkpoint
  (skip task planning's Phase 0–4 tasks, add tasks:
  `{ subject: "Phase 4-checkpoint (reprise)" }` and `{ subject: "Phase 4.5 — Serialize JSON (reprise)" }`).
- **Recommencer** → delete `.strengthen-checkpoint.json`, proceed to task planning below.

**Case B — `checkpoint_validated: true`** (session expired during Phase 4.5 serialization)

```
⚠️  Interrupted strengthen session detected — $SANDBOX/.strengthen-checkpoint.json

  Sandbox   : <sandbox>
  Started   : <timestamp>
  Gaps      : <total_gaps> gap(s) classified (Bucket B: N · C: N · A: N)
  Status    : Session expired during Phase 4.5 serialization.
              Hypotheses were validated — only serialization is pending.

  Options:
    [default] Resume  — skip Phases 0–4, serialize directly from checkpoint → Phase 4.5
    Restart   — delete checkpoint and run from Phase 0 (full re-analysis)
```

Call `eca__ask_user` with options `["Reprendre depuis Phase 4.5", "Recommencer depuis Phase 0"]`.
> ⚠️ Sub-agent context: if `AUTONOMOUS_MODE = true`, skip this call and apply default (Resume). See ADR-017.

- **Reprendre** → read the checkpoint JSON into memory as the `gaps[]` array and all
  metadata fields, then jump directly to Phase 4.5 (skip task planning's Phase 0–4 tasks,
  add only `{ subject: "Phase 4.5 — Serialize JSON (reprise)" }` to the task list).
- **Recommencer** → delete `.strengthen-checkpoint.json`, proceed to task planning below.

### Step 0-bis.2 — Task planning

Call `eca__task` once to plan the full session.
This gives the webapp terminal a live checklist (☐⏳☑) updated as phases progress.

```
eca__task(op="plan", tasks=[
  { subject: "Phase 0 — Sandbox inventory",       description: "Verify run.pl, .kb-hash, project-*.json" },
  { subject: "Phase 1 — Suite results",            description: "Cache hit (1.1) or chorus-check --all (1.2)" },
  { subject: "Phase 2 — Classify discordances",    description: "Gap type per discordant element" },
  { subject: "Phase 3 — Read KB sections",         description: "Agent org files for implicated rules" },
  { subject: "Phase 4 — Gap report",               description: "Produce structured text report" },
  { subject: "Phase 4.5-pre — Write checkpoint",   description: "Write .strengthen-checkpoint.json (resume guard — avant validation)" },
  { subject: "Phase 4-checkpoint",                 description: "Interactive hypothesis validation" },
  { subject: "Phase 4.5 — Serialize JSON",         description: "Write .last-strengthen-report.json" },
  { subject: "Phase 5 — Enrichment roadmap",       description: "Bucket A/B/C + corpus-correctif" },
])
```

Then call `eca__task(op="start", ids=[<phase-0-id>])` immediately and proceed.
At the start of each subsequent phase, call `eca__task(op="start", ids=[<id>])` and
`eca__task(op="complete", ids=[<id>])` when done.

---

## Phase 0 — Sandbox inventory

**Coverage state (WEB-039 — optionnel, non-bloquant) :**
```
# X-Chorus-Client: eca-skill-chorus-strengthen
cov = chorus_coverage_report(sandbox)
# cov.deferred_c · cov.deferred_s · cov.coverage_pct · cov.sp1
# → inclure dans l'en-tête du gap report (Phase 4) : "KB : <pct>% · Deferred-S=<n>"
# Fallback si NOT_FOUND : continuer sans ces stats
```

Read the directory tree $SANDBOX/ (max_depth=3) to confirm:

- `$SANDBOX/run.pl` — infrastructure present
- `$SANDBOX/agent/.kb-hash` — hash present (infra is up to date)
- `$SANDBOX/project-*.json` — at least one project file

If the infrastructure is absent or the hash is missing → stop:
```
⛔ Infrastructure not generated yet.
   Run: chorus-check <sandbox-name> <any-project.json>
```

If no `project-*.json` → stop:
```
⛔ No coverage suite found in $SANDBOX/.
   Run: chorus-create-project <sandbox-name> --batch
```

---

## Phase 1 — Obtain full-suite results

### 1.1 — Check for a cached result (fast path)

**MCP-first (WEB-039) :**
```
# X-Chorus-Client: eca-skill-chorus-strengthen
run = chorus_run_report(sandbox)
# run.kb_hash · run.proj_hash → utiliser pour la comparaison de cache ci-dessous
# run.files[] · run.overall_discordances → données structurées si cache valide
# Si run.error=NOT_FOUND → go to 1.2 directement
```

Fallback / validation de cache (toujours nécessaire pour la comparaison de hash) :

```bash
cat $SANDBOX/.last-check-results.json   # absent → go to 1.2
(cd $SANDBOX/agent/chorus && sha256sum *.org)   # compute current KB hash (path-independent — see chorus-check.md § Phase 5.5)
sha256sum $SANDBOX/project-*.json       # compute current project-file hash
```

Compute a **composite cache key** covering BOTH KB org files AND project files:

```bash
# KB hash — read agent/.kb-hash VERBATIM (do NOT recompute with sha256sum | sha256sum —
# that produces a composite incompatible with the multiline format stored by chorus-check
# Phase 6-all.6; same issue as Phase 4.5 kb_hash — see fix note there).
kb_hash_current=$(cat $SANDBOX/agent/.kb-hash)

# Project-files hash — composite is fine here (both sides use sha256sum | sha256sum).
proj_hash_current=$(sha256sum $SANDBOX/project-*.json 2>/dev/null | awk '{print $1}' | sha256sum | awk '{print $1}')
```

**Comparison — first-token normalisation (mirrors `scanner.js § normalizeHash`):**

```bash
# Extract first whitespace-delimited token from each side before comparing.
# This is robust to path differences (absolute vs relative) in the multiline output.
kb_token_stored=$(awk 'NR==1{print $1}' <<< "$stored_kb_hash")
kb_token_current=$(awk 'NR==1{print $1}' <<< "$kb_hash_current")

# proj_hash: also normalise to first token — Phase 6.3 (single-project chorus-check)
# and Phase 6-all.6 (--all) both now produce hex-only, but normalise defensively.
proj_token_stored=$(awk '{print $1}' <<< "$stored_proj_hash")
proj_token_current=$(awk '{print $1}' <<< "$proj_hash_current")
```

Compare the **normalised tokens** against the fields in `.last-check-results.json`
(compare `kb_token_stored == kb_token_current` AND `proj_token_stored == proj_token_current` — never raw strings):

- **Both match** → KB has not changed AND no project file has been regenerated since
  the last `chorus-check --all`. Load the structured results directly from the file.
  **Skip Phase 1.2 entirely** — no sub-agent is spawned, no `perl run.pl` is run.
  Note in the gap report header: `Suite results: from cache (.last-check-results.json)`.

- **Either mismatches** (or file absent) → the cache is stale. Go to Phase 1.2.
  Common causes:
  - `kb_hash` mismatch → KB org enriched since last check
  - `proj_hash` mismatch → one or more `project-*.json` regenerated since last check
    (e.g., `chorus-create-project --strategy cross` fixed CO-PRESENCE catalog errors)

> ⚠️ **Design note — why the project-file hash matters:** the legacy cache key (KB hash
> only) produced a silent stale-cache bug: after regenerating a project file with
> `chorus-create-project` (which does NOT modify KB org files), `chorus-strengthen`
> would hit the cache, load discordance counts from BEFORE the regeneration, and
> produce a misleading gap report against already-fixed data. Adding `proj_hash` as
> a second cache key field closes this gap.
>
> **Context:** a project file was regenerated going from many discordances down to
> zero, but `.last-check-results.json` still showed the old count.
> The KB hash happened to mismatch (coincidental org change), forcing a re-run — but
> if the KB had been unchanged, the stale cache would have been used silently.

### 1.2 — Run the full suite (fallback)

Execute `chorus-check <sandbox-name> --all` (fast path — no infrastructure
regeneration, but spawns one sub-agent per `project-*.json`).

This produces the synthesis table with CONFORME / NON_CONFORME / Unproc / Disc
counts per project file, and writes a fresh `.last-check-results.json`.
Capture the full output.

---

Whether results come from cache (1.1) or a fresh run (1.2):

If **all files converge** (SOLVED, 0 discordances, 0 unprocessed) → report:

```
✅ Suite converged — no gaps detected.
   The KB covers all tested cases. No enrichment needed at this time.
```

> ⚠️ **Partial convergence warning:** this message is only reliable if a
> `project-stress-*.json` file also exists in `$SANDBOX/`. Without adversarial
> test cases (boundary values, missing mandatory slots, `_AFTER` propagation
> chains), the suite exercises nominal paths only — edge-case gaps remain
> invisible. If no stress file is present, append to the report:
> ```
> ⚠️ Convergence is partial — no chorus-stress suite found.
>    Run: chorus-stress <sandbox-name>  then re-run chorus-strengthen
>    for a complete picture.
> ```

and stop. No gap report is needed.

---

## Phase 2 — Classify discordances

### 2.0 — Uncertain-elements pre-filter (stress files only)

Before classifying any discordance, scan all `project-stress-*.json` files in `$SANDBOX/`
and build the **uncertain-elements exclusion set**:

```
uncertain_ids = Set()

for each project-stress-*.json in $SANDBOX/:
  for each element in elements[]:
    if element._expected_uncertain == true:
      uncertain_ids.add(element.id)
```

If `uncertain_ids` is non-empty, record the count for the gap report:
```
  N element(s) with _expected_uncertain=true — excluded from gap classification.
  See stress-manifest.org for manual review details.
```

**Any discordant element whose id is in `uncertain_ids` is excluded from the
classification below** — it does NOT count as a gap, is NOT listed in Phase 4,
and does NOT appear in the enrichment roadmap. It is reported separately in Phase 4
under a dedicated section (§ Uncertain stress results).

If no `project-stress-*.json` file exists → skip this step silently.

### 2.0-bis — Project-file bug pre-filter (C1–C8 detection)

> **Purpose:** some discordances originate from a bug in the project JSON itself
> (wrong slot, wrong id convention) rather than from a missing or incorrect KB rule.
> Classifying them as "rule gaps" would produce misleading gap reports and unnecessary
> KB modifications. This step detects and quarantines them **before** Phase 2.1.
>
> **Context:** an SFR-like element had `besoin_conformite: 1` in a project file →
> `toe-structure` fired on an SFR component → `introduction_ok: 0` → `verdict: FAILED`.
> `chorus-strengthen` would have misclassified this as "Rule too permissive" and
> proposed spurious YAML changes.
>
> **Context:** several discordances (component contamination, generic `-KO-\d+`
> sfr_element/component pairs not caught by a literal id match, a file-wide aggregate
> conflict, a grammar-only id misread as an overall-verdict assertion, component-
> as-dependency-target cases) went undetected by C1–C5 as originally scoped and had
> to be diagnosed manually against the live `run.pl` trace. See `chorus-create-
> project.md § C3 (widened)`, `§ C4 (Case C added)`, `§ C6`, `§ C7`, `§ C8` for the
> generalised detection logic now folded into those corrections.

For each discordant element, read its entry in its project JSON file and check:

| Pattern | Bug type | Signature |
|---|---|---|
| **C2** | `besoin_conformite` on non-ST/PP/TOE | Element has `besoin_conformite` in JSON AND `type_element` does NOT match `^(ST\|PP\|TOE)$` |
| **C3** | sfr_element paired with a KO component (any `-KO-<suffix>`, not just `-KO-R04`) | Element `type_element` matches `\.\d+\.\d+$` (sfr_element) AND **the run.pl trace explicitly shows the implicated slot was never written** for this element AND a sibling element shares the same parent component (`type_element` minus trailing `.\d+`) with `-KO-` in its own id. ⚠️ **Require explicit run.pl evidence** — do NOT apply C3 on structural reasoning alone (see caution below table) |
| **C4** | SAR `-KO-` with sar_component_declared=1, **or** a component declared only as a dependency TARGET with incomplete elements (Case C) | Element id contains `-KO-` AND `type_element` matches `^(ACO\|ADV\|AGD\|ALC\|ASE\|ATE\|AVA)_` AND run output shows `sar_component_declared: 1` — **or** `_note_calc` mentions "dependency target"/"Annex-C"/"so ... resolves" AND the component's own D/C/E elements are missing/incomplete |
| **C5** | conformance-ctrl driver on -OK- ST/PP/TOE | Element id contains `-OK-` AND `type_element` in `(ST, PP, TOE)` AND run output shows `pipeline_complete_ok: 1` on this frame |
| **C6** | duplicate `type_element` across an OK/KO Frame pair in the same file | Two or more elements share the exact same `type_element` value AND their ids carry mixed `-OK-`/`-KO-` polarity — any component-level aggregate rule matching elements by `type_element` regex will merge both, contaminating the OK Frame's verdict |
| **C7** | single element/component shared between two mutually exclusive file-level scenarios | A file-wide aggregate slot (`eal_package_complete`, `global_non_conformity_count`, or similar) is expected to resolve to two different values by two different ids in the same file, both depending on the same shared component/element instance |
| **C8** | grammar/syntax-only id's `expected` value conflated with the Frame's overall `verdict_of()` result | Element id contains `-GRAMMAR-`/`-SYNTAX-`/`-FORMAT-` AND `expected` assumes the Frame's overall verdict matches the named sub-check's own slot, without the file actually carrying a complete baseline/package for that Frame |

Build a **project-bug exclusion set** `project_bug_ids`:

```
project_bug_ids = {}   # id → { bug_type, project_file, fix_action }

for each discordant element:
    entry = read element from its project-*.json
    if C2 pattern matches:
        project_bug_ids[id] = {
          bug_type: "C2 — besoin_conformite on SFR/SAR frame",
          project_file: "<slug>.json",
          fix_action: "regenerate with ⟲ (chorus-create-project --strategy <slug> applies C2 automatically)"
        }
    elif C3 pattern matches: project_bug_ids[id] = { bug_type: "C3 — sfr_element paired with KO component (structural check, any -KO- suffix)", … }
    elif C4 pattern matches: project_bug_ids[id] = { bug_type: "C4 — SAR -KO- sar_component_declared=1, or dependency-target component incomplete (Case C)", … }
    elif C5 pattern matches: project_bug_ids[id] = { bug_type: "C5 — conformance-ctrl driver on -OK-", … }
    elif C6 pattern matches: project_bug_ids[id] = { bug_type: "C6 — duplicate type_element across OK/KO Frame pair", … }
    elif C7 pattern matches: project_bug_ids[id] = { bug_type: "C7 — shared component across mutually exclusive file-level scenarios", … }
    elif C8 pattern matches: project_bug_ids[id] = { bug_type: "C8 — grammar-only id conflated with overall verdict", … }
```

**Any element in `project_bug_ids` is excluded from Phase 2.1 classification** — it is
NOT a KB gap, NOT listed in Phase 4 gap report, and does NOT appear in the enrichment
roadmap. It is reported in Phase 4 under a dedicated section **§ Project-file bugs**.

If `project_bug_ids` is non-empty, record for the gap report:
```
  N element(s) identified as project-file bugs (Cx) — excluded from KB gap classification.
  Fix: click ⟲ on the affected test card(s) in the webapp Tests tab to regenerate.
```

> **Caution — false negatives:** this filter covers only the known mechanical patterns.
> A project-file bug that does not match any pattern will pass through to Phase 2.1
> and may be misclassified. If a Phase 2.1 hypothesis feels implausible (e.g. "a rule
> fires on a frame that should never be in scope"), always re-read the element's JSON
> entry to rule out a C-type bug first.
>
> **Caution — C3 false positives (R5):** C3 requires confirming that *no rule writes
> the implicated slot on this exact `type_element`*. This cannot be determined reliably
> by reading YAML files alone — the slot may be written conditionally, or only on a
> specific subtype. **Only apply C3 when the run.pl trace explicitly shows the slot
> was never written for this element** (e.g. `dependency_catalog_ok` absent from the
> element's frame dump). If the trace is unavailable or ambiguous, **do not quarantine**
> — let the element fall through to Phase 2.1. A false Phase 2.1 misclassification is
> recoverable; a false C3 quarantine silently removes a real gap from the roadmap.

### 2.1 — Gap classification

For each discordant element (expected ≠ actual) **not in `uncertain_ids`** and **not in
`project_bug_ids`**, classify into one of three gap types:

| Gap type | Pattern | Root cause |
|---|---|---|
| **Rule too strict** | Expected CONFORME → got NON_CONFORME | A rule rejects a valid case — threshold wrong, CONDITION too narrow, or edge case not covered |
| **Rule too permissive** | Expected NON_CONFORME → got CONFORME | No rule fires on this case — missing rule, threshold too high, or CONDITION excludes this type |
| **Rule permanently blocked** | Expected NON_CONFORME → got CONFORME — no rule fired | A sibling rule wrote the EXCEPTION guard slot first in an earlier cycle, permanently blocking the veto/override rule via Pattern 1 (`defined $f->{slot}`). The veto rule will never fire on this Frame regardless of subsequent cycles. |
| **Feed gap** | Element is `(unprocessed)` | Targeting slot not set by Feed for this element type — `besoin_<slug>` missing from `%SLOTS_REQUIS` or Feed logic |

> **Distinguishing "Rule too permissive" from "Rule permanently blocked":**
> Both produce `got CONFORME` when `NON_CONFORME` was expected. Diagnostic:
> - If no rule mentions this element in the pipeline output → could be either.
>   Check: did a sibling rule write the shared EXCEPTION guard slot for this Frame?
>   If yes → permanently blocked (fix: Pattern 2 on the veto rule).
>   If no → rule condition genuinely not met (fix: add/adjust rule or threshold).
> - `CONDITION` is **always transient**: if the rule's prerequisite slot was not yet
>   available, it retried every cycle. If it still didn't fire, the issue is that the
>   prerequisite was never set (Feed gap or missing rule upstream) — not a CONDITION bug.
> - `filtre` exclusion: if the veto rule uses `filtre` instead of `CONDITION` to test
>   for its prerequisite, the Frame is permanently out of scope. Check whether the
>   `filtre` expression references a slot that is computed by another rule (must be
>   in `CONDITION`, never in `filtre`).

For each element, identify:
- The element `id` and `type_element`
- The expected result — priority order:
  1. `expected_verdict` field in the project JSON (set by `chorus-create-project` — ENG-036;
     covers elements without `-OK-`/`-KO-` in the id: boundary BELOW/ABOVE, PROT/PD suffix, etc.)
  2. `_resultats_attendus` field in the JSON (legacy convention)
  3. ID naming convention: `-OK-` → CONFORME, `-KO-` → NON_CONFORME
- The actual result (from the pipeline output)
- The rule that fired (if any) — visible in the pipeline output as `raison_non_conformite`
- The project file it belongs to (`project-rules-iso`, `project-edges`, `project-cross`, `project-scale`)

> **Diagnostic method by suite type — run these checks BEFORE modifying any YAML:**
>
> | Suite in discordance | First diagnostic | Rationale |
> |---|---|---|
> | `edges` or `scale` | Run `chorus-markdown --report` on the source `.md` file(s) for the implicated threshold | A discordance concentrated on numeric thresholds may come from an OCR/vision extraction error in the `.md` — fixing the YAML would address a symptom, not the cause |
> | `cross` | Read `agent/chorus/index.org § Slot ownership` for the implicated slot | Cross discordances often trace to a "rule permanently blocked" pattern — a guard EXCEPTION was written too early by an upstream agent. The slot ownership table immediately identifies the responsible agent |
> | `iso` | The gap is most likely a genuine rule quality issue — proceed normally with Phase 3 |
>
> A discordance concentrated on a single suite type is a **diagnostic signal**: apply
> the above check before reading any rule file. If the check reveals an extraction
> error or a slot ownership conflict, fix at that level — do not modify the YAML rule.
  or from the absence of any firing rule
- The project file it belongs to (`project-rules-iso`, `project-edges`, etc.)

---

## Phase 3 — Read the relevant KB sections

For each gap identified in Phase 2, read only the sections of the relevant
agent KB that cover the implicated rule:

- `Règles` / `Rule catalog` section → rule intent, CONDITION, threshold
- `Helpers Perl` section → normative tables for the implicated slot
- `Contraintes & Pitfalls` section → known edge cases

> **Strict isolation:** read only `$SANDBOX/agent/chorus/<slug>.org`.
> Never read any file from another sandbox.

---

## Phase 4 — Produce the gap report

> **⚠️ Language rule — gap report:** all section headings, column labels, field names,
> hypotheses, and suggested fixes in this report must be written in the **corpus language**.
> → See canonical rule in `chorus-engine.md § Canonical Language Rule`.

Display a structured report:

```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  chorus-strengthen  <sandbox-name>
  <N> gap(s) detected across <M> project file(s)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

For each gap, one entry:

```
  ── Gap #N — <gap-type> ─────────────────────────────────────
  Element    : <id>  (<type_element>)  in <project-file>
  Expected   : <CONFORME|NON_CONFORME>
  Got        : <CONFORME|NON_CONFORME|unprocessed>
  Rule fired : <R0N-slug> — "<rule name>"  (or: none)
  Agent      : <agent-slug>

  Hypothesis : <concise description of the probable cause>
               e.g. "Threshold for slot 'hauteur_libre' is set to 2.50 m
                     in R02 but the corpus §4.2 states 2.40 m for class C."

  Corpus ref : §<N> — <section title> — <document>
               (or: unknown — needs manual verification)

  Suggested fix:
    → YAML: adjust CONDITION/threshold in <R0N-slug>.yml
    → OR: EXCEPTION Pattern 1→2: replace `EXCEPTION: defined $f->{slot}`
          with `EXCEPTION: '($f->{slot} // "") eq "<veto_value>"'`
          (use when a sibling rule fired first and permanently blocked this rule)
    → OR: filtre→CONDITION: move cross-rule slot tests from `filtre` to `CONDITION`
          (use when the Frame was permanently excluded but should have waited for
           another rule to set its prerequisite)
    → OR: add new rule R<NN>-<slug>.yml covering this case
    → OR: Feed: add 'besoin_<slug>' to %SLOTS_REQUIS for type <X>
```

After all gaps:

```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Summary by gap type
  Rule too strict       : N gap(s)  → thresholds or CONDITION to relax
  Rule too permissive   : N gap(s)  → missing rules or thresholds to tighten
  Rule perm. blocked    : N gap(s)  → EXCEPTION Pattern 1→2, or filtre→CONDITION
  Feed gap              : N gap(s)  → %SLOTS_REQUIS or Feed logic to extend
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

If `project_bug_ids` (from Phase 2.0-bis) is non-empty, append a dedicated section
**before** the Uncertain stress results section:

```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Project-file bugs — excluded from KB gap classification
  Fix: click ⟲ on the affected test card(s) in the webapp Tests tab
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

For each element in `project_bug_ids`:

```
  ── Project bug #N ──────────────────────────────────────────
  Element      : <id>  in <project_file>
  Bug type     : <C2 — besoin_conformite on SFR/SAR frame>
  Symptom      : Expected CONFORME → got FAILED
                 (toe-structure fired on SFR component due to besoin_conformite: 1)
  Fix          : ⟲ Régénérer — chorus-create-project --strategy <slug>
                 (Phase 5b C2 auto-correction removes besoin_conformite)
  NOT a KB gap : do not modify any YAML rule or org file for this element.
```

If `uncertain_ids` (from Phase 2.0) is non-empty, append a dedicated section:

```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Uncertain stress results — manual review required
  (excluded from gap classification above)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

For each element in `uncertain_ids` that produced a discordance:

```
  ── Uncertain #N ────────────────────────────────────────────────
  Element   : <id>  in <project-stress-file>
  Got       : <CONFORME|NON_CONFORME|unprocessed>
  Stress    : family=<family>  slot=<slot>  threshold=<value>
  Note      : <_stress_note content from the JSON>

  Action    : Manual review — compare pipeline result against corpus source.
              If result is wrong → treat as a real gap (classify above,
              add to enrichment roadmap).
              If result is correct → set _expected_uncertain=false and
              _resultats_attendus to the verified verdict in the JSON.
              Ref: stress-manifest.org § Uncertain expected results
```

---

## Phase 4.5-pre — Write resume checkpoint

> **Run IMMEDIATELY AFTER Phase 4 (gap report displayed), BEFORE Phase 4-checkpoint.**
> This is the anti-timeout safety net: `eca__ask_user` in the webapp terminal holds
> the SSE streaming connection open while waiting for operator input. If the operator
> takes more than ~60–90 s, the backend Java session may expire. By writing the
> checkpoint BEFORE the interactive prompt, the gap data is already on disk — Phase
> 0-bis can resume from Phase 4-checkpoint on the next run without repeating Phases 0–4.

Write `$SANDBOX/.strengthen-checkpoint.json` using `eca__write_file`:

```json
{
  "sandbox":              "<sandbox-name>",
  "started":              "<ISO 8601 — timestamp of the current strengthen run>",
  "status":               "pending_validation",
  "checkpoint_validated": false,
  "total_gaps":           N,
  "summary": { "bucket_b": N, "bucket_c": N, "bucket_a": N, ... },
  "gaps":         [ ... ],
  "project_bugs": [ ... ],
  "kb_hash":   "<verbatim content of agent/.kb-hash>",
  "proj_hash": "<sha256sum project-*.json | sha256sum>"
}
```

> ⚠️ `checkpoint_validated: false` signals that the operator has not yet confirmed
> the hypotheses. Phase 4.5 sets this to `true` in `.last-strengthen-report.json`
> and deletes this checkpoint.
> Phase 0-bis uses this field to determine resume point:
> `false` → resume from Phase 4-checkpoint · `true` → resume from Phase 4.5.

Print confirmation:
```
[chorus-strengthen] ✅ Checkpoint écrit → .strengthen-checkpoint.json
                       (reprise possible si la session expire pendant la validation)
```

Then proceed to Phase 4-checkpoint.

---

## Phase 4-checkpoint — Validation interactive des hypothèses

> **Autonomous mode policy** — see `chorus-engine.md § Autonomous mode` for the
> canonical definition. This checkpoint implements that policy.

**Step 1 — Detect AUTONOMOUS_MODE:**

```
AUTONOMOUS_MODE = true  if any of:
  • eca__ask_user absent from the agent's tool catalog
  • running inside a eca__spawn_agent sub-agent (no direct operator terminal)
  • --batch / --batch-seq / --unattended flag present
  • triggered by another skill (chorus-fix --bucket-c, unattended loop, etc.)
```

**Step 2a — If AUTONOMOUS_MODE = true:**
```
[checkpoint] Phase 4-checkpoint — skipped (autonomous: <reason>)
  → OUI-default applied: hypotheses accepted as-is.
  → checkpoint_validated = false
  → checkpoint_skip_reason = "<reason>"
Proceed directly to Phase 4.5.
```

**Step 2b — If AUTONOMOUS_MODE = false (interactive, WEB-025 re-enabled):**

> **WEB-025 (2026-10-26):** race condition corrigée dans `server/routes/terminal.js`
> (flag `waitingForUserInput`) — `eca__ask_user` est fiable dans le terminal webapp.
> Le checkpoint (Phase 4.5-pre) a déjà été écrit avant cet appel — si la session
> expire pendant l'attente, Phase 0-bis reprendra ici sans répéter Phases 0–4.

Call `eca__ask_user` to let the operator validate or correct hypotheses:

```
eca__ask_user(
  question: "Phase 4-checkpoint — <N> gap(s) détecté(s).\n\n" +
            "<brief gap list: #1 [B] rule_too_strict · S-XXX — hypothesis>\n" +
            "<#2 [C] feed_gap · S-YYY — hypothesis>\n\n" +
            "Les hypothèses sont-elles correctes ?\n" +
            "• Répondez OUI pour continuer vers Phase 4.5.\n" +
            "• Répondez NON + corrections pour ajuster avant la sérialisation.",
  options: [
    { label: "OUI — hypothèses correctes, continuer", description: "Sérialiser le rapport JSON tel quel" },
    { label: "NON — corriger les hypothèses", description: "Indiquez les corrections dans votre réponse" }
  ]
)
```

**OUI (or freeform confirmation):** set `checkpoint_validated = true`, proceed to Phase 4.5.

**NON + corrections:**
- Parse corrections from the freeform response (e.g. "Gap #2 : hypothesis should be…").
- Update the in-memory `gaps[]` array (do NOT re-run Phases 2–3).
- Summarise changes applied. Set `checkpoint_validated = true`. Proceed to Phase 4.5.

---

## Phase 4.5 — Serialize gap report to JSON

> **This step is mandatory** — it enables `chorus-fix` and the webapp Tests tab
> to consume the gap report without re-parsing the text output.

> ⛔ **FIELD NAMES ARE SNAKE_CASE — strict contract with `scanner.js`**
> The webapp (`chorus/scanner.js § readLastStrengthenReport`) reads this file
> using **exact snake_case keys**. Any camelCase drift silently returns 0 and
> the webapp displays "✅ 0 gap KB" regardless of actual gaps found.
>
> | ✅ Correct | ❌ Wrong (silent failure) |
> |---|---|
> | `total_gaps` | `totalGaps` |
> | `project_bugs` | `projectBugs` |
> | `bucket_b` / `bucket_c` / `bucket_a` | `bucketB` / `bucketC` / `bucketA` |
> | `gap_type` | `gapType` |
> | `rule_file` | `ruleFile` |
> | `element_id` | `elementId` |
> | `corpus_ref` | `corpusRef` |
>
> **Verification before writing:** scan your JSON for any camelCase key — if found,
> convert to snake_case before `eca__write_file`. The webapp has a defensive
> camelCase fallback (ENG-037-bis) but that fallback is a safety net, not a contract.
> Always generate snake_case as primary output.
>
> Write immediately after displaying the text report. Do not skip even if no
> gaps were found (write with `total_gaps: 0` and an empty `gaps[]` array —
> the webapp uses this to distinguish "strengthen ran, no gaps" from "strengthen
> never ran").

Write `$SANDBOX/.last-strengthen-report.json`:

```json
{
  "kb_hash":    "<verbatim content of $SANDBOX/agent/.kb-hash — read with eca__read_file, never recomputed (see kb_hash note below)>",
  "proj_hash":  "<sha256sum $SANDBOX/project-*.json | awk '{print $1}' | sha256sum | awk '{print $1}'>",
  "timestamp":  "<ISO 8601 — now>",
  "sandbox":    "<sandbox-name>",
  "checkpoint_validated":   true | false,
  "checkpoint_skip_reason": null | "<reason — e.g. 'autonomous: sub-agent context'>",
  "total_gaps": N,
  "summary": {
    "bucket_b": N,
    "bucket_c": N,
    "bucket_a": N,
    "rule_too_strict":       N,
    "rule_too_permissive":   N,
    "rule_perm_blocked":     N,
    "feed_gap":              N
  },
  "gaps": [
    {
      "id":                1,
      "gap_type":          "rule_too_strict|rule_too_permissive|rule_perm_blocked|feed_gap",
      "bucket":            "B|C|A",
      "agent":             "<agent-slug>",
      "rule_file":         "<R0N-slug.yml>  (or null if no rule fired)",
      "element_id":        "<id from project JSON>",
      "type_element":      "<type_element value>",
      "project_file":      "<project-rules-iso.json>",
      "expected":          "CONFORME|NON_CONFORME",
      "got":               "CONFORME|NON_CONFORME|unprocessed",
      "hypothesis":        "<concise one-line description>",
      "corpus_ref":        "<§N — section — document>  (or null)",
      "suggested_fix_type":"threshold|condition|exception_pattern|filtre_to_condition|new_rule|feed",
      "blocked":           false
    }
  ],
  "project_bugs": [
    {
      "id":           "<element id>",
      "bug_type":     "C2|C3|C4|C5|C6|C7|C8",
      "project_file": "<project-scale.json>",
      "symptom":      "Expected CONFORME → got FAILED",
      "fix_action":   "regenerate — chorus-create-project --strategy <slug>"
    }
  ]
}
```

> `project_bugs` may be an empty array `[]` (no C-type bug detected).
> Never include a project bug entry in `gaps[]` — these two arrays are mutually exclusive.

**`bucket` derivation rules** (for the webapp — derived mechanically, not from LLM judgment):

| `gap_type` | `suggested_fix_type` | `bucket` |
|---|---|---|
| `rule_too_strict` or `rule_too_permissive` | `threshold` **AND** the CONDITION/ACTION tests a numeric security parameter (slot name contains `bits`, `niveau`, `seuil`, `taille`, `score`, `longueur`, or the change matches pattern `>=N→>=M`) | **`A`** — ⛔ NEVER `B` — human expert validation required (see `chorus-fix.md § SECURITY GUARD`) |
| `rule_too_strict` or `rule_too_permissive` or `rule_perm_blocked` | `threshold`, `condition`, `exception_pattern`, `filtre_to_condition` | `B` |
| `rule_too_strict` or `rule_too_permissive` | `new_rule` | `C` |
| `feed_gap` | `feed` | `C` |
| any | corpus ref is `null` or `unknown` | `A` |

> **`blocked` field:** set to `true` when the anti-regression guard in `chorus-fix`
> has previously flagged this gap as requiring manual verification before patching.
> On a fresh strengthen run, always set to `false` — `chorus-fix` may update this
> field in place after running the guard (the webapp reads the updated file).

**`kb_hash`:** always use the **verbatim content** of `$SANDBOX/agent/.kb-hash`
(read the file as a string — do NOT recompute a sha256 of the org files, as that
would produce a different format). The webapp scanner (`scanner.js § normalizeHash`)
compares the first whitespace-delimited token of this field against the first token
of `agent/.kb-hash` — any other computation format will cause a permanent false "stale".

```bash
# ⛔ WRONG — produces a composite hash incompatible with .kb-hash format:
sha256sum $SANDBOX/agent/chorus/*.org | sha256sum

# ✅ CORRECT — read verbatim:
cat $SANDBOX/agent/.kb-hash   →  copy the full content into "kb_hash"
```

> ⛔ **Mechanical copy only** — produce `kb_hash` via a literal file-read tool
> call on `agent/.kb-hash` and insert its exact returned string; never retype
> or reconstruct it from memory/earlier conversation context — a one-line
> slip silently misattributes every subsequent hash↔filename pairing,
> undetectable by inspection, and breaks the webapp's stale-detection.

---

After writing `.last-strengthen-report.json` successfully, **delete the checkpoint**:

```
eca__shell_command("rm -f $SANDBOX/.strengthen-checkpoint.json")
```

Print:
```
[chorus-strengthen] ✅ .last-strengthen-report.json écrit — checkpoint supprimé.
```

> If `eca__write_file` fails (disk full, permission error, etc.), do NOT delete the
> checkpoint — it is the only copy of the gap data. Report the error and stop.

---

## Phase 5 — Enrichment roadmap

### 5.1 Group gaps by corrective action

Group all gaps into three buckets:

| Bucket | Content | Action |
|---|---|---|
| **A — Corpus clarification** | Gaps where the normative source is unclear or ambiguous | Need to re-read the original corpus §, possibly extract a correction text |
| **B — Rule adjustment** | Gaps where the corpus reference is known and the fix is a threshold / CONDITION change | Direct YAML edit (does not require `chorus-feed --enrich`) |
| **C — Missing coverage** | Gaps where the KB has no rule at all for this case | New rule needed → `chorus-feed --enrich` with a targeted corpus fragment |

### 5.2 Enrichment corpus recommendation

For bucket **C** (missing coverage), produce a recommendation:

```
Recommended enrichment corpus
──────────────────────────────
For each missing-coverage gap, draft the normative text fragment that covers it.
This text should be passed to:

  chorus-feed <sandbox-name> <corpus-correctif.txt> --enrich

Suggested corpus-correctif.txt content:
─────────────────────────────────────────
[Gap #N — <type>/<slot>]
<Normative extract or paraphrase covering the missing rule.
 Include: element type, triggering condition, threshold value, rejection reason.>

[Gap #M — <type>/<slot>]
<...>
─────────────────────────────────────────
After running chorus-feed --enrich, re-run:
  chorus-check <sandbox-name> --all
  chorus-strengthen <sandbox-name>   ← to verify convergence
```

### 5.3 Convergence loop reminder

```
Reinforcement loop:
  chorus-create-project <sb> --batch          ← (once, or if suite is stale)
       ↓
  chorus-stress <sb>                          ← adversarial cases (boundary/missing/edge/cascade)
       ↓
  chorus-strengthen <sb>                      ← identify gaps (typical + stress suites)
       ↓
  chorus-fix <sb> [--dry-run]                 ← apply bucket B patches + generate corpus-correctif
  chorus-feed <sb> corpus-correctif.txt --enrich  ← bucket C new rules (auto via chorus-fix --bucket-c)
       ↓
  chorus-check <sb> --all                     ← verify both suites
       ↓
  chorus-strengthen <sb>                      ← check convergence
       ↓
  ✅ CONVERGED  — all projects pass, 0 discordances, 0 unprocessed
     (typical suite: project-rules-iso / edges / cross / scale
      stress suite:  project-stress-* with _expected_uncertain=false)
```

---

## Separation of responsibilities

| | `chorus-feed` | `chorus-create-project` | `chorus-stress` | `chorus-check` | `chorus-strengthen` | `chorus-fix` |
|---|---|---|---|---|---|---|
| **Reads** | corpus | sandbox org KB | org KB + YAML CONDITIONs | org KB + YAML | pipeline output + org KB | gap report + YAML + project JSON |
| **Produces** | KB org, YAML, Helpers.pm | `project-*.json` (typical) | `project-stress-*.json` (adversarial) | Feed.pm, Agent shells, Expert.pm, run.pl | gap report + enrichment roadmap | patched YAML + `corpus-correctif.txt` |
| **Expected results** | — | LLM + KB inference | **Deterministic from threshold_registry** | — | — | — |
| **Modifies KB** | ✅ | ✗ | ✗ | ✗ | ✗ | ✗ |
| **Modifies YAML** | ✅ | ✗ | ✗ | ✗ | ✗ | **✅ (Bucket B)** |
| **Triggered by** | new standard | coverage need | after `--batch` | project to validate | failed `--all` | strengthen gap report |
