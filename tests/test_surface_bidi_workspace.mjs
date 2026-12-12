// Bidi safety for direct user-data renderers in the React workspace: the
// same isolateDisplayText rule the Native surface uses, shared from the
// interpolation owner. Stored identity (keys, ids, action targets) stays
// byte-identical; only rendered strings are neutralized/isolated.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import {
  interpolateLocalizationMessage,
  isolateDisplayText,
  neutralizeDisplayControls,
} from '../system/services/i18n/interpolation.mjs';

const hostile = 'Trabalho\u202Eexe.txt\u202C';
const rtl = '\u0645\u0633\u0627\u062D\u0629 \u0627\u0644\u0639\u0645\u0644 5G';

test('hostile controls are removed from rendered workspace text', () => {
  assert.equal(isolateDisplayText(hostile), 'Trabalhoexe.txt');
  assert.equal(neutralizeDisplayControls('a\u2066b\u0007c'), 'abc');
});

test('strong RTL user data is isolated, LTR is byte-identical', () => {
  assert.equal(isolateDisplayText(rtl), `\u2068${rtl}\u2069`);
  assert.equal(isolateDisplayText('Projeto · hoje'), 'Projeto · hoje');
  assert.equal(
    interpolateLocalizationMessage('Space atual: {name}', { name: hostile }),
    'Space atual: Trabalhoexe.txt',
  );
});

const renderers = {
  'components/central/desktop.tsx': [
    'isolateDisplayText(authorized.activeSpace.name)',
    'isolateDisplayText(space.name)',
  ],
  'components/central/home-space-picker.tsx': ['isolateDisplayText(space.name)'],
  'components/central/meridian-home.tsx': [
    'isolateDisplayText(authorized.activeSpace.name)',
    'isolateDisplayText(displayName)',
  ],
  'components/central/meridian-navigation.tsx': [
    'isolateDisplayText(authorized.activeSpace.name)',
    'isolateDisplayText(sidebarAccount.displayName)',
  ],
  'components/central/primitives.tsx': [
    'isolateDisplayText(displayName)',
    'isolateDisplayText(initials)',
    'isolateDisplayText(authorized.activeSpace.name)',
  ],
  'components/central/space-members-panel.tsx': [
    'isolateDisplayText(activeSpaceName)',
    'isolateDisplayText(member.userId)',
  ],
  'components/central/space-profile-apps.tsx': ['isolateDisplayText(space.name)'],
  'components/intelligence/surface.tsx': [
    'isolateDisplayText(entryTitle(e, t))',
    'isolateDisplayText(active.prompt)',
  ],
};

test('every direct workspace renderer of user data isolates it', () => {
  for (const [file, needles] of Object.entries(renderers)) {
    const source = readFileSync(
      new URL(`../system/surface/workspace/${file}`, import.meta.url),
      'utf8',
    );
    assert.match(source, /from '[^']*services\/i18n\/interpolation\.mjs'/, file);
    for (const needle of needles) assert.ok(source.includes(needle), `${file}: ${needle}`);
  }
});

test('no unwrapped user-data expression remains in those renderers', () => {
  const unwrapped = [
    '{authorized.activeSpace.name}',
    '{space.name}',
    '{displayName}',
    '>{member.userId}<',
    '{e.title}',
    '{active.prompt}',
    '{activeSpaceName}',
  ];
  for (const file of Object.keys(renderers)) {
    const source = readFileSync(
      new URL(`../system/surface/workspace/${file}`, import.meta.url),
      'utf8',
    );
    for (const needle of unwrapped) {
      assert.ok(!source.includes(needle), `${file} still renders ${needle} raw`);
    }
  }
});
