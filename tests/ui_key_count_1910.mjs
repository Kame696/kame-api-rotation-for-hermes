/**
 * 1.9.1.0 defect D (owner point 112, 2026-12-13): his menu said "11 of 11 keys ready" for gemini-4-hydrogen, "13 of
 * 13" for 3.8 and "14 of 14" for 3.6 in the same minute, while he has 14 Gemini keys. A model's pool lists only the
 * keys KAME has already used on that model (state.json pools 14/12/14/13/11), and the count read the pool alone.
 *
 * Now a key of the provider that this model has not used yet counts as ready: "14 of 14" on every model. Run
 * directly or through `tests/test_1_9_1_0_key_count.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { chipRowStatus, oneCount } = panelHelpers

const NOW = 1_765_000_000
const keys = (n, code = 'r') => Array.from({ length: n }, (_, i) => [`k${i}`, code, null])
const snap = {
  credentials: { providers: [{ benched: 0, keys: 14, provider: 'gemini' }] },
  fallback: { entries: [{ identity: 'gemini:gemini-4-hydrogen:global', role: 'primary' }, { identity: 'gemini:gemini-3.8-flash:global' }], state: 'on' },
  installed: true,
  pools: [
    { identity: 'gemini:gemini-4-hydrogen:global', key_states: keys(11), keys: 11 },
    { identity: 'gemini:gemini-3.8-flash:global', key_states: [...keys(12), ['k12', 'd', null]], keys: 13 }
  ],
  totals: { keys: 14, physical_keys: 14, physical_ready: 14, ready: 14 },
  updated_at: NOW,
  version: '1.9.1.0'
}

const one = oneCount(snap, NOW * 1000)
assert.equal(one.model, 'gemini:gemini-4-hydrogen:global')
assert.deepEqual([one.ready, one.total], [14, 14], 'the header counts his 14 keys, not the 11 the main has used')

const row = identity => {
  const pool = snap.pools.find(p => p.identity === identity)
  return chipRowStatus({ entry: snap.fallback.entries.find(e => e.identity === identity), identity, pool }, snap, NOW * 1000)
}
assert.equal(row('gemini:gemini-4-hydrogen:global').text, '14 of 14 ready')
assert.equal(row('gemini:gemini-3.8-flash:global').text, '13 of 14 ready', 'a key out for today on 3.8 still counts against 14')

// no provider count known (an older backend): the pool alone, as before
const bare = { ...snap, credentials: undefined }
assert.deepEqual([oneCount(bare, NOW * 1000).ready, oneCount(bare, NOW * 1000).total], [11, 11])

console.log('ui_key_count_1910: ok')
