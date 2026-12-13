#!/usr/bin/env python3
"""
harvest-enrich-suggestions.py v2 — Collect ENRICH-SUGGESTED markers from sandbox
reports and emit separate output files depending on the qualifier.

RATIONALE
---------
When an engineer reads a chorus-complete-report or chorus-check --explain
output, they may notice gaps that no automated skill surfaced: a normative
rule that exists in the source corpus but was never brought into the KB.
The ENRICH-SUGGESTED inline annotation convention lets them mark such
observations *at the point of reading*, without breaking the review flow.

Two qualifiers are supported (required):

  source:existing  — the section is in a corpus file already present in the
                     sandbox; the script can produce a corpus-correctif-
                     harvested-NNN.txt directly usable by chorus-feed --enrich.

  source:missing   — the normative reference is NOT yet in the corpus
                     (PDF to download, norm to acquire); the script produces
                     a missing-sources-NNN.md acquisition checklist instead.

A marker without a recognized qualifier generates a warning and is classified
as source:unknown (appears in both output files with a ⚠️ prefix).

SYNTAX (v2)
-----------
  source:existing:
    > 🌱 **ENRICH-SUGGESTED** `source:existing` — corpus/019-fips186-5-dss.md §7
    > EdDSA Ed25519/Ed448 : section présente dans le PDF source mais non extraite.
    > <texte normatif ou paraphrase directement utilisable par chorus-feed --enrich>

  source:missing:
    > 🌱 **ENRICH-SUGGESTED** `source:missing` — NIST SP 800-186 (Curves for ECC)
    > url: https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-186.pdf
    > Contenu visé : courbes Edwards pour ECDH/EdDSA — acquisition requise avant enrich.

SCAN SCOPE
----------
For a given <sandbox> directory:
  • workspace/**/reports/*.md          (chorus-check, import reports)
  • agent/explain-*.md                 (chorus-check --explain)
  • agent/synthese-*.md                (chorus-check --summary)

OUTPUT
------
  source:existing entries  → <sandbox>/corpus-correctif-harvested-<NNN>.txt
                              (ready for chorus-feed <sandbox> … --enrich)
  source:missing entries   → <sandbox>/missing-sources-<NNN>.md
                              (acquisition checklist)
  source:unknown entries   → both files, with ⚠️ prefix

USAGE
-----
  python3 scripts/harvest-enrich-suggestions.py <sandbox-path> [--dry-run]

  --dry-run   Print collected entries to stdout, do not write any file.
  --out <f>   Override output filename for corpus-correctif (source:existing).
              Has no effect on missing-sources output (always auto-named).
"""

import argparse
import datetime
import os
import re
import sys
from pathlib import Path

MARKER = "ENRICH-SUGGESTED"
MARKER_RE = re.compile(r"ENRICH-SUGGESTED")

# Recognized qualifier values
QUALIFIER_EXISTING = "source:existing"
QUALIFIER_MISSING  = "source:missing"
QUALIFIER_UNKNOWN  = "source:unknown"

QUALIFIER_RE = re.compile(r"`(source:[^`]+)`")


def find_report_files(sandbox: Path) -> list:
    """Return all .md report files within the scan scope."""
    found = []
    for p in sandbox.glob("workspace/**/reports/*.md"):
        found.append(p)
    agent_dir = sandbox / "agent"
    if agent_dir.is_dir():
        for pattern in ("explain-*.md", "synthese-*.md"):
            for p in agent_dir.glob(pattern):
                found.append(p)
    return sorted(set(found))


def collect_suggestion_block(lines: list, start: int) -> str:
    """
    Starting at `start` (the line containing ENRICH-SUGGESTED), collect
    the full blockquote block (lines starting with ">"), up to the first
    blank or non-blockquote line.  Returns the collected text, with
    blockquote markers stripped.
    """
    parts = []
    for i in range(start, len(lines)):
        line = lines[i].rstrip()
        stripped = re.sub(r"^>\s?", "", line)
        if i == start:
            parts.append(stripped)
        else:
            if lines[i].startswith(">"):
                parts.append(stripped)
            else:
                break
    return "\n".join(parts).strip()


def parse_qualifier(trigger_line: str) -> str:
    """
    Extract the qualifier from the ENRICH-SUGGESTED trigger line.
    Returns one of QUALIFIER_EXISTING, QUALIFIER_MISSING, or QUALIFIER_UNKNOWN.
    Emits a warning to stderr if no recognized qualifier is found.
    """
    m = QUALIFIER_RE.search(trigger_line)
    if m:
        raw = m.group(1).strip().lower()
        if raw == QUALIFIER_EXISTING:
            return QUALIFIER_EXISTING
        if raw == QUALIFIER_MISSING:
            return QUALIFIER_MISSING
        print(f"[WARN] Unrecognized qualifier `{raw}` — classified as {QUALIFIER_UNKNOWN}",
              file=sys.stderr)
        return QUALIFIER_UNKNOWN
    # No qualifier at all
    print(f"[WARN] ENRICH-SUGGESTED marker has no qualifier (expected `source:existing` or "
          f"`source:missing`) — classified as {QUALIFIER_UNKNOWN}",
          file=sys.stderr)
    return QUALIFIER_UNKNOWN


def harvest(sandbox: Path) -> list:
    """
    Scan all report files in the sandbox.
    Returns a list of entries:
      { 'source': '<rel path:line>', 'qualifier': <str>, 'text': <str> }
    """
    entries = []
    report_files = find_report_files(sandbox)

    for report in report_files:
        try:
            lines = report.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as e:
            print(f"[WARN] Cannot read {report}: {e}", file=sys.stderr)
            continue

        for lineno, line in enumerate(lines, start=1):
            if MARKER_RE.search(line):
                qualifier = parse_qualifier(line)
                text = collect_suggestion_block(lines, lineno - 1)
                rel = report.relative_to(sandbox)
                entries.append({
                    "source":    f"{rel}:{lineno}",
                    "qualifier": qualifier,
                    "text":      text,
                })

    return entries


def next_nnn(sandbox: Path, pattern: str) -> str:
    """
    Return the next available 3-digit suffix for a file pattern.
    pattern should contain a literal 'NNN' placeholder, e.g.:
        'corpus-correctif-harvested-NNN.txt'
    """
    glob_pattern = pattern.replace("NNN", "*")
    # Build a regex to extract the numeric part
    regex_pattern = re.escape(pattern).replace("NNN", r"(\d+)")
    rx = re.compile(regex_pattern + r"$")
    used = set()
    for p in sandbox.glob(glob_pattern):
        m = rx.search(p.name)
        if m:
            used.add(int(m.group(1)))
    n = 1
    while n in used:
        n += 1
    return f"{n:03d}"


def render_correctif(sandbox_name: str, entries: list, date_str: str) -> str:
    """
    Format source:existing (and source:unknown) entries as a
    corpus-correctif-harvested file for chorus-feed --enrich.
    """
    target = [e for e in entries if e["qualifier"] in (QUALIFIER_EXISTING, QUALIFIER_UNKNOWN)]
    lines = [
        "## Suggestions d'enrichissement — récoltées automatiquement",
        f"## Sandbox  : {sandbox_name}",
        f"## Date     : {date_str}",
        f"## Script   : scripts/harvest-enrich-suggestions.py",
        "##",
        "## Commande suggérée :",
        f"##   chorus-feed {sandbox_name} corpus-correctif-harvested-NNN.txt --enrich",
        "## (remplacer NNN par le suffixe réel de ce fichier)",
        "##",
        f"## Entrées  : {len(target)}",
        "",
    ]
    for i, entry in enumerate(target, start=1):
        prefix = "⚠️ [source:unknown] " if entry["qualifier"] == QUALIFIER_UNKNOWN else ""
        lines.append(f"[Gap #{i} — enrichissement-manuel]")
        lines.append(f"Source rapport : {entry['source']}")
        if prefix:
            lines.append(f"{prefix}Qualifier manquant ou non reconnu — vérifier manuellement.")
        lines.append(entry["text"])
        lines.append("")
    return "\n".join(lines)


def render_missing_sources(sandbox_name: str, entries: list, date_str: str) -> str:
    """
    Format source:missing (and source:unknown) entries as a
    missing-sources acquisition checklist.
    """
    target = [e for e in entries if e["qualifier"] in (QUALIFIER_MISSING, QUALIFIER_UNKNOWN)]
    lines = [
        f"# Sources normatives manquantes — {sandbox_name}",
        f"Date : {date_str}",
        "",
        "Ces sources doivent être acquises avant tout `chorus-feed --enrich`.",
        "Workflow : acquérir le document → `chorus-pdf`/`chorus-word` → `chorus-feed --enrich`.",
        "",
    ]
    for i, entry in enumerate(target, start=1):
        prefix = "[source:unknown] " if entry["qualifier"] == QUALIFIER_UNKNOWN else ""
        lines.append(f"## Source #{i}")
        lines.append(f"- **Rapport d'origine** : `{entry['source']}`")
        if prefix:
            lines.append(f"- **⚠️ {prefix}Qualifier manquant ou non reconnu — vérifier manuellement.**")
        lines.append("")
        lines.append(entry["text"])
        lines.append("")
        lines.append("- [ ] Document acquis")
        lines.append("- [ ] Converti (`chorus-pdf`/`chorus-word`/`chorus-excel`)")
        lines.append("- [ ] Enrichi (`chorus-feed --enrich`)")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Harvest ENRICH-SUGGESTED markers from sandbox reports "
            "and emit corpus-correctif-harvested-NNN.txt (source:existing) "
            "and/or missing-sources-NNN.md (source:missing)."
        )
    )
    parser.add_argument("sandbox", help="Path to the sandbox directory.")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print collected entries to stdout, do not write any file."
    )
    parser.add_argument(
        "--out", metavar="FILE",
        help="Override output file path for corpus-correctif (source:existing entries)."
    )
    args = parser.parse_args()

    sandbox = Path(args.sandbox).resolve()
    if not sandbox.is_dir():
        print(f"[ERROR] Sandbox not found: {sandbox}", file=sys.stderr)
        return 1

    sandbox_name = sandbox.name
    date_str = datetime.date.today().isoformat()

    print(f"[harvest] Scanning {sandbox} …", file=sys.stderr)
    entries = harvest(sandbox)

    if not entries:
        print(f"[harvest] No {MARKER} marker found in scan scope.", file=sys.stderr)
        print(f"[harvest] Scope: workspace/**/reports/*.md, agent/explain-*.md, "
              f"agent/synthese-*.md", file=sys.stderr)
        return 0

    existing_entries = [e for e in entries if e["qualifier"] in (QUALIFIER_EXISTING, QUALIFIER_UNKNOWN)]
    missing_entries  = [e for e in entries if e["qualifier"] in (QUALIFIER_MISSING,  QUALIFIER_UNKNOWN)]

    n_existing = len([e for e in entries if e["qualifier"] == QUALIFIER_EXISTING])
    n_missing  = len([e for e in entries if e["qualifier"] == QUALIFIER_MISSING])
    n_unknown  = len([e for e in entries if e["qualifier"] == QUALIFIER_UNKNOWN])

    print(f"[harvest] {len(entries)} suggestion(s) found: "
          f"{n_existing} source:existing, {n_missing} source:missing, "
          f"{n_unknown} source:unknown.", file=sys.stderr)

    # --- source:existing → corpus-correctif-harvested-NNN.txt ---
    if existing_entries:
        correctif_output = render_correctif(sandbox_name, existing_entries, date_str)

        if args.dry_run:
            print("=== corpus-correctif-harvested-NNN.txt (source:existing) ===")
            print(correctif_output)
        else:
            if args.out:
                correctif_path = Path(args.out)
            else:
                nnn = next_nnn(sandbox, "corpus-correctif-harvested-NNN.txt")
                correctif_path = sandbox / f"corpus-correctif-harvested-{nnn}.txt"
            correctif_path.write_text(correctif_output, encoding="utf-8")
            print(f"[harvest] Written → {correctif_path}", file=sys.stderr)
            print(f"[harvest] Next step:", file=sys.stderr)
            print(f"[harvest]   chorus-feed {sandbox_name} {correctif_path.name} --enrich",
                  file=sys.stderr)

    # --- source:missing → missing-sources-NNN.md ---
    if missing_entries:
        missing_output = render_missing_sources(sandbox_name, missing_entries, date_str)

        if args.dry_run:
            print("=== missing-sources-NNN.md (source:missing) ===")
            print(missing_output)
        else:
            nnn_m = next_nnn(sandbox, "missing-sources-NNN.md")
            missing_path = sandbox / f"missing-sources-{nnn_m}.md"
            missing_path.write_text(missing_output, encoding="utf-8")
            print(f"[harvest] Written → {missing_path}", file=sys.stderr)

    if not existing_entries and not missing_entries:
        print(f"[harvest] No entries to write (all classified as unknown?).", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
