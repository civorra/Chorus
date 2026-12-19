# Sub-skill — chorus-pdf-eca-vision (ENG-106)

> Chargé par `chorus-pdf.md` Phase 2 quand `--eca-vision` est détecté.
> Prerequisite: `chorus-pdf.md` (core) already loaded — sandbox path, PDF path, slug resolved.
> Ne pas charger `call_claude_with_retry()` ni `claude-python` — ce mode utilise la session ECA.

## Vue d'ensemble

Mode `--eca-vision` : extraction des pages PDF en PNG via `pdftoppm` (Phase 1 — zéro API call),
puis analyse visuelle via la session ECA active (Playwright MCP + Claude Vision, Phase 2).

**Contraintes :**
- ⛔ Images déposées dans `corpus/img/<slug>/` — jamais dans `$HOME` ni le workspace root.
- ⛔ Dimensions de page lues dynamiquement depuis chaque PNG (header PNG via `struct`) — jamais codées en dur.
- ⛔ Serveur HTTP éphémère arrêté immédiatement après Phase 2.
- ⛔ Blocs de **5 images maximum** par tour ECA — `eca__task` obligatoire pour tracker.
- ⛔ `--eca-vision` est toujours **explicite** — jamais auto-détecté par Phase 0.0.

Sortie : `corpus/<slug>-eca-vision.md`

---

## Phase 0.1 — Gate playwright-mcp

> ⛔ HARD STOP si le service playwright-mcp est inaccessible — Phase 1 ne démarre pas.

```bash
# Depuis le container Docker (réseau interne) :
curl -s --max-time 5 \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"chorus-pdf-gate","version":"1.0"}}}' \
  http://playwright-mcp:3004/mcp 2>/dev/null | grep -q "serverInfo" && echo "MCP_OK" || echo "MCP_FAIL"

# Fallback hôte (hors Docker) :
curl -s --max-time 5 \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"chorus-pdf-gate","version":"1.0"}}}' \
  http://localhost:3004/mcp 2>/dev/null | grep -q "serverInfo" && echo "MCP_OK" || echo "MCP_FAIL"
```

- `MCP_OK` → continuer vers Phase 0.2.
- `MCP_FAIL` → ⛔ HARD STOP :
  ```
  [chorus-pdf] --eca-vision requiert le service playwright-mcp (WEB-067).
  Vérifier : docker compose up -d playwright-mcp
  Ou utiliser --hybrid / --auto avec ANTHROPIC_API_KEY.
  ```

---

## Phase 0.2 — Vérification capacité vision du modèle actif

| Famille modèle détectée | Vision | Action |
|---|---|---|
| `claude` (toute version ≥ 3) | ✅ | continuer |
| `gpt-4o` | ✅ | continuer |
| modèle inconnu / non listé | ⚠️ | test préalable (ci-dessous) |
| modèle texte-only connu | ❌ | WARN + proposer fallback |

**Test préalable si modèle inconnu :**
```
playwright__browser_navigate("data:text/html,<h1 style='color:red'>vision-test-ENG106</h1>")
playwright__browser_take_screenshot()
→ demander à Claude de décrire ce qu'il voit
→ si réponse contient "rouge" ou "red" ou "h1" → vision_ok = True
→ sinon → WARN "Vision indisponible pour ce modèle"
   proposer : continuer (risque) | basculer --text | utiliser ANTHROPIC_API_KEY
```

---

## Phase 1 — Extraction Python (zéro appel API)

> **Principe : mode `--hybrid` + crops figures pour ECA vision.**
> - Texte : `pdfminer` (toutes les pages)
> - Tableaux vectoriels : `pdfplumber` (pipe tables — comme `--hybrid`)
> - Figures (`LTFigure`) : `pdftoppm` sur les pages concernées uniquement → **crop PIL** de chaque figure
> - ⛔ Pas de rasterisation des pages sans figure — pas de comportement `--images`

### 1.1 Générer le script d'extraction

Créer `$SANDBOX/agent/extract-pdf-<slug>-eca-vision.py` avec le contenu suivant.

> Le script produit :
> - `corpus/img/<slug>/fig_NNN_pPP.png` — **crops** des figures uniquement (pas de pages entières)
> - `corpus/img/<slug>/manifest.json` — dimensions des crops + métadonnées par figure
> - `corpus/<slug>-eca-vision.md` — texte pdfminer + tableaux pdfplumber + marqueurs `[FIGURE_ECA:]`

```python
#!/usr/bin/env python3
"""chorus-pdf --eca-vision : Phase 1 — hybrid text/tables + crops figures pour ECA vision."""
import json, re, struct, subprocess, sys, tempfile
from pathlib import Path

# ── Configuration ────────────────────────────────────────────────────────────
PDF_PATH  = "PLACEHOLDER_PDF_PATH"
SANDBOX   = "PLACEHOLDER_SANDBOX"
SLUG      = "PLACEHOLDER_SLUG"
DPI       = 150
SCALE     = DPI / 72.0   # points PDF → pixels PNG

IMG_DIR   = Path(SANDBOX) / "corpus" / "img" / SLUG
OUT_MD    = Path(SANDBOX) / "corpus" / f"{SLUG}-eca-vision.md"
MANIFEST  = IMG_DIR / "manifest.json"

IMG_DIR.mkdir(parents=True, exist_ok=True)

# ── Helpers ───────────────────────────────────────────────────────────────────
def png_dimensions(path):
    """Lire W×H depuis le header PNG (struct, sans PIL)."""
    with open(path, "rb") as f:
        f.read(16)
        w = struct.unpack(">I", f.read(4))[0]
        h = struct.unpack(">I", f.read(4))[0]
    return w, h

def rasterize_page(pdf_path, page_num, dpi, out_prefix):
    """Rasteriser une seule page via pdftoppm. Retourne le chemin du PNG produit."""
    result = subprocess.run(
        ["pdftoppm", "-r", str(dpi), "-f", str(page_num), "-l", str(page_num),
         "-png", pdf_path, str(out_prefix)],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        raise RuntimeError(f"pdftoppm page {page_num}: {result.stderr}")
    # pdftoppm produit <prefix>-NNN.png (zéro-paddé selon nb total de pages)
    matches = sorted(Path(out_prefix).parent.glob(f"{Path(out_prefix).name}-*.png"))
    return matches[-1] if matches else None

def crop_figure(page_png, bbox_pdf, page_height_pt, scale):
    """Crop un LTFigure depuis la page PNG. Retourne PIL Image.
    bbox_pdf = (x0, y0, x1, y1) en points, origine bas-gauche PDF.
    PNG origine haut-gauche — conversion nécessaire.
    """
    from PIL import Image
    img = Image.open(page_png)
    pw, ph = img.size
    x0, y0, x1, y1 = bbox_pdf
    # Conversion PDF (bas-gauche) → pixels (haut-gauche)
    px0 = int(x0 * scale)
    py0 = int((page_height_pt - y1) * scale)
    px1 = int(x1 * scale)
    py1 = int((page_height_pt - y0) * scale)
    # Clamp aux dimensions réelles
    px0, py0 = max(0, px0), max(0, py0)
    px1, py1 = min(pw, px1), min(ph, py1)
    if px1 <= px0 or py1 <= py0:
        return None
    return img.crop((px0, py0, px1, py1))

# ── Phase 1a : scan pdfminer — détecter les pages avec LTFigure ──────────────
print("[chorus-pdf eca-vision] Phase 1a — scan pdfminer (LTFigure detection)")
from pdfminer.high_level import extract_pages
from pdfminer.layout import LAParams, LTFigure, LTTextBox, LTLayoutContainer
import pdfplumber

laparams  = LAParams()
pages_data = []   # [{page_num, height_pt, figures:[bbox,...], textboxes:[text,...]}]

for page_num, page_layout in enumerate(extract_pages(PDF_PATH, laparams=laparams), 1):
    figures, texts = [], []
    for element in page_layout:
        if isinstance(element, LTTextBox):
            t = element.get_text().strip()
            if t:
                texts.append((element.bbox[1], t))   # (y0, text) pour tri vertical
        elif isinstance(element, LTFigure):
            figures.append(element.bbox)
    # Tri textes par position verticale décroissante (haut → bas)
    texts.sort(key=lambda x: -x[0])
    pages_data.append({
        "page_num":  page_num,
        "height_pt": page_layout.height,
        "width_pt":  page_layout.width,
        "figures":   figures,
        "texts":     [t for _, t in texts],
    })

total_pages  = len(pages_data)
pages_w_figs = [p for p in pages_data if p["figures"]]
print(f"  {total_pages} pages · {len(pages_w_figs)} pages avec figures "
      f"· {sum(len(p['figures']) for p in pages_data)} LTFigure total")

# ── Phase 1b : rasterisation + crop — pages avec LTFigure uniquement ─────────
print("[chorus-pdf eca-vision] Phase 1b — rasterisation + crop figures")
manifest    = {}
fig_index   = 0

with tempfile.TemporaryDirectory(prefix="chorus-eca-vision-") as tmpdir:
    for pdata in pages_w_figs:
        pnum       = pdata["page_num"]
        height_pt  = pdata["height_pt"]
        pad        = len(str(total_pages))
        prefix     = str(Path(tmpdir) / f"page")

        page_png = rasterize_page(PDF_PATH, pnum, DPI, prefix)
        if not page_png:
            print(f"  ⚠️  page {pnum} — rasterisation échouée, figures ignorées")
            continue

        for bbox in pdata["figures"]:
            fig_index += 1
            crop_name = f"fig_{fig_index:03d}_p{str(pnum).zfill(pad)}.png"
            crop_path = IMG_DIR / crop_name

            cropped = crop_figure(page_png, bbox, height_pt, SCALE)
            if cropped is None:
                print(f"  ⚠️  fig {fig_index:03d} page {pnum} — bbox vide, ignorée")
                continue

            cropped.save(crop_path)
            w, h = cropped.size
            manifest[crop_name] = {"page": pnum, "fig_index": fig_index,
                                   "width": w, "height": h,
                                   "bbox_pdf": list(bbox)}
            print(f"  fig {fig_index:03d} p{pnum} → {crop_name} ({w}×{h})")

        # La page PNG temporaire est supprimée automatiquement (tmpdir)

MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
print(f"[chorus-pdf eca-vision] manifest → {MANIFEST} ({len(manifest)} crops)")

# ── Phase 1c : extraction texte + tableaux + insertion marqueurs ─────────────
print("[chorus-pdf eca-vision] Phase 1c — extraction texte + pdfplumber tables")

# Index des figures par page (pour insertion au bon endroit)
figs_by_page = {}
for crop_name, meta in manifest.items():
    figs_by_page.setdefault(meta["page"], []).append((meta["fig_index"], crop_name, meta["bbox_pdf"]))

md_lines    = []
pad         = len(str(total_pages))

with pdfplumber.open(PDF_PATH) as pdf_doc:
    for pdata in pages_data:
        pnum = pdata["page_num"]
        md_lines.append(f"\n=== PAGE {pnum} ===\n")

        # Tableaux pdfplumber (vectoriels) — comme mode --hybrid
        plumber_page = pdf_doc.pages[pnum - 1]
        tables = plumber_page.extract_tables()
        table_texts = set()
        for table in tables:
            if not table:
                continue
            rows = []
            for row in table:
                cells = [str(c).strip() if c else "" for c in row]
                rows.append("| " + " | ".join(cells) + " |")
            if rows:
                sep = "| " + " | ".join(["---"] * len(table[0])) + " |"
                rows.insert(1, sep)
                table_md = "\n".join(rows)
                md_lines.append(table_md + "\n\n")
                # Mémoriser le texte du tableau pour éviter la double extraction pdfminer
                for row in table:
                    for cell in row:
                        if cell:
                            table_texts.add(str(cell).strip())

        # Texte pdfminer (hors cellules tableau déjà extraites)
        for text in pdata["texts"]:
            if text not in table_texts:
                md_lines.append(text + "\n")

        # Marqueurs [FIGURE_ECA:] pour les crops de cette page
        for fig_idx, crop_name, bbox in sorted(figs_by_page.get(pnum, [])):
            md_lines.append(
                f"[FIGURE_ECA: corpus/img/{SLUG}/{crop_name} | "
                f"page {pnum} | fig {fig_idx:03d} | "
                f"bbox {bbox[0]:.0f},{bbox[1]:.0f},{bbox[2]:.0f},{bbox[3]:.0f}]\n"
            )

        md_lines.append(f"=== END PAGE {pnum} ===\n")

OUT_MD.write_text("".join(md_lines), encoding="utf-8")
marker_count = sum(1 for l in md_lines if "[FIGURE_ECA:" in l)
print(f"[chorus-pdf eca-vision] → {OUT_MD}")
print(f"[chorus-pdf eca-vision] Phase 1 terminée : {total_pages} pages · "
      f"{marker_count} marqueurs FIGURE_ECA · {len(manifest)} crops PNG")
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
- `corpus/img/<slug>/manifest.json` : uniquement des **crops** de figures (pas de pages entières).
- `corpus/<slug>-eca-vision.md` : texte + tableaux pipe + marqueurs `[FIGURE_ECA:]`.
- Nombre de PNG dans `corpus/img/<slug>/` = nombre de `LTFigure` détectées (≪ nombre de pages).

---

## Phase 2 — Analyse ECA (session courante — vision forfait)

> La session ECA reprend la main. Chaque marqueur `[FIGURE_ECA:]` est remplacé
> par une description visuelle générée par Claude Vision via Playwright MCP.

### 2.1 Lire le manifest et recenser les marqueurs

```python
import json, re
from pathlib import Path

manifest = json.loads((Path(SANDBOX) / "corpus" / "img" / SLUG / "manifest.json").read_text())
md_text  = (Path(SANDBOX) / "corpus" / f"{SLUG}-eca-vision.md").read_text()

markers = re.findall(
    r'\[FIGURE_ECA: (corpus/img/[^\|]+)\| page (\d+) \| bbox ([^\]]+)\]',
    md_text
)
# markers = [("corpus/img/<slug>/page-003.png", "3", "50,100,500,700"), ...]
print(f"{len(markers)} marqueurs FIGURE_ECA à traiter")
```

### 2.2 Démarrer le serveur HTTP éphémère

```bash
# Trouver un port libre
PORT=$(python3 -c "import socket; s=socket.socket(); s.bind(('',0)); print(s.getsockname()[1]); s.close()")

# Démarrer le serveur depuis corpus/img/<slug>/
python3 -m http.server $PORT --directory "$SANDBOX/corpus/img/$SLUG/" &
IMG_SERVER_PID=$!
echo "[chorus-pdf eca-vision] serveur HTTP PID=$IMG_SERVER_PID port=$PORT"
sleep 1  # attendre que le serveur soit prêt
```

### 2.3 Créer la page HTML wrapper

Écrire `corpus/img/<slug>/view.html` :

```html
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
* { margin:0; padding:0; box-sizing:border-box; }
html, body { width:100%; height:100%; background:#fff; }
img#p { display:block; width:100%; height:auto; }
</style>
</head>
<body><img id="p" src="" alt=""></body>
</html>
```

### 2.4 Planifier avec eca__task (obligatoire)

Créer un plan `eca__task` avec **une tâche par marqueur** :
```
T01 — page-003.png (page 3)  → pending
T02 — page-007.png (page 7)  → pending
...
```

### 2.5 Traiter par blocs de 5 marqueurs maximum

> ⛔ **Maximum 5 images par tour ECA** — évite l'explosion de contexte LLM.

Pour chaque marqueur (en ordre, blocs de 5) :

```
# a. Lire les dimensions du CROP depuis le manifest
img_name = Path(img_path).name          # ex: "fig_003_p016.png"
W = manifest[img_name]["width"]         # dimensions du crop (pas de la page entière)
H = manifest[img_name]["height"]

# b. Redimensionner le viewport aux dimensions exactes de CETTE page
playwright__browser_resize(W, H)

# c. Mettre à jour view.html : src = img_name
#    (eca__edit_file sur corpus/img/<slug>/view.html — remplacer src="")

# d. Naviguer vers le wrapper
playwright__browser_navigate("http://localhost:<PORT>/view.html")
playwright__browser_wait_for(2)

# e. Vérifier le rendu (guard)
playwright__browser_evaluate(
  "() => { const i=document.querySelector('#p'); return i && i.complete && i.naturalWidth > 0; }"
)
# Si False → log WARNING, conserver le marqueur original, marquer tâche ⚠️, passer au suivant

# f. Screenshot → Claude Vision analyse
playwright__browser_take_screenshot()

# g. Générer la description structurée (voir format ci-dessous)

# h. Remplacer le marqueur dans le .md
#    [FIGURE_ECA: ...] → [FIGURE N — <titre>]\n<description>\n[END FIGURE N]

# i. Marquer tâche DONE dans eca__task
```

### 2.6 Format de sortie — description visuelle

Remplacer chaque marqueur par un bloc structuré :

```markdown
[FIGURE <N> — <titre inféré depuis le contenu visuel>]
<Description structurée de l'image — éléments, labels, valeurs, relations>

Si tableau présent :
| Col 1 | Col 2 | ... |
|---|---|---|
| val | val | ... |

Si diagramme de flux / schéma coté :
- Décrire chaque nœud et ses connexions
- Lister les identifiants alphanumériques (H, W₁, t₁, etc.)
- Reproduire les contraintes numériques annotées

IDENTIFIERS: ["<id1>", "<id2>", ...]
[END FIGURE <N>]
```

> ⚠️ **Si la description Vision est vide ou < 5 mots** (image illisible, trop petite,
> hors-page) : NE PAS supprimer le marqueur. Remplacer par :
> `[FIGURE: description non disponible — vérification manuelle requise | <chemin PNG>]`

### 2.7 Arrêter le serveur HTTP et nettoyer

```bash
kill $IMG_SERVER_PID
echo "[chorus-pdf eca-vision] serveur HTTP arrêté"
```

> Les PNGs dans `corpus/img/<slug>/` sont conservés (utiles pour re-runs partiels
> et pour `chorus-markdown` validation). Le script `extract-pdf-<slug>-eca-vision.py`
> peut être supprimé.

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
  Figures analysées   : N/N
  Marqueurs résiduels : 0  (ou N ⚠️)
  Sortie              : corpus/<slug>-eca-vision.md
  Images conservées   : corpus/img/<slug>/ (NNN PNG)
```

### 3.3 Enchaîner chorus-markdown (optionnel mais recommandé)

```
chorus-markdown <sandbox> corpus/sources/<pdf-file> corpus/<slug>-eca-vision.md --report
```

---

## Contraintes et pitfalls

| Pitfall | Symptôme | Fix |
|---|---|---|
| `file://` bloqué dans Playwright | `Error: Access to "file:" protocol is blocked` | Toujours servir via HTTP (Phase 2.2) |
| Dimensions codées en dur | Mauvais viewport (crop ≠ page entière, format variable) | Lire dimensions du **crop** depuis manifest (Phase 2.5a) |
| Images dans `$HOME` ou workspace root | Pollution des répertoires utilisateur | Toujours `corpus/img/<slug>/` (Phase 1.1) |
| Port HTTP déjà utilisé | `OSError: [Errno 98] Address already in use` | Détecter port libre via `socket.bind(('',0))` (Phase 2.2) |
| Bloc > 5 images par tour | Explosion contexte LLM, timeout | ⛔ Max 5 par bloc, `eca__task` obligatoire (Phase 2.5) |
| `img.complete = False` au screenshot | Image non chargée → description vide | Guard `playwright__browser_evaluate` + `wait_for(2)` (Phase 2.5e) |
| PDF sans figures (texte pur) | 0 marqueurs `[FIGURE_ECA:]` | Normal — sortie = texte pdfminer uniquement, naming `-eca-vision.md` conservé |
| `pdftoppm` sur **toutes** les pages | Comportement `--images` (toutes pages en PNG) | ⛔ `pdftoppm` uniquement sur `pages_w_figs` (Phase 1b) — pages sans `LTFigure` = texte seul |
