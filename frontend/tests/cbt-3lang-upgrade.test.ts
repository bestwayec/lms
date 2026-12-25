import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { PERIODIC_ELEMENTS } from '../src/data/periodicElements.ts';

const readSrc = (rel: string) => fs.readFileSync(path.resolve(process.cwd(), rel), 'utf8');

describe('CBT runner upgrades, 118-element Chemistry modal, Rubric CRUD & 3-lang shells', () => {
  it('provides all 118 IUPAC elements with localized names and atomic weights', () => {
    assert.equal(PERIODIC_ELEMENTS.length, 118);
    const nums = new Set(PERIODIC_ELEMENTS.map((e) => e.num));
    assert.equal(nums.size, 118, 'atomic numbers 1..118 must be unique');
    for (let z = 1; z <= 118; z += 1) {
      assert.ok(nums.has(z), `missing element Z=${z}`);
    }
    for (const el of PERIODIC_ELEMENTS) {
      assert.ok(el.sym.trim().length > 0);
      assert.ok(el.name.trim().length > 0);
      assert.ok(el.nameRu.trim().length > 0);
      assert.ok(el.nameEn.trim().length > 0);
      assert.ok(el.mass.trim().length > 0);
    }
  });

  it('wires localized E / O / M / - solubility table in both Chemistry modals', () => {
    const periodicModal = readSrc('src/components/PeriodicTableModal.tsx');
    assert.ok(periodicModal.includes('PERIODIC_ELEMENTS'));
    assert.ok(periodicModal.includes("tab === 'solubility'"));
    assert.ok(periodicModal.includes('chem_sol_e') && periodicModal.includes('chem_sol_o') && periodicModal.includes('chem_sol_m'));

    const solubilityModal = readSrc('src/components/SolubilityTableModal.tsx');
    assert.ok(solubilityModal.includes('useLang'));
    assert.ok(solubilityModal.includes('chem_sol_e') && solubilityModal.includes('chem_sol_o') && solubilityModal.includes('chem_sol_m'));
  });

  it('clears local CBT resume keys on successful submit and keeps split-screen highlight tool', () => {
    const takeTest = readSrc('src/pages/TakeTest.tsx');
    assert.ok(takeTest.includes("localStorage.removeItem(`cbt_q_index_${attemptId}`)"));
    assert.ok(takeTest.includes("localStorage.removeItem(`cbt_eliminated_${attemptId}`)"));
    assert.ok(takeTest.includes("localStorage.removeItem(`cbt_session_token_${attemptId}`)"));
    assert.ok(takeTest.includes('single-q-split has-passage'));

    const examQs = readSrc('src/components/ExamQuestions.tsx');
    assert.ok(examQs.includes('cbt-highlight'));
    assert.ok(examQs.includes('cbt_hl_yellow') && examQs.includes('cbt_hl_green'));
  });

  it('mounts LanguageSwitcher across navigation shells and exposes full Rubric CRUD', () => {
    for (const rel of [
      'src/components/Navbar.tsx',
      'src/components/panel/AdminCommandShell.tsx',
      'src/components/MobileNavDrawer.tsx',
      'src/pages/Login.tsx',
      'src/pages/Register.tsx',
    ]) {
      assert.ok(readSrc(rel).includes('LanguageSwitcher'), `${rel} must mount LanguageSwitcher`);
    }

    const app = readSrc('src/App.tsx');
    assert.ok(app.includes('/panel/essays'), 'App.tsx must expose /panel/essays route alias');

    const rubricCard = readSrc('src/components/panel/PanelEssayRubricsCard.tsx');
    assert.ok(rubricCard.includes('/api/v1/panel/essay-rubrics/'));
    assert.ok(rubricCard.includes('ConfirmDialog'));
    assert.ok(rubricCard.includes('rub_add_criterion'));
    assert.ok(rubricCard.includes('systemInstructions'));
  });
});
