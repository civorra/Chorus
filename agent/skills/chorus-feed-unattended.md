# Sub-skill — chorus-feed-unattended

> **Internal sub-skill** — loaded by `chorus-feed.md` when `--unattended` is present.
> Implements **Mode D — Unattended batch**: an orchestrator that processes exactly
> one corpus file per invocation (via Mode A or Mode B, depending on checkpoint
> state) and exits, so the webapp (or the operator) can re-invoke until convergence
> without ever risking a session timeout on a large corpus.
>
> **Not a 4th independent mode** — Mode D does not duplicate Mode A/Mode B logic.
> At Step 3 below, it determines which file to process this session and then
> **delegates to `chorus-feed.md § Mode A` or `§ Mode B` directly** (this same
> session, same invocation — not a separate `eca__skill` call) for the actual
> corpus analysis / KB enrichment. Mode D's own responsibility is purely the
> checkpoint lifecycle (read/write `.chorus-unattended-state.json`), file
> selection, `coverage_pct` bookkeeping, and the final report.
>
> Trigger: loaded via `eca__read_file` on `$ENGINE/agent/skills/chorus-feed-unattended.md`
> from `chorus-feed.md` when `chorus-feed <sandbox-name> --unattended [--corpus-dir <path>] [--max-passes N]`
> is the invoking command (see `chorus-feed.md § Mode Selection`).

> **One session = one file.** Each invocation processes exactly one corpus
> file (Mode A or Mode B depending on checkpoint state) and exits.
> This keeps every ECA session within timeout limits regardless of corpus size.
> The webapp (or the operator) re-invokes until `"converged": true`.

### Prerequisites check (blocking)

Before any processing, verify:

1. `SCOPING.md` exists in `$SANDBOX/` with status `CONFIRMED` or `LOCKED`.
2. `CORPUS-DIRECTIVES.md` exists in `$SANDBOX/`.
3. No `.chorus-wip.md` in `$SANDBOX/` (previous operation incomplete — stop and warn).
4. At least one supported corpus file in `--corpus-dir` (default: `$SANDBOX/corpus/`):
   `.md`, `.txt` (used as-is). Document files (`.pdf`, `.docx`, `.xlsx`, `.csv`,
   `.xml`, `.html`, `.htm`) must already have validated `.md` equivalents recorded
   in `$SANDBOX/.corpus-ready.json` — Step 0.0 below enforces this gate.
   A `--corpus-dir` containing only unvalidated document files cannot start.

If any prerequisite is missing → stop immediately:
```
⛔ chorus-feed --unattended: prerequisite missing — <reason>
   Never create SCOPING.md or CORPUS-DIRECTIVES.md automatically.
```

### Step 0.0 — Corpus conversion gate (ENG-077, blocking)

> **Applies before any file is processed.** `chorus-feed-unattended` runs Mode A/B on
> every file in `--corpus-dir`; a single unvalidated or truncated `.md` silently
> contaminates every coverage count and rule generated during the entire unattended session.

**Two-pass scan of `--corpus-dir`:**

```python
import os, json, re as _re

SOURCE_EXTS = {'.pdf', '.docx', '.xlsx', '.csv', '.xml', '.html', '.htm'}
corpus_dir  = args.corpus_dir or os.path.join(SANDBOX, 'corpus')

def read_split_from(path):
    """Return the SPLIT FROM parent path if present in the first 5 lines, else None."""
    try:
        with open(path, encoding='utf-8') as f:
            for _ in range(5):
                line = f.readline()
                m = _re.match(r'^#\s*SPLIT FROM:\s*(.+)$', line.strip())
                if m:
                    return m.group(1).strip()   # e.g. "corpus/001-source-text.md"
    except Exception:
        pass
    return None

# Pass 1 — document source files (PDF/DOCX/etc.)
source_files = sorted(
    os.path.join(corpus_dir, f)
    for f in os.listdir(corpus_dir)
    if os.path.splitext(f)[1].lower() in SOURCE_EXTS
)

# Pass 2 — pre-split .md files whose parent may be unvalidated
split_md_files = {}   # {split_md_path: parent_md_rel}
for f in sorted(os.listdir(corpus_dir)):
    if f.lower().endswith('.md'):
        full = os.path.join(corpus_dir, f)
        parent = read_split_from(full)
        if parent:
            split_md_files[full] = parent   # parent relative to SANDBOX
```

**Check `.corpus-ready.json`:**

```python
corpus_ready_path = os.path.join(SANDBOX, '.corpus-ready.json')
if os.path.exists(corpus_ready_path):
    with open(corpus_ready_path) as f:
        corpus_ready = json.load(f)
    # Index by both 'source' and 'md' paths for the two check types
    validated_by_source = {
        e['source'] for e in corpus_ready.get('validated', [])
        if e.get('status') == 'ok'
    }
    validated_by_md = {
        e['md'] for e in corpus_ready.get('validated', [])
        if e.get('status') == 'ok'
    }
else:
    validated_by_source = set()
    validated_by_md     = set()

missing = []

# Check 1 — document source files
for src in source_files:
    rel = os.path.relpath(src, SANDBOX)
    if rel not in validated_by_source:
        missing.append(('source', rel))

# Check 2 — pre-split .md parents
for split_md, parent_rel in split_md_files.items():
    if parent_rel not in validated_by_md:
        missing.append(('split-parent', parent_rel,
                        os.path.relpath(split_md, SANDBOX)))
```

If both `source_files` and `split_md_files` are empty → gate passes trivially.

**HARD STOP if any file is unvalidated:**

```
If missing is non-empty:

⛔ Corpus conversion gate — chorus-feed --unattended cannot proceed.
   N corpus file(s) have no validated entry in .corpus-ready.json:

   For source document files — run outside of this session:
     1. chorus-pdf|word|excel <sandbox> <source>
     2. chorus-markdown <sandbox> <source> <output.md> --report

   For pre-split parent .md files — run outside of this session:
     1. Find the source document for <parent.md> (original PDF/DOCX in corpus/sources/)
     2. chorus-pdf|word|excel <sandbox> <source>   ← if not yet done
     3. chorus-markdown <sandbox> <source> <parent.md> --report
     4. chorus-corpus-scoping <sandbox> --split    ← regenerate agent files from
                                                      the now-validated parent

   Missing:
     - [source] <rel-path>
     - [split-parent] <parent.md>  (referenced by <split_md>)

   Then re-run: chorus-feed <sandbox> --unattended
```

> This gate does **not** create or update the checkpoint. Never write
> `.chorus-unattended-state.json` before the gate passes — a checkpoint written
> before validation would list unvalidated files in `files_mode_a_pending`,
> making every subsequent resume attempt also fail the gate.

**Redirect validated document files** (gate passed):

For each document file that IS validated, replace it with its validated `.md` path:

```python
source_to_md = {
    e['source']: e['md']
    for e in corpus_ready.get('validated', [])
    if e.get('status') == 'ok'
}
# Applied when Step 1 builds files_mode_a_pending:
# source files → their .md equivalent; split .md files → kept as-is (already .md)
```

> `files_mode_a_pending` will contain only `.md`/`.txt` paths after this redirect —
> `chorus-feed.md § Mode A` never sees a raw document file or an unvalidated parent.

### 📌 Adding a new document before `--unattended`

Prepare **outside** any unattended session, then relaunch:

```bash
chorus-pdf <sandbox> corpus/sources/new.pdf          # or chorus-word / chorus-excel
chorus-markdown <sandbox> corpus/sources/new.pdf corpus/NNN-new-text.md --report
# If a checkpoint exists (status: waiting/converged) → delete it first:
# rm $SANDBOX/.chorus-unattended-state.json
chorus-feed <sandbox> --unattended
```

### Step 0 — OOS reclassification (silent)

Read existing coverage reports (`README.org * Coverage`) across all agents.
For each `⛔ Out of scope` entry:

| Motif | Action |
|---|---|
| `informative` / out-of-domain | Keep `⛔` — truly definitive |
| `external-norm` | **Reclassify to `⏭ Deferred (external-norm)`** — the norm is absent from corpus, not out-of-domain |
| `⛔ pré-exclu (scoping)` | Keep `⛔` — managed by `chorus-corpus-scoping`, not here |

Record reclassifications for the final report.

**⏭/⛔ decision rule:**

| Pattern | Correct classification | Definitive? |
|---|---|---|
| Pure informative section (examples, rationale) | `⛔ OOS` | ✅ Yes |
| Explicit out-of-domain | `⛔ OOS` | ✅ Yes |
| External norm absent from corpus | `⏭ Deferred (external-norm)` | ⚠️ No — reopenable |
| Procedural, no threshold | `⏭-S Deferred` | ⚠️ No — reopenable |
| `⛔ pré-exclu (scoping)` | Separate category | ⚠️ No — revisable via scoping |

### Step 0.5 — Detect mode: pre-split vs single-corpus

> ⚠️ **Do not use a single regex on SCOPING.md to detect pre-split** — the
> `## Corpus reviewed` section always lists `corpus/NNN-*.md` source files,
> producing a guaranteed false positive. Use the 3-indicator logic below.

Detection requires **all 3 indicators** to be true for `mode: "presplit"`:

1. **Indicator 1 — Phase 2 section present in SCOPING.md**
   The SCOPING.md contains a line matching:
   `chorus-corpus-scoping.*Phase 2` OR `Corpus pre-split complete`
   (case-insensitive). This section is only written by `chorus-corpus-scoping`
   after Phase 2 completes — never by Phase 1 alone.

2. **Indicator 2 — Agent slugs listed in SCOPING.md**
   Extract slugs from the `## Agents` table (e.g. `` `crypto-alea` ``,
   `` `crypto-asym` ``). At least one slug must be found.

3. **Indicator 3 — Agent corpus files exist on the filesystem**
   At least one file matching `$SANDBOX/corpus/NNN-<slug>.md` exists where
   `<slug>` matches one of the slugs from Indicator 2.
   → Filesystem check, not just a regex on SCOPING.md content.

```
if indicator_1 AND indicator_2 AND indicator_3:
    mode = "presplit"
    agent_files = sorted matched files from indicator_3
else:
    mode = "single"
```

Edge case — Phase 2 planned but files not yet generated:
if Indicator 1 is true but Indicator 3 is false → `mode: "single"` (Phase 2
was scoped but corpus files were not yet produced; treat as single-corpus
until files exist).

> **Pre-split constraint:** in `presplit` mode, Phase A (Mode A × N agents)
> must be **fully completed before any Mode B** pass. Agents share SHARED/CONTEXT
> sections — enriching one agent before its dependencies are initialized produces
> incorrect Deferred counts and cascading misses.

### Step 1 — Read / initialize checkpoint

Read `$SANDBOX/.chorus-unattended-state.json` if present.

**If absent** (first run): scan `--corpus-dir` for all supported formats and
create checkpoint:
```json
{ "status": "waiting", "mode": "presplit|single", "phase": "A",
  "files_mode_a_pending": ["001-slug.md", "002-loi.txt", "003-reco.pdf", ...],
  "files_mode_b_pending": [],
  "passes_done": 0, "max_passes": 2N }
```

**⛔ Corpus scan guard (first run — presplit mode):** before collecting files,
check for mixed-content in `--corpus-dir`:

```
IF mode == "presplit":
  raw_files   = [f for f in corpus/*.md if first_5_lines(f) contains "# ORIGINAL:"
                 OR (filename matches /\d{3}-[^/]+-text\.md$/ AND no "# AGENT:" header)]
  agent_files = [f for f in corpus/*.md if first_5_lines(f) contains "# AGENT:"]

  IF raw_files AND agent_files coexist in corpus/ (not in corpus/raw/):
    ⛔ STOP — do not create checkpoint, do not process any file.
    Display:
      "⛔ corpus/ contains both raw extraction files and agent split files:
         Raw   : <list raw_files>
         Agent : <list agent_files>
       Run `chorus-corpus-scoping <sandbox> --split` to isolate raw files
       into corpus/raw/ before relaunching chorus-feed --unattended."
    EXIT (non-zero).

  ELSE IF raw_files AND NOT agent_files:
    ⚠️  Warn: "Pre-split agent files not found — falling back to single-corpus mode."
    mode = "single"   (re-evaluate Step 0.5 result)
```

> This guard fires **only when no checkpoint exists** (first run). On resume,
> the checkpoint's `files_mode_a_pending` list is authoritative — no re-scan.

**Corpus scan rule (first run):** collect every file in `--corpus-dir` whose
extension (case-insensitive) is one of: `.md`, `.txt`, `.pdf`, `.docx`,
`.xlsx`, `.csv`, `.xml`, `.html`, `.htm`. Sort by filename. This list becomes
`files_mode_a_pending`.
- `.pdf`/`.docx`/`.xlsx`/`.csv`/`.xml`/`.html`/`.htm` files are listed as-is
  in the checkpoint; `chorus-feed.md § Document Format Guard` auto-converts
  them when their turn comes in Step 3.
- Pre-existing `.md`/`.txt` files are used as-is.
- Files already converted (e.g. `003-reco-text.md` exists alongside
  `003-reco.pdf`) → include only the `.md` (skip the source `.pdf`).
- **`presplit` mode — additional filter:** after the guard above passes,
  collect **only** files whose `# AGENT:` header slug matches an entry in
  `SCOPING.md ## Agents` table. Files without `# AGENT:` header are excluded
  from `files_mode_a_pending` even if they remain in `corpus/`.

**If present**:
- `status: "converged"` → display convergence summary and exit.
- `status: "cancelled"` → display cancellation message and exit.
- `status: "stopped_max_passes"` → display max-passes message and exit.
- `status: "waiting"` → resume from next pending file (Phase A or B).
- `status: "running"` → previous session may have crashed; resume from `current_file`.

### Step 2 — Write "running" checkpoint

**Before processing the file**, update checkpoint:

```json
{ "status": "running", "current_file": "<NNN-slug.md>",
  "current_mode": "A|B", "last_update": "<ISO8601>" }
```

This ensures the webapp sees `status: "running"` immediately (progress bar active).

### Step 3 — Process one file

Determine which file to process this session:

**`presplit` mode:**
- If `files_mode_a_pending` is non-empty → take first file, run **Mode A**
  (`chorus-feed.md § Mode A`).
- Else if `files_mode_b_pending` is non-empty → take first file, run **Mode B
  `--enrich`** (`chorus-feed.md § Mode B`).
- Else → evaluate convergence (Step 4).

**`single` mode:**
- If `files_mode_a_pending` is non-empty → take first file, run **Mode A**
  (all agents, `chorus-feed.md § Mode A`).
- Else if `files_mode_b_pending` is non-empty → take first file, run **Mode B
  `--enrich`** (`chorus-feed.md § Mode B`).
- Else → evaluate convergence (Step 4).

After processing, remove the file from its pending list and evaluate
Mode A's own Phase 6.5 (which loads `chorus-feed-coverage.md` as usual —
nothing changes in that call chain from Mode D's perspective).
If the processed file still has Deferred after Mode A → add to `files_mode_b_pending`.

Convergence criterion:
`Deferred-S = 0 AND Deferred-C = 0 AND CORPUS:unresolved = 0`

### Step 3.5 — Compute `coverage_pct` (mechanical, mandatory)

> ⚠️ **Why this step exists.** Prior to this step's introduction, `coverage_pct`
> had no defined formula anywhere in this skill — every occurrence below used
> a bare `X` placeholder, leaving the actual number to the enriching agent's
> own judgment call each pass. This produced visibly inconsistent results: a
> pass that mechanically closed 4 entire families (`families_closed_this_pass:
> 4`, `deferred_s` dropping from 16 to 3) reported a `coverage_pct` gain of
> only 2 points — the number was an impression, not a measurement, and did not
> reflect the real progress already visible in the other structured fields
> (incident: sandbox 06-CC-3.1.5, pass 16). `coverage_pct` MUST now be computed
> mechanically from counts already produced elsewhere in this same pass —
> never estimated, never eyeballed, never carried over "by feel" from the
> previous pass's number.
>
> ⚠️ **Incremental, not a full re-scan (cost control — mandatory).** The first
> version of this step required a full re-read of `README.org § Coverage` on
> *every* pass to recompute `families_integrated`/`families_deferred`/
> `families_oos` from scratch. On a sandbox with a large README (many agents,
> many enrichment passes already recorded), this added a non-trivial amount of
> extra reading/reasoning on top of an already substantial `--unattended` pass
> (Mode B enrichment + its own coverage update via `chorus-feed-coverage.md` +
> this step), and correlated with a session ending in a "Error in input stream"
> backend timeout (incident: sandbox 06-CC-3.1.5, pass 18 — same class of
> timeout already documented for `chorus-check --summary`+`--explain` combined
> in one turn, cf. `chorus-web.js` § `openAnalyseFromReport`). The revised
> procedure below keeps the three family counters **persisted in the checkpoint
> itself** and updates them incrementally — a full `README.org § Coverage`
> re-scan is now the **exception**, not the per-pass default.

**Inputs — incremental update, not full re-derivation:**

- Read the **previous checkpoint's** `families_integrated_total` /
  `families_deferred_total` / `families_oos_total` (new persisted fields —
  see Step 4's checkpoint shape below). On the very first pass that ever
  reaches this step (fields absent), fall back once to a full
  `README.org § Coverage` scan (see "Full re-scan" below) to seed them.
- For this pass only, determine the **delta** from the agent(s)/section(s)
  actually touched this pass (already known from Phase B1.5's per-family
  tier classification and Phase B3's applied changes — no extra reading
  required beyond what this pass already did):
  - `+N` to `families_integrated_total` for each family this pass moved from
    Deferred/unscanned to `✅ Integrated` (this is exactly
    `families_closed_this_pass`, already computed — reuse it, don't recount).
  - `-N` to `families_deferred_total` for the same families (one family
    cannot be both newly-Integrated and still-Deferred after the same pass).
  - `+N` to `families_deferred_total` (and to the *_total sum, growing the
    denominator) only if this pass's own corpus reading **discovered** new
    families not previously listed anywhere in `README.org § Coverage` for
    the agent(s) touched this pass (e.g. an `≈18 families` estimate refined
    into an exact higher count for the agent processed this pass) — never
    for agents/sections this pass did not touch.
  - `families_oos_total` changes only via Step 0's OOS reclassification
    (already a mandatory, already-read step — reuse its output, don't
    re-scan for it here).

**Formula (unchanged):**
```
total     = families_integrated_total + families_deferred_total + families_oos_total
coverage_pct = round(100 × families_integrated_total / total)   (total == 0 → 100)
```

**Full re-scan — exceptional, not per-pass:**

Only perform a complete `README.org § Coverage` re-read (summing every
`** ✅ Integrated`/`** ⏭ Deferred`/`** ⛔ Out of scope` sub-heading's detail-table
row count from scratch, as the original version of this step always did) when:
- This is the very first pass to reach Step 3.5 (counters not yet persisted), OR
- The operator explicitly requests a recount (e.g. after manually editing
  `README.org`, or after suspecting drift between the persisted counters and
  the file), OR
- A `deferred_unchanged_passes` stagnation streak (≥ 3) suggests the
  incremental counters may have drifted from reality and a reset is warranted.

Document which path was taken (`incremental` vs `full re-scan`) in
`next_action`'s free text alongside the three raw counts.

**Required consistency checks before writing `coverage_pct` to the checkpoint:**

1. **Never silently reuse a stale total** — if this pass took the incremental
   path, the three `*_total` fields written to the checkpoint are the
   previous checkpoint's values plus/minus this pass's own delta only, never
   an untouched copy-paste of the previous value when a delta was computed.
2. If this pass closed `families_closed_this_pass` families (Phase B1.5), the
   new `coverage_pct` MUST be strictly greater than the previous checkpoint's
   value, unless the denominator itself grew this pass (newly-discovered
   families — document this explicitly in `next_action` if it happens, e.g.
   "coverage_pct appears to drop because N newly-identified families were
   added to the denominator this pass, not a regression").
3. Report the three raw counts (`families_integrated_total`/
   `families_deferred_total`/`families_oos_total`) in `next_action`'s free
   text alongside the computed `coverage_pct` — a bare percentage with no
   visible arithmetic behind it is exactly what this step was introduced to
   eliminate.

> **Known limitation — `≈N` estimates.** Several `README.org § Coverage`
> entries use an approximate count (`≈18 families`) for agents whose corpus
> section has been scanned at class/family-header level but not deep-read
> component by component (cf. `agent-ape-ace-ase`). Using an approximate
> number here is intentional and acceptable — the alternative (deep-reading
> every agent's full component list before the first `coverage_pct` can ever
> be computed) would defeat the purpose of an incremental, per-pass metric.
> Once an agent's families are deep-read and its Deferred entry replaced with
> an exact count, update the persisted `*_total` fields accordingly as part
> of that pass's normal delta — this is a **refinement of the denominator**,
> not an error to "fix" by keeping the old estimate.

### Step 4 — Update checkpoint ("waiting") and evaluate

After processing, update checkpoint:

```json
{
  "status": "waiting",
  "files_done": K,
  "files_pending": N-K,
  "coverage_pct": X,
  "families_integrated_total": FI,
  "families_deferred_total": FD,
  "families_oos_total": FO,
  "deferred_s": DS,
  "deferred_c": DC,
  "last_update": "<ISO8601>",
  "next_action": "chorus-feed <sandbox> --unattended",
  "new_rules_this_pass": R,
  "suggested_next_file": "<NNN-slug.md>|null",
  "deferred_unchanged_passes": U,
  "families_closed_this_pass": F,
  "unresolved_deferred_notes": [
    {"item": "<short id/section ref>", "reason": "<why genuinely non-codifiable this pass>"}
  ]
}
```

> ⚠️ **Structured fields (added alongside `next_action`, not replacing it)** —
> `next_action` remains a free-text summary for humans/ECA reading the
> checkpoint directly; the fields below exist so the webapp can render
> conditional UI (badges, stagnation warnings, priority target) **without
> parsing free text**, which would be fragile against LLM phrasing drift
> across sessions. Compute each as follows:
>
> - **`coverage_pct`** (int): **never estimated here** — computed mechanically
>   per Step 3.5 above (incremental update of the three persisted `*_total`
>   fields, full re-scan only on the exceptional paths listed there). Do not
>   recompute its formula redundantly in this step; Step 3.5 already produced
>   the final value and the three `*_total` fields below before Step 4 begins.
> - **`families_integrated_total`** / **`families_deferred_total`** /
>   **`families_oos_total`** (int each): persisted running totals maintained
>   incrementally by Step 3.5 — write them unchanged from what Step 3.5
>   computed (previous checkpoint's values ± this pass's delta). Never
>   recompute them from a fresh full `README.org` scan here "just to be safe"
>   — that defeats the cost-control purpose of Step 3.5's incremental path.
> - **`new_rules_this_pass`** (int): count of new `rules/<agent>/R<NN>-*.yml`
>   files created *during this pass only* (compare `rules/` tree before/after
>   this session's Mode A/B pass — not a cumulative sandbox-wide count).
>   `0` if this pass only closed/reconfirmed Deferred items without adding a rule.
> - **`suggested_next_file`** (string or `null`): the single file this session
>   recommends targeting next, following the same precedence as Step 3 (Mode A
>   pending first, else Mode B pending) — but informed by this pass's findings
>   (e.g. "the only remaining Mode B file carries the bulk of the backlog").
>   `null` if `files_mode_a_pending` and `files_mode_b_pending` are both empty
>   (i.e. converged or stopped_max_passes with no further file to target).
> - **`deferred_unchanged_passes`** (int): read the previous checkpoint's
>   `deferred_s`/`deferred_c` **before** overwriting it this Step. If
>   `(this pass's DS + DC) == (previous checkpoint's deferred_s + deferred_c)`
>   → increment the previous checkpoint's `deferred_unchanged_passes` by 1;
>   otherwise reset to `0`. Absent on the very first checkpoint (treat as `0`).
>   This is a **stagnation signal**: N consecutive passes with no reduction in
>   total Deferred count despite rules/notes being added, usually meaning the
>   remaining Deferred backlog needs content from another not-yet-enriched
>   agent/corpus file (as opposed to being simply unworked).
> - **`unresolved_deferred_notes`** (array, may be empty): one entry per
>   Deferred item this pass **specifically attempted** to close and could not,
>   with a short human-readable reason (e.g. "requires agent-sfr content,
>   not available from Part 1 alone"). Do not enumerate the entire residual
>   Deferred backlog here — only items this pass actively investigated and
>   explicitly reconfirmed non-codifiable (mirrors the detail already given
>   in `next_action`'s free text, structured for UI consumption).
> - **`families_closed_this_pass`** (int): count of distinct families/
>   components this pass moved from Deferred to Integrated/Promoted —
>   Simple-tier batched closures (Phase B1.5) **and** the single Complex-tier
>   closure, if any, all counted together. Distinct from `new_rules_this_pass`:
>   a pass batching 4 Simple families (no new rule needed for any of them)
>   plus 1 Complex family (1 new rule) reports `new_rules_this_pass: 1` but
>   `families_closed_this_pass: 5` — the gap between the two numbers is itself
>   informative (large gap = productive Simple-family batching happened;
>   `families_closed_this_pass == new_rules_this_pass` = no batching this
>   pass, one family needed one rule).

Determine next state — **evaluate in this exact order** (SP1/SP2 take priority over `passes_done`):

> ⚠️ **ENG-035 — Order is mandatory.** The SP1/SP2 convergence check MUST be evaluated
> BEFORE `passes_done ≥ max_passes`. Inverting the order causes a confirmed SP1 run to
> emit `stopped_max_passes` instead of `converged` when both conditions are true simultaneously
> (i.e. convergence is reached on the final allowed pass).

| Priority | Condition | Next state |
|---|---|---|
| **1 — SP2** | `deferred_c == 0` AND `deferred_s == 0` AND `new_rules_this_pass == 0` AND `families_oos_total` unchanged for ≥ 2 passes | `converged` (SP2) |
| **2 — SP1** | `deferred_c == 0` AND `new_rules_this_pass == 0` AND `deferred_unchanged_passes ≥ 1` | `converged` (SP1) |
| **3 — files pending** | `files_mode_a_pending` or `files_mode_b_pending` non-empty | `waiting` — process next file next session |
| **4b — no-file + stagnation** | `suggested_next_file == null` AND both pending lists empty AND `deferred_unchanged_passes ≥ 1` | `stopped_max_passes` — corpus exhausted, Deferred-C terminal (ENG-117) |
| **4 — max_passes** | `passes_done ≥ max_passes` AND neither SP1 nor SP2 met | `stopped_max_passes` |
| **5 — default** | None of the above | `waiting` — continue |

> **SP1 note:** when `deferred_s > 0` at SP1, the remaining Deferred-S items are
> structurally non-codifiable (confirmed non-encodable from static project data).
> `converged: true` is correct — further passes cannot close them. Recommend
> `chorus-review-kb` in the final report (Step 5).

> **Condition 4b rationale (ENG-117):** when all corpus files have been processed
> (`suggested_next_file == null`) and the Deferred count has not moved for ≥ 1 pass,
> the remaining Deferred-C items are unresolvable with the current corpus — typically
> an external norm (e.g. BS 8103-3, TRADA span tables) explicitly referenced in the
> corpus but not provided as a document. Emitting `waiting` in this case is misleading:
> it invites another pass that will produce `new_rules_this_pass=0` and no progress,
> leaving the webapp showing `▶ Feed (N/M)` with nothing useful to do.
> `stopped_max_passes` correctly signals "corpus exhausted" to the webapp, which then
> shows the diagnostic Cas A message with the external-norm recovery suggestion.
> The `deferred_unchanged_passes ≥ 1` guard avoids premature termination on the first
> pass that happens to produce no new rules but hasn't yet confirmed stagnation.
> **Populate `unresolved_deferred_notes` with reason `"external-norm confirmed terminal"`
> for each Deferred-C item that is blocked on an external norm absent from the corpus.**

### Step 5 — Display end-of-session message

**Intermediate pass (status: "waiting"):**
```
✅ Pass P/MAX done — <NNN-slug.md> (Mode A|B)
   Coverage: X% · Deferred-S: DS · Deferred-C: DC · CORPUS:unresolved: U
   Next: chorus-feed <sandbox> --unattended
```

**Convergence SP2 — KB complète (status: "converged", deferred_s == 0):**
```
✅ KB complète — SP2 atteint.
   Couverture maximale atteinte. Passes: P · Fichiers: N · Couverture finale: X%
   Rapport : $SANDBOX/agent/autofeed-report-<NNN>.md
```

**Convergence SP1 — KB stable, Deferred-S non-encodables (status: "converged", deferred_s > 0):**
```
✅ KB stable — SP1 atteint.
   DS section(s) structurellement non-encodables restent en ⏭-S (voir autofeed-report).
   Passes: P · Fichiers: N · Couverture finale: X%
   Recommandé : chorus-review-kb <sandbox>
   Rapport : $SANDBOX/agent/autofeed-report-<NNN>.md
```

**Arrêt sur limite (status: "stopped_max_passes", ni SP1 ni SP2 atteint) :**

Lire les champs du checkpoint (`deferred_c`, `new_rules_this_pass`,
`deferred_unchanged_passes`, `unresolved_deferred_notes`) pour diagnostiquer le
cas applicable — affiché SEUL dans le message, sans cumuler les blocs.

**Priorité de détection :** Cas A (`deferred_c > 0`) prime → Cas B (`new_rules_this_pass > 0`) →
Cas D (`deferred_unchanged_passes ≥ 3`) → Cas C (cas résiduel, tous les autres = 0).

**Cas A — `deferred_c > 0` :**

> **Sous-cas A-ext (ENG-117) — Norme externe absente du corpus :**
> `suggested_next_file == null` AND `deferred_unchanged_passes ≥ 1`
> AND `unresolved_deferred_notes[*].reason` contains `external-norm`.
> Triggered by condition 4b (before `max_passes` limit).

```
⚠️ Couverture maximale atteinte avec le corpus actuel — norme externe manquante.
   Passes effectuées : P/MAX · Couverture : X%

   Diagnostic [Cas A — norme externe] — deferred_c=DC item(s) bloqué(s) sur une norme externe absente du corpus.
   Item(s) : <unresolved_deferred_notes[*].item>
   Raison   : <unresolved_deferred_notes[*].reason>

   Pour débloquer :
     1. Ajouter la norme manquante au corpus (chorus-corpus-add <sandbox> <fichier>)
     2. puis : chorus-feed <sandbox> --unattended

   Couverture actuelle (X%) est le maximum atteignable sans ce corpus.
   Rapport : $SANDBOX/agent/autofeed-report-<NNN>.md
```

> **Sous-cas A-dep — Dépendances inter-agents non résolues :**
> `deferred_c > 0` AND reason does NOT contain `external-norm`.

```
⚠️ Limite max_passes atteinte avant convergence.
   Passes effectuées : P/MAX.

   Diagnostic [Cas A] — deferred_c=DC : dépendances inter-agents non résolues.
   L'agent bloquant est identifiable dans unresolved_deferred_notes[*].reason.

   Commande de récupération :
     chorus-feed <sandbox> --enrich <corpus-agent-bloquant>
     puis : chorus-feed <sandbox> --unattended

   Rapport : $SANDBOX/agent/autofeed-report-<NNN>.md
```
> **Slug agent bloquant :** lire `unresolved_deferred_notes[*].reason` dans le
> checkpoint. Le motif contient généralement la référence de l'agent dépendant
> (ex. `multi-element: needs agent-classification`). Si ambigu : afficher le
> motif brut et inviter l'opérateur à cibler manuellement.

**Cas B — `deferred_c == 0` ET `new_rules_this_pass > 0` (génération encore active) :**
```
⚠️ Limite max_passes atteinte avant convergence.
   Passes effectuées : P/MAX.

   Diagnostic [Cas B] — new_rules_this_pass=N : génération encore active, budget épuisé.

   Commande de récupération :
     chorus-feed <sandbox> --unattended --max-passes <MAX+4>

   Rapport : $SANDBOX/agent/autofeed-report-<NNN>.md
```

**Cas D — `deferred_c == 0` ET `new_rules_this_pass == 0` ET `deferred_unchanged_passes ≥ 3` (stagnation confirmée) :**
```
⚠️ Limite max_passes atteinte avant convergence.
   Passes effectuées : P/MAX.

   Diagnostic [Cas D] — unchanged_passes=DUP≥3, new_rules=0, deferred_c=0.
   Stagnation confirmée — SP1 sera atteint à la prochaine passe.

   Commande de récupération :
     chorus-feed <sandbox> --unattended --max-passes <MAX+1>
     → SP1 sera atteint à la prochaine passe

   Rapport : $SANDBOX/agent/autofeed-report-<NNN>.md
```

**Cas C — `deferred_c == 0` ET `new_rules_this_pass == 0` ET `deferred_unchanged_passes == 0` (passe de confirmation manquante) :**
```
⚠️ Limite max_passes atteinte avant convergence.
   Passes effectuées : P/MAX.

   Diagnostic [Cas C] — deferred_c=0, new_rules=0, unchanged_passes=0.
   Une passe de confirmation manquante.

   Commande de récupération :
     chorus-feed <sandbox> --unattended --max-passes <MAX+1>

   Rapport : $SANDBOX/agent/autofeed-report-<NNN>.md
```

### Step 5.7 — Gate pre-`chorus-check` — `chorus-audit-rules` (ENG-057, mandatory)

> **Triggered at `converged` OR `stopped_max_passes` only** — never on
> intermediate `waiting` checkpoints.
>
> **Why not per-pass:** running `chorus-audit-rules` after every intermediate
> `--unattended` pass would (1) audit a partially-built KB (agents not yet
> initialized produce misleading findings), (2) add non-trivial overhead on
> each session, and (3) generate noise that obscures the actual generation
> progress. One audit at the end is sufficient and accurate.

**Read `agents_modified` from the checkpoint:**

```json
"agents_modified": ["agent-reaction-feu", "agent-securite-incendie-facades"]
```

This field (see Checkpoint JSON structure below) is updated after every
processed file: any pass that writes or modifies at least one `.yml` rule or
`.org` KB file adds the corresponding agent slug to `agents_modified`.
On first run (field absent): fall back to `--all` (conservative).

**Command:**

```bash
# If agents_modified is non-empty and not all agents:
chorus-audit-rules <sandbox-name> --agent <slug1>
chorus-audit-rules <sandbox-name> --agent <slug2>
# ... one per slug in agents_modified

# If agents_modified contains all agents (or field absent):
chorus-audit-rules <sandbox-name>
```

**Outcome gate:** same as `chorus-feed.md § Phase 6.5 gate` — zero 🔴/🟠
required before `chorus-check`. Findings 🟡/📝 are non-blocking.

If 🔴 or 🟠 findings are found: surface them in the final report
(Step 5's display) alongside the convergence summary. Do not block the
display of the convergence message itself — the audit result is a
pre-`chorus-check` gate, not a convergence criterion.

Include in `autofeed-report-<NNN>.md` under a dedicated section:

```markdown
## ⛔ Audit pré-`chorus-check` — `chorus-audit-rules`

| Agent | Findings 🔴 | Findings 🟠 | Findings 🟡 | Findings 📝 | Statut |
|---|---|---|---|---|---|
| agent-X | 0 | 0 | 1 | 2 | ✅ Prêt pour chorus-check |
| agent-Y | 1 | 0 | 0 | 0 | ⛔ Corriger avant chorus-check |
```

> **Never skip this step** even if `agents_modified` is empty (defensive check
> — if no agent was modified, the KB was not changed, `chorus-audit-rules`
> exits immediately with zero findings).

### Step 5.5 — Audit `_rule_trace` coverage (convergence + stopped_max_passes only)

> **Triggered only when** `status` is `converged` or `stopped_max_passes` —
> not on intermediate `waiting` checkpoints.
>
> **Rationale (ENG-037):** rules generated before the `_rule_trace` traceability
> convention was introduced do not publish to that slot. This gap is otherwise
> only discovered at the next explicit `chorus-check --all` (Steps 5b–5l) — too
> late for the operator. This step surfaces it immediately at convergence, while
> the sandbox context is still active.
>
> **Why not automatic:** `chorus-feed --enrich` modifies the KB. Auto-triggering
> risks reopening stabilised passes or creating an infinite loop. Operator must
> confirm manually after reading the report.

Run the audit (read-only, no sub-agent):

```bash
# List YAML rule files whose ACTION block does not publish _rule_trace
missing_files=$(find "$SANDBOX/rules" -name "*.yml" -exec grep -L "_rule_trace" {} \; 2>/dev/null)
n_missing=$(echo "$missing_files" | grep -c "\.yml" 2>/dev/null || echo 0)
```

After computing `n_missing`, **write it into the checkpoint** so the webapp can
display the badge immediately (without waiting for `chorus-check --all`):

```python
# Patch .chorus-unattended-state.json — add rule_trace_gaps field
import json, os
state_path = os.path.join(SANDBOX, '.chorus-unattended-state.json')
with open(state_path) as f:
    state = json.load(f)
state['rule_trace_gaps'] = n_missing
with open(state_path, 'w') as f:
    json.dump(state, f, indent=2, ensure_ascii=False)
```

**If `n_missing == 0`** → add to the final report (silent ✅):
```markdown
- `_rule_trace` coverage : ✅ all rules publish traceability
```

**If `n_missing > 0`** → display inline AND add to the final report:

```
⚠️  Traçabilité incomplète — N règle(s) YAML sans _rule_trace
    Fichiers :
      rules/agent-X/R04-nom.yml
      rules/agent-Y/R07-nom.yml
      ...
    Impact   : run.pl n'affichera pas les références §corpus pour ces éléments.
               La webapp ne peut pas lier les verdicts aux articles du corpus.
    Action   : chorus-feed <sandbox-name> --enrich
```

Include in the final report under a dedicated section:
```markdown
## ⚠️ Traçabilité incomplète — action requise

N règle(s) YAML ne publient pas `_rule_trace` dans leur bloc `ACTION` :

| Fichier | Agent |
|---|---|
| `rules/agent-X/R04-nom.yml` | agent-X |
| ... | ... |

**Action :** `chorus-feed <sandbox-name> --enrich`
```

### Step 5.6 — README.org convergence update (ENG-040)

> **Triggered only at `converged` status** (SP1 or SP2) — not on `waiting`,
> `stopped_max_passes`, or `cancelled`.
>
> **Rationale:** the `--unattended` orchestrator writes `.chorus-unattended-state.json`
> and `autofeed-report-<NNN>.md` at convergence, but never updates `README.org`.
> Without this step, the README retains a stale `** Next step` block that still calls
> `chorus-feed ... --unattended`, and the final pass has no session note — leaving
> the sandbox apparently mid-run when it is in fact fully stabilised.
> (Incident: sandbox `02a-EU-copyright`, pass 16, 2026-11-12 — see ENG-040.)
>
> **Non-optional:** both writes below must complete before displaying the convergence
> summary to the operator. If either `eca__edit_file` call fails (e.g. README not
> found, permission error), surface the error explicitly — do not silently skip.

**Write 1 — Session note** (append to `* Session notes` in `README.org`):

Use `eca__edit_file` to append to the last session note line:

```
  - <YYYY-MM-DD> :: Pass <passes_done> (Mode B) — corpus/<last_file_processed> —
    Deferred-S confirmation. <new_rules_this_pass> new rules. <deferred_s> Deferred-S
    confirmed <(list of unresolved_deferred_notes slugs if ≤ 5, else "see autofeed-report")>.
    Coverage <prev_coverage_pct>%→<coverage_pct>% (<families_integrated_total>/<total_families>).
    files_mode_b_pending: []. ✅ **STABILITY POINT SP<1|2> ATTEINT** — Deferred-C=0,
    Deferred-S=<deferred_s>, Coverage=<coverage_pct>% (<families_integrated_total>/<total_families>),
    <total_rules> règles YAML, rule_trace_gaps=<rule_trace_gaps>.
    Recommandé : chorus-review-kb <sandbox>.
```

Where `<last_file_processed>` = the last file removed from `files_mode_b_pending`
(available from the previous pass's checkpoint), and `<total_rules>` = count of
all `.yml` files under `$SANDBOX/rules/`.

**Write 2 — Next step** (replace `** Next step #+BEGIN_EXAMPLE` block in `README.org`):

```org
** Next step
   #+BEGIN_EXAMPLE
   # ✅ SP<1|2> ATTEINT — <YYYY-MM-DD> (pass <passes_done>)
   # Deferred-C : 0 — all items closed
   # Deferred-S : <deferred_s> — structurally non-encodable (confirmed definitive)
   # Coverage finale : <coverage_pct>% (<families_integrated_total>/<total_families>)
   # files_mode_b_pending : [] — tous corpus traités
   # Recommended : chorus-review-kb <sandbox>
   #+END_EXAMPLE
```

After both writes, run `emacsclient --eval '(with-current-buffer (find-file-noselect
"$SANDBOX/README.org") (revert-buffer t t))'` if Emacs is open.

---

### Checkpoint JSON structure (reference)

```json
{
  "sandbox": "<name>",
  "started": "<ISO8601>",
  "status": "running|waiting|converged|stopped_max_passes|cancelled",
  "mode": "presplit|single",
  "phase": "A|B",
  "files_total": N,
  "files_mode_a_pending": ["003-crypto-asym.md", "004-gestion-cles.md"],
  "files_mode_b_pending": ["001-crypto-alea.md"],
  "current_file": "<NNN-slug.md>",
  "current_mode": "A|B",
  "passes_done": P,
  "max_passes": "2N",
  "coverage_pct": X,
  "families_integrated_total": 0,
  "families_deferred_total": 0,
  "families_oos_total": 0,
  "deferred_s": DS,
  "deferred_c": DC,
  "oos_reclassified": [{"section": "§3.2", "from": "⛔ OOS", "to": "⏭ Deferred"}],
  "last_update": "<ISO8601>",
  "converged": false,
  "next_action": "chorus-feed <sandbox> --unattended",
  "new_rules_this_pass": 0,
  "suggested_next_file": "<NNN-slug.md>|null",
  "deferred_unchanged_passes": 0,
  "families_closed_this_pass": 0,
  "unresolved_deferred_notes": [],
  "agents_modified": []
}
```

- `phase`: `"A"` while `files_mode_a_pending` is non-empty; `"B"` once Phase A is complete.
- `files_mode_a_pending`: files not yet initialized (Mode A). In `presplit` mode, each maps to one agent.
- `files_mode_b_pending`: files whose agent has residual Deferred after Mode A.
- `families_integrated_total` / `families_deferred_total` / `families_oos_total`:
  persisted running totals behind `coverage_pct` — see Step 3.5 for the
  incremental-update procedure (full re-scan is the exception, not the
  per-pass default).
- `new_rules_this_pass` / `suggested_next_file` / `deferred_unchanged_passes` /
  `families_closed_this_pass` / `unresolved_deferred_notes`: structured
  counterparts to `next_action`'s free text — see Step 4 for the exact
  computation of each. Written on every `waiting`/`stopped_max_passes`/
  `converged` checkpoint update, not only on the very first one shown above
  as a shape reference.
- **`agents_modified`** (array of slug strings): cumulative list of agent
  slugs for which at least one `.yml` rule or `.org` KB file was written or
  modified during this `--unattended` session. Updated after each processed
  file — append the slug if not already present. Used by Step 5.7 to scope
  `chorus-audit-rules` to only the modified agents, avoiding a full `--all`
  audit on a large sandbox when only 1–2 were actually touched.

> **Webapp integration (WEB-004):** poll `$SANDBOX/.chorus-unattended-state.json`
> every 2s via `/api/sandbox/:id/unattended-state`. Progress bar =
> `passes_done / max_passes * 100`. Cancel by writing `status: "cancelled"`.
> The checkpoint replaces the complex real-time SSE originally planned for
> WEB-004 Phase 1 — same UX, less code.
>
> **Structured fields consumption (added alongside `next_action`):** the
> webapp's "Confirmer → Feed" button renders conditional UI from
> `new_rules_this_pass` (badge, e.g. "+1 règle"), `deferred_unchanged_passes`
> (stagnation warning past a threshold, e.g. ≥2), and `suggested_next_file`
> (explicit "→ cible : <file>" label) — all without parsing `next_action`'s
> free text, which remains reserved for the ECA session prompt context (human/
> LLM-readable summary, not meant for UI regex matching). Keep both in sync:
> any future field renamed/removed here must be mirrored in the webapp's
> `readFeedStatus()` (`chorus/scanner.js` and `server/routes/scan.js`).

### Final report (`$SANDBOX/agent/autofeed-report-<NNN>.md`)

Written at convergence or `stopped_max_passes`. Contains:

- Run summary (files, passes, duration, coverage)
- Deferred-S residuals with motif (structural/too-ambiguous — corpus revision needed)
- Deferred-C residuals with motif (contextual — dependency or external norm)
- `⛔ OOS` definitive list
- OOS reclassified to Deferred (Step 0)
- CORPUS:unresolved residuals
- **`_rule_trace` coverage** — ✅ all covered, or ⚠️ N rules missing + `chorus-feed --enrich` recommendation (see Step 5.5)
- **"Corpus extensions suggested"** section (if any `external-norm` Deferred):

```markdown
## Corpus extensions suggested

The following sections are blocked on an external norm absent from the corpus.
Add the listed sources and re-run --unattended.

| Blocked section | Missing norm | Deferred motif |
|---|---|---|
| §3.2 — PQC algorithms | NIST SP 800-208 | external-norm |
```
