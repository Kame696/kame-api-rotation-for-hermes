/**
 * 1.9.1.3 (owner points 134-138): Hermes' mini menu - short row words with the full sentence in the hover, an
 * "Events" link beside "Last replies", the rings' halo on every model asked now (not only the request sent last),
 * and the model suggestions without KAME's routing suffix `:global`. Run directly or through
 * `tests/test_1_9_1_3_mini_menu.py`.
 */
import assert from 'node:assert/strict'
import fs from 'node:fs'

import { loadPlugin, SOURCE } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { askingNow, chipLanesModel, chipMenuModel, chipRowStatus, chipRowWord, isAsked, knownModels, modelState, nowSentences, ringArt, ringModels } = panelHelpers

// short words on a row; the whole sentence stays in the hover (title)
assert.equal(chipRowWord('14 of 14 ready'), '14 ready')
assert.equal(chipRowWord('8 of 14 ready'), '8 of 14')
assert.equal(chipRowWord('3 keys refused'), '3 refused')
assert.equal(chipRowWord('resting · back in 2m 10s'), 'resting')
assert.equal(chipRowWord('overloaded (Google 503)'), 'overloaded')
assert.equal(chipRowWord(''), '')

const NOW = 1_765_000_000
const keys = (n, code = 'r') => Array.from({ length: n }, (_, i) => [`k${i}`, code, null])
const g = model => ({ model, provider: 'gemini' })
const base = {
  fallback: {
    entries: [
      { identity: 'gemini:gemini-4-hydrogen', role: 'primary' },
      { identity: 'gemini:gemini-3.8-flash' }
    ],
    state: 'on'
  },
  installed: true,
  lanes: { head: 'gemini:gemini-4-hydrogen', main: [g('gemini-3.8-flash')], no_fallback: [], presets: [], secondary: [] },
  pools: [
    { identity: 'gemini:gemini-4-hydrogen:global', key_states: keys(14), keys: 14 },
    { identity: 'gemini:gemini-3.8-flash:global', key_states: [...keys(8), ...keys(6, 'c')], keys: 14 }
  ],
  replies: [],
  totals: { keys: 28, ready: 22 },
  updated_at: NOW,
  version: '1.9.1.3'
}

const v = chipMenuModel(base, NOW * 1000)
assert.ok(v.rows.every(r => r.title && r.status.length <= r.title.length), 'the row shows the short word, the hover the whole')
assert.equal(v.events, 'Open API Rotation (Events)')

// the main still answers and a fallback is asked beside it: both are lit, the main is not dropped for the probe
const beside = {
  ...base,
  activity: {
    asking: ['gemini:gemini-4-hydrogen:global', 'gemini:gemini-3.8-flash:global'],
    identity: 'gemini:gemini-3.8-flash:global',
    kind: 'beside',
    started_at: NOW - 4
  }
}
const rows = chipMenuModel(beside, NOW * 1000).rows
assert.equal(ringArt(rows[0].model, beside, NOW * 1000).answering, true)
assert.equal(ringArt(rows[1].model, beside, NOW * 1000).answering, true)
assert.deepEqual(chipLanesModel(beside).asked, ['gemini:gemini-4-hydrogen', 'gemini:gemini-3.8-flash'])

// the main won: only it is asked now, though the request sent last was the fallback's
const won = { ...beside, activity: { ...beside.activity, asking: ['gemini:gemini-4-hydrogen:global'] } }
assert.equal(isAsked(won, rows[0].model), true)
assert.equal(isAsked(won, rows[1].model), false)
assert.equal(ringArt(rows[1].model, won, NOW * 1000).answering, false)

// an older backend (no list): the request sent last, as before
const older = { ...base, activity: { identity: 'gemini:gemini-3.8-flash:global', kind: 'calling', started_at: NOW - 2 } }
assert.deepEqual(askingNow(older), ['gemini:gemini-3.8-flash:global'])
assert.equal(isAsked(older, rows[1].model), true)
assert.equal(isAsked(older, rows[0].model), false)
assert.deepEqual(askingNow({ ...base, activity: { kind: 'idle' } }), [])

// the lanes card marks the model asked now, also for a pool named with `:global` (it never matched before)
assert.ok(chipLanesModel(older).asked.includes('gemini:gemini-3.8-flash'))

// suggestions name the model, never `model:global` (Google answers 404 to that name)
const names = knownModels(base)
assert.ok(names.includes('gemini/gemini-3.8-flash'))
assert.ok(names.every(n => !/:global$/i.test(n)), names.join(', '))

// a model the core holds busy after "overloaded" says so in yellow, as Agent Zero's menu does; the page stays calm
const held = { ...base, fallback: { ...base.fallback, entries: [{ ...base.fallback.entries[0], marked: true }, base.fallback.entries[1]] } }
const heldRow = chipMenuModel(held, NOW * 1000).rows[0]
assert.equal(heldRow.status, 'overloaded earlier')
assert.equal(heldRow.title, 'overloaded earlier · asked again before it is used')
assert.equal(heldRow.tone, 'warn')
assert.equal(modelState(ringModels(held).main[0], held, NOW * 1000).tone, 'warn')
assert.equal(nowSentences(held, NOW * 1000).line2, 'Nothing wrong.')

// the Events link sits in the "Last replies" heading and opens the Events tab
const source = fs.readFileSync(SOURCE, 'utf8')
assert.match(source, /kame-events-link/)
assert.match(source, /\$tab\.set\('events'\)/)
console.log('ok')
