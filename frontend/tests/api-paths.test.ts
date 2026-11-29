import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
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
  for (const file of walk(new URL('../src', import.meta.url).pathname)) {
    const src = readFileSync(file, 'utf8');
    for (const m of src.matchAll(call)) {
      if (!isApiPath(m[2])) offenders.push(`${file}: ${m[2]}`);
    }
  }
  assert.deepEqual(offenders, []);
});
