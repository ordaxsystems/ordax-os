import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

import {
  focusMenuEdge,
  menuItems,
  moveMenuFocus,
} from '../system/services/surface/menu-navigation.mjs';

function menuFixture() {
  const items = Array.from({ length: 4 }, (_, index) => ({
    disabled: index === 1,
    hidden: index === 3,
    focused: false,
    closest(selector) {
      if (selector === 'button') return this;
      if (selector === '[hidden]') return this.hidden ? this : null;
      return null;
    },
    focus() { this.focused = true; },
    scrollIntoView() {},
  }));
  const container = { querySelectorAll: () => items };
  const event = (key, target, modifiers = {}) => ({
    key,
    target,
    ...modifiers,
    prevented: false,
    preventDefault() { this.prevented = true; },
  });
  return { items, container, event };
}

test('menu navigation wraps with arrows and skips disabled and hidden items', () => {
  const { items, container, event } = menuFixture();
  assert.deepEqual(menuItems(container, 'button'), [items[0], items[2]]);
  const down = event('ArrowDown', items[0]);
  assert.equal(moveMenuFocus(down, container, 'button'), true);
  assert.equal(down.prevented, true);
  assert.equal(items[2].focused, true);
  assert.equal(items[1].focused, false);
  const wrap = event('ArrowDown', items[2]);
  assert.equal(moveMenuFocus(wrap, container, 'button'), true);
  assert.equal(items[0].focused, true);
});

test('menu Home and End jump to the edges; modified keys are left alone', () => {
  const { items, container, event } = menuFixture();
  assert.equal(moveMenuFocus(event('End', items[0]), container, 'button'), true);
  assert.equal(items[2].focused, true);
  assert.equal(moveMenuFocus(event('Home', items[2]), container, 'button'), true);
  assert.equal(items[0].focused, true);
  const modified = event('ArrowDown', items[0], { ctrlKey: true });
  assert.equal(moveMenuFocus(modified, container, 'button'), false);
  assert.equal(modified.prevented, false);
});

test('focusMenuEdge focuses the first or last enabled item only', () => {
  const { items, container } = menuFixture();
  assert.equal(focusMenuEdge(container, 'button', 'last'), true);
  assert.equal(items[2].focused, true);
  assert.equal(focusMenuEdge({ querySelectorAll: () => [] }, 'button'), false);
});

test('menu owners scope Escape to the menu and wire arrow navigation', async () => {
  const [power, surface, store] = await Promise.all([
    readFile(new URL('../system/surface/ui/power-controls.mjs', import.meta.url), 'utf8'),
    readFile(new URL('../system/surface/ui/surface.mjs', import.meta.url), 'utf8'),
    readFile(new URL(
      '../system/surface/workspace/components/store/presentation/app.js',
      import.meta.url,
    ), 'utf8'),
  ]);
  // Power: Escape only from toggle/menu (already scoped in the base, in
  // capture phase so the layer beneath keeps its own Escape), arrows move.
  assert.match(power, /!overlay\.contains\(event\.target\) && !toggle\.contains\(event\.target\)/);
  assert.match(power, /root\.addEventListener\("keydown", onRootKeyDown, true\)/);
  assert.match(power, /moveMenuFocus\(event, overlay, "\[data-power-action\]"\)/);
  assert.match(power, /focusMenuEdge\(overlay, "\[data-power-action\]"/);
  // Area + navigation menus: Escape only from menu/toggle, arrows wired.
  assert.match(surface, /navigationMenu\.contains\(event\.target\)/);
  assert.match(surface, /areaMenu\.contains\(event\.target\) \|\| areaMenuToggle\.contains\(event\.target\)/);
  assert.match(surface, /moveMenuFocus\(event, areaMenu, "button"\)/);
  assert.match(surface, /focusMenuEdge\(areaMenu, "button"/);
  // Store sidebar: Escape restores focus to its toggle when focus was inside.
  assert.match(store, /focusInside.*menu-toggle.*focus/s);
});
