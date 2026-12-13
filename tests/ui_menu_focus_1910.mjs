/**
 * 1.9.1.0 (owner point 112, 2026-12-13): the composer chip's menu closed at the first move of a real mouse.
 *
 * Hermes 1.0.0 gives the composer's text box the focus whenever the mouse moves over the composer, unless the focus
 * already sits in a text field or inside a dialog, menu or popper (installed Store build 2026.8261.190.0,
 * main-BC66d60A.js `f0`/`l0`; the guard selector is combo-qVTxNkfI.js `_`). The chip sits in the composer. 1.9.0.9
 * cancelled the menu's open focus, so the focus stayed on the chip's button, outside the menu: the first mouse move
 * over the chip moved the focus to the text box, and Radix closes a menu when the focus leaves it.
 *
 * So the menu takes the focus itself when it opens: the content box (not its first button, so no focus ring
 * shows). Run directly or through `tests/test_1_9_1_0_menu_focus.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { menuOpenFocus } = panelHelpers

assert.equal(typeof menuOpenFocus, 'function', 'the open-focus handler is exported for this check')

const calls = []
const event = {
  currentTarget: { focus: options => calls.push(['focus', options]) },
  preventDefault: () => calls.push(['preventDefault'])
}
menuOpenFocus(event)
assert.deepEqual(calls, [['preventDefault'], ['focus', { preventScroll: true }]],
  'Radix\'s own focus (the first button) is cancelled and the menu box itself takes the focus')

// a Radix build that dispatches without a focusable target must not throw
menuOpenFocus({ preventDefault: () => {} })

console.log('ui_menu_focus_1910: ok')
