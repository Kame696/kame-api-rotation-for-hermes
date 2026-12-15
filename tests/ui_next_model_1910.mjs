/**
 * 1.9.1.0 defect E (owner point 112, 2026-12-13): his menu said "Ready, next reply: gemini-3.8-flash" while the reply
 * went to gemini-3.6-flash, and "Ready - nothing has been asked yet" after about 100 replies. A busy model whose probe
 * is due has a busy window that ends at the publish time, so the menu read it as ready; the core only probes it.
 *
 * Now the menu names the backend's `next_model` (the core's own rank, tests/test_1_9_1_0_next_model.py), a model the
 * core still holds busy (`marked`) reads busy, and "nothing has been asked yet" is said only when nothing was. Run
 * directly or through `tests/test_1_9_1_0_next_model_ui.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { chipPopoverModel, chipMenuModel, chipRowStatus, nowSentences } = panelHelpers

const NOW = 1_765_000_000
const keys = (n, code = 'r') => Array.from({ length: n }, (_, i) => [`k${i}`, code, null])
const ids = ['gemini:gemini-4-hydrogen:global', 'gemini:gemini-3.8-flash:global', 'gemini:gemini-3.6-flash:global']
const base = {
  fallback: {
    entries: [
      // his 07:48: hydrogen and 3.8 still busy in the core, their probes due (the window ended at the publish)
      { busy_kind: 'busy', busy_until: NOW - 3, identity: ids[0], marked: true, probe_at: NOW - 3, role: 'primary' },
      { busy_kind: 'busy', busy_until: NOW - 3, identity: ids[1], marked: true, probe_at: NOW - 3 },
      { identity: ids[2] }
    ],
    state: 'on'
  },
  installed: true,
  pools: ids.map(identity => ({ identity, key_states: keys(14), keys: 14 })),
  replies: [],
  totals: { keys: 14, ready: 14 },
  updated_at: NOW,
  version: '1.9.1.0'
}
const at = NOW * 1000

// his 07:48 (main and 3.8 held busy by the core, an older backend without next_model): 3.6, as KAME really did
let v = chipPopoverModel(base, at)
assert.equal(v.sentence, 'Ready - next reply: gemini-3.6-flash')
const row = i => chipRowStatus({ entry: base.fallback.entries[i], identity: ids[i], pool: base.pools[i] }, base, at)
// 1.9.1.3: "overloaded" in yellow, in both ports; the page's line stays "Nothing wrong." (it may stay so for days)
assert.equal(row(0).text, 'overloaded earlier · asked again before it is used')
assert.equal(row(0).tone, 'warn')
assert.equal(row(1).text, 'overloaded earlier · asked again before it is used')
assert.equal(row(2).text, '14 of 14 ready')
assert.equal(nowSentences(base, at).line2, 'Nothing wrong.')
// nothing held busy: the core's own choice wins when the backend publishes it (e.g. a slow main yields to 3.6, R1a)
const calm = { ...base, fallback: { ...base.fallback, entries: [{ identity: ids[0], role: 'primary' }, { identity: ids[1] }, { identity: ids[2] }] } }
assert.equal(chipPopoverModel(calm, at).sentence, 'Ready - next reply: gemini-4-hydrogen')
v = chipPopoverModel({ ...calm, next_model: 'gemini:gemini-3.6-flash' }, at)
assert.equal(v.sentence, 'Ready - next reply: gemini-3.6-flash')
assert.equal(chipMenuModel({ ...calm, next_model: 'gemini:gemini-3.6-flash' }, at).sentence, 'Ready, next reply: gemini-3.6-flash')
// a backend that names 3.6 while the main is held busy: 3.6
assert.equal(chipPopoverModel({ ...base, next_model: 'Gemini:Gemini-3.6-Flash' }, at).sentence, 'Ready - next reply: gemini-3.6-flash')
assert.equal(chipPopoverModel({ ...base, next_model: 'gemini:gemini-3.6-flash' }, at).sentence, 'Ready - next reply: gemini-3.6-flash')

// every model with a pool is busy: never "nothing has been asked yet"
const allBusy = { ...base, fallback: { ...base.fallback, entries: base.fallback.entries.map(e => ({ ...e, busy_kind: 'busy', busy_until: NOW - 3, marked: true })) } }
v = chipPopoverModel(allBusy, at)
assert.doesNotMatch(v.sentence, /nothing has been asked/)
assert.match(nowSentences(allBusy, at).line2, /^Every model is busy/)
assert.doesNotMatch(nowSentences(allBusy, at).line1, /nothing has been asked/)

// a fresh start (no pool at all) still says it
const fresh = { ...base, pools: [], fallback: { ...base.fallback, entries: ids.map(identity => ({ identity })) } }
assert.match(chipPopoverModel(fresh, at).sentence, /nothing has been asked yet/)

console.log('ui_next_model_1910: ok')
