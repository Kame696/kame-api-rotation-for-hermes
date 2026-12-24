/**
 * 1.9.1.6 (owner points 275 and 276, 2026-12-24) - the fallback presets as the screens show them, checked as data:
 * only what was saved in KAME, each with its models in order, and how the setup in use stands to it.
 * Run directly or through `tests/test_1_9_1_6_preset_names.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { presetRowsOf } = panelHelpers

const g = model => ({ model, provider: 'gemini' })
const daily = { fallbacks: [g('gemini-3.7-flash'), g('gemini-3.6-flash')], model: g('gemini-3.8-flash'), name: 'Daily', secondary: { title_generation: [g('gemini-3.1-flash-lite')] } }
const light = { active: false, fallbacks: [g('gemini-3.6-flash'), g('gemini-3.5-flash')], model: g('gemini-3.6-flash'), modified: false, name: 'Light', secondary: {} }
const snapOf = (head, state) => ({
  fallback: { entries: [{ identity: `gemini:${head}:global`, role: 'primary' }] },
  lanes: { main: [], presets: [{ ...daily, ...state }, light], secondary: [] }
})
const rows = (head, state) => presetRowsOf(snapOf(head, state))

let [first, second] = rows('gemini-3.8-flash', { active: true, modified: false })
assert.equal(first.line, '0 gemini-3.8-flash → 1 gemini-3.7-flash → 2 gemini-3.6-flash · 1 background list')
assert.deepEqual(first.ids, ['gemini:gemini-3.8-flash', 'gemini:gemini-3.7-flash', 'gemini:gemini-3.6-flash'])
assert.equal(first.state, 'in use')
assert.equal(second.line, '0 gemini-3.6-flash → 1 gemini-3.5-flash', 'the main model is not counted twice when its list holds it')
assert.equal(second.state, '', 'a preset that is not in use says nothing')

// the main model changed in Hermes' own picker: only model 0 moved, the preset's fallbacks are still the ones in use
assert.equal(rows('gemini-3.5-flash', { active: true, modified: false })[0].state, 'fallbacks in use')
assert.equal(rows('gemini-3.8-flash', { active: true, modified: true })[0].state, 'changed')

// a preset saved by an older version, or with nothing in it, never breaks the page
assert.deepEqual(presetRowsOf({ lanes: { presets: [{ name: 'Old' }] } }).map(r => [r.name, r.line, r.state]), [['Old', '', '']])
assert.equal(presetRowsOf({ lanes: { presets: [{ fallbacks: [g('b')], model: null, name: 'No main' }] } })[0].line, '1 b', 'without a main model the list keeps its numbers')
assert.deepEqual(presetRowsOf({}), [])
assert.deepEqual(presetRowsOf(null), [])
console.log('ok')
