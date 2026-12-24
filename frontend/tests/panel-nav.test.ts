import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  ALL_PANEL_NAV_ITEMS,
  PANEL_NAV_GROUPS,
  panelNavItemActive,
  resolveActivePanelItem,
} from '../src/components/panel/panelNav.ts';

describe('AdminCommandShell panel navigation architecture', () => {
  it('exposes 15 unique admin sections grouped in 4 areas', () => {
    assert.equal(PANEL_NAV_GROUPS.length, 4);
    assert.equal(ALL_PANEL_NAV_ITEMS.length, 15);

    const routes = ALL_PANEL_NAV_ITEMS.map((item) => item.to);
    assert.equal(new Set(routes).size, 15, 'panel nav routes must be unique');

    const labelKeys = ALL_PANEL_NAV_ITEMS.map((item) => item.labelKey);
    assert.equal(new Set(labelKeys).size, 15, 'panel nav label keys must be unique');

    for (const group of PANEL_NAV_GROUPS) {
      assert.ok(group.items.length > 0, `${group.id} group must not be empty`);
    }
  });

  it('includes Smart Test (JSON/AI) as an independent section resolved by its own route', () => {
    const smart = ALL_PANEL_NAV_ITEMS.find((item) => item.to === '/panel/tests/smart-create');
    assert.ok(smart, 'missing /panel/tests/smart-create nav item');
    assert.equal(smart.labelKey, 'panel_action_smart_test');

    const resolve = (pathname: string) => resolveActivePanelItem(pathname)?.to;
    assert.equal(resolve('/panel'), '/panel');
    assert.equal(resolve('/panel/tests'), '/panel/tests');
    assert.equal(resolve('/panel/tests/new'), '/panel/tests/new');
    assert.equal(resolve('/panel/tests/smart-create'), '/panel/tests/smart-create');
    assert.equal(resolve('/panel/tests/smart-create/preview'), '/panel/tests/smart-create');
    assert.equal(resolve('/panel/tests/12/questions'), '/panel/tests');
    assert.equal(resolve('/panel/rash-admin'), '/panel/rash-admin');
  });

  it('keeps every nav label and fallback wired to translations and app routes', () => {
    const trPath = path.resolve(process.cwd(), 'src/i18n/translations.json');
    const appPath = path.resolve(process.cwd(), 'src/App.tsx');
    const tr = JSON.parse(fs.readFileSync(trPath, 'utf8')) as Record<string, Record<string, string>>;
    const appSource = fs.readFileSync(appPath, 'utf8');

    for (const item of ALL_PANEL_NAV_ITEMS) {
      for (const lang of ['uz', 'ru', 'en']) {
        assert.ok(tr[lang]?.[item.labelKey], `missing translation ${lang}.${item.labelKey}`);
      }
      assert.ok(item.labelFallback.trim().length > 0, `empty fallback for ${item.to}`);
      assert.ok(appSource.includes(item.to), `route ${item.to} is not declared in App.tsx`);
      assert.equal(panelNavItemActive(item, item.to), true, `${item.to} must activate itself`);
    }
  });
});
