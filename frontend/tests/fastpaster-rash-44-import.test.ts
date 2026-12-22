import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  formatFastPasterFilesSelected,
  formatFastPasterInvalidKeyOpts,
  formatFastPasterIssuesPill,
  formatFastPasterJumpHint,
  formatFastPasterReadyPill,
  parseBulkAnswerKeys,
  parseFastPasterText,
  shouldShowChemistryFormatButton,
  upsertBulkAnswerKeyEntry,
} from '../src/lib/fastPaster.ts';
import {
  applyFastPasterToRashDraft,
  computeRashReadiness,
  parseRashManifestJson,
} from '../src/lib/phase4rHelpers.ts';
import type { RashManifest, RashQuestionRow } from '../src/lib/rash.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const translationsPath = path.resolve(__dirname, '../src/i18n/translations.json');
const translations = JSON.parse(fs.readFileSync(translationsPath, 'utf-8')) as Record<
  'uz' | 'ru' | 'en',
  Record<string, string>
>;

function buildRealisticRash44Text(): string {
  const parts: string[] = [];

  for (let n = 1; n <= 32; n += 1) {
    if (n === 18) {
      parts.push('1-matn (Ilmiy matn)\n[1] Ilmiy matnning birinchi parchasi haqida ma’lumot.\n[2] Ikkinchi parcha mazmuni.');
    } else if (n === 23) {
      parts.push('2-matn (Badiiy matn)\n[1] Badiiy asardan parcha birinchi qism.\n[2] Ikkinchi qism.');
    } else if (n === 28) {
      parts.push("3-matn (G'azal)\n[1] Ey ko'ngil, ilm istab yurgin mudom.\n[2] Ikkinchi bayt misralari.");
    }

    if ([3, 4, 12, 17].includes(n)) {
      parts.push(
        `${n}. Quyidagi hukmlardan qaysilari to'g'ri (${n}-savol)?
1. Unli va undosh tovushlar talaffuzda farqlanadi.
2. Bosh harflar imlosi qat'iy qoidaga bo'ysunadi.
3. Tutuq belgisi unlidan keyin cho'ziqlik beradi.
4. Qo'shma so'zlar ajratib yoziladi.
A) 1, 2
B) 2, 3
C) 1, 3, 4
D) 1, 4`,
      );
    } else if ([8, 10].includes(n)) {
      parts.push(
        `${n}. Berilgan jumlalardagi imlo xatolarini aniqlang (${n}-savol):
1) Birinchi jumla namunasi.
2) Ikkinchi jumla namunasi.
3) Uchinchi jumla namunasi.
4) To'rtinchi jumla namunasi.
5) Beshinchi jumla namunasi.
6) Oltinchi jumla namunasi.
A) 1, 3, 5
B) 2, 4, 6
C) 1, 2, 4
D) 3, 5, 6`,
      );
    } else {
      parts.push(
        `${n}. Ona tili va adabiyot bo'yicha ${n}-savol matni?
A) ${n}-savol birinchi variant
B) ${n}-savol ikkinchi variant
C) ${n}-savol uchinchi variant
D) ${n}-savol to'rtinchi variant`,
      );
    }
  }

  parts.push(`33-35-topshiriqlar. Gaplar va grammatik ma'nolar o'zaro mosligini toping.
33. Birinchi moslashtirish gapi.
34. Ikkinchi moslashtirish gapi.
35. Uchinchi moslashtirish gapi.
A) Aniqlovchi ergash gap
B) To'ldiruvchi ergash gap
C) Sabab ergash gap
D) Maqsad ergash gap
E) Payt ergash gap
F) Shart ergash gap`);

  parts.push(`36-39-topshiriqlar. Qisqa javob yozing.
36. Gapdagi qaysi so'z ko'chma ma'noda qo'llangan?
37. Berilgan gapda tushirib qoldirilgan tinish belgilarini ketma-ketlikda yozing:
Ustoz dedi Bugun dars boshlanadi dedi u
38. Harakat nomi yasovchi qo'shimchani chiziqcha bilan yozing.
39. Ajratib ko'rsatilgan bo'lakning sintaktik vazifasini yozing.`);

  parts.push(`40-44-topshiriqlar. Ikki qismli ochiq topshiriqlarga javob yozing.
40. Berilgan qo'shma gapni tahlil qiling.
a) Ergash gapning bosh gapga bog'lanish vositasini yozing.
b) Ajratib ko'rsatilgan bo'lakning sintaktik vazifasini yozing.

41. Quyidagi ikki gapni qiyosiy tahlil qiling:
1. Bahorda bog'lar chiroy ochadi.
2. Yozda mevalar pishib yetiladi.
a) 1-gapdagi holning ma'no turini yozing.
b) 2-gapdagi kesimning ifodalanishini yozing.

42. She'riy parchadagi badiiy san'atlarni aniqlang.
a) Birinchi baytdagi badiiy san'at nomini yozing.
b) Ikkinchi baytdagi qofiya turini yozing.

43. Gapdagi uslubiy xatoni aniqlang va tuzating.
a) Xato qo'llangan so'zni yozing.
b) Uning to'g'ri muqobilini yozing.

44. Matndagi asosiy fikrni tahlil qiling.
a) Muallif ilgari surgan asosiy g'oyani yozing.
b) Xulosa qismidagi tayanch tushunchani yozing.`);

  return parts.join('\n\n');
}

function buildRealisticRash44Keys(): string {
  const mcqPairs: string[] = [];
  const letters = 'BACD';
  for (let n = 1; n <= 32; n += 1) {
    mcqPairs.push(`${n}-${letters[(n - 1) % 4]}`);
  }
  mcqPairs.push('33-E', '34-F', '35-A');
  const openKeys = [
    '36-nozik',
    '37-:":-:,-:".',
    '38--ish',
    '39-aniqlovchi',
    "40a-Bog'liq, 40b-o'rin holi",
    "41a-payt holi, 41b-fe'l kesim",
    '42a-tashbeh, 42b-mutlaq qofiya',
    "43a-ko'p sonli, 43b-ko'plab",
    "44. Bog'liq/o'rin holi",
  ];
  return `${mcqPairs.join(', ')}\n${openKeys.join(', ')}`;
}

function buildScaffoldManifest(): RashManifest {
  const questions: RashQuestionRow[] = [];
  for (let n = 1; n <= 44; n += 1) {
    if (n <= 32) {
      questions.push({
        number: n,
        page: n <= 17 ? 1 : 2,
        text: `${n}-savol matni`,
        topic: 'fonetika',
        options: ['A variant', 'B variant', 'C variant', 'D variant'],
        answers: [[]],
        explanation: '',
      });
    } else if (n <= 35) {
      questions.push({
        number: n,
        page: 3,
        text: `${n}-moslashtirish savoli (A–F)`,
        topic: 'grammatika',
        options: ['A variant', 'B variant', 'C variant', 'D variant', 'E variant', 'F variant'],
        answers: [[]],
        explanation: '',
      });
    } else if (n <= 39) {
      questions.push({
        number: n,
        page: 3,
        text: `${n}-qisqa javobli savol`,
        topic: 'punktuatsiya',
        options: [],
        answers: [[]],
        explanation: '',
      });
    } else {
      questions.push({
        number: n,
        page: 4,
        text: `${n}-ikki qismli (a/b) topshiriq`,
        topic: 'sintaksis',
        options: [],
        subparts: ['a) Birinchi kichik topshiriq', 'b) Ikkinchi kichik topshiriq'],
        answers: [[], []],
        explanation: '',
      });
    }
  }
  return {
    schema_version: 'rash-manifest-1.0',
    identifier: 'teacher-rash-draft',
    mode: 'practice',
    revision: 'builder-v1',
    attribution: 'Teacher',
    title: 'Yangi RASH imtihoni',
    time_limit_minutes: 150,
    essay_title: 'Esse mavzusi',
    essay_prompt: '',
    passages: [
      { identifier: 'ilmiy-matn', title: '1-matn', text: '[1] Birinchi parcha matnini shu yerga kiriting.' },
      { identifier: 'badiiy-matn', title: '2-matn', text: '[1] Badiiy matnning birinchi parchasi.' },
      { identifier: 'gazal-sher', title: '3-matn', text: '[1] Birinchi bayt yoki band.' },
    ],
    questions,
  };
}

describe('FastPaster RASH 44-question parser, key tokenizer, draft merge & i18n fixes', () => {
  it('parses full 44-question Uzbek RASH exam with inner numbered lists without duplicate splitting or option errors', () => {
    const rawText = buildRealisticRash44Text();
    const keyText = buildRealisticRash44Keys();
    const parsed = parseFastPasterText(rawText, keyText, { rashMode: true, subject: 'uzbek' });

    assert.equal(parsed.questions.length, 44);
    assert.deepEqual(
      parsed.questions.map((q) => q.number),
      Array.from({ length: 44 }, (_, i) => i + 1),
    );
    assert.deepEqual(parsed.duplicateNumbers, []);
    assert.deepEqual(parsed.optionErrors, []);

    const byNum = new Map(parsed.questions.map((q) => [q.number, q]));

    // Inner numbered lists kept inside their parent stems (Q3, Q4, Q8, Q10, Q12, Q17, Q41)
    for (const num of [3, 4, 12, 17]) {
      const q = byNum.get(num)!;
      assert.equal(q.type, 'mcq');
      assert.equal(q.options.length, 4);
      assert.ok(q.text.includes('1. Unli va undosh'), `Q${num} missing item 1`);
      assert.ok(q.text.includes('4. Qo\'shma so\'zlar'), `Q${num} missing item 4`);
    }
    for (const num of [8, 10]) {
      const q = byNum.get(num)!;
      assert.equal(q.type, 'mcq');
      assert.equal(q.options.length, 4);
      assert.ok(q.text.includes('1) Birinchi jumla'), `Q${num} missing item 1)`);
      assert.ok(q.text.includes('6) Oltinchi jumla'), `Q${num} missing item 6)`);
    }

    // Matching Q33-35 (6 options A-F)
    for (const num of [33, 34, 35]) {
      const q = byNum.get(num)!;
      assert.equal(q.type, 'matching');
      assert.equal(q.options.length, 6);
    }
    assert.equal(byNum.get(33)!.answer, 'E');
    assert.equal(byNum.get(34)!.answer, 'F');
    assert.equal(byNum.get(35)!.answer, 'A');

    // Short-answer Q36-39 (including punctuation key and leading-hyphen affix key)
    for (const num of [36, 37, 38, 39]) {
      const q = byNum.get(num)!;
      assert.equal(q.type, 'short');
      assert.equal(q.options.length, 0);
    }
    assert.equal(byNum.get(36)!.answer, 'nozik');
    assert.equal(byNum.get(37)!.answer, ':":-:,-:".');
    assert.equal(byNum.get(38)!.answer, '-ish');
    assert.equal(byNum.get(39)!.answer, 'aniqlovchi');

    // Two-part a/b Q40-44 (including inner list 1./2. inside Q41 and slash key on Q44)
    for (const num of [40, 41, 42, 43, 44]) {
      const q = byNum.get(num)!;
      assert.equal(q.type, 'multipart');
      assert.equal(q.options.length, 0);
      assert.equal(q.subparts?.length, 2);
    }
    assert.ok(byNum.get(41)!.text.includes('1. Bahorda bog\'lar'));
    assert.ok(byNum.get(41)!.text.includes('2. Yozda mevalar'));
    assert.deepEqual(byNum.get(40)!.answers, ["Bog'liq", "o'rin holi"]);
    assert.deepEqual(byNum.get(44)!.answers, ["Bog'liq", "o'rin holi"]);
  });

  it('parses compact letter string keys + open punctuation/hyphen/multipart keys without corruption', () => {
    const compact35 = 'BAADDBCACBBAADCBABDCCADBCBACCAABCDF';
    const combined = `${compact35}\n36-nozik, 37-:":-:,-:"., 38--ish, 39-aniqlovchi\n40a-Bog'liq, 40b-o'rin holi, 41. Birinchi/Ikkinchi`;
    const keys = parseBulkAnswerKeys(combined);

    assert.equal(keys.intAnswers[1], 'B');
    assert.equal(keys.intAnswers[2], 'A');
    assert.equal(keys.intAnswers[35], 'F');
    assert.equal(keys.intAnswers[36], 'nozik');
    assert.equal(keys.intAnswers[37], ':":-:,-:".');
    assert.equal(keys.intAnswers[38], '-ish');
    assert.equal(keys.intAnswers[39], 'aniqlovchi');
    assert.deepEqual(keys.multipartAnswers[40], ["Bog'liq", "o'rin holi"]);
    assert.equal(keys.intAnswers[41], 'Birinchi/Ikkinchi');

    // Upserting Q1 must NOT split or corrupt 37-:":-:,-:". or 38--ish or 40a/40b
    const updated = upsertBulkAnswerKeyEntry(combined, 1, 'D');
    const reparsed = parseBulkAnswerKeys(updated);
    assert.equal(reparsed.intAnswers[1], 'D');
    assert.equal(reparsed.intAnswers[37], ':":-:,-:".');
    assert.equal(reparsed.intAnswers[38], '-ish');
    assert.deepEqual(reparsed.multipartAnswers[40], ["Bog'liq", "o'rin holi"]);
  });

  it('applyFastPasterToRashDraft replaces Q1-Q44 scaffold placeholders (text, options, subparts, answers)', () => {
    const scaffold = buildScaffoldManifest();
    const parsed = parseFastPasterText(buildRealisticRash44Text(), buildRealisticRash44Keys(), {
      rashMode: true,
      subject: 'uzbek',
    });

    const { nextManifest, updatedCount, skippedNumbers } = applyFastPasterToRashDraft(scaffold, parsed.blocks);
    assert.equal(updatedCount, 44);
    assert.deepEqual(skippedNumbers, []);

    // Verify Q1 replaced "1-savol matni" & "A variant"..."D variant"
    const q1 = nextManifest.questions[0];
    assert.notEqual(q1.text, '1-savol matni');
    assert.ok(q1.text.includes('1-savol matni?'));
    assert.deepEqual(q1.options, [
      '1-savol birinchi variant',
      '1-savol ikkinchi variant',
      '1-savol uchinchi variant',
      "1-savol to'rtinchi variant",
    ]);
    assert.deepEqual(q1.answers, [['B']]);

    // Verify Q33-35 received all 6 matching options (replacing "A variant"..."F variant")
    for (const num of [33, 34, 35]) {
      const q = nextManifest.questions[num - 1];
      assert.equal(q.options.length, 6);
      assert.equal(q.options[0], 'Aniqlovchi ergash gap');
      assert.equal(q.options[5], 'Shart ergash gap');
      assert.ok(!q.options.some((o) => /^[A-F] variant$/i.test(o)));
    }

    // Verify Q36-39 short answers preserved verbatim
    assert.deepEqual(nextManifest.questions[35].answers, [['nozik']]);
    assert.deepEqual(nextManifest.questions[36].answers, [[':":-:,-:".']]);
    assert.deepEqual(nextManifest.questions[37].answers, [['-ish']]);
    assert.deepEqual(nextManifest.questions[38].answers, [['aniqlovchi']]);

    // Verify Q40-44 subparts and two-part answers replaced placeholders
    for (const num of [40, 41, 42, 43, 44]) {
      const q = nextManifest.questions[num - 1];
      assert.equal(q.subparts?.length, 2);
      assert.ok(!q.subparts![0].includes('Birinchi kichik topshiriq'));
      assert.ok(!q.subparts![1].includes('Ikkinchi kichik topshiriq'));
      assert.equal(q.answers.length, 2);
      assert.ok(q.answers[0].length > 0 && q.answers[1].length > 0);
    }
    assert.deepEqual(nextManifest.questions[39].answers, [["Bog'liq"], ["o'rin holi"]]);
    assert.deepEqual(nextManifest.questions[43].answers, [["Bog'liq"], ["o'rin holi"]]);

    // Readiness should now be 44/44 ready!
    const readiness = computeRashReadiness(nextManifest.questions);
    assert.equal(readiness.readyCount, 44);
    assert.equal(readiness.issueCount, 0);
    assert.equal(readiness.emptyCount, 0);
    assert.equal(readiness.readyToPublish, true);
  });

  it('parseRashManifestJson imports full rash-manifest-1.0 JSON (44 questions, passages, answers, essay)', () => {
    const scaffold = buildScaffoldManifest();
    const parsed = parseFastPasterText(buildRealisticRash44Text(), buildRealisticRash44Keys(), {
      rashMode: true,
      subject: 'uzbek',
    });
    const { nextManifest } = applyFastPasterToRashDraft(scaffold, parsed.blocks);
    nextManifest.mode = 'full';
    nextManifest.title = 'Ona tili RASH #1';
    nextManifest.essay_title = 'Ilm va ma’rifat';
    nextManifest.essay_prompt = 'Ilmning jamiyat taraqqiyotidagi o‘rni haqida esse yozing.';

    const imported = parseRashManifestJson(JSON.stringify(nextManifest));
    assert.equal(imported.schema_version, 'rash-manifest-1.0');
    assert.equal(imported.title, 'Ona tili RASH #1');
    assert.equal(imported.mode, 'full');
    assert.equal(imported.questions.length, 44);
    assert.equal(imported.passages.length, 3);
    assert.equal(imported.essay_title, 'Ilm va ma’rifat');
    assert.ok(imported.essay_prompt.includes('Ilmning jamiyat'));
    assert.deepEqual(imported.questions[36].answers, [[':":-:,-:".']]);
    assert.deepEqual(imported.questions[39].answers, [["Bog'liq"], ["o'rin holi"]]);
  });

  it('interpolates FastPaster i18n badges/hints across UZ/RU/EN with zero raw {n}/{opts} or double colons', () => {
    for (const lang of ['uz', 'ru', 'en'] as const) {
      const dict = translations[lang];
      const ready = formatFastPasterReadyPill(dict.fp_pill_ready, 44);
      const issues = formatFastPasterIssuesPill(dict.fp_pill_issues, 0);
      const invalid4 = formatFastPasterInvalidKeyOpts(dict.fp_invalid_key_opts, 4);
      const invalid6 = formatFastPasterInvalidKeyOpts(dict.fp_invalid_key_opts, 6);
      const jumpHint = formatFastPasterJumpHint(dict.fp_jump_hint);
      const filesSel = formatFastPasterFilesSelected(dict.fp_files_selected, 2);

      for (const rendered of [ready, issues, invalid4, invalid6, jumpHint, filesSel]) {
        assert.ok(!rendered.includes('{n}'), `Raw {n} leaked in ${lang}: ${rendered}`);
        assert.ok(!rendered.includes('{opts}'), `Raw {opts} leaked in ${lang}: ${rendered}`);
        assert.ok(!rendered.includes('::'), `Double colon leaked in ${lang}: ${rendered}`);
      }
      assert.ok(ready.includes('44'));
      assert.ok(issues.includes('0'));
      assert.ok(invalid4.includes('A–D'));
      assert.ok(invalid6.includes('A–F'));
      assert.ok(filesSel.includes('2'));
      assert.ok(dict.r4_import_json_btn && dict.r4_import_json_btn.trim().length > 0);
    }
    assert.equal(formatFastPasterReadyPill(translations.uz.fp_pill_ready, 29), 'Tayyor: 29');
    assert.equal(formatFastPasterIssuesPill(translations.uz.fp_pill_issues, 85), 'Kalitsiz/Xato: 85');
  });

  it('gates the Chemistry formula formatter button strictly to chemistry subject', () => {
    assert.equal(shouldShowChemistryFormatButton('chemistry'), true);
    assert.equal(shouldShowChemistryFormatButton('CHEMISTRY'), true);
    assert.equal(shouldShowChemistryFormatButton('uzbek'), false);
    assert.equal(shouldShowChemistryFormatButton('biology'), false);
    assert.equal(shouldShowChemistryFormatButton('law'), false);
    assert.equal(shouldShowChemistryFormatButton('english'), false);
    assert.equal(shouldShowChemistryFormatButton(''), false);
  });
});
