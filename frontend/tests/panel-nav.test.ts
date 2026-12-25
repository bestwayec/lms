import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  ALL_PANEL_NAV_ITEMS,
  ENTERPRISE_PANEL_NAV_ITEMS,
  PANEL_NAV_GROUPS,
  getVisiblePanelNavItems,
  panelNavItemActive,
  resolveActivePanelItem,
} from '../src/components/panel/panelNav.ts';
import { isFeatureEnabled, resetFeatureFlags, setFeatureFlag } from '../src/lib/featureFlags.ts';

describe('AdminCommandShell panel navigation architecture', () => {
  it('exposes 8 focused admin sections in 4 areas with zero duplicate billing items', () => {
    resetFeatureFlags();
    assert.equal(PANEL_NAV_GROUPS.length, 4);
    assert.equal(ALL_PANEL_NAV_ITEMS.length, 8);

    const routes = ALL_PANEL_NAV_ITEMS.map((item) => item.to);
    assert.equal(new Set(routes).size, 8, 'panel nav routes must be unique');

    const labelKeys = ALL_PANEL_NAV_ITEMS.map((item) => item.labelKey);
    assert.equal(new Set(labelKeys).size, 8, 'panel nav label keys must be unique');

    const billingLinks = routes.filter((r) => /billing|subscription|tuition/.test(r));
    assert.deepEqual(billingLinks, ['/panel/billing'], 'strictly ONE billing item allowed in admin nav');

    for (const group of PANEL_NAV_GROUPS) {
      assert.ok(group.items.length > 0, `${group.id} group must not be empty`);
    }
  });

  it('hides enterprise clutter by default behind enterpriseOrg=false flag', () => {
    resetFeatureFlags();
    assert.equal(isFeatureEnabled('enterpriseOrg'), false);
    const visibleRoutes = getVisiblePanelNavItems().map((i) => i.to);
    for (const enterpriseItem of ENTERPRISE_PANEL_NAV_ITEMS) {
      assert.equal(visibleRoutes.includes(enterpriseItem.to), false, `${enterpriseItem.to} must be hidden by default`);
    }

    setFeatureFlag('enterpriseOrg', true);
    const expandedRoutes = getVisiblePanelNavItems().map((i) => i.to);
    assert.ok(expandedRoutes.includes('/panel/branches'));
    assert.ok(expandedRoutes.includes('/panel/resources'));
    resetFeatureFlags();
  });

  it('resolves nested panel routes cleanly including /panel/settings and /panel/rash-admin', () => {
    const resolve = (pathname: string) => resolveActivePanelItem(pathname)?.to;
    assert.equal(resolve('/panel'), '/panel');
    assert.equal(resolve('/panel/tests'), '/panel/tests');
    assert.equal(resolve('/panel/tests/new'), '/panel/tests');
    assert.equal(resolve('/panel/tests/12/questions'), '/panel/tests');
    assert.equal(resolve('/panel/billing'), '/panel/billing');
    assert.equal(resolve('/panel/subscriptions'), '/panel/billing');
    assert.equal(resolve('/panel/settings'), '/panel/settings');
    assert.equal(resolve('/panel/rash-admin'), '/panel/settings');
  });

  it('keeps every nav label wired to translations and App routes, and student nav uncluttered', () => {
    const trPath = path.resolve(process.cwd(), 'src/i18n/translations.json');
    const appPath = path.resolve(process.cwd(), 'src/App.tsx');
    const layoutPath = path.resolve(process.cwd(), 'src/components/Layout.tsx');
    const drawerPath = path.resolve(process.cwd(), 'src/components/MobileNavDrawer.tsx');
    const tr = JSON.parse(fs.readFileSync(trPath, 'utf8')) as Record<string, Record<string, string>>;
    const appSource = fs.readFileSync(appPath, 'utf8');
    const layoutSource = fs.readFileSync(layoutPath, 'utf8');
    const drawerSource = fs.readFileSync(drawerPath, 'utf8');

    for (const item of [...ALL_PANEL_NAV_ITEMS, ...ENTERPRISE_PANEL_NAV_ITEMS]) {
      for (const lang of ['uz', 'ru', 'en']) {
        assert.ok(tr[lang]?.[item.labelKey], `missing translation ${lang}.${item.labelKey}`);
      }
      assert.ok(item.labelFallback.trim().length > 0, `empty fallback for ${item.to}`);
      assert.ok(appSource.includes(item.to), `route ${item.to} is not declared in App.tsx`);
      assert.equal(panelNavItemActive(item, item.to), true, `${item.to} must activate itself`);
    }

    // Student workspace nav strictly excludes Arena, Learning Path, Subject Centers, Group Ranking, and OMR
    const studentLayoutSection = layoutSource.split("{workspace === 'student' && (")[1]?.split("{workspace === 'parent'")[0] ?? '';
    const studentDrawerSection = drawerSource.split("{workspace === 'student' && (")[1]?.split('</nav>')[0] ?? '';
    for (const banned of ['/arena', '/learning', '/tests/scan-omr', '/games', 'Fan markazi', 'Guruhim va Reyting', '1v1 Arena']) {
      assert.equal(studentLayoutSection.includes(banned), false, `Layout student nav leaked ${banned}`);
      assert.equal(studentDrawerSection.includes(banned), false, `MobileNavDrawer student nav leaked ${banned}`);
    }
    assert.ok(studentLayoutSection.includes('/dashboard/student'));
    assert.ok(studentLayoutSection.includes('/tests'));
    assert.ok(studentLayoutSection.includes('/topics'));
    assert.ok(studentLayoutSection.includes('/essays'));
    assert.ok(studentLayoutSection.includes('/live'));
    assert.ok(studentLayoutSection.includes('/profile'));
  });
});
