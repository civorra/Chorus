# Instructions — Chorus Engine

## Paths (relative to the repository root)

| Alias | Path |
|---|---|
| `$ENGINE` | `.` — repository root |
| `$SKILLS` | `./agent/skills/` — versioned ECA skills |
| `KB` | `./agent/org/` — Chorus Knowledge Base templates + pipeline index (versioned in git) |
| `$EAKB` | `./agent/kb/` — KB ECA sur les internals `Chorus::*` (versioned in git, excluded from CPAN) |
| `$SANDBOXES` | `./sandboxes/` — user sandbox working area (not committed) |
| `$WORKSPACE` | `workspace` (default) — per-sandbox reports output folder name, resolved as `$SANDBOX/$WORKSPACE/reports/` (not committed) |

> **`$SANDBOXES` override:** si redéfini dans un `AGENTS.md` parent, cette définition prime. Ne jamais hardcoder un chemin parent dans un skill.

> **`$WORKSPACE` layout:** rapports (`explain-*`, `synthese-*`, `import-report-*`, `audit-import-*`) → `$SANDBOX/$WORKSPACE/reports/`. Fichiers de travail (`thesaurus.org`, `.import-inventory-*`, `.import-alignment-*`) → `$SANDBOX/agent/` (Scope=global) ou `$SANDBOX/workspace/<client>/` (Scope=`<client>`, ENG-062). `project-import-*.json` → `$SANDBOX/agent/` pour Scope=global, `<client>/` pour Scope=`<client>`.

> **`$WORKSPACE/<client>/` (multi-client, opt-in):** `$SANDBOX/$WORKSPACE/<client>/sources/` + `.../reports/` — créé seulement si l'ingénieur crée `<client>/sources/`. Conformant dès que `sources/` + `reports/` présents (tout autre contenu accepté sans contrainte). Seule `chorus-import-project` dérive un comportement (thesaurus `Scope`) de cette structure — aucun autre skill n'en infère quoi que ce soit.

> **KB locations:** `./agent/org/` = templates KB versionnés (utilisés par les skills). `./agent/kb/` = ECA KB sur `Chorus::*` internals (non CPAN, `MANIFEST.SKIP`) — **lire avant tout travail sur `lib/Chorus/*.pm`**, mettre à jour dans le même commit.

## Project

- **Domain:** inference-based expert system, classic Perl 5
- **CPAN modules:** `Chorus::Expert`, `Chorus::Engine`, `Chorus::Frame`
- **Tracker:** `rt.cpan.org`, queues `Chorus-Expert` / `Chorus-Frame`
- **Commits:** conventional format (`type: message`) — no `eca.dev` footer, no `Co-Authored-By`

## Convention `claude-python`

Scripts Python appelant l'API Anthropic directement → utiliser `claude-python` (jamais `python3`). Le wrapper lit `~/.config/anthropic/api_key` et injecte `ANTHROPIC_API_KEY` uniquement dans le subprocess — `ANTHROPIC_API_KEY` n'est pas défini globalement (OAuth Pro). Fallback text mode automatique si le fichier clé est absent.

Scripts concernés : `chorus-pdf`, `chorus-word`, `chorus-excel`, `chorus-xml`, `chorus-import-project`.

## Incremental generation — multi-artefact operations

Générer les artefacts sandbox **incrémentalement** (jamais tout en une seule opération) :

| Artefact type | Max per operation |
|---|---|
| `<slug>.org` (KB agent) / `Helpers.pm` | **1 file** |
| YAML rules (`rules/<slug>/R<NN>-*.yml`) | **3** si ≤ 80 lignes · **2** si ≤ 120 · **1** si > 120 |
| `README.org` / `index.org` | bundleable with 1 lightweight artefact if ≤ 50 lines |

## `.chorus-wip.md` — in-progress marker convention

For any multi-step operation that spans several writes (e.g. `chorus-feed --enrich`:
KB org + YAML rules + Helpers.pm + README), a `.chorus-wip.md` file **must** be
created in the sandbox root at the very start and deleted only on full completion.

| Event | Action |
|---|---|
| Start of multi-step operation | **Create** `$SANDBOX/.chorus-wip.md` |
| All artefacts written + README updated | **Delete** `$SANDBOX/.chorus-wip.md` |
| File still present at next invocation | Previous operation incomplete — **stop and warn** |

**`.chorus-wip.md` is never committed.** Add to `.gitignore` if not already excluded.

```markdown
# chorus-feed WIP checkpoint
sandbox: <name>
corpus: <filename>
started: <YYYY-MM-DD>
status: IN_PROGRESS
```

Présent = opération incomplète — ne pas supprimer silencieusement, reporter à l'utilisateur. Full protocol: `chorus-feed.md § WIP checkpoint check`.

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

> `agent/kb/` exclu du CPAN (`MANIFEST.SKIP`) — uniquement pour les sessions ECA, jamais chargé depuis un skill.

## KB org ↔ YAML sync

Les `.org` sous `$SANDBOX/agent/chorus/` sont la source de vérité. Quatre vecteurs peuvent désynchroniser YAML ↔ `.org` : V1 `chorus-feed` (✅ sync auto) · V2 `chorus-check` Phase 1.5 (❌) · V3 `chorus-fix` Bucket B (❌) · V4 édition directe (❌).

**Règle obligatoire V4 (édition directe de `.yml`) :** toute écriture/modification d'un `rules/<slug>/*.yml` hors `chorus-feed`/`chorus-fix` → mettre à jour le Rule Catalog dans `agent/chorus/<slug>.org` dans le même tour de conversation. L'update doit couvrir : CONDITION/EXCEPTION, nouveaux slots ACTION, comportements edge-case, nouvelles lignes Rule Catalog.
⛔ Ne jamais commiter un `.yml` sans `.org` mis à jour dans le même commit.

**Advisory V2/V3 :** après `chorus-check` Phase 1.5 ou `chorus-fix` Bucket B, signaler les YAML patchés et inviter l'opérateur à réviser les `.org` correspondants.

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

**R1 — Lecture complète avant toute action :** `eca__read_file` tronque à 2000 lignes. ⛔ Si `[CONTENT TRUNCATED]` → relire avec `line_offset` jusqu'à la fin. Aucune action avant lecture intégrale.

**R2 — Plan `eca__task` obligatoire pour tout skill > 1500 lignes** (vérifier via `wc -l`). Skills concernés :

| Skill | Phases post-exécution critiques |
|---|---|
| `chorus-feed.md` | Phase 6.5 coverage · SP check |
| `chorus-import-project.md` | Thésaurus · audit-import NON OPTIONAL |
| `chorus-engine-yaml.md` | Checklist · `chorus-engine-yaml-pitfalls.md` |
| `chorus-excel.md` | Phase 3.5 `chorus-markdown` ⛔ · Phase 4 README |
| `chorus-word.md` | Phase 3.5 `chorus-markdown` ⛔ · Phase 4 README |

Sous le seuil (pas de plan systématique) : `chorus-pdf.md` · `chorus-check.md` · `chorus-create-project.md`

**R3 — Clôture :** vérifier que toutes les tâches `eca__task` sont `done`. Toute tâche **OBLIGATOIRE** / ⛔ ne peut pas rester `pending`.

## Triggers and skills

> **Règles triggers :** charger via `eca__read_file` (jamais `eca__skill`) sur le chemin absolu `$ENGINE/agent/skills/` — pré-approuvé même dans un nouveau tour. ⛔ `eca__skill` échoue silencieusement pour tout skill Chorus.
>
> **MCP `X-Chorus-Client` (ENG-097) :** tout skill appelant un MCP tool → header `X-Chorus-Client: eca-skill-<trigger-name>` (observabilité `mcp/logs/`, jamais bloquant).
>
> **Agents :** `code` = claude-sonnet-4-6/medium · `fast` = claude-haiku-4-5/medium · `architect` = claude-sonnet-4-6/large (extended thinking, plus lent — préférer `--batch-seq` sur grands sandboxes).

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
| `chorus-corpus-add <sandbox> <fichier> [--kind amendment\|new-source\|context] [--source <ID>] [--dry-run] [--no-feed] [--rollback <NNN>] [--force]` | command | `./agent/skills/chorus-corpus-add.md` — single entry point to add a new corpus file to an already-initialised sandbox (KB exists, `SCOPING.md CONFIRMED`). **8 phases:** Phase 0 (pre-flight guards) · Phase 1 (git tag `corpus-add/pre-<NNN>` + branch) · Phase 2 (normalisation + `index.org`) · Phase 3 (classification: amendment/new-source/context) · Phase 4 (delta analysis: section assignment, STRUCTURE-CHANGE, thesaurus, thresholds) · Phase 5 (append-only patches to `CORPUS-DIRECTIVES.md` + `SCOPING.md`, operator confirmation) · Phase 6 (agent corpus file update, pre-split mode) · Phase 7 (relay to `chorus-feed --enrich` Mode B) · Phase 8 (before/after comparison + merge/rollback decision). `--dry-run`: Phases 0–4 only, produces `corpus-add-report.md`, no writes. `--rollback <NNN>`: restore git snapshot + delete branch. See ADR-026. | `architect` |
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

> **Sub-skills** — pas de trigger direct. Masqués sans `--all` :
> `chorus-engine-infra.md` · `chorus-engine-yaml.md` · `chorus-frame-advanced.md` · `chorus-templates.md` · `chorus-xml.md` · `chorus-import-extract.md` · `chorus-feed-coverage.md` · `chorus-feed-unattended.md` · `chorus-check-report.md` · `chorus-pdf-_shared-text-hybrid.md` · `chorus-pdf-_shared-auto-images.md` · `chorus-pdf-text.md` · `chorus-pdf-hybrid.md` · `chorus-pdf-auto.md` · `chorus-pdf-images.md`
>
> `chorus-import-extract.md` — ENG-030: pipelines d'extraction document (PDF/Excel/Word). Chargé par `chorus-import-project` Phase 0 uniquement pour sources document (PDF/DOCX/XLSX/CSV) — pas pour JSON/CycloneDX/XML (Phase -0.1).
>
> `chorus-feed-coverage.md` — ENG-031: protocole coverage (too-ambiguous retry), template `README.org § Coverage`, stability-point check. Chargé par `chorus-feed` Phases 6.5 (Mode A) et B4.5 (Mode B).
>
> `chorus-feed-unattended.md` — ENG-031: orchestrateur Mode D (`--unattended`). Chargé quand `--unattended` présent. Délègue à Mode A/B pour l'analyse corpus — pas un 4ème mode indépendant.
>
> `chorus-pdf-_shared-text-hybrid.md` — ENG-042: utilitaires partagés text+hybrid (`detect_table_columns`, `extract_tables_from_page`, `analyse_pages`, borderless ENG-059).
> `chorus-pdf-_shared-auto-images.md` — ENG-042: vision prompt + `image_to_b64` (modes `--auto` et `--images`).
> `chorus-pdf-text.md` — ENG-042: script text mode + `detect_and_tag_formulas`.
> `chorus-pdf-hybrid.md` — ENG-042: Phase 1.5 nohup gate + script hybrid + Phase 2.5.
> `chorus-pdf-auto.md` — ENG-042: script auto mode.
> `chorus-pdf-images.md` — ENG-042: script images mode.
>
> `chorus-check-report.md` — ENG-068/069: `--explain` (E0–E4), `--summary` (S1–S2), `--from-report` (FR0–FR1). **Trigger direct :** `chorus-check-report <sandbox> <run-report.json> [--explain] [--summary]`. Chargé aussi comme sous-skill par `chorus-check` quand un flag rapport est présent.
 présent.
