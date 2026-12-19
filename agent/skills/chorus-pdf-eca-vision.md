# Sub-skill — chorus-pdf-eca-vision (ENG-106)

> Chargé par `chorus-pdf.md` Phase 2 quand `--eca-vision` est détecté.
> Prerequisite: `chorus-pdf.md` (core) already loaded — sandbox path, PDF path, slug resolved.
> Ne pas charger `call_claude_with_retry()` ni `claude-python` — ce mode utilise la session ECA.

## Vue d'ensemble

Mode `--eca-vision` : extraction des pages PDF en PNG via `pdftoppm` (Phase 1 — zéro API call),
puis **crop au niveau des figures** (Phase B — ENG-110), puis analyse visuelle via
`eca__view_image` (outil natif ECA, Phase 2).

**Contraintes :**
- ⛔ Images déposées dans `corpus/img/<slug>/` — jamais dans `$HOME` ni le workspace root.
- ⛔ Blocs de **5 images maximum** par tour ECA — `eca__task` obligatoire pour tracker.
- ⛔ `--eca-vision` est toujours **explicite** — jamais auto-détecté par Phase 0.0.
- ⛔ Ne jamais utiliser `playwright__browser_navigate` / `playwright__browser_take_screenshot`
  comme chemin d'accès à Vision — `eca__view_image` est l'outil natif, sans prérequis.

Sortie : `corpus/<slug>-eca-vision.md`

---

---

## Phase 1 — Extraction Python (zéro appel API)

> **Principe : mode `--hybrid` + classification densité texte pour ECA vision.**
> - Texte : `pdfminer` (toutes les pages — y compris depuis les Form XObjects)
> - Tableaux vectoriels : `pdfplumber` (pipe tables — comme `--hybrid`)
> - Détection visuelle : **densité de texte** (nb `LTTextBox` par page), pas `LTFigure`
>   - Pages **denses** (> `TEXT_DENSITY_THRESHOLD` LTTextBox) → texte seul
>   - Pages **légères** (≤ seuil) → rasterisation pleine page → `[FIGURE_ECA:]`
> - ⛔ `LTFigure` bbox inutilisable sur les PDFs à Form XObjects (ratio=1.00 sur chaque page)
>   — ce pattern est détecté et ignoré automatiquement

### 1.1 Générer le script d'extraction

Créer `$SANDBOX/agent/extract-pdf-<slug>-eca-vision.py` avec le contenu suivant.

> Le script produit (Phase B — ENG-110) :
> - `corpus/img/<slug>/page_NNN_fig_MM.png` — **crops de figures** (1 PNG par zone graphique détectée)
>   - `source="pdfplumber_images"` : bbox depuis `pdfplumber page.images` (raster embarquées)
>   - `source="ltcurve_cluster"` : bbox depuis clustering `LTCurve` pdfminer (vectoriel)
>   - `source="full_page"` : fallback page entière si aucune figure détectée (`page_NNN.png`)
> - `corpus/img/<slug>/manifest.json` — dimensions + `bbox_pt` + `source` + `fig_index` par crop
> - `corpus/<slug>-eca-vision.md` — texte pdfminer + tableaux pdfplumber + marqueurs `[FIGURE_ECA:]` (un par crop)

```python
#!/usr/bin/env python3
"""chorus-pdf --eca-vision : Phase 1 — hybrid text/tables + classification densité texte.

Fonctions injectées depuis les sub-skills lors de la génération du script :
  analyse_pages(), extract_tables_from_page(), detect_table_columns()
      ← chorus-pdf-_shared-text-hybrid.md (§ Shared utilities)
  xref_pass(), parse_identifiers(), find_text_occurrences()
      ← chorus-pdf-hybrid.md (§ Phase 2.5 / Script template)
  extract_page_via_pdftotext_layout()
      ← définie ci-dessous (implémentation autonome, §1.4d borderless — ENG-109)
"""
import json, re, struct, subprocess, sys
from pathlib import Path
from PIL import Image                                        # crop figures (Phase B)
from pdfminer.high_level import extract_pages as _ep        # scan LTCurve (Phase B)
from pdfminer.layout    import LTCurve as _LTCurve          # détection vectorielle (Phase B)

# ── Configuration ────────────────────────────────────────────────────────────
PDF_PATH  = "PLACEHOLDER_PDF_PATH"
SANDBOX   = "PLACEHOLDER_SANDBOX"
SLUG      = "PLACEHOLDER_SLUG"
DPI       = 150

# Seuil de densité texte : pages avec PLUS de N LTTextBox → texte seul (pas de vision)
# Calibré sur PDFs UK Building Regs (TOC ~126, prose dense ~50-100, diagrammes 5-45)
# Ajuster si nécessaire selon le corpus.
TEXT_DENSITY_THRESHOLD = 50

IMG_DIR  = Path(SANDBOX) / "corpus" / "img" / SLUG
OUT_MD   = Path(SANDBOX) / "corpus" / f"{SLUG}-eca-vision.md"
MANIFEST = IMG_DIR / "manifest.json"

IMG_DIR.mkdir(parents=True, exist_ok=True)

# ── Helpers ───────────────────────────────────────────────────────────────────
def png_dimensions(path):
    """Lire W×H depuis le header PNG (struct, sans dépendance externe)."""
    with open(path, "rb") as f:
        f.read(16)
        w = struct.unpack(">I", f.read(4))[0]
        h = struct.unpack(">I", f.read(4))[0]
    return w, h

def rasterize_page(pdf_path, page_num, dpi, out_path):
    """Rasteriser une seule page via pdftoppm → out_path (PNG)."""
    tmp_prefix = str(out_path.parent / "_tmp_ppm")
    result = subprocess.run(
        ["pdftoppm", "-r", str(dpi), "-f", str(page_num), "-l", str(page_num),
         "-png", pdf_path, tmp_prefix],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        raise RuntimeError(f"pdftoppm page {page_num}: {result.stderr}")
    # pdftoppm produit _tmp_ppm-NNN.png
    matches = sorted(Path(tmp_prefix).parent.glob("_tmp_ppm-*.png"))
    if not matches:
        return False
    matches[-1].rename(out_path)   # renommer proprement
    return True

def extract_page_via_pdftotext_layout(pdf_path, page_num):
    """Extraire une page via pdftotext -layout (fallback borderless table — §1.4d / ENG-109).
    Retourne le texte brut avec l'alignement spatial préservé, ou None si indisponible.
    Requiert poppler-utils (pdftoppm est déjà présent pour Phase 1b).
    """
    result = subprocess.run(
        ["pdftotext", "-layout", "-f", str(page_num), "-l", str(page_num),
         pdf_path, "-"],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None

# ── Phase B helpers (ENG-110) ─────────────────────────────────────────────────

def cluster_curves_to_figure_bbox(curves, page_width_pt, page_height_pt,
                                   merge_gap=20, padding=10, min_area_pt2=500):
    """Agréger les LTCurve d'une page en zones graphiques candidates (Phase B).

    Algorithme :
    1. Exclure les séparateurs couvrant > 80% de la largeur OU hauteur de page.
    2. Exclure les lignes fines traversantes : bandeau horizontal (bh<5%h ET bw>50%w)
       ou filet vertical (bw<5%w ET bh>50%h). Ne filtre PAS les lignes courtes
       de cellules de table (fines mais non traversantes).
    3. Fusion itérative des bboxes distantes de < merge_gap pts.
    4. Filtrer les zones trop petites (< min_area_pt2).
    5. Ajouter une marge padding autour de chaque cluster retenu.

    Returns : liste de [x0, y0, x1, y1] en coordonnées PDF points.
    """
    bboxes = []
    for x0, y0, x1, y1 in curves:
        bw = abs(x1 - x0); bh = abs(y1 - y0)
        if bw > 0.8 * page_width_pt or bh > 0.8 * page_height_pt:
            continue   # séparateur pleine-page — ignorer
        # Lignes traversantes fines : bandeau horizontal ou filet vertical
        if bh < 0.05 * page_height_pt and bw > 0.5 * page_width_pt:
            continue   # pied/en-tête de page (fin ET large)
        if bw < 0.05 * page_width_pt and bh > 0.5 * page_height_pt:
            continue   # séparateur vertical traversant (fin ET haut)
        bboxes.append([min(x0,x1), min(y0,y1), max(x0,x1), max(y0,y1)])

    if not bboxes:
        return []

    merged = True
    while merged:
        merged = False; result = []; used = [False] * len(bboxes)
        for i, b1 in enumerate(bboxes):
            if used[i]:
                continue
            cluster = list(b1)
            for j, b2 in enumerate(bboxes):
                if i == j or used[j]:
                    continue
                gap = max(0,
                          b2[0] - cluster[2], cluster[0] - b2[2],
                          b2[1] - cluster[3], cluster[1] - b2[3])
                if gap <= merge_gap:
                    cluster[0] = min(cluster[0], b2[0])
                    cluster[1] = min(cluster[1], b2[1])
                    cluster[2] = max(cluster[2], b2[2])
                    cluster[3] = max(cluster[3], b2[3])
                    used[j] = True; merged = True
            result.append(cluster); used[i] = True
        bboxes = result

    final = []
    for b in bboxes:
        area = (b[2] - b[0]) * (b[3] - b[1])
        if area >= min_area_pt2:
            final.append([
                max(0,              b[0] - padding),
                max(0,              b[1] - padding),
                min(page_width_pt,  b[2] + padding),
                min(page_height_pt, b[3] + padding),
            ])
    return final


def crop_figure(page_png_path, bbox_pt, page_w_pt, page_h_pt, out_path):
    """Cropper page_NNN.png à la bbox figure (coords PDF points → pixels PNG).

    Conversion :
      scale_x = img_w_px / page_w_pt
      scale_y = img_h_px / page_h_pt
      Y-inversion : pdfminer origine bas-gauche → PIL origine haut-gauche
        y0_px = int((page_h_pt - bbox_pt[3]) * scale_y)
        y1_px = int((page_h_pt - bbox_pt[1]) * scale_y)
    """
    img = Image.open(page_png_path)
    pw, ph = img.size
    sx = pw / page_w_pt
    sy = ph / page_h_pt
    x0 = max(0,  int(bbox_pt[0] * sx))
    y0 = max(0,  int((page_h_pt - bbox_pt[3]) * sy))
    x1 = min(pw, int(bbox_pt[2] * sx))
    y1 = min(ph, int((page_h_pt - bbox_pt[1]) * sy))
    if x1 <= x0 or y1 <= y0:
        return False   # bbox dégénérée
    img.crop((x0, y0, x1, y1)).save(out_path)
    return True

# ── Phase 1a : scan pdfminer via analyse_pages() (shared — ENG-109) ──────────
# analyse_pages() injecté depuis chorus-pdf-_shared-text-hybrid.md :
#   7 LAParams explicites (line_overlap=0.5, char_margin=2.0, line_margin=0.5,
#   word_margin=0.1, boxes_flow=0.5, detect_vertical=False, all_texts=False),
#   détection vectorielle des tableaux (has_table), borderless_table_suspect.
print("[chorus-pdf eca-vision] Phase 1a — scan pdfminer (text density classification)")
import pdfplumber

pages_shared = analyse_pages(PDF_PATH)
pages_data   = []

for page_num in sorted(pages_shared):
    pd      = pages_shared[page_num]
    n_texts = len(pd['texts'])
    needs_vision = (n_texts <= TEXT_DENSITY_THRESHOLD)

    pages_data.append({
        "page_num":               page_num,
        "height_pt":              pd['height'],
        "texts":                  [t for t, *_ in pd['texts']],      # str pour Phase 1c
        "texts_full":             pd['texts'],                        # tuples pour xref_pass
        "n_texts":                n_texts,
        "needs_vision":           needs_vision,
        "has_table":              pd['has_table'],
        "borderless_table_suspect": pd['borderless_table_suspect'],
        "borderless_reason":      pd['borderless_reason'],
    })

total_pages   = len(pages_data)
vision_pages  = [p for p in pages_data if p["needs_vision"]]
n_borderless  = sum(1 for p in pages_data if p.get("borderless_table_suspect"))
print(f"  {total_pages} pages total · {len(vision_pages)} pages → vision "
      f"· {total_pages - len(vision_pages)} pages → texte seul "
      f"(seuil TEXT_DENSITY_THRESHOLD={TEXT_DENSITY_THRESHOLD})"
      + (f" · {n_borderless} pages borderless-table" if n_borderless else ""))
for p in vision_pages:
    print(f"  p{p['page_num']:03d} texts={p['n_texts']:3d} table={p['has_table']} borderless={p['borderless_table_suspect']}")

# ── Phase 1b_i : scan LTCurves pour les pages vision (Phase B — ENG-110) ──────
print("[chorus-pdf eca-vision] Phase 1b_i — scan LTCurves (Phase B)")
vision_page_nums = {p["page_num"] for p in vision_pages}
page_curves   = {}   # pnum → [(x0,y0,x1,y1), ...]
page_dims_pt  = {}   # pnum → (width_pt, height_pt)

for page_layout in _ep(PDF_PATH):
    pnum_ly = int(page_layout.pageid)
    if pnum_ly not in vision_page_nums:
        continue
    curves = [(el.x0, el.y0, el.x1, el.y1)
              for el in page_layout if isinstance(el, _LTCurve)]
    page_curves[pnum_ly]  = curves
    page_dims_pt[pnum_ly] = (page_layout.width, page_layout.height)

print("  " + " · ".join(
    f"p{n}:{len(page_curves.get(n,[]))}c" for n in sorted(vision_page_nums)))

# ── Phase 1b : rasterisation + crop figures (Phase B) ─────────────────────────
print("[chorus-pdf eca-vision] Phase 1b — rasterisation + crop figures")
manifest = {}
pad      = len(str(total_pages))

for pdata in vision_pages:
    pnum     = pdata["page_num"]
    full_png = IMG_DIR / f"page_{str(pnum).zfill(pad)}.png"

    # Rasteriser la page entière (fichier temporaire)
    if not full_png.exists():
        ok = rasterize_page(PDF_PATH, pnum, DPI, full_png)
        if not ok:
            print(f"  ⚠️  p{pnum:03d} — rasterisation échouée, page ignorée")
            continue

    pw_pt, ph_pt = page_dims_pt.get(pnum, (595.0, 842.0))
    full_w, full_h = png_dimensions(full_png)

    # ── Détection bboxes (priorité 1 : raster, 2 : vectoriel, 3 : fallback) ──
    fig_metas = []

    # Priorité 1 : images raster embarquées via pdfplumber page.images
    with pdfplumber.open(PDF_PATH) as _pdf:
        plumber_imgs = _pdf.pages[pnum - 1].images
    for im in plumber_imgs:
        fig_metas.append({
            "bbox_pt": [im["x0"], im["y0"], im["x1"], im["y1"]],
            "source":  "pdfplumber_images"
        })

    # Priorité 2 : clustering LTCurve (vectoriel) si aucune image raster
    if not fig_metas:
        clusters = cluster_curves_to_figure_bbox(
            page_curves.get(pnum, []), pw_pt, ph_pt)
        for b in clusters:
            fig_metas.append({"bbox_pt": b, "source": "ltcurve_cluster"})

    # Fallback : page entière
    if not fig_metas:
        fig_metas.append({
            "bbox_pt": [0, 0, pw_pt, ph_pt],
            "source":  "full_page"
        })

    # ── Crop et enregistrement dans manifest ──────────────────────────────────
    for fig_idx, fmeta in enumerate(fig_metas, 1):
        if fmeta["source"] == "full_page":
            fig_name = f"page_{str(pnum).zfill(pad)}.png"
            fig_path = full_png
            fw, fh   = full_w, full_h
        else:
            fig_name = f"page_{str(pnum).zfill(pad)}_fig_{str(fig_idx).zfill(2)}.png"
            fig_path = IMG_DIR / fig_name
            if not fig_path.exists():
                ok = crop_figure(full_png, fmeta["bbox_pt"], pw_pt, ph_pt, fig_path)
                if not ok:
                    print(f"  ⚠️  p{pnum:03d} fig{fig_idx:02d} — crop bbox dégénérée, skip")
                    continue
            fw, fh = png_dimensions(fig_path)

        manifest[fig_name] = {
            "page":      pnum,
            "fig_index": fig_idx,
            "bbox_pt":   fmeta["bbox_pt"],
            "width":     fw,
            "height":    fh,
            "n_texts":   pdata["n_texts"],
            "source":    fmeta["source"]
        }
        print(f"  p{pnum:03d} fig{fig_idx:02d} → {fig_name} ({fw}×{fh}) [{fmeta['source']}]")

    # Supprimer la page entière si des crops ont été produits (économie disque)
    if fig_metas[0]["source"] != "full_page" and full_png.exists():
        full_png.unlink()

MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
n_raster  = sum(1 for m in manifest.values() if m["source"] == "pdfplumber_images")
n_cluster = sum(1 for m in manifest.values() if m["source"] == "ltcurve_cluster")
n_full    = sum(1 for m in manifest.values() if m["source"] == "full_page")
print(f"[chorus-pdf eca-vision] manifest → {MANIFEST} "
      f"({len(manifest)} crops : {n_raster} raster · {n_cluster} cluster · {n_full} full_page)")

# ── Phase 1c : extraction texte + tableaux + insertion marqueurs ─────────────
print("[chorus-pdf eca-vision] Phase 1c — extraction texte + pdfplumber tables")

# Phase B : construire vision_map pnum → [fig_name, ...] (trié par fig_index)
vision_map = {}
for fig_name, meta in manifest.items():
    vision_map.setdefault(meta["page"], []).append(fig_name)
for pnum in vision_map:
    vision_map[pnum].sort(key=lambda n: manifest[n].get("fig_index", 1))

vision_set = set(vision_map.keys())
md_lines   = []

with pdfplumber.open(PDF_PATH) as pdf_doc:
    for pdata in pages_data:
        pnum = pdata["page_num"]
        md_lines.append(f"\n=== PAGE {pnum} ===\n")

        # Tableaux pdfplumber via extract_tables_from_page() (shared — ENG-109)
        # extract_tables_from_page() injecté depuis chorus-pdf-_shared-text-hybrid.md :
        #   detect_table_columns() + quality_check() (4 filtres) + detect_and_fix_header_split()
        plumber_page  = pdf_doc.pages[pnum - 1]
        table_entries = extract_tables_from_page(plumber_page) if pdata["has_table"] else []
        table_texts   = set()
        for (_bbox, md_table) in table_entries:
            md_lines.append(md_table + "\n\n")
            # Collecter les cellules pour déduplication texte pdfminer
            for row_line in md_table.split("\n"):
                if row_line.startswith("| ") and "---" not in row_line:
                    for cell in row_line.strip("| ").split(" | "):
                        c = cell.strip()
                        if c:
                            table_texts.add(c)
        # ⚠️ Gap vs --hybrid (C1/C2) : --hybrid utilise assemble_page() avec test
        # bbox 2D (Y-overlap pdfplumber→pdfminer coords) pour supprimer les fragments
        # pdfminer dans la bbox du tableau. Ici : déduplication exact string match
        # (table_texts set) — moins précise. Fragment avec formatage légèrement
        # différent peut passer. Surveiller via chorus-markdown §2.2 (pipe table
        # count vs source). Acceptable en pratique : pdfminer et pdfplumber extraient
        # généralement les mêmes chaînes pour les cellules tabulaires.

        # §1.4d — Fallback borderless (pdftotext -layout — ENG-109)
        # Activé uniquement si has_table=False ET borderless_table_suspect=True
        if pdata.get("borderless_table_suspect") and not table_entries:
            reason      = pdata.get("borderless_reason", "detected")
            layout_text = extract_page_via_pdftotext_layout(PDF_PATH, pnum)
            if layout_text:
                md_lines.append(
                    f"[MATRIX TABLE — extracted via pdftotext -layout "
                    f"(borderless table detected: {reason})]\n"
                    f"{layout_text.strip()}\n"
                    "[END MATRIX TABLE]\n\n"
                )

        # Texte pdfminer (hors cellules tableau)
        for text in pdata["texts"]:
            if text not in table_texts:
                md_lines.append(text + "\n")

        # Marqueurs [FIGURE_ECA:] — un par crop (Phase B)
        if pnum in vision_set:
            for fig_name in vision_map[pnum]:
                meta = manifest[fig_name]
                fi   = meta.get("fig_index", 1)
                src  = meta.get("source", "full_page")
                # Format : "page N" pour full_page (compatibilité Phase A)
                #          "page N fig M" pour crops (Phase B)
                label = f"page {pnum}" if src == "full_page" else f"page {pnum} fig {fi}"
                md_lines.append(
                    f"[FIGURE_ECA: corpus/img/{SLUG}/{fig_name} | {label}]\n"
                )

        md_lines.append(f"=== END PAGE {pnum} ===\n")

OUT_MD.write_text("".join(md_lines), encoding="utf-8")
marker_count = sum(1 for l in md_lines if "[FIGURE_ECA:" in l)
print(f"[chorus-pdf eca-vision] → {OUT_MD}")
print(f"[chorus-pdf eca-vision] Phase 1 terminée : {total_pages} pages · "
      f"{marker_count} marqueurs FIGURE_ECA · {len(manifest)} crops "
      f"({n_raster} raster · {n_cluster} cluster · {n_full} full_page)")
```

### 1.2 Dépendances requises

| Package | Rôle | Disponible dans le container |
|---|---|---|
| `pdfminer.six` | Texte + détection `LTFigure` | ✅ |
| `pdfplumber` | Tableaux vectoriels (pipe tables) | ✅ |
| `Pillow` (`PIL`) | Crop des figures | ✅ (vérifier : `python3 -c "from PIL import Image"`) |
| `pdftoppm` | Rasterisation pages avec figures | ✅ |

### 1.3 Exécuter le script Phase 1

```bash
python3 "$SANDBOX/agent/extract-pdf-<slug>-eca-vision.py"
```

> ⚠️ **Ne pas utiliser `claude-python`** — ce script n'appelle aucune API Anthropic.

Vérifier après exécution :
- `corpus/img/<slug>/manifest.json` : chaque entrée possède les clés `source`, `bbox_pt`, `fig_index`.
- Compteurs log Phase 1b : `N raster · M cluster · K full_page` cohérents avec le profil PDF.
- `corpus/img/<slug>/` : fichiers `page_NNN_fig_MM.png` (crops) ou `page_NNN.png` (full_page uniquement).
- `corpus/<slug>-eca-vision.md` : texte + tableaux pipe + **N marqueurs `[FIGURE_ECA:]`** (un par crop).

---

## Phase 2 — Analyse ECA (session courante — vision via eca__view_image)

> La session ECA reprend la main. Chaque marqueur `[FIGURE_ECA:]` est remplacé
> par une description visuelle générée via `eca__view_image` (outil natif ECA — ENG-110).
> ⛔ Blocs de **5 images maximum** par tour ECA — `eca__task` obligatoire pour tracker.
> ⛔ Ne jamais utiliser `playwright__browser_navigate` / `playwright__browser_take_screenshot`
>   en Phase 2 — ces outils ne sont plus le chemin d'accès à la vision pour `--eca-vision`.

### 2.1 Lire le manifest et recenser les marqueurs

```python
import json, re
from pathlib import Path

manifest = json.loads((Path(SANDBOX) / "corpus" / "img" / SLUG / "manifest.json").read_text())
md_text  = (Path(SANDBOX) / "corpus" / f"{SLUG}-eca-vision.md").read_text()

# Format marqueur Phase B : [FIGURE_ECA: corpus/img/<slug>/page_NNN_fig_MM.png | page N fig M]
# Format marqueur fallback : [FIGURE_ECA: corpus/img/<slug>/page_NNN.png | page N]
# Les deux formats sont supportés — le nom de fichier dans manifest est la clé.
markers = re.findall(
    r'\[FIGURE_ECA: (corpus/img/[^\|]+)\|([^\]]+)\]',
    md_text
)
# Normaliser : [(img_path, label), ...]
parsed = []
for img_path_raw, label_raw in markers:
    img_path = img_path_raw.strip()
    label    = label_raw.strip()
    # Extraire page_num (toujours présent dans le label)
    page_num_m = re.search(r'page\s+(\d+)', label)
    page_num   = int(page_num_m.group(1)) if page_num_m else 0
    # source depuis manifest
    img_name = Path(img_path).name
    source   = manifest.get(img_name, {}).get("source", "full_page")
    parsed.append((img_path, page_num, source))

n_crops   = sum(1 for _, _, s in parsed if s != "full_page")
n_fullpg  = sum(1 for _, _, s in parsed if s == "full_page")
print(f"{len(parsed)} marqueurs FIGURE_ECA à traiter "
      f"({n_crops} crops · {n_fullpg} full_page)")
```

### 2.1b — Contexte textuel adjacent (ENG-107)

> **Principe :** pour chaque marqueur `[FIGURE_ECA:]`, extraire les lignes pdfminer
> adjacentes dans le `.md` produit en Phase 1 et les injecter dans le prompt Vision.
> Cela ancre la description dans les identifiants de slots (Hp, t₁, 2C11…) déjà présents
> dans le texte normatif, au lieu d'une description aveugle générique.

```python
# ── Fenêtre de contexte — Option 1 : paramètres CLI (ENG-108) ────────────────
# Transmis via variables d'environnement injectées par chorus-pdf.md avant la Phase 2.
# Si absentes → valeurs par défaut (non-régression garantie).
# CHORUS_CTX_BEFORE_EXPLICIT=1 indique que l'opérateur a fourni --context-before explicitement
# (désactive l'adaptation automatique Option 3).
CONTEXT_LINES_BEFORE = int(os.environ.get("CHORUS_CTX_BEFORE", "20"))
CONTEXT_LINES_AFTER  = int(os.environ.get("CHORUS_CTX_AFTER",  "10"))
_CTX_EXPLICIT        = os.environ.get("CHORUS_CTX_BEFORE_EXPLICIT", "0") == "1"


# ── Option 3 : fenêtre adaptative par densité de texte (ENG-108) ─────────────
def adaptive_context_window(n_texts,
                             cli_before=CONTEXT_LINES_BEFORE,
                             cli_after=CONTEXT_LINES_AFTER):
    """Moduler la fenêtre de contexte selon la densité de texte de la page.

    Si l'opérateur a fourni --context-before / --context-after explicitement
    (CHORUS_CTX_BEFORE_EXPLICIT=1), les valeurs CLI priment sans adaptation.

    Seuils calibrés sur normes techniques UK/FR (ENG-107) :
      > 80 LTTextBox : page très dense (TOC, article détaillé) → contexte ciblé
      < 20 LTTextBox : page légère (peu de texte, diagramme dominant) → fenêtre élargie
      nominal        : valeurs CLI / défaut inchangées

    Parameters
    ----------
    n_texts    : nombre de LTTextBox sur la page (depuis manifest["n_texts"])
    cli_before : valeur CONTEXT_LINES_BEFORE (CLI ou défaut 20)
    cli_after  : valeur CONTEXT_LINES_AFTER  (CLI ou défaut 10)
    """
    if _CTX_EXPLICIT:
        return cli_before, cli_after   # CLI explicite → pas d'adaptation
    if n_texts > 80:
        return 10, 5    # dense : réduire le bruit inter-figures
    if n_texts < 20:
        return 30, 15   # légère : élargir pour capturer les clauses référencées
    return cli_before, cli_after


def extract_surrounding_context(md_text, img_path,
                                 n_before=CONTEXT_LINES_BEFORE,
                                 n_after=CONTEXT_LINES_AFTER):
    """Extraire jusqu'à n_before + n_after lignes de contenu pdfminer autour du marqueur.

    Filtre les lignes vides et les en-têtes de page (=== PAGE N ===).
    Retourne une chaîne vide si le marqueur est introuvable ou si aucun contexte n'est disponible.

    Parameters
    ----------
    md_text   : contenu complet de <slug>-eca-vision.md (string)
    img_path  : chemin de l'image tel qu'il apparaît dans le marqueur,
                ex. "corpus/img/05-building/page_004.png"
    n_before  : nombre maximum de lignes de contenu avant le marqueur
    n_after   : nombre maximum de lignes de contenu après le marqueur
    """
    import re as _re

    lines = md_text.split('\n')

    # Localiser la ligne du marqueur (match partiel sur img_path)
    target = f'[FIGURE_ECA: {img_path}'
    marker_idx = next((i for i, l in enumerate(lines) if target in l), None)
    if marker_idx is None:
        return ""

    # Détecteur de frontière de page — STOP (ne pas traverser)
    # On stoppe la collecte dès qu'une balise === PAGE N === ou === END PAGE N ===
    # est rencontrée : le contexte utile est celui de la MÊME page que le marqueur.
    _page_boundary = _re.compile(r'^===\s*(END\s+)?PAGE\s+\d+\s*===\s*$')

    def _is_content(line):
        s = line.strip()
        return (bool(s)
                and not _page_boundary.match(s)
                and not s.startswith('[FIGURE_ECA:'))

    # Lignes avant — s'arrêter à la frontière de page (⛔ ne pas traverser)
    before = []
    i = marker_idx - 1
    while i >= 0 and len(before) < n_before:
        if _page_boundary.match(lines[i].strip()):
            break      # frontière de page atteinte — arrêt immédiat
        if _is_content(lines[i]):
            before.insert(0, lines[i].strip())
        i -= 1

    # Lignes après — même contrainte de frontière
    after = []
    i = marker_idx + 1
    while i < len(lines) and len(after) < n_after:
        if _page_boundary.match(lines[i].strip()):
            break      # frontière de page atteinte — arrêt immédiat
        if _is_content(lines[i]):
            after.append(lines[i].strip())
        i += 1

    return '\n'.join(before + after)
```

### 2.2 Planifier avec eca__task (obligatoire)

Créer un plan `eca__task` avec **une tâche par marqueur** :
```
T01 — page-003_fig_01.png (page 3 — ltcurve_cluster)   → pending
T02 — page-003_fig_02.png (page 3 — ltcurve_cluster)   → pending
T03 — page-004.png        (page 4 — full_page)          → pending
...
```

### 2.3 Traiter par blocs de 5 marqueurs maximum — eca__view_image

> ⛔ **Maximum 5 images par tour ECA** — évite l'explosion de contexte LLM.

Pour chaque marqueur (en ordre, blocs de 5) :

```
# a. Lire le manifest pour ce crop (Phase B : img_name = page_NNN_fig_MM.png ou page_NNN.png)
img_name = Path(img_path).name          # ex: "page_003_fig_01.png" ou "page_004.png"
meta     = manifest.get(img_name, {})
n_texts  = meta.get("n_texts", 50)     # ENG-108 — densité pour adaptive_context_window
source   = meta.get("source", "full_page")   # "pdfplumber_images"|"ltcurve_cluster"|"full_page"

# b. Calculer la fenêtre adaptive + extraire le contexte (ENG-107/108)
n_before, n_after = adaptive_context_window(n_texts)
context = extract_surrounding_context(md_text, img_path, n_before, n_after)
# img_path = valeur de la variable issue de parsed[] pour ce marqueur
# ex. "corpus/img/05-building-regulations-2010/page_003_fig_01.png"

# c. Appeler eca__view_image avec le chemin absolu du crop
#    Le chemin absolu est SANDBOX + "/" + img_path
#    ex. "/chorus/engine/sandboxes/05-building-regulations-2010/corpus/img/<slug>/page_003_fig_01.png"
#    Note Phase B : Vision reçoit UNIQUEMENT la zone graphique cropée — pas la page entière
#    sauf source="full_page" (aucune figure détectée — même comportement que Phase A)
eca__view_image(path="<SANDBOX>/<img_path>")

→ Prompt Vision obligatoire (à formuler explicitement dans le message à Claude) :

  Si context non vide (cas nominal — Pattern A/B/C) :

  "Cette image est extraite d'une norme technique. Le texte pdfminer extrait
   autour de cette image est disponible ci-dessous.

   SURROUNDING TEXT ({CONTEXT_LINES_BEFORE} lignes avant / {CONTEXT_LINES_AFTER} lignes après) :
   ---
   {context}
   ---

   TASK : Décris UNIQUEMENT ce que l'image AJOUTE au-delà du texte adjacent ci-dessus.
   Ne pas décrire le texte visible dans l'image — il a déjà été extrait par pdfminer
   et figure dans le contexte adjacent.
   Concentre-toi UNIQUEMENT sur les éléments graphiques : formes géométriques, cotes,
   flèches, légendes de diagramme, relations visuelles, valeurs numériques annotées
   sur le schéma, dimensions cotées (Hp, t₁, t₂, h, w…), identifiants alphanumériques
   non définis dans le texte, contraintes structurelles visuelles.
   Si l'image ne contient aucune information nouvelle par rapport au texte adjacent
   (redondance totale ou texte seul sans élément graphique) → réponds uniquement : NO_FIGURE"

  Si context vide (aucun texte pdfminer adjacent trouvé — page isolée) :

  "Cette image est une page d'une norme technique. Le texte de la page a déjà été extrait
   séparément — ne pas le retranscrire.
   Identifie et décris UNIQUEMENT les éléments graphiques présents :
   diagrammes cotés, schémas annotés, organigrammes, figures techniques, tableaux dessinés.
   Si la page ne contient AUCUN élément graphique (texte seul, liste, prose), réponds
   uniquement : NO_FIGURE"

# d. Si réponse = "NO_FIGURE" (ou variante : "no figure", "NO FIGURE", vide < 5 mots)
#    → supprimer le marqueur du .md (pas de remplacement)
#    → marquer tâche SKIP dans eca__task
#    → logger : "[eca-vision] p<N> → NO_FIGURE (page texte détectée a posteriori)"

# e. Sinon → générer la description structurée (voir format ci-dessous)
#    → remplacer le marqueur dans le .md :
#       [FIGURE_ECA: ...] → [FIGURE N — <titre>]\n<description>\n[END FIGURE N]

# f. Marquer tâche DONE dans eca__task
```

### 2.6 Format de sortie — description visuelle

**Cas 1 — Réponse `NO_FIGURE`** (page texte, aucun graphique) :
→ Supprimer le marqueur `[FIGURE_ECA:]` du `.md` sans le remplacer.
→ Logger `[eca-vision] p<N> → NO_FIGURE supprimé`.

**Cas 2 — Graphique détecté** :
Remplacer le marqueur par un bloc structuré :

```markdown
[FIGURE <N> — <titre inféré depuis le contenu visuel>]
<Description structurée — éléments graphiques UNIQUEMENT, pas de retranscription du texte déjà présent>

Si tableau dessiné (non extrait par pdfplumber) :
| Col 1 | Col 2 | ... |
|---|---|---|
| val | val | ... |

Si diagramme coté / schéma annoté :
- Décrire chaque élément graphique et ses relations
- Lister les identifiants alphanumériques (H, W₁, t₁, etc.)
- Reproduire les contraintes numériques annotées sur le schéma

IDENTIFIERS: ["<id1>", "<id2>", ...]
[END FIGURE <N>]
```

**Cas 3 — Description vide ou < 5 mots** (image illisible, erreur rendu) :
→ NE PAS supprimer le marqueur. Remplacer par :
`[FIGURE: description non disponible — vérification manuelle requise | <chemin PNG>]`

---

## Phase 2.8 — Cross-reference pass (ENG-109)

> Après que tous les marqueurs `[FIGURE_ECA:]` ont été remplacés par des blocs
> `[FIGURE N]...[END FIGURE N]` (Phase 2.5), exécuter un pass de cross-référence
> identique à `chorus-pdf-hybrid.md § Phase 2.5`.
>
> `xref_pass()` / `parse_identifiers()` / `find_text_occurrences()` sont les fonctions
> définies dans `chorus-pdf-hybrid.md` — injectées dans le script généré.

```python
# ── Phase 2.8 — Cross-reference pass (ENG-109) ───────────────────────────────
# xref_pass() / parse_identifiers() / find_text_occurrences() injectés depuis
# chorus-pdf-hybrid.md (§ Phase 2.5 / Script template).
print("[chorus-pdf eca-vision] Phase 2.8 — cross-reference pass")

md_final_path = Path(SANDBOX) / "corpus" / f"{SLUG}-eca-vision.md"
md_text_final = md_final_path.read_text(encoding="utf-8")

# Parser les blocs [FIGURE N]...[END FIGURE N] pour reconstruire all_figure_descs
all_figure_descs = {}
fig_pattern      = re.compile(
    r'(\[FIGURE\s+(\d+)[^\]]*\].*?\[END FIGURE \2\])',
    re.DOTALL
)
page_boundary    = re.compile(r'=== PAGE (\d+) ===')
for m in fig_pattern.finditer(md_text_final):
    fig_idx  = int(m.group(2))
    preceding = md_text_final[:m.start()]
    page_matches = page_boundary.findall(preceding)
    page_num = int(page_matches[-1]) if page_matches else 0
    all_figure_descs[(page_num, fig_idx)] = m.group(1)

# Construire page_texts depuis texts_full (tuples complets — pour find_text_occurrences)
page_texts = {p["page_num"]: p["texts_full"] for p in pages_data}

if all_figure_descs:
    annotated_descs, xref_index = xref_pass(all_figure_descs, page_texts)
    # Réécrire les descriptions annotées dans le .md
    for (page_num, fig_idx), orig_desc in all_figure_descs.items():
        annotated = annotated_descs.get((page_num, fig_idx), orig_desc)
        if annotated != orig_desc:
            md_text_final = md_text_final.replace(orig_desc, annotated, 1)
    # Ajouter l'index XREF en fin de fichier
    md_text_final = md_text_final.rstrip() + "\n\n" + xref_index + "\n"
    md_final_path.write_text(md_text_final, encoding="utf-8")
    total_xref = sum(len(parse_identifiers(d)) for d in all_figure_descs.values())
    print(f"[chorus-pdf eca-vision] Phase 2.8 ✅ — {len(all_figure_descs)} figure(s) · "
          f"{total_xref} identifiant(s) cross-référencés → === XREF INDEX === ajouté")
else:
    print("[chorus-pdf eca-vision] Phase 2.8 — aucune figure décrite, xref_pass ignoré")
```

---

## Phase 3 — Validation et rapport

### 3.1 Vérifier l'absence de marqueurs résiduels

```bash
grep -c '\[FIGURE_ECA:' "$SANDBOX/corpus/<slug>-eca-vision.md" || echo "0"
```

- `0` → ✅ tous les marqueurs remplacés.
- `> 0` → ⚠️ marqueurs résiduels (échec vision partiel) — signaler le nombre et les pages concernées.

### 3.2 Log de synthèse

```
[chorus-pdf eca-vision] ✅ Phase 2 terminée
  Pages analysées     : N (marqueurs traités)
  Figures décrites    : N (réponse ≠ NO_FIGURE)
  NO_FIGURE (exclus)  : N (pages texte détectées a posteriori)
  Marqueurs résiduels : 0  (ou N ⚠️)
  Sortie              : corpus/<slug>-eca-vision.md
  Images conservées   : corpus/img/<slug>/ (NNN PNG)
```

### 3.3 ⛔ Enchaîner chorus-markdown — OBLIGATOIRE (identique à --hybrid)

> ⛔ **Non optionnel** — même règle que `chorus-pdf.md` Phase 3.5 :
> `chorus-markdown` DOIT être lancé immédiatement après la fin de la Phase 2,
> avant de rendre le contrôle à l'utilisateur. Les défauts d'extraction
> (tableaux aplatis, ratio de mots anormal) ne sont pas visibles dans les
> logs de Phase 1/2 — ils n'apparaissent que sur le `.md` comparé à la source.
> L'omission invalide la chaîne qualité.

```
chorus-markdown <sandbox> corpus/sources/<pdf-file> corpus/<slug>-eca-vision.md --report
```

Le rapport est écrit dans `workspace/reports/markdown-check-<slug>-eca-vision.md`.

**Seuil ratio mots spécifique `--eca-vision` (identique à `--hybrid`) :**

| Situation | Seuil accepté | Comportement |
|---|---|---|
| Ratio ≤ 1.30 | ✅ Normal | Aucune alerte |
| 1.30 < ratio ≤ **1.80** | ℹ️ Normal en mode vision | Afficher `ℹ️ Ratio Xn — normal en mode eca-vision (descriptions vision Claude incluses)` — **ne pas traiter comme ❌** |
| Ratio > 1.80 | ⚠️ Suspect | Vérifier duplication/hallucination Claude |

**Justification :** les blocs `[FIGURE N — ...]...[END FIGURE N]` ajoutés en Phase 2 augmentent mécaniquement le compte de mots du `.md` par rapport au texte pdfminer seul. Un ratio entre 1.30 et 1.80 est **attendu** et ne signale pas un défaut d'extraction.

---

## Contraintes et pitfalls

| Pitfall | Symptôme | Fix |
|---|---|---|
| Chemin absolu incorrect pour `eca__view_image` | `file not found` ou description vide | Le chemin doit être absolu : `<SANDBOX>/<img_path>` — ex. `/chorus/engine/sandboxes/05-building/corpus/img/<slug>/page_003_fig_01.png` |
| Images dans `$HOME` ou workspace root | Pollution des répertoires utilisateur | Toujours `corpus/img/<slug>/` (Phase 1.1) |
| Bloc > 5 images par tour | Explosion contexte LLM, timeout | ⛔ Max 5 par bloc, `eca__task` obligatoire (Phase 2.3) |
| PDF sans figures (texte pur) | 0 marqueurs `[FIGURE_ECA:]` | Normal — sortie = texte pdfminer uniquement, naming `-eca-vision.md` conservé |
| `LTFigure` bbox = page entière | PDF à Form XObjects → `LTFigure` ratio=1.00 sur chaque page → inutilisable | ⛔ Ne pas utiliser `LTFigure` bbox pour la détection — utiliser la densité `LTTextBox` (Phase 1a) |
| `TEXT_DENSITY_THRESHOLD` trop bas | Pages mixtes (texte + diagramme) exclues de la vision | Ajuster le seuil — défaut 50 convient aux normes techniques ; hausser pour corpora très denses |
| `pdftoppm` sur **toutes** les pages | Comportement `--images` (toutes pages en PNG) | ⛔ `pdftoppm` uniquement sur `vision_pages` (n_texts ≤ seuil) — Phase 1b |
| Vision retranscrit le texte de la page | Contenu redondant avec pdfminer | ⛔ Prompt Phase 2.3 obligatoire : "Ne pas décrire le texte visible — graphiques UNIQUEMENT" |
| Page texte passe le seuil densité | Marqueur `[FIGURE_ECA:]` inutile envoyé à Vision | Vision répond `NO_FIGURE` → marqueur supprimé proprement (Phase 2.3d) |
| Pattern C — table + prose (image = redondance totale) | Vision re-décrit des valeurs déjà capturées par pdfminer | ⛔ Prompt contextualisé ENG-107 : "SURROUNDING TEXT" adjacent → Vision répond `NO_FIGURE` → marqueur supprimé |
| Contexte extrait vide (page isolée en début de section) | `extract_surrounding_context()` retourne `""` | Fallback automatique vers le prompt original sans bloc `SURROUNDING TEXT` (Phase 2.3) |
| Marqueur introuvable dans md_text (`img_path` mal formé) | `extract_surrounding_context()` retourne `""` silencieusement | Vérifier que `img_path` correspond exactement au chemin dans le marqueur (sans espace de trop) |
| **[Phase B]** `pageid` pdfminer ≠ numéro de page 1-based | `page_curves` vide → fallback `full_page` systématique | Vérifier `page_layout.pageid` sur le PDF ; si décalage : utiliser `enumerate(_ep(PDF_PATH), 1)` à la place |
| **[Phase B]** Cluster trop large (bandeau horizontal) | Vision reçoit un crop très large et peu haut → texte seul | Acceptable — Vision répond `NO_FIGURE` ; ajuster `min_area_pt2` ou `0.8*page_height_pt` si trop de faux positifs |
| **[Phase B]** `crop_figure()` bbox dégénérée (x0≥x1 ou y0≥y1) | Crop vide ou erreur PIL | Y-inversion correcte requise : `y0_px = (page_h_pt - bbox_pt[3]) * sy` — vérifier signe |
| **[Phase B]** `page_NNN.png` supprimé avant tous les crops | `FileNotFoundError` sur crops suivants | La suppression se fait **après** tous les crops de la page — jamais en cours de boucle `fig_metas` |
