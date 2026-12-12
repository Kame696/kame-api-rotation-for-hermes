/**
 * 1.9.0.9 (decisions/0009) - the lanes on Hermes' screens, checked as data: the chip's lane rows, the native pill's
 * label, the model menu's badge, the chain text and a row's identity. Run directly or through
 * `tests/test_1_9_0_9_ui_lanes.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { chainText, chipLanesModel, laneIdentity, laneRowText, menuBadge, pillLabel } = panelHelpers

const g = model => ({ model, provider: 'gemini' })
const snap = {
  activity: { identity: 'gemini:gemini-3.8-flash' },
  fallback: { entries: [{ identity: 'gemini:gemini-4-hydrogen', role: 'primary' }] },
  lanes: {
    main: [g('gemini-3.8-flash'), g('gemini-3.7-flash'), g('gemini-3.6-flash')],
    no_fallback: [],
    presets: [{ active: true, modified: true, name: 'Daily' }],
    secondary: [
      { default: false, list: [g('gemini-2.5-flash-lite')], model: 'gemini-3.5-flash-lite', task: 'title_generation', undo: false },
      { default: true, list: [], model: '', task: 'vision', undo: false }
    ]
  }
}

const lanes = chipLanesModel(snap)
assert.deepEqual(lanes.rows.map(r => r.id), ['main', 'title_generation'], 'a task on auto has no lane row')
assert.deepEqual(lanes.rows[0].chain, ['gemini:gemini-4-hydrogen', 'gemini:gemini-3.8-flash', 'gemini:gemini-3.7-flash', 'gemini:gemini-3.6-flash'])
assert.equal(lanes.asking, 'gemini:gemini-3.8-flash')
assert.equal(lanes.preset, 'Daily (modified)')
assert.equal(lanes.mainOff, false)
assert.equal(chipLanesModel({}), null)

assert.equal(pillLabel(snap, 'gemini-4-hydrogen'), 'gemini-4-hydrogen →3')
assert.equal(pillLabel(snap, 'gemini-3.8-flash'), null, 'only the main model carries the chain')
const off = { ...snap, lanes: { ...snap.lanes, no_fallback: ['gemini:gemini-4-hydrogen'] } }
assert.equal(pillLabel(off, 'gemini-4-hydrogen'), 'gemini-4-hydrogen ⊘')
assert.equal(chipLanesModel(off).mainOff, true)

assert.deepEqual(menuBadge(snap, g('gemini-4-hydrogen')), { badge: 'fallback →3' })
assert.deepEqual(menuBadge(snap, g('gemini-3.5-flash-lite')), { badge: 'fallback →1' })
assert.equal(menuBadge(snap, g('gemini-3.7-flash')), null)

assert.equal(chainText(['gemini:gemini-4-hydrogen', 'gemini:gemini-3.8-flash', 'gemini:gemini-3.7-flash', 'gemini:gemini-3.6-flash', 'gemini:gemini-3.5-flash']),
  'gemini-4-hydrogen → 3.8 → 3.7 → 3.6 +1')
assert.equal(laneIdentity('nvidia/z-ai/glm-5.3 @ https://x/v1'), 'nvidia:z-ai/glm-5.3')
assert.equal(laneIdentity('gemini:gemini-3.8-flash'), 'gemini:gemini-3.8-flash')
assert.equal(laneIdentity('nothing'), '')
// 1.9.0.9 (his Fallback tab, 2026-12-11): the provider's own default endpoint is not printed; any other one is
assert.equal(laneRowText({ provider: 'gemini', model: 'gemini-3.8-flash', base_url: 'https://generativelanguage.googleapis.com/v1beta' }),
  'gemini/gemini-3.8-flash')
assert.equal(laneRowText({ provider: 'gemini', model: 'm', base_url: 'https://generativelanguage.googleapis.com/v1beta/' }), 'gemini/m')
assert.equal(laneRowText({ provider: 'nvidia', model: 'z-ai/glm-5.3', base_url: 'https://x/v1' }), 'nvidia/z-ai/glm-5.3 @ https://x/v1')
assert.equal(laneRowText({ provider: 'gemini', model: 'm', base_url: 'https://proxy.example/v1' }), 'gemini/m @ https://proxy.example/v1')
console.log('ui_lanes_1909: ok')
