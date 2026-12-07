# Instructions — Chorus Engine

> This file is read automatically at the start of any working session on this repository.
> It defines conventions, skill triggers, and contribution rules.

## Paths (relative to the repository root)

| Alias | Path |
|---|---|
| `$ENGINE` | `.` — repository root |
| `$SKILLS` | `./agent/skills/` — versioned ECA skills |
| `KB` | `./agent/org/` — Chorus Knowledge Base templates + pipeline index (versioned in git) |
| `$EAKB` | `./agent/kb/` — KB ECA sur les internals `Chorus::*` (versioned in git, excluded from CPAN) |
| `$SANDBOXES` | `./sandboxes/` — user sandbox working area (not committed) |
| `$WORKSPACE` | `workspace` (default) — per-sandbox reports output folder name, resolved as `$SANDBOX/$WORKSPACE/reports/` (not committed) |

> **Override:** if `$SANDBOXES` is redefined in a parent `AGENTS.md`,
> that definition takes precedence over this default. All skills use `$SANDBOXES` as the
> canonical sandbox root — never hardcode a parent directory path in a skill.

> **`$WORKSPACE` convention:** every report produced by `chorus-check`
> (`explain-*.md`, `synthese-*.md`), `chorus-import-project`
> (`import-report-*.org`, `align-review-*.org`, `import-batch-*.org`) and
> `chorus-audit-import` (`audit-import-*.md`) is written
> to `$SANDBOX/$WORKSPACE/reports/`, created automatically if absent. This keeps
> human-facing deliverables (reports) separate from the operational KB/YAML
> artefacts under `$SANDBOX/agent/`. Working files that are internal pipeline memory
> (`thesaurus.org` / `thesaurus/*.org`) stay in `$SANDBOX/agent/`.
> `.import-inventory-*.org` and `.import-alignment-*.org` follow the **`$WORKFILES_DIR`
> rule** (ENG-062): `$SANDBOX/agent/` for Scope=global, `$SANDBOX/workspace/<client>/`
> for Scope=`<client>` (keeping `agent/` free of project-scoped data).
> `project-import-*.json` is the
> one exception: it stays in `$SANDBOX/agent/` only for Scope=global imports — for a
> `$WORKSPACE/<client>/`-scoped import it is written to that same `<client>/` folder
> instead (see `chorus-import-project.md § "Output JSON location"`), so that a
> client's produced project JSON lives alongside its `sources/` and `reports/` rather
> than in a shared, unscoped location.

> **`$WORKSPACE/<client>/` convention (multi-client / multi-project sandboxes):**
> on a sandbox shared across several clients or project contexts (single engine,
> single KB — see `chorus-feed.md § Strict sandbox isolation` for why this differs
> from a per-client sandbox), sources and reports MAY be organised per client under:
> ```
> $SANDBOX/$WORKSPACE/<client>/sources/    ← engineer-deposited import sources
> $SANDBOX/$WORKSPACE/<client>/reports/    ← reports for imports run on that client
> ```
> `<client>` is a free-form label (client name, project family, business domain —
> whatever `chorus-import-project`'s `--context` mechanism is scoping against).
> This is **strictly opt-in**: a sandbox that never creates `<client>/sources/`
> subfolders keeps the flat `$SANDBOX/$WORKSPACE/reports/` layout exactly as today —
> no migration required, no behaviour change for single-project sandboxes.
> Only `chorus-import-project.md` currently derives behaviour (thesaurus `Scope`)
> from this structure — see that skill's "Thesaurus scoping by context" section for
> the exact detection rule. No other skill infers anything from `<client>/` presence.
>
> **Conformance rule — `sources/` and `reports/` are the only requirement:** a
> `$WORKSPACE/<client>/` folder is considered conformant to this convention **as soon
> as it contains both a `sources/` and a `reports/` subfolder** — regardless of
> whatever else it also contains. Any additional file or subfolder placed directly
> under `<client>/` (produced project JSON, reference fixtures, working notes, ad hoc
> scratch data, anything not fitting neatly into `sources/` or `reports/`) is
> **accepted and out of scope for this convention** — it is neither a violation nor
> something any skill needs to categorise, move, or reason about. Do not propose
> reorganising such extra content unless the engineer explicitly asks for it.

> **Two distinct KB locations:**
> `./agent/org/` (this repo) contains versioned KB **templates** and the pipeline index —
> used by skills at generation time.
> `./agent/kb/` (this repo) contains the **ECA knowledge base** on `Chorus::*` internals
> (pitfalls, architecture decisions, component docs) — versioned in git, excluded from CPAN
> via `MANIFEST.SKIP`. **Not optional:** read before any work on `lib/Chorus/*.pm`,
> updated in the same commit as any significant change to Perl source files.

## Project

- **Domain:** inference-based expert system, classic Perl 5
- **CPAN modules:** `Chorus::Expert`, `Chorus::Engine`, `Chorus::Frame`
- **Tracker:** `rt.cpan.org`, queues `Chorus-Expert` / `Chorus-Frame`
- **Commits:** conventional format (`type: message`) — no `eca.dev` footer, no `Co-Authored-By`

## Convention `claude-python`

> Applies to all projects using Python scripts that call the Anthropic API directly
> (vision, etc.), in particular Chorus scripts.

ECA authenticates via **Pro subscription (OAuth)** — the `ANTHROPIC_API_KEY` environment
variable is **not** set globally to prevent accidental switching to pay-per-token API mode.

For Python scripts that require `ANTHROPIC_API_KEY` (hybrid vision mode),
use the **`claude-python`** wrapper instead of `python3`:

```bash
claude-python /path/to/script.py [arguments...]
```

This wrapper:
- Reads the key from `~/.config/anthropic/api_key` (secure file, mode 600)
- Injects `ANTHROPIC_API_KEY` only for the Python subprocess
- Does **not** affect ECA authentication
- Automatically falls back to text mode if the key file is absent

Chorus scripts concerned: `chorus-pdf`, `chorus-word`, `chorus-excel`, `chorus-xml`,
`chorus-import-project` (auto-detection of hybrid mode via `probe_claude()`).

## Incremental generation — multi-artefact operations

When generating multiple artefacts for a sandbox (KB org files, YAML rules,
Helpers.pm, README updates), **write them incrementally** rather than all at once.

| Artefact type | Max per operation |
|---|---|
| `<slug>.org` (KB agent) / `Helpers.pm` | **1 file** — these require dense reasoning |
| YAML rules (`rules/<slug>/R<NN>-*.yml`) | **3 files** if ≤ 80 lines each · **2** if ≤ 120 lines · **1** if > 120 lines |
| `README.org` / `index.org` | bundleable with 1 lightweight artefact if ≤ 50 lines |

**Rationale:** generating many artefacts in a single operation risks context truncation
and leaves the sandbox in a partially consistent state if the operation is interrupted
mid-way (KB org missing while YAMLs already exist, README not updated, etc.).
Incremental writes make each step independently verifiable and recoverable.

## `.chorus-wip.md` — in-progress marker convention

For any multi-step operation that spans several writes (e.g. `chorus-feed --enrich`:
KB org + YAML rules + Helpers.pm + README), a `.chorus-wip.md` file **must** be
created in the sandbox root at the very start and deleted only on full completion.

| Event | Action |
|---|---|
| Start of multi-step operation | **Create** `$SANDBOX/.chorus-wip.md` |
| All artefacts written + README updated | **Delete** `$SANDBOX/.chorus-wip.md` |
| File still present at next invocation | Previous operation incomplete — **stop and warn** |

**`.chorus-wip.md` is never committed** (it is a transient signal, like a lock file).
Add it to `.gitignore` if not already excluded by the `sandboxes/` ignore rule.

The file content should identify the interrupted operation:
```markdown
# chorus-feed WIP checkpoint
sandbox: <name>
corpus: <filename>
started: <YYYY-MM-DD>
status: IN_PROGRESS
```

> Presence = incomplete. Absence = clean state.
> A coding agent encountering this file must not delete it silently —
> it must surface the interruption and let the user decide how to recover.
> Full protocol: `chorus-feed.md § WIP checkpoint check`.

## ⛔ `agent/` — commit rules

- `agent/skills/` — **must be committed**: versioned skills, integral to the engine
- `agent/org/` — **must be committed**: KB templates and agent index, versioned
- `agent/kb/` — **must be committed**: ECA KB on Chorus::* internals — update whenever `lib/Chorus/*.pm` changes significantly
- `agent/sessions/` — **never commit**: local session summaries
- Never run `git add agent/` as a bulk command — always use `git add agent/skills/` and `git add agent/org/` explicitly.
- `git add -A` or `git add .` are forbidden without prior verification of staged content.

### `agent/kb/` — update matrix

Each `agent/kb/` file has specific update triggers. The rule: **same session as the change that made it stale**.

| Event | KB file(s) to update |
|---|---|
| `lib/Chorus/Engine.pm` modified | `components.org` · `architecture.org` |
| `lib/Chorus/Frame.pm` modified | `components.org` · `pitfalls.org` |
| `lib/Chorus/Expert.pm` modified | `components.org` · `architecture.org` |
| New pitfall discovered (any source) | `pitfalls.org` |
| `chorus-templates.md` modified (guard added, bug fixed) | `templates.org` |
| `run.pl` output format changed (new field, timestamp format) | `pipeline-dataflow.org` · `templates.org` |
| Webapp scanner naming convention changed | `pipeline-dataflow.org` |
| Helpers.pm collision / naming convention changed | `helpers-pm.org` |
| New YAML DSL pattern or pitfall (from `chorus-audit-rules` finding) | `yaml-dsl-patterns.org` · `pitfalls.org` |
| New ADR accepted | `decisions/ADR-NNN.org` · `decisions/ADR-index.org` |
| `chorus-check` Phase 1.5 slot derivation logic changed | `templates.org` (§ T1 SLOTS_REQUIS) |

> **Scope:** `agent/kb/` is excluded from CPAN (`MANIFEST.SKIP`). These files are for
> ECA development sessions only — **never** load them from within a Chorus skill.
> Skills are operationally self-contained; the KB accelerates development work on skills
> and engine internals in Emacs-ECA sessions.

## KB org ↔ YAML sync

> **Context (ENG-041):** the `.org` agent files under `$SANDBOX/agent/chorus/` are the
> canonical source of truth for every rule. Four modification vectors can silently
> desynchronise the YAML rules from their `.org` definition:
>
> | Vector | Triggered by | Updates `.org`? |
> |---|---|---|
> | V1 — `chorus-feed` Mode A/B | corpus ingestion / `--enrich` | ✅ yes — only skill that keeps sync by design |
> | V2 — `chorus-check` Phase 1.5 | `chorus-check` (Steps 5b–5i) | ❌ no |
> | V3 — `chorus-fix` Bucket B | `chorus-fix` | ❌ no (single-responsibility by design) |
> | V4 — Direct edit | any manual or ECA edit of a `.yml` | ❌ no |

**Rule — mandatory for V4 (direct YAML edits):**

Whenever ECA directly writes or modifies a file matching `rules/<slug>/*.yml` in a
sandbox — outside of a `chorus-feed` or `chorus-fix` invocation — it **must** update
the corresponding Rule Catalog entry in `agent/chorus/<slug>.org` in the same
conversation turn, before ending the response.

The update must reflect:
- **CONDITION / EXCEPTION** changes (new guard, threshold adjustment, alias added)
- **New output slots** written by the rule's ACTION (add to Outgoing table + Slot dictionary)
- **Behavioural changes** on edge/error cases (update Constraints & Pitfalls if affected)
- **New rule files** added to `rules/<slug>/` (add row to Rule Catalog table)

> ⛔ **Never** commit a `.yml` change without a matching `.org` update in the same
> commit (or the immediately preceding one in the same session).
> Detection: `agent/.kb-hash` will be extended (ENG-041) to track YAML hashes
> alongside `.org` hashes — a mismatch will produce a warning in `chorus-check` Phase 0.

**Rule — advisory for V2/V3 (`chorus-check` Phase 1.5 / `chorus-fix`):**

When running `chorus-check` or `chorus-fix` and observing that YAML files were
patched (Steps 5b–5i fixups, or Bucket B patches), surface a summary of which
rules were modified and prompt the operator to review the corresponding `.org`
entries — these skills do not update `.org` automatically.

## Markdown → PDF conversion

- Always use `$ENGINE/scripts/md2pdf.py` to convert a Markdown (`.md`) file to PDF.
  Never use another tool/library (pandoc, wkhtmltopdf, etc.) for this conversion.

## Language & conventions

- **Perl 5.006+** — classic style (no Moose/Moo), `use strict; use warnings;`
- **YAML — default language: English** (`RULE`, `FIND`, `ACTION`, `PREMISES`).
  Use the French form (`REGLE`, `CHERCHER`, `EFFET`, `PREMISSES`) only when the corpus
  processed by `chorus-feed` is in French.
  The sub-keys `attribut` and `filtre` are invariant (no English alias in the engine).
- **Tests** — `Test::More`, suite in `t/`
- **Build** — `ExtUtils::MakeMaker` (`Makefile.PL`)

## Skill execution protocol (ENG-058)

> **Applies to any skill trigger received in a session.**

### Règle 1 — Lecture complète avant toute action

`eca__read_file` tronque à **2000 lignes** par défaut. Tout skill > 2000 lignes
sera tronqué au premier appel.

**⛔ Si la réponse contient `[CONTENT TRUNCATED]` → continuer la lecture avec
`line_offset` jusqu'à atteindre la fin du fichier (réponse sans truncation).**
Aucune action (génération de script, écriture de fichier, lancement de commande)
n'est autorisée tant que le skill n'est pas intégralement lu.

### Règle 2 — Plan `eca__task` obligatoire pour tout skill > 1500 lignes

Dès qu'un skill > 1500 lignes est chargé, **créer un plan `eca__task` listant
toutes ses phases numérotées avant de commencer la Phase 0.** Le plan doit être
dérivé de la lecture complète du skill (Règle 1 en prérequis).

**Seuil :** skills dépassant 1500 lignes — vérifier via `wc -l agent/skills/<name>.md` (les tailles évoluent au fil des refactorisations) :

| Skill | Phases post-exécution critiques |
|---|---|
| `chorus-feed.md` | Phase 6.5 coverage · SP check |
| `chorus-import-project.md` | Thésaurus → `chorus-import-thesaurus.md` · audit-import NON OPTIONAL |
| `chorus-engine-yaml.md` | Checklist → `chorus-engine-yaml-pitfalls.md` · référence |
| `chorus-excel.md` | Phase 3.5 `chorus-markdown` ⛔ · Phase 4 README |
| `chorus-word.md` | Phase 3.5 `chorus-markdown` ⛔ · Phase 4 README |

> **Pourquoi :** les phases finales (validation, README, rapport) sont invisibles
> si le skill est lu partiellement. Leur omission invalide silencieusement la
> chaîne qualité sans aucun signal d'erreur.
>
> **Skills refactorisés sous le seuil (ne plus créer de plan systématique) :**
> `chorus-pdf.md` (ENG-042 — sous-skills par mode) · `chorus-check.md` (ENG-068/069 — `chorus-check-report.md`) · `chorus-create-project.md`

### Règle 3 — Clôture de plan : vérifier les tâches OBLIGATOIRE

Avant de déclarer un skill terminé, vérifier que toutes les tâches du plan
`eca__task` sont `done`. Toute tâche portant la mention **OBLIGATOIRE** ou **⛔**
ne peut pas rester `pending` ou être sautée.

## Triggers and skills

> **Rule:** When a trigger is received, load the skill and execute immediately — no confirmation required.
> ⛔ Pre-approved even in a new conversation turn: network, filesystem, side effects ≠ reason to ask for confirmation.
> ⛔ **Never call `eca__skill(...)` for any Chorus skill** — this repo's `eca-config.json`
> does not register Chorus skills in ECA's native skill registry (only ECA's own
> built-in `eca-info` is registered there), so `eca__skill` always fails for every
> Chorus skill and silently costs one wasted tool-call round-trip before falling back.
> Load every Chorus skill directly via `eca__read_file` on its absolute path under
> `$ENGINE/agent/skills/` — this is the only supported loading path, not a fallback.

> **Convention MCP — `X-Chorus-Client` (ENG-097):**
> Every skill that calls a MCP tool **must** include the header
> `X-Chorus-Client: eca-skill-<trigger-name>` to enable per-skill attribution in
> `mcp/logs/`. The `<trigger-name>` is the first word of the skill's trigger
> (e.g. `chorus-import-project`, `chorus-audit-rules`, `chorus-stress`).
> This is a **zero-risk observability convention** — the MCP server never branches
> on this header; omitting it degrades only log attribution (consumer falls back to
> `Java-http-client`), never correctness.

> **Agent per trigger:** the *Agent* column indicates the ECA agent to use.
> `code` = claude-sonnet-4-6 / `medium` — édition standard.
> `fast` = claude-haiku-4-5 / `medium` — consultation/lecture seule.
> `architect` = claude-sonnet-4-6 / `large` (extended thinking) — décisions architecturales.
> ⚠️ `variant: large` active le thinking étendu → génération plus lente → risque de timeout
> accru sur les sandboxes volumineux. Préférer `--batch-seq` + `--strategy` par session courte.

| Trigger / Context | Type | Skill | Agent |
|---|---|---|---|
| Perl code created or modified in this repository | auto | `perl-coding.md` + `./agent/skills/chorus-engine.md` + **read `./agent/kb/components.org` + `./agent/kb/pitfalls.org` + `./agent/kb/helpers-pm.org` + `./agent/kb/templates.org` + `./agent/kb/pipeline-dataflow.org` before starting; update relevant KB files in the same session if internals change** | `architect` |
| `chorus-quickstart` | command | `./agent/skills/chorus-quickstart.md` — **pipeline overview**: Path A (real project via `chorus-import-project`) vs Path B (synthetic coverage via `chorus-create-project`), step-by-step from corpus to compliance report, reinforcement loop, sandbox layout | `fast` |
| `chorus-pdf <sandbox-name> <file.pdf> [--out <slug>] [--auto] [--hybrid] [--images] [--batch]` | command | `./agent/skills/chorus-pdf.md` — extracts PDFs → enriched corpus. **4 modes: default (auto-detect → `--hybrid` if API key present, otherwise pdfminer without API → `-text.txt`) · `--hybrid` (pdfminer + cropped vision → `-vision.md`, default when key present) · `--auto` (pdfminer + targeted LLM vision → `-vision.md`) · `--images` (LLM vision all pages → `-vision.md`).** Prerequisite for `chorus-feed` when the corpus contains PDFs. | `architect` |
| `chorus-word <sandbox-name> <file.docx> [--out <slug>] [--batch]` | command | `./agent/skills/chorus-word.md` — extracts Word documents (.docx) → enriched corpus. **2 modes: default (auto-detect → `--hybrid` if API key present, python-docx text + Claude vision on embedded images → `-vision.md`) · text fallback (python-docx only → `-text.txt`).** Tables reconstructed as Markdown pipe (merged-cell aware). XREF pass links figure identifiers to paragraph text. Prerequisite for `chorus-feed` when the corpus contains DOCX files. | `architect` |
| `chorus-excel <sandbox-name> <file.xlsx\|file.csv> [--out <slug>] [--sheet <name>] [--batch]` | command | `./agent/skills/chorus-excel.md` — extracts Excel (.xlsx) and CSV → enriched corpus. **3 modes: hybrid (openpyxl tables + Claude vision on embedded images/charts via LibreOffice → `-vision.md`) · text fallback (openpyxl tables + placeholders → `-text.txt`) · CSV auto-detected (csv.reader → Markdown pipe → `-text.txt`).** Multi-sheet output (`=== SHEET: name ===`), merged-cell aware, XREF pass links figure identifiers to cell values. Prerequisite for `chorus-feed` when the corpus contains XLSX/CSV files. | `architect` |
| `chorus-feed <sandbox-name> <corpus>` | command | `./agent/skills/chorus-feed.md`
| `chorus-feed <sandbox-name> --unattended [--corpus-dir <path>] [--max-passes N]` | command | `./agent/skills/chorus-feed.md` § Mode D — one session = one corpus file; checkpoint `.chorus-unattended-state.json`; prereq: `SCOPING.md` confirmed + `CORPUS-DIRECTIVES.md` | `architect` | — enriches sandbox knowledge: KB org per agent + YAML (Mode A init / Mode B incremental enrichment). Phase 1.0: pre-annotation scan (`CHORUS:no_auto_rules` markers) excludes doctrinal sections (15–25% of large corpora) from analysis before Phase 1.1. Pre-split mode (when agent files from `chorus-corpus-scoping` Phase 2 exist): runs Mode A once per agent file, enforces `no_auto_rules` on CONTEXT/SHARED sections — virtually eliminates structural `⏭ Deferred`. Phase 6.5: coverage report with mandatory too-ambiguous retry (Step 2b), CORPUS: header audit (Step 1b), stability point check (Step 4b) → `chorus-review-kb` suggested only at SP1/SP2. Convergence loop: SP1/SP2 → review-kb → strengthen → stress → enrich → repeat until Deferred=0 + CORPUS:unresolved=0 + Uncovered=0 + Orphan=0 + strengthen gaps=0. Loads `chorus-corpus-directives.md` only when ≥2 independently-versioned normative sources; auto-loads `chorus-corpus-scoping.md` on corpora >2 files or >~50 pages. | `architect` |
| `chorus-corpus-directives <sandbox-name> [--init]` | command | `./agent/skills/chorus-corpus-directives.md` — domain-agnostic pre-flight gate: settles version pinning, `no_auto_rules` scope, thesaurus seed, and cross-reference format for a sandbox before/during `chorus-feed`. Creates/updates `sandboxes/<sandbox-name>/CORPUS-DIRECTIVES.md` | `architect` |
| `chorus-corpus-scoping <sandbox-name> [--corpus <file(s)>] [--split] [--rescan]` | command | `./agent/skills/chorus-corpus-scoping.md` — domain-agnostic pre-`chorus-feed` structural scoping gate: proposes agents, Frames, inter-Frame relationships, control slots (`_DEFAULT`/`_NEEDED`/`_AFTER`/`_BEFORE`/`_REQUIRE`), BOARD slots, and pipeline order → `SCOPING.md`, held for operator confirmation before any KB/YAML/Helpers.pm is generated. **Phase 2 (auto after CONFIRMED or via `--split`):** multi-target corpus pre-split — extracts one focused corpus file per agent (`corpus/NNN-<slug>.md`), each section tagged `PRIMARY`/`SHARED`/`CONTEXT`. Classification uses (1) inline `CHORUS:no_auto_rules` markers, (2) `CORPUS-DIRECTIVES.md` `no_auto_rules` declarations (STEP 0, takes precedence over keyword scoring), (3) keyword + identifier scoring against agent intents. Deterministic section ordering: primary key = source file number, secondary = position within file. Handles partial pre-split resumption automatically. `--split`: force Phase 2 regeneration. `--rescan`: force Phase 1 re-analysis (resets to DRAFT, deletes agent files). | `architect` |
| `chorus-check <sandbox-name> <project-file> [--all] [--explain] [--summary]` | command | `./agent/skills/chorus-check.md` — generates Feed+Agent+Expert+run.pl from the KB, runs the pipeline, produces the compliance report. `--all`: runs all `projet-*.json` in the sandbox and produces a synthesis table. `--explain`: rule-by-rule human-readable explanation per NON_CONFORME/`_a_confirmer` element (substantive non-conformity vs. terminology-mapping anomaly classification) → `agent/explain-<slug>-NNN.md`. `--summary`: one-page consultation-friendly synthesis (headline figures + recommendation) → `agent/synthese-<slug>-NNN.md` | `architect` |
| `chorus-schema-export <sandbox-name>` | command | `./agent/skills/chorus-schema-export.md` — derives a versioned JSON Schema contract from the stabilised KB (reuses `chorus-check` Phase 1.5 slot analysis). Enables project-JSON validation independent of any LLM-based alignment step — prerequisite for future `chorus-check --package`. See design rationale in `agent/org/proposals/production-packaging.org` | `architect` |
| `chorus-create-project <sandbox-name> <file.json> [--batch] [--batch-seq] [--strategy iso|edges|cross|scale]` | command | `./agent/skills/chorus-create-project.md` — creates a JSON project file from the KB (slots, thresholds, conforming/KO variants) — ⛔ never reads Helpers.pm or Feed.pm. `--batch`: 4 sub-agents en parallèle (risque timeout sur grands sandboxes). `--batch-seq`: ✅ Phase 0+1 une fois → écrit `.chorus-batch-ctx.md` → affiche 4 commandes `--strategy` à lancer chacune dans une session séparée. `--strategy <slug>`: génère exactement un fichier ciblé — ⚠️ peut encore timeout sur très grands sandboxes (variant: large + volume JSON élevé). | `architect` |
| `chorus-stress <sandbox-name> [--slots <s1,s2,...>] [--families <f1,f2,...>] [--out <dir>]` | command | `./agent/skills/chorus-stress.md` — generates adversarial stress-test project JSON files: boundary values (exact/below/above each numeric threshold), missing mandatory slots (`_DEFAULT`/`_NEEDED` handling), rare edge combinations (`Contraintes & Pitfalls`), `_AFTER` propagation chains, and qualifier-sensitive rules. Expected results computed **deterministically** from threshold_registry — never by LLM inference. Run after `chorus-create-project --batch`, before `chorus-check --all`. ⚠️ `--out <subdir>` hides files from `chorus-check --all` (default: `$SANDBOX/`). | `architect` |
| `chorus-strengthen <sandbox-name>` | command | `./agent/skills/chorus-strengthen.md` — runs the full project suite (typical + stress), classifies discordances (rule too strict / too permissive / Feed gap), produces a structured gap report and an enrichment roadmap for `chorus-feed --enrich` | `architect` |
| `chorus-review-kb <sandbox-name> [--agent <slug>] [--format html\|org] [--decisions <file>] [--min-coverage N]` | command | `./agent/skills/chorus-review-kb.md` — produces a corpus-coverage review: interactive HTML viewer (article → rule → Helper mapping, Validate/Flag buttons for domain expert) + machine-readable org report. Detects uncovered articles, orphan CORPUS references, rules without traceability. `--decisions <file>`: loads expert decisions exported from the HTML viewer, updates the org report, and generates `corpus-correctif-<NNN>.txt` for `chorus-feed --enrich`. Run after `chorus-feed`, before the automated test pipeline. ⚠️ `--format org` skips HTML generation (recommended for large corpora). | `architect` |
| `chorus-compare-kb <sandbox-A> <sandbox-B> [--step <0\|1\|2\|3\|4\|5\|W>] [--thesaurus <file>] [--out <matrix-file>] [--no-witness] [--report [--report-lang fr\|en] [--report-out <file>]]` | command | `./agent/skills/chorus-compare-kb.md` — cross-sandbox KB comparison: identifies structural divergences, coverage gaps, and legal divergences (threshold · scope · obligation) between two sandboxes modelling related normative corpora. Output: `compare/<A>-vs-<B>/matrix-compare.org`. Prereq: `chorus-review-kb --format org` on both sandboxes. `--step N`: run only phase N. `--no-witness`: skip Phase W (engine-level witness test via chorus-stress). `--report`: post-process the matrix into a legally-focused comparison report for external readers (no Chorus technical terms — see `chorus-compare-kb.md § Option --report`); produces `rapport-comparatif-<A>-vs-<B>.md` + PDF. | `architect` |
| `chorus-showcase <sandbox-name> [--out <file.html>] [--audience business\|technical] [--agents <slug1,slug2,...>]` | command | `./agent/skills/chorus-showcase.md` — generates a self-contained, presentation-ready HTML/PDF-ready document explaining the KB architecture and agent/rule/Helper organization for external stakeholders (prospects, decision-makers). Never exposes raw corpus text, full rule sets, Helper internals, or internal bug/incident notes — only 1 representative rule + 1 representative Helper, reformulated. Read-only, does not modify the sandbox. | `architect` |
| `chorus-import-project <sandbox-name> <source…> [--out <f.json>] [--batch] [--check-fidelity] [--keep-patches\|--discard-patches]` | command | `./agent/skills/chorus-import-project.md` — aligns the terminology of a project document (PDF/Word/Excel/inline) with KB slots. **3 modes:** unit (1 file), fusion (N files → 1 JSON), batch (directory/glob → 1 JSON per file + synthesis report). `--check-fidelity`: invokes `chorus-markdown` (advisory, non-blocking) on each auto-converted document source before alignment, surfacing a fidelity report. `--keep-patches`/`--discard-patches`: on a re-import over an existing JSON carrying prior `chorus-audit-import --patch` corrections, force replay or discard without prompting (default: ask interactively; fail-safe `--keep-patches` when delegated to a sub-agent — see `chorus-import-project.md § Patch replay`). ⛔ **thesaurus consolidation is NOT optional** — the skill's "Post-import — thesaurus consolidation (automatic)" phase (§ after the import report is written) MUST run every time, even when delegated to a sub-agent: any ✅ certain alignment → the appropriate shard's Aliases section (`agent/thesaurus/global.org`, or `agent/thesaurus/<client>.org` per Scope — see `chorus-import-project.md § Thesaurus storage layout — sharded by Scope`); any ⚠️/`_a_confirmer` mapping → Pending section (always in `global.org`); any ⬜ exclusion → Out-of-scope section (always in `global.org`). If no thesaurus shard exists yet, this import must create `global.org` (+ a client shard if applicable) (per `chorus-import-project.md § 1.2b — Thesaurus initialisation`). When spawning a sub-agent for this command, explicitly restate this consolidation requirement in the task prompt and require it to confirm, in its final summary, which shard(s) were created/updated (path + entry counts) — never assume it happened silently. (Incident: sandbox `09-cyber-sec-ANSII`, CBOM import 2026-09-16 — thesaurus not created, reconstructed manually afterwards; predates the sharded layout, but the same non-optional-consolidation rule applies.) ⛔ **audit qualité NON OPTIONAL** — immediately after thesaurus consolidation, `chorus-audit-import` MUST run in autonomous mode (report only, no `--patch`) on every produced JSON; the `_audit` block must be written into the JSON and the audit summary displayed. When delegated to a sub-agent, require confirmation of `_audit.run: true` and gap counts in the sub-agent's final summary. | `code` |
| `chorus-audit-import <sandbox-name> <projet.json> [--patch] [--source <file.md>] [--kb]` | command | `./agent/skills/chorus-audit-import.md` — audits an imported project JSON against its source document(s): classifies each gap (✅ comblable · ⚠️ extraction partielle · ❌ structurellement absent · 🔄 mapping à confirmer · 🚫 frame manquante · 🔴 incohérence KB), identifies missing Frame types, and optionally patches the JSON. ⛔ **audit automatique NON OPTIONAL** — runs automatically at the end of every `chorus-import-project` (autonomous mode, report only — `--patch` always explicit). | `code` |
| `chorus-complete-report <sandbox-name> <projet-slug> [--source <file>]` | command | `./agent/skills/chorus-complete-report.md` — cross-checks every `❓ incertain`/`_a_confirmer` element left by a prior `chorus-check --explain`/`--summary` run directly against the original source document (any format), classifies each as ✅ genuine source limitation / 🛠️ pipeline artefact / ❓ still unresolved, and patches the existing `explain-*`/`synthese-*` reports (+ HTML/PDF regeneration) — never re-runs the compliance pipeline, never changes a verdict. Run after `chorus-check --explain --summary`. | `architect` |
| `chorus-audit-rules <sandbox-name> [--agent <slug>] [--fix] [--report]` | **auto** after `chorus-feed` Mode A/B — ⛔ **gate obligatoire pre-`chorus-check`** (ENG-057) · command | `./agent/skills/chorus-audit-rules.md` — semantic audit of YAML rules vs agent `.org` definitions: (1) header slots (ENTRÉES/SORTIES/HELPERS) vs EFFET reads/writes, (2) `.org` Catalogue + Contraintes & Pitfalls vs CONDITION/EFFET implementation, (3) engine pitfalls (PREMISSES-PERL-EXPR ENG-047, filtre-not-string, fmatch(value=>), hash-read-domain, multistatement-guard, missing-motif, missing-rule-trace), (4) CHERCHER/CONDITION/EFFET scope coherence. Read-only by default; `--fix` auto-corrects syntactic pitfalls only (Phase 3 subset). Loads `chorus-engine-yaml.md` as prerequisite. Run before `chorus-check`. | `code` |
| `chorus-kb-maintenance <sandbox-name> [--since <date\|sha>] [--patch] [--report]` | command | `./agent/skills/chorus-kb-maintenance.md` — audits KB internal consistency over time: (1) engine-side drift of skills/templates that generate rules/org content since the sandbox's KB creation, (2) for every YAML rule touched since creation (sandbox must be a git repo), checks its `.org` Rule Catalog entry is still aligned, (3) scans every `.yml` against the mechanical pitfall checklist from `chorus-engine-yaml.md` (`do{}` wrapping, `filtre` string vs mapping, `|` vs `>` for multi-line `ACTION`, `$f->{slot}` vs `->get()`, `non_conformity_motif` presence, unfiltered `fmatch`, BOARD-global vs Frame-local confusion, etc.) — `--patch` auto-fixes only the purely syntactic subset, semantic findings always reported for review, (4) checks `README.org` against ground truth (agent/rule counts, pipeline order, last-feed date, coverage claims). Also covers `.kb-hash`/`.template-hash` freshness, Rule Catalog ↔ YAML bijection, residual `.chorus-wip.md`, thesaurus orphan aliases. Never auto-commits. | `architect` |
| `chorus-markdown <sandbox> <source> <output.md> [--strict] [--report]` | command | `./agent/skills/chorus-markdown.md` — validates that a Markdown/text file produced by a conversion or alignment skill (`chorus-pdf`, `chorus-word`, `chorus-excel`, `chorus-import-project`) is faithful to its source document: section completeness, table syntactic validity + count vs. source, borderless-table/rotated-header flattening heuristics, formula placeholder presence + ambiguous-exponent heuristic, word-count ratio, residual encoding artefacts, XREF orphan detection. `--strict`: blocks the pipeline (non-zero exit) on any `❌`. `--report`: writes `workspace/reports/markdown-check-<slug>.md`. Never modifies `<output.md>` — detection and reporting only. | `code` |
| Writing or modifying a YAML rule | auto | *(no dedicated skill — apply engine conventions documented in `./agent/skills/chorus-engine-yaml.md`)* **read `./agent/kb/yaml-dsl-patterns.org` + `./agent/kb/pitfalls.org` before starting** · **⚠️ KB org sync required — see § "KB org ↔ YAML sync" below** | `code` |
| Modifying `chorus-templates.md` or debugging a generated file (`Feed.pm`, `run.pl`, `Agent/*.pm`, `Expert.pm`) | auto | *(no dedicated skill)* **read `./agent/kb/templates.org` + `./agent/kb/pipeline-dataflow.org` before starting; update `./agent/kb/templates.org` in the same session if a template bug is fixed or a guard is added** | `code` |
| Analyzing or modifying a Chorus skill (`.md` file in `agent/skills/`) | auto | *(no dedicated skill)* **read `$EAKB` files relevant to the skill's domain before starting** — never on a command trigger (`chorus-feed sandbox corpus`, `chorus-check …`, etc.) which loads the skill for execution and never touches the KB: · skills generating YAML rules or `Helpers.pm` (`chorus-feed`, `chorus-audit-rules`, `chorus-kb-maintenance`) → `./agent/kb/yaml-dsl-patterns.org` + `./agent/kb/helpers-pm.org` + `./agent/kb/pitfalls.org` · skills generating `Feed.pm` / `Expert.pm` / `run.pl` (`chorus-check`) → `./agent/kb/templates.org` + `./agent/kb/pipeline-dataflow.org` · skills analysing pipeline output (`chorus-strengthen`, `chorus-complete-report`) → `./agent/kb/pipeline-dataflow.org` · any skill → `./agent/kb/pitfalls.org` (minimum) | `code` |
| `deep-chorus [<focus>]` | command | `./agent/skills/deep-chorus.md` — deep implementation analysis of `Chorus::*` sources; maps internal data structures, documents undocumented mechanisms, identifies extension points. Focus options: `backward-chaining` · `explain` · `planner` *(omit for full analysis)* | `architect` |
| `cpan-release` | command | `./agent/skills/cpan-release.md` *(local — not distributed in the CPAN package)* | `code` |
| `git-ctx` | command | *(no skill — call `git__git_branch` + `git__git_status` + `git__git_log` on this repository)* | `fast` |
| `chorus-adr [<NNN>] [--list]` | meta | *(no skill — `eca__read_file` on `$EAKB/decisions/ADR-NNN.org` or `ADR-index.org` when `--list`)* | `fast` |
| `skills [--all]` | meta | `eca__directory_tree ./agent/skills/` → name + status `✅` loaded / `○` available. Without `--all`: sub-skills are hidden (see list below). If the webapp context is active, also list `$WEBAPP/agent/skills/` in the same output. | `fast` |
| `skills details [--all]` | meta | same + description and trigger per skill. Without `--all`: sub-skills are hidden. If the webapp context is active, also list `$WEBAPP/agent/skills/` in the same output. | `fast` |

> **Sub-skills** — internal support files, no direct user trigger. Hidden from `skills` / `skills details` unless `--all` is passed:
> `chorus-engine-infra.md` · `chorus-engine-yaml.md` · `chorus-frame-advanced.md` · `chorus-templates.md` · `chorus-xml.md` · `chorus-import-extract.md` · `chorus-feed-coverage.md` · `chorus-feed-unattended.md` · `chorus-check-report.md` · `chorus-pdf-_shared-text-hybrid.md` · `chorus-pdf-_shared-auto-images.md` · `chorus-pdf-text.md` · `chorus-pdf-hybrid.md` · `chorus-pdf-auto.md` · `chorus-pdf-images.md`
>
> `chorus-import-extract.md` — ENG-030: document extraction pipelines (PDF/Excel/Word) extracted from `chorus-import-project.md`
> to keep the main skill ≤ 2000 lines for CBOM imports. Loaded via `eca__read_file` from Phase 0
> of `chorus-import-project` **only when source is a document file** (PDF/DOCX/XLSX/CSV). Never loaded for structured
> sources (JSON/CycloneDX/XML) — Phase -0.1 handles those directly.
>
> `chorus-feed-coverage.md` — ENG-031: coverage classification protocol (too-ambiguous
> retry), `README.org § Coverage` grammar/template, and stability-point convergence
> check factored out of `chorus-feed.md` — logic identical between Mode A (Phase 6.5,
> first full scan) and Mode B (Phase B4.5, `--enrich` delta). Loaded via
> `eca__read_file` from both phases; each mode retains its own
> mode-specific steps (Mode A: mechanical inventory audit, `_rule_trace` audit; Mode B:
> delta-against-existing-report logic, WIP checkpoint cleanup).
>
> `chorus-feed-unattended.md` — ENG-031: Mode D (`--unattended` orchestration —
> checkpoint lifecycle, pre-split/single-corpus detection, `coverage_pct`
> bookkeeping, final report) factored out of `chorus-feed.md`. Loaded via
> `eca__read_file` when `--unattended` is present; delegates
> back into `chorus-feed.md § Mode A`/`§ Mode B` for the actual per-file corpus
> analysis/enrichment, and transitively into `chorus-feed-coverage.md` via those
> modes' own coverage phases — not a 4th independent mode, purely an orchestrator.
>
> `chorus-pdf-_shared-text-hybrid.md` — ENG-042: shared utilities for text & hybrid modes
> (`detect_table_columns`, `extract_tables_from_page`, `analyse_pages` with borderless
> detection per ENG-059). Loaded by `chorus-pdf.md` for text and `--hybrid` modes.
>
> `chorus-pdf-_shared-auto-images.md` — ENG-042: vision extraction prompt + `image_to_b64`.
> Loaded by `chorus-pdf.md` for `--auto` and `--images` modes.
>
> `chorus-pdf-text.md` — ENG-042: Text mode script template + `detect_and_tag_formulas`.
> `chorus-pdf-hybrid.md` — ENG-042: Phase 1.5 nohup gate + Hybrid script template + Phase 2.5.
> `chorus-pdf-auto.md` — ENG-042: Auto mode script template.
> `chorus-pdf-images.md` — ENG-042: Images mode script template.
>
> `chorus-check-report.md` — ENG-068/ENG-069: Phase L0 (language resolution),
> `--explain` (Phases E0–E4), `--summary` (Phases S1–S2), and `--from-report`
> (Phases FR0–FR1). **Direct trigger:**
> `chorus-check-report <sandbox> <run-report.json> [--explain] [--summary]` — produces
> explain/synthese reports from an existing run-report JSON without re-running the
> pipeline. Also loaded as a sub-skill by `chorus-check` when a report flag is present.
> Reduces `chorus-check.md` from 2927 to ~1477 lines (below 1500-line threshold).
