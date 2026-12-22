import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { isApiPath, redirectedToLogin } from '../src/lib/httpClient.ts';

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = join(dir, name);
    return statSync(full).isDirectory() ? walk(full) : /\.(ts|tsx)$/.test(name) ? [full] : [];
  });
}

test('isApiPath accepts only prefixes production nginx proxies to Django', () => {
  assert.ok(isApiPath('/api/v1/school/groups/'));
  assert.ok(isApiPath('/tma/api/auth/'));
  assert.ok(isApiPath('/essays/api/topics/'));
  assert.ok(!isApiPath('/parents/relation/'));
  assert.ok(!isApiPath('/v1/school/groups/1/broadcast-vedomost/'));
  assert.ok(!isApiPath('/groups'));
});

test('redirectedToLogin flags API calls that ended on the login page', () => {
  assert.ok(redirectedToLogin({ redirected: true, url: 'https://grandec.uz/login?next=/api/x/' }));
  assert.ok(!redirectedToLogin({ redirected: false, url: 'https://grandec.uz/login' }));
  assert.ok(!redirectedToLogin({ redirected: true, url: 'https://grandec.uz/api/v1/school/groups/' }));
});

test('no api()/api.get/post/patch/put/delete call uses a literal non-API path', () => {
  const call = /\bapi(?:\.(?:get|post|patch|put|delete))?(?:<[^>()]*(?:<[^>]*>[^>()]*)*>)?\(\s*(['`"])(\/[^'`"$]*)/g;
  const offenders: string[] = [];
  for (const file of walk(fileURLToPath(new URL('../src', import.meta.url)))) {
    const src = readFileSync(file, 'utf8');
    for (const m of src.matchAll(call)) {
      if (!isApiPath(m[2])) offenders.push(`${file}: ${m[2]}`);
    }
  }
  assert.deepEqual(offenders, []);
});

test('safeNext keeps in-app paths and rejects off-site or auth loops', async () => {
  const { safeNext, loginRedirectFor } = await import('../src/lib/safeNext.ts');
  assert.equal(safeNext('/groups/7?tab=tests'), '/groups/7?tab=tests');
  assert.equal(safeNext('//evil.example/x'), null);
  assert.equal(safeNext('/\\evil.example'), null);
  assert.equal(safeNext('https://evil.example'), null);
  assert.equal(safeNext('/login?next=/x'), null);
  assert.equal(loginRedirectFor('/tests/42', '?resume=1'), '/login?next=%2Ftests%2F42%3Fresume%3D1');
  assert.equal(loginRedirectFor('/'), '/login');
});

test('paywall perks follow the test subject (no Ona tili perks on Kimyo)', async () => {
  const { paywallSubject } = await import('../src/lib/paywall.ts');
  assert.equal(paywallSubject({ subject: 'chemistry', title: 'Atom' }), 'chemistry');
  assert.equal(paywallSubject({ subject: 'biology' }), 'biology');
  assert.equal(paywallSubject({ subject: 'law' }), 'law');
  assert.equal(paywallSubject({ subject: 'english' }), 'english');
  assert.equal(paywallSubject({ subject: 'uzbek', category_slug: 'attestatsiya' }), 'attestation');
  assert.equal(paywallSubject({ subject: 'uzbek' }), 'uzbek');
});
