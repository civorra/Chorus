/**
 * ENG-111 — chorus-pdf Phase 0.0.2 : faux positif --eca-vision sur PDF textuel
 * avec décoration vectorielle.
 *
 * Tests unitaires : logique select_mode() selon la table Phase 0.0.2 (7 conditions).
 */

'use strict';
const assert = require('assert');

// ---------------------------------------------------------------------------
// Implémentation de reference de la table Phase 0.0.2 (7 conditions, ENG-111)
// Reflète exactement la table du skill chorus-pdf.md §0.0.2
// ---------------------------------------------------------------------------
function select_mode(profile) {
  const { rast = 0, vec = 0, fig = 0 } = profile;
  if (rast > 0.30)                        return '--images';
  if (rast > 0.10)                        return '--auto';
  if (vec > 0.20 && fig > 0.10)           return '--eca-vision';
  if (vec > 0.20 && fig <= 0.10)          return 'text';
  if (fig > 0.20)                         return '--auto';
  if (fig > 0.05)                         return '--eca-vision';
  return 'text';
}

let passed = 0;
let failed = 0;

function test(id, description, fn) {
  try {
    fn();
    console.log(`  ✅ ${id} — ${description}`);
    passed++;
  } catch (err) {
    console.error(`  ❌ ${id} — ${description}`);
    console.error(`     ${err.message}`);
    failed++;
  }
}

console.log('\n── ENG-111 unit tests ──────────────────────────────────────────\n');

// T01 — vec élevé, fig=0 → text (faux positif ENG-111 corrigé)
test('T01', 'profil rast=0, vec=0.6, fig=0 → text (LTCurve décoration seule)', () => {
  const result = select_mode({ rast: 0, vec: 0.60, fig: 0 });
  assert.strictEqual(result, 'text',
    `Expected 'text', got '${result}'. vec>0.20 sans fig ne doit pas sélectionner --eca-vision.`);
});

// T02 — vec élevé + fig significatif → --eca-vision (vec + vraies figures)
test('T02', 'profil rast=0, vec=0.3, fig=0.15 → --eca-vision (vec + fig)', () => {
  const result = select_mode({ rast: 0, vec: 0.30, fig: 0.15 });
  assert.strictEqual(result, '--eca-vision',
    `Expected '--eca-vision', got '${result}'.`);
});

// T03 — PDF pur texte (sinon) → text
test('T03', 'profil rast=0, vec=0, fig=0 (PDF pur texte) → text', () => {
  const result = select_mode({ rast: 0, vec: 0, fig: 0 });
  assert.strictEqual(result, 'text',
    `Expected 'text', got '${result}'. Catch-all doit mener au mode text.`);
});

// T04 — nombreuses figures → --auto
test('T04', 'profil rast=0, vec=0, fig=0.25 → --auto (nombreuses figures)', () => {
  const result = select_mode({ rast: 0, vec: 0, fig: 0.25 });
  assert.strictEqual(result, '--auto',
    `Expected '--auto', got '${result}'.`);
});

// T05 — quelques figures (fig > 0.05) → --eca-vision
test('T05', 'profil rast=0, vec=0, fig=0.08 → --eca-vision (fig > 0.05)', () => {
  const result = select_mode({ rast: 0, vec: 0, fig: 0.08 });
  assert.strictEqual(result, '--eca-vision',
    `Expected '--eca-vision', got '${result}'.`);
});

// T06 — profil réel 001-uk-building-regulations-2010.pdf : vec=70%, fig=23%
//        → règle 3 (vec>0.20 AND fig>0.10) → --eca-vision ✅ justifié
//        NOTE : ce PDF a de vraies figures (fig≈23%) + décoration vectorielle (vec≈70%)
//               → --eca-vision est correct (sortie déjà produite, ne pas relancer)
test('T06', 'profil réel uk-building-regs-2010 vec=0.70, fig=0.23 → --eca-vision', () => {
  const result = select_mode({ rast: 0, vec: 0.70, fig: 0.23 });
  assert.strictEqual(result, '--eca-vision',
    `Expected '--eca-vision', got '${result}'. vec+fig justifie la vision.`);
});

// T07 — scan PDF → --images (rast > 0.30)
test('T07', 'profil rast=0.8, vec=0, fig=0 (PDF scanné) → --images', () => {
  const result = select_mode({ rast: 0.80, vec: 0, fig: 0 });
  assert.strictEqual(result, '--images',
    `Expected '--images', got '${result}'.`);
});

// T08 — PDF mixte scan+texte → --auto (rast > 0.10)
test('T08', 'profil rast=0.15, vec=0, fig=0 (PDF mixte scan) → --auto', () => {
  const result = select_mode({ rast: 0.15, vec: 0, fig: 0 });
  assert.strictEqual(result, '--auto',
    `Expected '--auto', got '${result}'.`);
});

// T09 — vec exact 0.20 (seuil non atteint) + fig=0 → text
test('T09', 'profil vec=0.20 exact (seuil), fig=0 → text (seuil non inclus)', () => {
  const result = select_mode({ rast: 0, vec: 0.20, fig: 0 });
  assert.strictEqual(result, 'text',
    `Expected 'text', got '${result}'. Seuil >0.20 strict.`);
});

console.log(`\n────────────────────────────────────────────────────────────────`);
console.log(`  ${passed + failed} test(s) : ${passed} ✅  ${failed} ❌`);
if (failed > 0) process.exit(1);
