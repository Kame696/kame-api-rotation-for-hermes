/**
 * 1.9.1.1 (owner points 119 and 121; mockup audit/2026-12-13-1.9.1.1-mockups/mockups.png, panel 1): Hermes' mini menu
 * shows "Last replies" again (clock, model, the model it answered for, first word / total) and each model with the
 * Overview's own ring, live (halo while it is asked, green just after it answered). Run directly or through
 * `tests/test_1_9_1_1_mini_menu.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { chipMenuModel, menuReplies, ringArt } = panelHelpers

const NOW = 1_765_000_000
const keys = (n, code = 'r') => Array.from({ length: n }, (_, i) => [`k${i}`, code, null])
const g = model => ({ model, provider: 'gemini' })
const snap = {
  activity: { identity: 'gemini:gemini-4-hydrogen', kind: 'calling', started_at: NOW - 6 },
  fallback: {
    entries: [
      { identity: 'gemini:gemini-4-hydrogen', role: 'primary' },
      { identity: 'gemini:gemini-3.8-flash' }
    ],
    state: 'on'
  },
  installed: true,
  lanes: { main: [g('gemini-3.8-flash')], no_fallback: [], presets: [], secondary: [] },
  pools: [
    { identity: 'gemini:gemini-4-hydrogen', key_states: keys(14), keys: 14 },
    { identity: 'gemini:gemini-3.8-flash', key_states: [...keys(11), ...keys(3, 'c')], keys: 14 }
  ],
  replies: [
    { at: NOW - 60, first_s: 1.9, for: 'gemini-4-hydrogen', model: 'gemini-3.8-flash', total_s: 6.3 },
    { at: NOW - 120, first_s: 4.4, model: 'gemini-4-hydrogen', total_s: 11 },
    { at: NOW - 180, failed: true, model: 'gemini-4-hydrogen', reason: 'every key refused', total_s: null },
    { at: NOW - 240, first_s: 3.2, model: 'gemini-4-hydrogen', total_s: 8.7 },
    { at: NOW - 300, first_s: 2.6, model: 'gemini-3.7-flash', total_s: 5.1 }
  ],
  totals: { keys: 14, ready: 14 },
  updated_at: NOW,
  version: '1.9.1.1'
}

const v = chipMenuModel(snap, NOW * 1000)
// Last replies: the newest four, model, "answered for", first word / total; a failed one says why
assert.equal(v.replies.length, 4)
assert.equal(v.replies[0].model, 'gemini-3.8-flash')
assert.equal(v.replies[0].forName, 'gemini-4-hydrogen')
assert.equal(v.replies[0].times, '1.9 / 6.3 s')
assert.equal(v.replies[1].forName, '')
assert.equal(v.replies[1].times, '4.4 / 11.0 s')
assert.equal(v.replies[2].failed, true)
assert.equal(v.replies[2].times, 'every key refused')
assert.match(v.replies[0].time, /^\d\d:\d\d$/)
assert.deepEqual(menuReplies({}), [], 'no replies yet: the section is not drawn')

// each main row carries its model, drawn with the Overview's ring: the one being asked has the pulsing halo
assert.ok(v.rows.every(r => r.model && r.model.identity === r.identity))
const asked = ringArt(v.rows[0].model, snap, NOW * 1000, 'size-7')
assert.equal(asked.answering, true)
assert.ok(asked.svg, 'a drawing')
const other = ringArt(v.rows[1].model, snap, NOW * 1000, 'size-7')
assert.equal(other.answering, false)

// just after a reply (no call now) the model that answered is marked answered
const after = { ...snap, activity: { kind: 'idle' }, replies: [{ at: NOW - 3, first_s: 1, model: 'gemini-3.8-flash', total_s: 2 }] }
const rows = chipMenuModel(after, NOW * 1000).rows
assert.equal(ringArt(rows[1].model, after, NOW * 1000).answered, true)
assert.equal(ringArt(rows[0].model, after, NOW * 1000).answered, false)
console.log('ok')
