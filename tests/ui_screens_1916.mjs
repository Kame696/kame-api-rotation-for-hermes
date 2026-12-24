/**
 * 1.9.1.6 (owner points 278 to 280, 2026-12-24) - what the screens say, checked as data: the fallback switch is truthful
 * whatever keeps the main model off its list, the folded presets line, and nothing said twice or added up wrongly.
 * Run directly or through `tests/test_1_9_1_6_screens.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const {
  chipLanesModel, chipMenuModel, laneKeysState, mainFallbackOff, nowSentences, oneCount, pillLabel, presetNow, ringAria, ringArt, ringModels
} = panelHelpers

const NOW_S = 1766600000
const g = model => ({ model, provider: 'gemini' })
const pool = (model, codes) => ({
  healthy: codes.filter(c => c === 'r').length, identity: `gemini:${model}`, idle_for_s: 5,
  key_states: codes.map((c, i) => [`key:${String(i).padStart(6, '0')}`, c, c === 'd' ? NOW_S + 3600 : null, '']), keys: codes.length, soonest_s: null
})
const snapOf = ({ held = false, noFallback = [], pools = [], state = 'on' } = {}) => ({
  activity: null,
  fallback: { entries: [{ identity: 'gemini:gemini-3.8-flash:global', role: 'primary' }, { identity: 'gemini:gemini-3.7-flash', role: 'fallback' }], held, state, why: '' },
  installed: true,
  lanes: { main: [g('gemini-3.7-flash')], no_fallback: noFallback, presets: [], secondary: [] },
  pools,
  replies: [],
  settings: [],
  updated_at: NOW_S
})

// point 279: the switch says off for each of the things that keep every reply on model 0, on every screen that draws it
const held = {
  "the model's own switch": snapOf({ noFallback: ['gemini:gemini-3.8-flash'] }),
  // 1.9.1.6 (owner point 281): the backend says a setting holds it (`fallback.held`), with a list or without one
  'an older Never or a set time of 0': snapOf({ held: true, state: 'off_by_zero' }),
  'Ignore my fallback list': snapOf({ held: true, state: 'off_by_flag' }),
  'Never before any list': snapOf({ held: true, state: 'no_chain' })
}
for (const [what, snap] of Object.entries(held)) {
  assert.equal(mainFallbackOff(snap), true, what)
  assert.equal(chipMenuModel(snap, NOW_S * 1000, 'main').fallbackOn, false, what)
  assert.equal(chipLanesModel(snap).mainOff, true, what)
  assert.equal(pillLabel(snap, 'gemini-3.8-flash:global'), 'gemini-3.8-flash:global ⊘', what)
}
assert.equal(mainFallbackOff(snapOf()), false)
assert.equal(mainFallbackOff(snapOf({ state: 'no_chain' })), false, 'an empty list is not a switch that is off')
assert.equal(chipMenuModel(snapOf(), NOW_S * 1000, 'main').fallbackOn, true)
assert.equal(mainFallbackOff(null), false)

// point 278: the folded line
assert.equal(presetNow([{ name: 'Daily', state: 'in use' }, { name: 'Night', state: '' }]), 'Daily')
assert.equal(presetNow([{ name: 'Daily', state: 'changed' }]), 'Daily · changed')
assert.equal(presetNow([{ name: 'Daily', state: 'fallbacks in use' }]), 'Daily · fallbacks in use')
assert.equal(presetNow([{ name: 'Daily', state: '' }, { name: 'Night', state: '' }]), '2 saved')
assert.equal(presetNow([]), '')

// point 280: a quota belongs to a key on one model, so keys of two models are never added up
const out = (a, b) => nowSentences(snapOf({ pools: [pool('gemini-3.8-flash', a), pool('gemini-3.7-flash', b)] }), NOW_S * 1000)
assert.equal(out(['r', 'd', 'd'], ['r', 'r', 'r']).line2, '2 of 3 keys of gemini-3.8-flash are out of quota for today — the others carry on.')
assert.equal(out(['r', 'd', 'd'], ['r', 'd', 'd']).line2, 'Some keys of 2 models are out of quota for today — the others carry on.')
assert.equal(out(['r'], ['r']).line2, 'Nothing wrong.')
assert.equal(out(['r'], ['r']).line3, '', 'the first line has just named the next model')
// point 280: an overload is one short word on a model's row, the whole sentence its tooltip (it made each row three lines high)
{
  const snap = snapOf({ pools: [pool('gemini-3.8-flash', ['r', 'r'])] })
  snap.fallback.entries[0].marked = true
  assert.deepEqual(laneKeysState(snap, 'gemini:gemini-3.8-flash', NOW_S * 1000),
    { text: 'overloaded earlier', title: 'overloaded earlier · asked again before it is used', tone: 'warn' })
}

// seen in the pictures for the public pages, 2026-12-24: a person with one key read "1 keys ready"
for (const [codes, text] of [[['r'], '1 key ready'], [['r', 'r'], '2 keys ready'], [['r', 'd'], '1 of 2 ready']]) {
  const snap = snapOf({ pools: [pool('gemini-3.8-flash', codes)] })
  assert.equal(laneKeysState(snap, 'gemini:gemini-3.8-flash', NOW_S * 1000).text, text)
}

// his Hermes, 2026-12-24 13:47, just opened: a model with no key resting has no pool until it is asked. Its keys are known all
// the same: a hollow ring with a dash stood beside "13 of 14", and the header added up the other models' keys
{
  const snap = { ...snapOf({ pools: [pool('gemini-3.7-flash', ['r', 'd', 'd'])] }), next_model: 'gemini:gemini-3.8-flash',
    totals: { physical_keys: 3, physical_ready: 1 } }
  const words = tree => (tree && typeof tree === 'object' ? [tree.props?.children].flat(9).flatMap(words) : tree == null ? [] : [String(tree)])
  const drawn = seen => words(ringArt(ringModels(seen).main[0], seen, NOW_S * 1000).svg)

  assert.deepEqual(drawn(snap), ['–'], 'no key known yet')
  assert.match(nowSentences(snap, NOW_S * 1000).line1, /goes to gemini-3\.8-flash\.$/)
  const known = { ...snap, credentials: { providers: [{ benched: 0, keys: 3, provider: 'gemini' }] } }
  assert.deepEqual(drawn(known), ['3', '/3'])
  assert.deepEqual(oneCount(known, NOW_S * 1000), { model: 'gemini:gemini-3.8-flash:global', ready: 3, total: 3 })
  assert.match(nowSentences(known, NOW_S * 1000).line1, /\(3 of 3 keys ready\)\.$/)
  assert.match(ringAria(ringModels(known).main[0], known, NOW_S * 1000), /3 of 3 keys ready/)
}

console.log('ui_screens_1916: ok')
