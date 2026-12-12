/**
 * 1.9.0.9 (owner points 94 and 100) - Hermes' mini menu in the approved order, checked as data, from the state of his
 * real window on 2026-12-08 08:45 (audit/2026-12-07-ui-review-mockups/real-hermes-mini-menu-2026-12-08.png):
 * a busy main model, 13 and 14 keys, replies named with ":global". Run directly or through
 * `tests/test_1_9_0_9_mini_menu.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { chipMenuModel, chipMenuPlace, replyLineText, liveLineText, shownName } = panelHelpers

const NOW = 1_765_000_000
const keys = (n, code = 'r') => Array.from({ length: n }, (_, i) => [`k${i}`, code, null])
const g = model => ({ model, provider: 'gemini' })
const snap = {
  fallback: {
    entries: [
      { busy_until: NOW + 90, identity: 'gemini:gemini-4-hydrogen:global', probe_at: NOW + 30, role: 'primary' },
      { identity: 'gemini:gemini-3.8-flash:global' },
      { identity: 'gemini:gemini-3.6-flash:global' }
    ],
    state: 'on'
  },
  installed: true,
  lanes: {
    main: [g('gemini-3.8-flash:global'), g('gemini-3.6-flash:global')],
    no_fallback: [],
    presets: [{ active: true, modified: false, name: 'Daily' }],
    secondary: [
      { default: false, list: [g('gemini-3.1-flash-lite')], model: 'gemini:gemini-3.5-flash-lite', task: 'title_generation' },
      { default: true, list: [], model: '', task: 'vision' }
    ]
  },
  pools: [
    { identity: 'gemini:gemini-4-hydrogen:global', key_states: keys(13), keys: 13 },
    { identity: 'gemini:gemini-3.8-flash:global', key_states: keys(13), keys: 13 },
    { identity: 'gemini:gemini-3.6-flash:global', key_states: keys(14), keys: 14 }
  ],
  replies: [{ at: NOW - 5, for: 'gemini-4-hydrogen:global', model: 'gemini-3.6-flash:global', total_s: 28.9, why: 'overloaded' }],
  speed: { mode: 'adaptive' },
  totals: { keys: 14, ready: 14 },
  updated_at: NOW,
  version: '1.9.0.9'
}

let v = chipMenuModel(snap, NOW * 1000)
// (c) the product's name once: the version is the number alone
assert.equal(v.title, 'API Rotation')
assert.equal(v.version, '1.9.0.9')
// (b) the main model's row carries its name, numbered 0, and its state; (d) no ":global" on screen
assert.deepEqual(v.rows.map(r => [r.index, r.name]), [[0, 'gemini-4-hydrogen'], [1, 'gemini-3.8-flash'], [2, 'gemini-3.6-flash']])
assert.match(v.rows[0].status, /^overloaded/)
assert.equal(v.rows[0].tone, 'warn')
assert.equal(v.rows[1].status, '13 ready')
assert.equal(v.rows[2].status, '14 ready')
assert.equal(v.mainCount, 3)
assert.equal(v.auxCount, 1, 'only a job with its own model counts')
assert.equal(v.fallbackOn, true)
assert.equal(v.head, 'gemini:gemini-4-hydrogen:global')
assert.equal(v.preset, 'Daily')
assert.equal(v.button, 'Open Fallback models')
assert.equal(v.gear, 'Open API Rotation (Overview)', 'the gear opens the page on Overview (owner, 2026-12-12)')
assert.match(v.keysLine, /keys ready · last reply 2 · 28\.9 s$/)
assert.ok(!JSON.stringify(v).includes('API Rotation 1.9.0.9'))

// the auxiliary lane: one row per background job, never numbered
v = chipMenuModel(snap, NOW * 1000, 'aux')
assert.deepEqual(v.rows.map(r => r.index), [null, null])
assert.equal(v.rows[0].status, 'gemini-3.5-flash-lite → 1')
assert.equal(v.rows[1].status, 'follows your main model')
assert.equal(v.fallbackOn, null, 'the switch is the main lane\'s')

// fallback off for the main model: the switch says so and the row is marked
const off = { ...snap, lanes: { ...snap.lanes, no_fallback: ['gemini:gemini-4-hydrogen:global'] } }
v = chipMenuModel(off, NOW * 1000)
assert.equal(v.fallbackOn, false)
assert.equal(v.rows[0].noFallback, true)

// (d) the sentences name models without the routing suffix
assert.equal(shownName('gemini-3.6-flash:global'), 'gemini-3.6-flash')
assert.equal(replyLineText({ kind: 'standin', model: 'gemini-3.6-flash:global', other: 'gemini-4-hydrogen:global', seconds: 28.9 }),
  '↪ gemini-3.6-flash answered for gemini-4-hydrogen in 28.9s')
assert.equal(liveLineText({ kind: 'overloaded', main: 'gemini-4-hydrogen:global', model: 'gemini-3.6-flash:global' }, null),
  'gemini-4-hydrogen is overloaded - gemini-3.6-flash is answering')

// (a) the menu opens above the chip that opened it, inside the window, never taller than the room above
let p = chipMenuPlace({ right: 1880, top: 960 }, 1917, 1017)
assert.equal(p.bottom, 1017 - 960 + 6)
assert.ok(p.right >= 8)
assert.equal(p.maxHeight, 960 - 16)
p = chipMenuPlace({ right: 1915, top: 980 }, 1917, 1017)
assert.ok(p.right >= 8, 'never past the right edge')
p = chipMenuPlace({ right: 100, top: 900 }, 1917, 1017)
assert.ok(1917 - p.right - 320 >= 0, 'never past the left edge')
p = chipMenuPlace(null, 1917, 1017)
assert.ok(p.maxHeight < 1017)

// (e) his Hermes 2026-12-12, a new chat's first screen: the composer is centred with a transform, so the menu is
// placed against the composer's box (bottom 420, right 1300 in a 1280x720 window), not the window. Seen from the
// window, its bottom must still be 6 px above the chip and its right edge where the window-based place puts it.
const anchor = { boxBottom: 420, boxRight: 1300 - 20, right: 1100, top: 372 }
const inBox = chipMenuPlace(anchor, 1280, 720)
const inWindow = chipMenuPlace({ right: 1100, top: 372 }, 1280, 720)
assert.equal(anchor.boxBottom - inBox.bottom, 372 - 6, 'the menu ends 6 px above the chip, on screen')
assert.equal(anchor.boxRight - inBox.right, 1280 - inWindow.right, 'the same right edge as without the transform')
assert.equal(inBox.maxHeight, inWindow.maxHeight)
// a box that is the window (a chat with messages: composer at the bottom) changes nothing
assert.deepEqual(chipMenuPlace({ boxBottom: 720, boxRight: 1280, right: 1100, top: 650 }, 1280, 720),
  chipMenuPlace({ right: 1100, top: 650 }, 1280, 720))

// (f) after a restart a model not called yet has no pool; its provider's keys are known (credentials.providers):
// the row says "14 ready", as the header does, never "not used yet" with 14 keys in hand (his Hermes, 2026-12-12)
const fresh = { ...snap, credentials: { providers: [{ benched: 0, keys: 14, provider: 'gemini' }] }, pools: [], replies: [] }
v = chipMenuModel(fresh, NOW * 1000)
assert.deepEqual(v.rows.slice(1).map(r => [r.status, r.tone]), [['14 ready', 'good'], ['14 ready', 'good']])
const benched = { ...fresh, credentials: { providers: [{ benched: 2, keys: 14, provider: 'gemini' }] } }
assert.equal(chipMenuModel(benched, NOW * 1000).rows[1].status, '12 of 14')
const unknown = { ...fresh, credentials: { providers: [] } }
assert.equal(chipMenuModel(unknown, NOW * 1000).rows[1].status, 'not used yet')

console.log('mini menu: ok')
