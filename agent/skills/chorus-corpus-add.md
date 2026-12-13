# chorus-corpus-add

> Trigger: `chorus-corpus-add <sandbox> <fichier> [options]`
> Agent: `architect`

## Purpose

Single entry point to add a file to the corpus of a sandbox whose KB is already
initialised (at least one `chorus-feed` Mode A completed, `SCOPING.md` confirmed).

Today, the operator must work around this manually — risks documented in §2 of the
spec: `SCOPING.md` desync, unclassified source, KB partially updated after
interruption. This skill orchestrates the complete 8-phase workflow with:
- mandatory git snapshot before any write,
- impact report + operator confirmation before patches,
- safe rollback at any point.

## Interface

```
chorus-corpus-add <sandbox> <fichier> [options]
```

| Option | Effect |
|---|---|
| `--kind amendment\|new-source\|context` | Force classification (otherwise proposed by Phase 3, confirmed by operator) |
| `--source <ID>` | Tie the file to an existing source in `CORPUS-DIRECTIVES.md` (amendment case) |
| `--dry-run` | Run Phases 0–4, produce `corpus-add-report.md`, write nothing else |
| `--no-feed` | Stop after patches (Phase 5), do not relay to `chorus-feed --enrich` |
| `--rollback <NNN>` | Restore git snapshot + delete branch; see § Rollback |
| `--force` | Bypass a present `.chorus-wip.md` |

The input file may be `.pdf`, `.docx`, `.xlsx`, `.md`. Non-`.md` files are
converted first via the appropriate skill (`chorus-pdf`, `chorus-word`,
`chorus-excel`), then validated with `chorus-markdown`.

---

## Initialisation

```
SANDBOX = $SANDBOXES/<sandbox>
```

If `--rollback <NNN>` is present: jump directly to § Rollback. No other phase runs.

---

## Phase 0 — Pré-vol (aucune écriture)

> All checks are read-only. Any failing check stops the skill with an actionable
> message. All checks must pass before Phase 1 starts.

### 0.1 — `.chorus-wip.md` check

```python
import os
wip_path = os.path.join(SANDBOX, '.chorus-wip.md')
if os.path.exists(wip_path):
    with open(wip_path) as f:
        content = f.read()
```

If present and `--force` is NOT set:

```
⛔ chorus-corpus-add — previous operation incomplete.

.chorus-wip.md content:
<content>

Options:
  (1) Continue the in-progress operation (finish Phase B4.5 of chorus-feed --enrich,
      then come back to Phase 7 of this run).
  (2) Rollback: chorus-corpus-add <sandbox> --rollback <NNN>
      (restores git snapshot, deletes branch)
  (3) Force past this check: chorus-corpus-add <sandbox> <file> --force
      (only if you are certain the previous operation left a consistent state)
```

If `--force` is set: log a warning and continue.

### 0.2 — `SCOPING.md` checks

```python
scoping_path = os.path.join(SANDBOX, 'SCOPING.md')
if not os.path.exists(scoping_path):
    # HARD STOP — redirect to chorus-corpus-scoping
```

```
⛔ chorus-corpus-add — no SCOPING.md found in <sandbox>.

This sandbox has not been scoped yet. Run:
  chorus-corpus-scoping <sandbox>
Then confirm the SCOPING.md, run chorus-feed once, and retry.
```

```python
with open(scoping_path) as f:
    scoping_content = f.read()

if 'status: DRAFT' in scoping_content or 'status: PENDING' in scoping_content:
    # HARD STOP — SCOPING.md must be CONFIRMED
```

```
⛔ chorus-corpus-add — SCOPING.md is in DRAFT/PENDING status in <sandbox>.

Confirm the SCOPING.md first (run chorus-corpus-scoping <sandbox> and validate
the proposed structure), then retry.
```

```python
if 'status: CONFIRMED' not in scoping_content:
    # HARD STOP — unknown status
```

### 0.3 — Partial pre-split recovery check

If `corpus/` contains files with `# AGENT:` headers but their count does not match
the number of agents declared in `SCOPING.md`:

```
⛔ chorus-corpus-add — partial pre-split state detected in <sandbox>.

Agent files in corpus/ are incomplete:
  Found: <list>
  Expected per SCOPING.md: <list>

Apply the "Partial pre-split recovery rule" from chorus-corpus-scoping first.
```

### 0.4 — Git state checks

```bash
cd $SANDBOX
git rev-parse --git-dir > /dev/null 2>&1   # is it a git repo?
git status --porcelain                      # is working tree clean?
git rev-parse --abbrev-ref HEAD             # capture B0 (current branch)
```

**Not a git repository:**
```
⛔ chorus-corpus-add — <sandbox> is not a git repository.

This skill requires git for safe snapshot and rollback. Initialise:
  cd <sandbox> && git init && git add -A && git commit -m "init"
Then retry.
```

**Working tree dirty:**
```
⛔ chorus-corpus-add — working tree is not clean in <sandbox>.

Uncommitted changes detected:
<git status output>

Please commit or stash your changes before running chorus-corpus-add.
```

**Detached HEAD:**
```
⛔ chorus-corpus-add — detached HEAD state in <sandbox>.

Place yourself on a named branch first:
  git checkout -b <branch-name>
Then retry.
```

Capture `B0 = $(git rev-parse --abbrev-ref HEAD)`.

### 0.5 — Input file checks

```python
import hashlib

# Resolve the input file path
input_path = os.path.abspath(fichier)
if not os.path.exists(input_path):
    # HARD STOP
```

```
⛔ chorus-corpus-add — file not found: <fichier>
```

Compute the SHA-256 hash of the input file. Scan `corpus/` for files with the
same hash (duplicate detection):

```python
def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()

input_hash = sha256(input_path)
corpus_dir = os.path.join(SANDBOX, 'corpus')

for existing in os.listdir(corpus_dir):
    existing_path = os.path.join(corpus_dir, existing)
    if os.path.isfile(existing_path) and sha256(existing_path) == input_hash:
        # HARD STOP — duplicate
```

```
⛔ chorus-corpus-add — duplicate file detected.

<fichier> (SHA-256: <hash>) is identical to an existing corpus file:
  <existing_path>

No action required — the file is already in the corpus.
```

### 0.6 — Remote check (corpus confidentiality)

```bash
cd $SANDBOX && git remote -v
```

If any remote URL is public (github.com without authentication, http:// without
credentials), log a warning:

```
⚠️  chorus-corpus-add — public remote detected: <url>

The corpus branch will NOT be pushed automatically.
Corpus text is considered private — only formalised YAML rules are publishable.
If this remote is intended to be private, ignore this warning.
```

The skill never runs `git push` automatically; this check is informational only.

---

## Phase 1 — Snapshot git

> This phase creates the safety net. All subsequent writes are on a dedicated
> branch; `B0` is never touched until the operator decides to merge (Phase 8)
> or rollback.

### 1.1 — Determine NNN

```python
# Find next NNN: highest existing corpus/NNN-*.md number + 1
import re, os, glob

corpus_dir = os.path.join(SANDBOX, 'corpus')
existing = glob.glob(os.path.join(corpus_dir, '*.md'))
nums = []
for f in existing:
    m = re.match(r'^(\d{3})-', os.path.basename(f))
    if m:
        nums.append(int(m.group(1)))

NNN = str(max(nums) + 1 if nums else 1).zfill(3)
```

### 1.2 — Slug derivation

Derive `<slug>` from the input filename (lowercase, hyphens, max 30 chars):

```python
import re
raw = os.path.splitext(os.path.basename(input_path))[0]
slug = re.sub(r'[^a-z0-9]+', '-', raw.lower()).strip('-')[:30]
```

### 1.3 — Annotated git tag

```bash
cd $SANDBOX

# Capture KB hash if present
KB_HASH=$(cat agent/.kb-hash 2>/dev/null || echo "unknown")

# Annotated tag — message = manifest
git tag -a "corpus-add/pre-${NNN}" -m "$(cat <<EOF
chorus-corpus-add snapshot
date: $(date -u +%Y-%m-%dT%H:%M:%SZ)
sandbox: <sandbox>
file: $(basename $input_path)
file_hash: <input_hash>
nnn: ${NNN}
slug: ${slug}
kb_hash: ${KB_HASH}
skill_version: ENG-103
base_branch: ${B0}
EOF
)"
```

### 1.4 — Dedicated branch

```bash
git switch -c "corpus-add/${NNN}-${slug}"
```

Log:
```
✅ Phase 1 — Snapshot created.
   Tag   : corpus-add/pre-<NNN>
   Branch: corpus-add/<NNN>-<slug>  (from <B0>)
   KB hash: <KB_HASH>
```

---

## Phase 2 — Normalisation et numérotation

### 2.1 — Corpus conversion gate (ENG-077)

If the input file is NOT `.md`:

| Extension | Skill |
|---|---|
| `.pdf` | `chorus-pdf <sandbox> <file> --hybrid` (default if API key present) |
| `.docx` | `chorus-word <sandbox> <file>` |
| `.xlsx`, `.csv` | `chorus-excel <sandbox> <file>` |

After conversion, run `chorus-markdown` validation (mandatory, non-blocking):

```
chorus-markdown <sandbox> <converted.md> --report
```

If `chorus-markdown` returns H1 findings (❌ HARD STOP level), log:

```
⚠️  chorus-corpus-add — chorus-markdown reported H1 findings on <converted.md>.
    Review the fidelity report before continuing.
    The file has been placed in corpus/ but Phase 2 is paused.
    Re-run after fixing the conversion issues, or proceed with --force.
```

### 2.2 — Copy and rename

```bash
TARGET="${corpus_dir}/${NNN}-${slug}.md"
cp "<converted_or_input>.md" "${TARGET}"
```

### 2.3 — Metadata extraction

Extract from the file header or content:

```python
# Fields to extract: title, publisher, version, date, article identifiers
# Any field that cannot be resolved → UNKNOWN
metadata = {
    'title':      extract_title(TARGET),       # or UNKNOWN
    'publisher':  extract_publisher(TARGET),   # or UNKNOWN
    'version':    extract_version(TARGET),     # or UNKNOWN
    'date':       extract_date(TARGET),        # or UNKNOWN
    'has_articles': bool(re.search(r'\bArt(?:icle)?\.?\s*\d+', open(TARGET).read()))
}
```

For each `UNKNOWN` field, ask the operator:

```
⚠️  Metadata incomplete for corpus/<NNN>-<slug>.md:
   - version: UNKNOWN
   - date:    UNKNOWN

Please provide this information (or confirm 'UNKNOWN' is acceptable):
  version [UNKNOWN]: _
  date    [UNKNOWN]: _
```

> If `--dry-run` is active and metadata is UNKNOWN: record as UNKNOWN in the
> report without blocking.

### 2.4 — `index.org` entry

Append to `$SANDBOX/index.org` under `* Integrated corpus`:

```org
** corpus/<NNN>-<slug>.md
:PROPERTIES:
:DATE:      <date>
:SOURCE:    <title> (<publisher> <version>)
:HASH:      <input_hash>
:ADDED_BY:  chorus-corpus-add ENG-103
:END:
```

### 2.5 — Commit

```bash
cd $SANDBOX
git add "corpus/${NNN}-${slug}.md" index.org
git commit -m "corpus-add: normalisation — ${NNN}-${slug}"
```

Log:
```
✅ Phase 2 — File normalised.
   corpus/<NNN>-<slug>.md  (SHA-256: <hash>)
   Metadata: title=<title> publisher=<publisher> version=<version> date=<date>
```

---

## Dry-run mode

If `--dry-run` was passed:

- Phase 0: execute fully (all checks, no writes).
- Phase 1: **skip** (no tag, no branch; a warning notes that no snapshot was taken).
- Phase 2: execute steps 2.1–2.3 (conversion + metadata), **do not copy the file**
  into `corpus/`, do not write `index.org`, do not commit.
- Phase 3: execute fully (classification proposal).
- Phase 4: execute fully (delta analysis).
- Phase 5: generate diff previews, **do not write anything**.
- Phases 6–8: **skip**.
- Write `corpus-add-report.md` (see § Report).

```
ℹ️  --dry-run active — no files written, no git commits, no git tag.
    See corpus-add-report.md for the full impact analysis.
```

---

## Rollback

Invoked via `chorus-corpus-add <sandbox> --rollback <NNN>`.

```bash
cd $SANDBOX

BRANCH="corpus-add/${NNN}-${slug}"
TAG="corpus-add/pre-${NNN}"

# Determine slug from tag message if not known
SLUG=$(git tag -n1 ${TAG} | grep -oP 'slug: \K\S+')

# Confirm with operator
echo "⚠️  This will DELETE branch ${BRANCH} (non-merged) and restore B0."
echo "    Tag ${TAG} will be KEPT as a historical marker."
echo "    .chorus-wip.md will be removed if present."
echo "    .kb-hash will be invalidated."
echo ""
echo "    Continue? [y/N]"
```

On confirmation:

```bash
# Switch back to B0
git switch ${B0}

# Delete the corpus-add branch (force, may be non-merged)
git branch -D "corpus-add/${NNN}-${slug}"

# Clean up WIP marker if present
rm -f "${SANDBOX}/.chorus-wip.md"

# Invalidate .kb-hash
rm -f "${SANDBOX}/agent/.kb-hash"

echo "✅ Rollback complete."
echo "   Branch corpus-add/${NNN}-${slug} deleted."
echo "   Tag corpus-add/pre-${NNN} preserved."
echo "   Back on branch: ${B0}"
```

Log any files that were NOT under git tracking at snapshot time (from `.gitignore`
scan) — these cannot be restored automatically:

```
⚠️  The following files were not tracked by git and cannot be automatically restored:
   - agent/.kb-hash          → deleted (above)
   - .last-check-results.json → may still reflect pre-add state
   Review manually if needed.

---

## Phase 3 — Classification

> Determines whether the new file is an `amendment`, a `new-source`, or `context`.
> Classification determines which patches are written in Phase 5 and whether rules
> will be generated from this file in Phase 7.

### 3.1 — Forced classification (`--kind`)

If `--kind <value>` was passed, skip the analysis and use that value directly.
Confirm with the operator:

```
ℹ️  Classification forced via --kind: <value>
    Continue? [Y/n]
```

### 3.2 — Automatic classification proposal

Analyse the metadata extracted in Phase 2 and the content of the file:

**Amendment indicators** (same source as an existing `CORPUS-DIRECTIVES.md` entry):
- Same publisher + same title root (fuzzy match ≥ 80%)
- Version is a minor increment of an existing pinned version
  (e.g. existing: `v1.0`, new: `v1.0.1` / `v1.0-errata` / `corrigendum`)
- File explicitly mentions "errata", "corrigendum", "révision mineure", "amendment"
- `--source <ID>` was provided and ties to an existing entry

**New-source indicators**:
- Different publisher, or same publisher with a substantially different title
- Version that does not inherit from any existing pinned version
- Explicitly normative or binding content (`shall`, `must`, `est tenu de`,
  `doit`, ISO/IEC/EN prefix, regulatory article identifiers)

**Context indicators**:
- No article identifiers (`Art. N`, `§ N`, `Section N`)
- Explicitly informative language (`for information only`, `guide`, `note`,
  `doctrine`, `recommandation`, `lignes directrices`, `informatif`)
- No binding clauses (`shall`/`must`/`doit`/`est tenu de`) in substantive sections
- Metadata fields both UNKNOWN (no version, no date) + no article identifiers

**Security rule (UNKNOWN metadata):**
If `version = UNKNOWN` **and** (`date = UNKNOWN` **or** no article identifiers):
- Block automatic `amendment` or `new-source` classification.
- Propose `context` as the safe default.
- Ask the operator explicitly:

```
⚠️  Classification blocked — insufficient metadata for <NNN>-<slug>.md:
    version: UNKNOWN   date: UNKNOWN

    Without reliable version or date, the file cannot be safely classified as
    'amendment' (no pinning target) or 'new-source' (no version to pin).

    Proposed default: context
    (no YAML rules will be generated from this file — thesaurus and context only)

    Override? [context] / amendment / new-source: _
```

### 3.3 — Operator confirmation

Present the classification decision:

```
📋 Classification proposal for corpus/<NNN>-<slug>.md:

   Kind        : <amendment | new-source | context>
   Confidence  : <high | medium | low>
   Rationale   : <one-line reason>

   Consequences:
   - amendment  → no new source line in CORPUS-DIRECTIVES.md; version pinning
                   updated only if confirmed; feed targets existing agents only
   - new-source → new entry in CORPUS-DIRECTIVES.md; full directives questions
                   (§ CORPUS-DIRECTIVES Phase 3); feed may target new agents
   - context    → no_auto_rules: true; thesaurus + context only; no YAML rules

   Confirm? [Y/n] or override [amendment / new-source / context]:
```

Record `CLASSIFICATION_CONFIRMED = true/false` for the report.

---

## Phase 4 — Analyse du delta (lecture seule)

> Read-only. Produces the structured data that fills `corpus-add-report.md` and
> powers the patch diffs of Phase 5. Runs in `--dry-run` mode.

### 4.1 — Section assignment

Apply the classification algorithm from `chorus-corpus-scoping` Phase 2 Steps 1–2
to each section of `corpus/<NNN>-<slug>.md`.

**Algorithm (reused from chorus-corpus-scoping):**

For each H2/H3 section of the file:

1. **STEP 0 — `CHORUS:no_auto_rules` markers:** if the section header or body
   contains a `CHORUS:no_auto_rules` marker, classify `CONTEXT-ONLY` immediately.

2. **STEP 0b — `CORPUS-DIRECTIVES.md` declarations:** if the sandbox has a
   `CORPUS-DIRECTIVES.md` with a `no_auto_rules:` block matching this section
   title/range, classify `CONTEXT-ONLY`.

3. **STEP 0c — Structural markers:** if the section is a table of contents,
   bibliography, definitions-only section, annex marked informative, or
   cross-reference table, classify `CONTEXT-ONLY`.

4. **Keyword + identifier scoring** against each agent's declared intent
   (from `SCOPING.md § Agents`):
   - Count binding clauses (`shall`, `must`, `doit`, `est tenu de`) → normative weight
   - Count article identifiers (`Art. N`, `§ N`, `Section N`) → coverage weight
   - Score each agent by keyword overlap with agent's Frame types and slot names
   - Best-scoring agent → candidate PRIMARY owner

5. **Classification decision:**
   - Score ≥ threshold **and** clear primary agent → `PRIMARY <agent>`
   - Score ≥ threshold **but** multiple agents tie → `SHARED <agent-A> <agent-B>`
   - Score < threshold → `CONTEXT-ONLY`
   - Explicitly informative → `OUT-OF-SCOPE`

**Output:** assignment table in the same format as `SCOPING.md § Corpus section assignment`.

### 4.2 — STRUCTURE-CHANGE test

For each `PRIMARY` section: verify that its dominant Frame type is declared in
`SCOPING.md § Domain Frames` for the target agent.

**STRUCTURE-CHANGE is raised if:**
- A PRIMARY section references a Frame type not declared in SCOPING.md
- A PRIMARY section uses slot names not declared in `## Control slots` or agent
  Frame definitions
- A PRIMARY section's content requires a cross-agent link not in `## Inter-Frame
  relationships`

```
🚩 STRUCTURE-CHANGE detected:
   Section "<title>" → PRIMARY but no agent covers Frame type "<type>"
   (or requires undeclared slot "<slot>")

   Impact:
   - Phase 5 will NOT patch ## Agents, ## Domain Frames, ## Control slots,
     ## BOARD slots in SCOPING.md
   - SCOPING.md will be set to DRAFT
   - You must run chorus-corpus-scoping [--split] to extend the structure,
     then retry chorus-corpus-add after SCOPING.md is re-confirmed
```

### 4.3 — Thesaurus delta

```python
# Load existing thesaurus (global.org + client shard if present)
thesaurus_global = load_org(os.path.join(SANDBOX, 'agent', 'thesaurus', 'global.org'))

# Extract candidate terms from corpus/<NNN>-<slug>.md
# Heuristic: noun phrases adjacent to binding clauses, identifiers, slot-like tokens
new_terms = extract_candidate_terms(TARGET)

# Compare against existing aliases
conflicts  = []   # term exists with different canonical → risk of duplicate rule
new_entries = []  # term not in thesaurus → candidate to add
for term in new_terms:
    existing = lookup_thesaurus(thesaurus_global, term)
    if existing and existing['canonical'] != expected_canonical(term):
        conflicts.append({'term': term, 'existing': existing, 'new': term})
    elif not existing:
        new_entries.append(term)
```

### 4.4 — Threshold delta (heuristique)

> **[HEURISTIC]** No deterministic threshold comparator exists in the engine.
> This step uses regex-based extraction + slot name matching. Results are
> advisory and marked `[heuristic]` in the report.

```python
# Extract numeric thresholds from PRIMARY sections
# Pattern: <number> <unit> near a slot-like identifier
thresholds_new = extract_thresholds(TARGET)   # → [{slot, value, unit, article}]

# Load existing thresholds from YAML rules
thresholds_existing = extract_thresholds_from_yaml(
    glob.glob(os.path.join(SANDBOX, 'rules', '**', '*.yml'), recursive=True)
)  # → [{slot, value, unit, rule_id}]

# Compare by slot name
delta_thresholds = []
for t in thresholds_new:
    for e in thresholds_existing:
        if t['slot'] == e['slot']:
            if t['value'] != e['value']:
                delta_thresholds.append({'type': 'conflit', 'slot': t['slot'],
                    'new': t, 'existing': e})
            else:
                delta_thresholds.append({'type': 'complément', 'slot': t['slot'],
                    'new': t, 'existing': e})
            break
    else:
        delta_thresholds.append({'type': 'nouveau', 'slot': t['slot'], 'new': t})
```

### 4.5 — Cross-reference applicability

Check whether the cross-reference format declared in `CORPUS-DIRECTIVES.md`
(e.g. `CIR-1.0 Art.<N> ⇒ ARF-2.1 §<N>`) is applicable to the new file:

- Scan `corpus/<NNN>-<slug>.md` for article/section identifiers
- If the file has no numbered articles: flag `XREF-MISSING`
- If the format regex matches: flag `XREF-OK`

---

## Phase 5 — Patchs proposés

> Generates diff previews for CORPUS-DIRECTIVES.md and SCOPING.md (append-only).
> Nothing is written until the operator confirms. STRUCTURE-CHANGE → DRAFT + stop.

### 5.1 — STRUCTURE-CHANGE path

If Phase 4.2 raised `STRUCTURE-CHANGE`:

1. Set `SCOPING.md` status to `DRAFT`:
   ```python
   # Replace 'status: CONFIRMED' with 'status: DRAFT' in SCOPING.md
   ```
2. Commit:
   ```bash
   git add SCOPING.md
   git commit -m "corpus-add: STRUCTURE-CHANGE — SCOPING.md → DRAFT"
   ```
3. Stop with message:
   ```
   🚩 corpus-corpus-add stopped at Phase 5 — STRUCTURE-CHANGE.

   SCOPING.md has been set to DRAFT.

   Next steps:
     1. chorus-corpus-scoping <sandbox> [--split]
        (extend agents / Frames / slots to cover the new file's domain)
     2. Confirm the updated SCOPING.md
     3. Re-run: chorus-corpus-add <sandbox> corpus/<NNN>-<slug>.md --kind <kind>

   The file corpus/<NNN>-<slug>.md is in place and committed.
   The git branch corpus-add/<NNN>-<slug> is still active.
   ```

### 5.2 — CORPUS-DIRECTIVES.md patch

**Only for `new-source` classification.**

Generate append-only diff:

```
## Proposed additions to CORPUS-DIRECTIVES.md

--- CORPUS-DIRECTIVES.md (current)
+++ CORPUS-DIRECTIVES.md (patched)
@@ Sources table @@
+| <NNN>-<slug> | <title> | <publisher> | <version> | <type> | <yes/no> |

@@ Version pinning notes @@
+- <NNN>-<slug>: pinned to version <version> (added <date> via chorus-corpus-add)

@@ no_auto_rules justification (if applicable) @@
+(added only if context sections detected)
```

For `amendment` classification: only update the version pinning note for the
amended source (do not add a new source line).

For `context` classification:
```
@@ no_auto_rules justification @@
+- corpus/<NNN>-<slug>.md — <reason> (added <date>, classification: context)
```

Apply the four structuring questions from `chorus-corpus-directives` for
`new-source` classification:
1. Is this source binding (`binding`) or technical-reference?
2. Version to pin?
3. Any sections to exclude via `no_auto_rules`?
4. Thesaurus seed entries from this source?

### 5.3 — SCOPING.md patch

**Always (for all classification types).**

Generate append-only diff:

```
## Proposed additions to SCOPING.md

--- SCOPING.md (current)
+++ SCOPING.md (patched)
@@ Corpus reviewed @@
+| corpus/<NNN>-<slug>.md | <title> | <version> | <date> | <classification> |

@@ Corpus section assignment @@
+(rows from Phase 4.1 assignment table)
+| <section-title> | <PRIMARY/SHARED/CONTEXT-ONLY/OUT-OF-SCOPE> | <agent(s)> |

@@ Open questions for the operator @@
+(any UNKNOWN fields, any thesaurus conflicts, any XREF-MISSING)
```

> No modifications to `## Agents`, `## Domain Frames`, `## Control slots`,
> `## BOARD slots`, or `## Inter-Frame relationships` — append-only rule.

### 5.4 — Thesaurus seed patch

Propose additions to `CORPUS-DIRECTIVES.md § Thesaurus seed` for `new_entries`
identified in Phase 4.3:

```
## Proposed thesaurus seed additions

+<term> → <candidate_canonical>   (confidence: <high|medium|low>)
...
```

### 5.5 — Operator confirmation

Present the full diff to the operator:

```
📋 Phase 5 — Proposed patches for corpus/<NNN>-<slug>.md

[CORPUS-DIRECTIVES.md diff — if applicable]
[SCOPING.md diff]
[Thesaurus seed diff — if applicable]

Apply these patches? [Y/n]
```

If operator declines (`n`):

```
ℹ️  Patches declined. Stopping.
    The file corpus/<NNN>-<slug>.md is in place (committed in Phase 2).
    Branch corpus-add/<NNN>-<slug> is still active.
    Re-run with adjusted --kind or modify the files manually, then:
      chorus-corpus-add <sandbox> corpus/<NNN>-<slug>.md --kind <kind>
```

If operator confirms: apply patches and commit:

```bash
# Write patched files
git add CORPUS-DIRECTIVES.md SCOPING.md
git commit -m "corpus-add: patchs directives/scoping — ${NNN}-${slug}"
```

Log:
```
✅ Phase 5 — Patches applied.
   CORPUS-DIRECTIVES.md: +<N> lines
   SCOPING.md: +<M> lines
```

If `--dry-run`: skip operator confirmation and application; include diffs in report only.
If `--no-feed`: stop here after Phase 5. Report is written (§ Report). Log:
```
ℹ️  --no-feed active. Stopping after Phase 5.
    Run chorus-feed --enrich <sandbox> manually when ready.

---

## Phase 6 — Fichiers par agent (pre-split mode)

> Only runs when the sandbox uses the pre-split corpus layout:
> `corpus/NNN-<agent>.md` files with `# AGENT: <agent-slug>` headers.
> If no agent files exist in `corpus/`, this phase is skipped.

### 6.1 — Detection

```python
agent_files = {
    f: open(os.path.join(corpus_dir, f)).read()
    for f in os.listdir(corpus_dir)
    if f.endswith('.md') and '# AGENT:' in open(os.path.join(corpus_dir, f)).readline()
}
presplit_mode = bool(agent_files)
```

If `presplit_mode = False`: log `ℹ️  Pre-split mode not active — Phase 6 skipped.`
and proceed to Phase 7.

### 6.2 — Targeted agents

From the Phase 4.1 assignment table, collect the set of agents that have at least
one `PRIMARY` or `SHARED` section in `corpus/<NNN>-<slug>.md`.

Agents with no assigned sections in the new file: **not modified** (idempotence).

### 6.3 — Append sections to agent files

For each targeted agent `<agent-slug>`:

1. Identify the corresponding agent corpus file:
   `corpus/<existing-NNN>-<agent-slug>.md`

2. Extract PRIMARY and SHARED sections from `corpus/<NNN>-<slug>.md` assigned to
   this agent.

3. Append to the agent file, preceded by a provenance header:

```markdown
<!-- corpus-add: appended from corpus/<NNN>-<slug>.md — <date> -->
<!-- section: <section-title> | classification: <PRIMARY|SHARED> -->

<section content>
```

4. Mark the agent as "needs re-enrichment":
   ```python
   agents_to_enrich.append(agent_slug)
   ```

### 6.4 — Commit

```bash
git add corpus/
git commit -m "corpus-add: fichiers agent mis à jour — ${NNN}-${slug}"
```

Log:
```
✅ Phase 6 — Agent files updated.
   Agents touched: <agent-A>, <agent-B>
   Agents untouched (idempotent): <agent-C>, <agent-D>
```

---

## Phase 7 — Relais vers `chorus-feed --enrich` (Mode B)

> Passes control to `chorus-feed --enrich` for the actual rule/KB generation.
> This skill does NOT generate YAML rules itself.

### 7.1 — Pré-conditions check

Before launching Mode B, verify:

- `SCOPING.md` status is `CONFIRMED` (Phase 5 may have set it to DRAFT if
  STRUCTURE-CHANGE — in that case Phase 7 never runs)
- `CORPUS-DIRECTIVES.md` is consistent with the new source (patched in Phase 5)
- Agent files are up to date (Phase 6 or pre-split not active)

### 7.2 — Write `.chorus-wip.md`

```markdown
# chorus-corpus-add WIP checkpoint
sandbox: <sandbox>
corpus: corpus/<NNN>-<slug>.md
started: <date>
phase: 7 — relais chorus-feed --enrich
branch: corpus-add/<NNN>-<slug>
status: IN_PROGRESS
```

### 7.3 — Agent targeting

Build the list of agents to enrich:
- If `presplit_mode`: use `agents_to_enrich` from Phase 6
- Otherwise: all agents that have PRIMARY sections in the new file (from Phase 4.1)
- For `context` classification: thesaurus pass only (no rules) — pass `--context-only`
  flag concept to Mode B (or run with minimal depth)

### 7.4 — Run Mode B

For each targeted agent (in pipeline order from `SCOPING.md § Pipeline`):

```
chorus-feed <sandbox> corpus/<NNN>-<slug>.md --enrich
```

Mode B behaviour (unchanged):
- Phase B-1: directives check (already updated in Phase 5 — simple verification)
- Phase B0–B4: incremental enrichment per agent
- Phase B4.5: coverage report + stability point check
- `.chorus-wip.md` managed by Mode B throughout

> Do not run Mode B in parallel across agents. Respect the pipeline order.
> At most one corpus file per Mode B invocation.

### 7.5 — `.chorus-wip.md` deletion

Deleted by Mode B on successful completion (Phase B4.5 clean exit). If still present
after Mode B: an error occurred — log and stop:

```
⚠️  .chorus-wip.md still present after chorus-feed --enrich.
    Mode B may have been interrupted. Options:
    (1) Re-run: chorus-feed <sandbox> corpus/<NNN>-<slug>.md --enrich
    (2) Rollback: chorus-corpus-add <sandbox> --rollback <NNN>
```

---

## Phase 8 — Comparaison avant / après

> Two-level comparison. Level 2 (verdict non-regression) is optional if no test
> projects exist in the sandbox.

### 8.1 — Level 1 — KB diff (git)

```bash
cd $SANDBOX
git diff "corpus-add/pre-${NNN}..HEAD" -- \
    agent/chorus/ rules/ lib/ Helpers*.pm
```

Summarise:
- Rules added / modified / deleted (by agent)
- Threshold changes (slot, old value, new value)
- Thesaurus additions

Output section in `corpus-add-report.md § Comparaison` (see § Report).

### 8.2 — Level 2 — Verdict non-regression (optional)

**Prerequisites:**
- Test project files (`project-*.json`) exist in the sandbox
- Reference run-reports from before the add are available (taken at Phase 0, or
  from an optional step 0b: `chorus-check --all` on existing projects before Phase 1)

If no project files exist:
```
ℹ️  Level 2 non-regression skipped — no test projects found in <sandbox>.
    Run chorus-create-project <sandbox> to generate test projects,
    then re-run chorus-check --all to establish a reference baseline.
```

If project files exist but no reference run-reports:
```
⚠️  No reference run-reports found (expected from before Phase 1).
    Level 2 comparison not available.
    Re-run chorus-check --all now to get the post-add baseline.
```

If reference run-reports available:

```bash
# Run chorus-check --all on the current state (post-feed)
# This generates new run-report-*.json files
chorus-check <sandbox> --all
```

Compare verdict by verdict:
```python
# For each project: compare expected_verdict vs actual verdict
# Any change on a project-*.json that was NOT modified by this add = unexplained change
unexplained = []
for project in test_projects:
    before = load_run_report_before(project)   # from reference
    after  = load_run_report_after(project)    # from chorus-check --all above
    for elem in after['elements']:
        b = find_element(before, elem['id'])
        if b and b['verdict'] != elem['verdict']:
            if project not in MODIFIED_BY_ADD:
                unexplained.append({...})
```

Report any unexplained verdict changes at the top of the comparison section.

### 8.3 — Decision

Present the comparison summary to the operator:

```
📋 Phase 8 — Comparison summary

Level 1 — KB changes:
  Rules added    : <N> (agents: <list>)
  Rules modified : <N> (agents: <list>)
  Thresholds     : <conflicts/complements/new>
  Thesaurus      : <N> new entries

Level 2 — Verdict non-regression: [OK | WARNING | SKIPPED]
  Unexplained changes: <N>  (see corpus-add-report.md § Comparaison)

Decision:
  (1) ✅ Merge — keep changes
         git merge --no-ff corpus-add/<NNN>-<slug>  (into <B0>)
  (2) ❌ Rollback — discard changes
         chorus-corpus-add <sandbox> --rollback <NNN>
  (3) 🔧 Correct — re-enrich a specific agent and re-compare
         chorus-feed <sandbox> corpus/<NNN>-<slug>.md --enrich
         (then re-run Phase 8 comparison)

Choice [1/2/3]:
```

**Merge path (choice 1):**

```bash
cd $SANDBOX
git checkout ${B0}
git merge --no-ff "corpus-add/${NNN}-${slug}" \
    -m "corpus-add: integrate corpus/${NNN}-${slug} [ENG-103]"
```

Log:
```
✅ Phase 8 — Merge complete.
   Branch corpus-add/<NNN>-<slug> merged into <B0>.
   Tag corpus-add/pre-<NNN> preserved as historical marker.
```

**Rollback path (choice 2):** execute § Rollback.

**Correct path (choice 3):** re-run `chorus-feed --enrich` on the targeted agent,
then loop back to Phase 8.

---

## Invariants (checked at end of Phase 8)

> These invariants are verified after the merge (or at end of `--dry-run` Phase 4).
> Any failing invariant is reported as a warning (non-blocking) with a remediation hint.

| ID | Invariant | Check |
|---|---|---|
| I1 | Every `corpus/*.md` has an entry in `index.org § Integrated corpus` and in `SCOPING.md § Corpus reviewed` | Scan `corpus/*.md`, cross-check both files |
| I2 | Every section of every corpus file has a row in `SCOPING.md § Corpus section assignment` | Parse section headers vs assignment table |
| I3 | Every source in `index.org` appears in `CORPUS-DIRECTIVES.md` (if file exists) with version pinned if binding | Cross-check source IDs |
| I4 | No YAML rule was generated from a `CONTEXT-ONLY`, `SHARED`, or `OUT-OF-SCOPE` section | Check `_rule_trace` corpus refs in generated YAML vs assignment table |
| I5 | KB org ↔ YAML sync (ENG-041) | `git diff HEAD -- agent/chorus/ rules/` — any YAML without corresponding `.org` update |
| I6 | `NNN` values are unique and continuous; no existing corpus file was modified (except agent files in Phase 6, which must be traced) | Hash check on pre-existing corpus files |
| I7 | `.chorus-wip.md` absent; `agent/.kb-hash` coherent with generated files | File existence + hash verification |

---

## Rapport `corpus-add-report.md`

Written to `$SANDBOX/corpus-add-report.md` after Phase 4 (and during `--dry-run`).
Updated after Phase 8 with the comparison results.

> This file is NOT committed to git (it may contain raw corpus text). Add to
> `.gitignore` if not already excluded.

```markdown
# Rapport d'ajout au corpus — <sandbox> — <YYYY-MM-DD>

**Fichier** : corpus/<NNN>-<slug>.md
**Hash**    : <SHA-256>
**Classification** : <amendment | new-source | context>
  Confirmée par l'opérateur : <oui | non | --kind forcé>
**Métadonnées** : title=<> publisher=<> version=<> date=<>
  Champs UNKNOWN : <list or none>
**Mode** : <normal | --dry-run | --no-feed>

---

## Affectation des sections

| Section | Classification | Agent(s) |
|---|---|---|
| <section-title> | PRIMARY / SHARED / CONTEXT-ONLY / OUT-OF-SCOPE | <agent-slug> |
...

## Impact sur les agents

| Agent | Statut | Sections touchées |
|---|---|---|
| <agent-slug> | à ré-enrichir / non touché | <list> |
...

## Thésaurus

### Entrées candidates (nouvelles)
| Terme | Canonique proposé | Confiance |
|---|---|---|
...

### Conflits
| Terme | Existant | Nouveau | Risque |
|---|---|---|---|
...

## Seuils [heuristique]

| Type | Slot | Valeur nouvelle | Valeur existante | Règle | Article |
|---|---|---|---|---|---|
| conflit / complément / nouveau | ... | ... | ... | ... | ... |
...

## Références croisées

Format déclaré : <XREF format from CORPUS-DIRECTIVES.md>
Statut : XREF-OK | XREF-MISSING | N/A

## Drapeaux

- STRUCTURE-CHANGE : <yes/no> — <reason if yes>
- UNKNOWN-VERSION  : <yes/no>
- UNKNOWN-DATE     : <yes/no>
- XREF-MISSING     : <yes/no>

## Patchs proposés (--dry-run) / Patchs appliqués

### CORPUS-DIRECTIVES.md
<diff or "N/A for context classification">

### SCOPING.md
<diff>

---

## Comparaison avant / après (rempli après Phase 8)

### Niveau 1 — Diff KB

```diff
<git diff corpus-add/pre-NNN..HEAD output>
```

### Niveau 2 — Non-régression des verdicts

| Projet | Élément | Verdict avant | Verdict après | Expliqué ? |
|---|---|---|---|---|
...

### Décision opérateur
<merge | rollback | correction en cours>
```

---

## MCP header

As required by ENG-097: any MCP tool call within this skill must include:
```
X-Chorus-Client: eca-skill-chorus-corpus-add
```
```
```
