import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { formatModelLabelUz } from '../src/lib/panelGovernance.ts';

const readSrc = (rel: string) => fs.readFileSync(path.resolve(process.cwd(), rel), 'utf8');

describe('Clean UX, Autofill Guards, Target Dashboard & Preserved Credits', () => {
  it('maps raw Django model labels to clean Uzbek labels', () => {
    assert.equal(formatModelLabelUz('accounts.profile'), 'Foydalanuvchi profili');
    assert.equal(formatModelLabelUz('courses.studentgroup'), 'O‘quv guruhlari');
    assert.equal(formatModelLabelUz('payments.teachersponsorship'), 'Ustoz homiyliklari');
    assert.equal(formatModelLabelUz('token_blacklist.outstandingtoken'), 'Faol sessiya tokenlari');
    assert.equal(formatModelLabelUz('weekly_reports.weeklyreportdelivery'), 'Haftalik hisobot yetkazishlari');
    assert.equal(formatModelLabelUz('courses.enrollment'), "A'zoliklar");
  });

  it('prevents Chrome autofill on confirmation phrase inputs and removes duplicate refresh buttons', () => {
    const confirmSection = readSrc('src/components/panel/PanelConfirmationSection.tsx');
    assert.ok(confirmSection.includes('name="confirm_phrase_token"'));
    assert.ok(confirmSection.includes('autoComplete="off"'));
    assert.ok(confirmSection.includes('data-lpignore="true"'));
    assert.ok(confirmSection.includes('gap: 6'));

    const impactModal = readSrc('src/components/panel/ImpactPreviewDeleteModal.tsx');
    assert.ok(impactModal.includes('!plan?.review_token'), 'footer refresh button must only show when TTL bar is absent');
    assert.ok(impactModal.includes('formatModelLabelUz'));
  });

  it('removes Churn Risk and duplicate warning icon in PanelBranches and exposes Titul status badge', () => {
    const branches = readSrc('src/pages/PanelBranches.tsx');
    assert.equal(branches.includes('Churn Risk'), false);
    assert.equal(branches.includes('⚠️'), false);
    assert.ok(branches.includes('Faol va o‘suvchi'));

    const toggle = readSrc('src/components/panel/PanelTeacherTitulToggle.tsx');
    assert.ok(toggle.includes('Titul: Faol'));
    assert.ok(toggle.includes("Titul: O'chiq"));
  });

  it('keeps FooterCredit Instagram link and @uz_essaygrader_bot intact', () => {
    const footer = readSrc('src/components/FooterCredit.tsx');
    assert.ok(footer.includes('https://www.instagram.com/rozievkomiljon/'));

    const drawer = readSrc('src/components/MobileNavDrawer.tsx');
    assert.ok(drawer.includes('@uz_essaygrader_bot') || drawer.includes('uz_essaygrader_bot'));
  });

  it('renders Student Target Card, Start Exam CTA, Option Eliminator, and GroupRaschPanel', () => {
    const dash = readSrc('src/pages/Dashboard.tsx');
    assert.ok(dash.includes('TargetPickerModal'));
    assert.ok(dash.includes('Imtihonni boshlash'));
    assert.ok(dash.includes('Maqsadni o‘zgartirish'));

    const takeTest = readSrc('src/pages/TakeTest.tsx');
    assert.ok(takeTest.includes('toggleEliminate'));
    assert.ok(takeTest.includes('cbt_q_index_'));
    assert.ok(takeTest.includes('cbt_eliminated_'));

    const groups = readSrc('src/pages/Groups.tsx');
    assert.ok(groups.includes('GroupRaschPanel'));
    assert.ok(groups.includes('Guruh imtihonlari va Rasch'));
  });
});
