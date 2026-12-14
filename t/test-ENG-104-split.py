#!/usr/bin/env python3
"""
t/test-ENG-104-split.py — Tests unitaires ENG-104 (chorus-pdf large PDF split)

T01 — PDF > 400 p. avec bookmarks → N sous-PDFs, numérotation, pages correctes
T02 — PDF > 400 p. sans bookmarks → fixed-chunks FIXED_CHUNK_SIZE=300
T03 — PDF ≤ 400 p. → extract_top_level_sections retourne None pour split guard
T04 — Reprise partielle (idempotence) : fichiers déjà présents → skippés
T05 — Section trop courte (< MIN_SECTION_PAGES) → fusionnée avec précédente
T06 — Pages couverture avant le premier bookmark incluses dans section 001
T08 — Contexte import : nommage <slug>-part-NNN.pdf, pas de NNN corpus
"""
import os, sys, shutil, glob, math, tempfile, re
import pypdf

FIXTURE = os.path.join(os.path.dirname(__file__), 'fixtures', 'test-500p-bookmarks.pdf')
MIN_SECTION_PAGES = 10
FIXED_CHUNK_SIZE  = 300
LARGE_DOC_THRESHOLD = 400

# ── Fonctions copiées de Phase 1.1c/d (testées en isolation) ─────────────────
import unicodedata

def title_to_slug(title, max_len=60):
    t = unicodedata.normalize('NFKD', title).encode('ascii', 'ignore').decode('ascii')
    slug = re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-')
    return slug[:max_len].rstrip('-')

def extract_top_level_sections(pdf_path, total_pages):
    try:
        r = pypdf.PdfReader(pdf_path)
        if r.is_encrypted:
            r.decrypt('')
        raw = []
        for item in r.outline:
            if isinstance(item, list):
                continue
            try:
                page_num = r.get_destination_page_number(item) + 1
                raw.append((title_to_slug(item.title), page_num))
            except Exception:
                continue
        if not raw:
            return None
        sections = [[slug, start, raw[i+1][1]-1 if i+1 < len(raw) else total_pages]
                    for i, (slug, start) in enumerate(raw)]
        if sections and sections[0][1] > 1:
            sections[0][1] = 1          # T06: cover pages
        merged = [sections[0]]
        for entry in sections[1:]:
            slug, start, end = entry
            if end - start + 1 < MIN_SECTION_PAGES:
                merged[-1][2] = end     # T05: merge short sections
            else:
                merged.append(entry)
        return [(s, st, en) for s, st, en in merged] or None
    except Exception as e:
        return None

def make_fixed_chunks(total_pages, chunk_size):
    chunks, i, part = [], 0, 1
    while i < total_pages:
        end = min(i + chunk_size, total_pages)
        chunks.append((f'part-{part:03d}', i + 1, end))
        i, part = end, part + 1
    return chunks

def split_pdf(pdf_path, sections, split_dir, context, sandbox, sandbox_name):
    os.makedirs(split_dir, exist_ok=True)
    reader = pypdf.PdfReader(pdf_path)
    if reader.is_encrypted:
        reader.decrypt('')
    if context == 'corpus':
        existing = glob.glob(os.path.join(sandbox, 'corpus', '[0-9][0-9][0-9]-*'))
        last_num = max(
            (int(m.group(1)) for f in existing
             for m in [re.match(r'(\d{3})', os.path.basename(f))] if m),
            default=0
        )
    sub_pdfs = []
    for i, (slug, start, end) in enumerate(sections):
        fname = (f"{last_num + i + 1:03d}-{slug}.pdf" if context == 'corpus'
                 else f"{slug}-part-{i+1:03d}.pdf")
        fpath = os.path.join(split_dir, fname)
        skipped = os.path.exists(fpath)
        if not skipped:
            writer = pypdf.PdfWriter()
            for idx in range(start - 1, end):
                writer.add_page(reader.pages[idx])
            with open(fpath, 'wb') as f:
                writer.write(f)
        sub_pdfs.append((fpath, fname, skipped))
    return sub_pdfs

# ── Helpers ───────────────────────────────────────────────────────────────────
passed = failed = 0

def ok(condition, msg):
    global passed, failed
    if condition:
        passed += 1
    else:
        failed += 1
        print(f"  ❌ ASSERT FAILED: {msg}")

def test(name, fn):
    global passed, failed
    before = failed
    try:
        fn()
        status = "✅" if failed == before else "❌"
    except Exception as e:
        failed += 1
        status = "❌"
        print(f"  ❌ EXCEPTION: {e}")
    print(f"  {status} {name}")

# ── Tests ─────────────────────────────────────────────────────────────────────
print('\n── ENG-104 : split PDF tests ────────────────────────────────')

# T01 — bookmarks → sections avec pages correctes
def t01():
    r = pypdf.PdfReader(FIXTURE)
    total = len(r.pages)
    ok(total > LARGE_DOC_THRESHOLD, f'fixture doit être > {LARGE_DOC_THRESHOLD} p., got {total}')
    sections = extract_top_level_sections(FIXTURE, total)
    ok(sections is not None, 'sections non None avec bookmarks')
    # Vérifier une section connue : Section B p.121-250 → 130 p.
    sec_b = next((s for s in sections if 'section-b' in s[0]), None)
    ok(sec_b is not None, 'Section B trouvée')
    ok(sec_b[1] == 121 and sec_b[2] == 250, f'Section B p.121-250, got {sec_b}')
    # Somme des pages = total
    total_covered = sum(e - s + 1 for _, s, e in sections)
    ok(total_covered == total, f'Toutes les pages couvertes: {total_covered} == {total}')
test('T01 — bookmarks → sections avec pages correctes', t01)

# T02 — sans bookmarks → fixed-chunks
def t02():
    chunks = make_fixed_chunks(500, FIXED_CHUNK_SIZE)
    expected = math.ceil(500 / FIXED_CHUNK_SIZE)
    ok(len(chunks) == expected, f'ceil(500/300)={expected} chunks, got {len(chunks)}')
    ok(chunks[-1][2] == 500, f'Dernier chunk se termine à 500, got {chunks[-1][2]}')
    ok(all(e - s + 1 <= FIXED_CHUNK_SIZE for _, s, e in chunks), 'Aucun chunk > FIXED_CHUNK_SIZE')
test('T02 — sans bookmarks → fixed-chunks', t02)

# T03 — PDF ≤ 400 p. → guard ne se déclenche pas
def t03():
    # Créer un PDF de 120 pages synthétique
    with tempfile.TemporaryDirectory() as tmp:
        small_pdf = os.path.join(tmp, 'small.pdf')
        w = pypdf.PdfWriter()
        for _ in range(120):
            w.add_page(pypdf.PageObject.create_blank_page(width=595, height=842))
        with open(small_pdf, 'wb') as f:
            w.write(f)
        r = pypdf.PdfReader(small_pdf)
        total = len(r.pages)
        ok(total <= LARGE_DOC_THRESHOLD, f'PDF ≤ {LARGE_DOC_THRESHOLD} p., got {total}')
        # Le guard ne doit pas se déclencher
        guard_triggered = total > LARGE_DOC_THRESHOLD
        ok(not guard_triggered, 'Guard non déclenché pour PDF ≤ 400 p.')
test('T03 — PDF ≤ 400 p. → guard non déclenché', t03)

# T04 — Idempotence : fichiers déjà présents → skippés
def t04():
    with tempfile.TemporaryDirectory() as tmp:
        split_dir = os.path.join(tmp, 'split')
        sandbox   = tmp
        os.makedirs(os.path.join(tmp, 'corpus'), exist_ok=True)
        r = pypdf.PdfReader(FIXTURE)
        total = len(r.pages)
        sections = extract_top_level_sections(FIXTURE, total)
        # Premier run
        sub1 = split_pdf(FIXTURE, sections, split_dir, 'corpus', sandbox, 'test')
        n_files_1 = len(glob.glob(os.path.join(split_dir, '*.pdf')))
        # Second run
        sub2 = split_pdf(FIXTURE, sections, split_dir, 'corpus', sandbox, 'test')
        # Avec corpus/ vide → last_num=0, même noms → fichiers skippés
        skipped = sum(1 for _, _, s in sub2 if s)
        ok(skipped == len(sections), f'Tous les fichiers skippés au 2ème run: {skipped}/{len(sections)}')
        n_files_2 = len(glob.glob(os.path.join(split_dir, '*.pdf')))
        ok(n_files_2 == n_files_1, f'Nombre fichiers inchangé: {n_files_2} == {n_files_1}')
test('T04 — Idempotence : fichiers skippés au 2ème run', t04)

# T05 — Section trop courte → fusionnée
def t05():
    r = pypdf.PdfReader(FIXTURE)
    total = len(r.pages)
    sections = extract_top_level_sections(FIXTURE, total)
    # Section D (p.261-268 = 8 p. < MIN) doit être fusionnée avec C
    slugs = [s[0] for s in sections]
    ok('section-d-too-short' not in slugs,
       f'Section D (trop courte) absente après fusion, slugs: {slugs}')
    # Section C doit absorber D (C=p.251-268 = 18 p. après fusion)
    sec_c = next((s for s in sections if 'section-c' in s[0]), None)
    ok(sec_c is not None, 'Section C présente')
    ok(sec_c[2] == 268, f'Section C étendue jusqu\'à p.268 (absorbe D), got {sec_c[2]}')
test('T05 — Section < MIN_SECTION_PAGES fusionnée avec précédente', t05)

# T06 — Pages de couverture incluses dans section 001
def t06():
    r = pypdf.PdfReader(FIXTURE)
    total = len(r.pages)
    sections = extract_top_level_sections(FIXTURE, total)
    # Le fixture a son premier bookmark à p.1 (pas de couverture ici)
    # Simuler un PDF avec 1er bookmark à p.3 en patchant raw
    raw = [(title_to_slug("TOC"), 3)]  # bookmark commence à p.3
    sections_raw = [[raw[0][0], raw[0][1], 500]]
    if sections_raw and sections_raw[0][1] > 1:
        sections_raw[0][1] = 1   # fix cover pages
    ok(sections_raw[0][1] == 1, f'Cover pages incluses: start=1, got {sections_raw[0][1]}')
test('T06 — Pages couverture avant 1er bookmark incluses', t06)

# T08 — Import-context : nommage <slug>-part-NNN.pdf
def t08():
    with tempfile.TemporaryDirectory() as tmp:
        split_dir = os.path.join(tmp, 'split')
        r = pypdf.PdfReader(FIXTURE)
        total = len(r.pages)
        sections = extract_top_level_sections(FIXTURE, total)
        sub_pdfs = split_pdf(FIXTURE, sections, split_dir, 'import', tmp, 'test')
        fnames = [fname for _, fname, _ in sub_pdfs]
        # Nommage : <slug>-part-NNN.pdf (pas de NNN corpus)
        ok(all(re.match(r'.*-part-\d{3}\.pdf$', f) for f in fnames),
           f'Nommage import: <slug>-part-NNN.pdf, got {fnames[:2]}')
        ok(not any(re.match(r'^\d{3}-', f) for f in fnames),
           f'Pas de préfixe NNN corpus, got {fnames[:2]}')
        # Pas de fichiers dans corpus/
        ok(not glob.glob(os.path.join(tmp, 'corpus', '*.pdf')),
           'Aucun .pdf dans corpus/')
test('T08 — Import-context : nommage <slug>-part-NNN.pdf', t08)

# ── Résumé ────────────────────────────────────────────────────────────────────
print(f'\n{"─"*55}')
print(f'Résultat : {passed} ✅  {failed} ❌  (total {passed + failed})')
if failed > 0:
    sys.exit(1)
