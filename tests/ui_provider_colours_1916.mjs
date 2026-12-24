/**
 * 1.9.1.6 (owner points 216-224): a ring's ready keys wear their provider's colour, the order of the list stays, a
 * limit shared by a key's models is a ring in one piece, and a local model (Ollama) has a colour and says it has no key.
 * Run directly or through `tests/test_1_9_1_6_provider_colours.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { PROVIDER_LOOK, PROVIDER_PALETTE, chipMenuModel, modelState, providerLooks, ringArt, ringModels, ringSegments, screenLooks } = panelHelpers

const NOW = 1_765_000_000
const keys = (...codes) => codes.map((code, i) => [`k${i}`, code, null])
const pool = (identity, states, limit_group = '') => ({ identity, key_states: states, keys: states.length, limit_group })
const snap = {
  fallback: {
    entries: ['openrouter:model-a', 'gemini:gemini-3.8-flash', 'ollama:llama3:8b', 'groq:model-b', 'openrouter:model-c'].map(identity => ({ identity }))
  },
  installed: true,
  pools: [
    pool('openrouter:model-a', keys('r', 'r', 'r', 's', 's'), 'openrouter'),
    pool('gemini:gemini-3.8-flash', keys('r', 'r', 's')),
    pool('groq:model-b', keys('r', 'r')),
    pool('openrouter:model-c', keys('r', 'r', 'r', 'r', 'r'), 'openrouter')
  ],
  updated_at: NOW
}
const flat = node => (Array.isArray(node) ? node.flatMap(flat) : node && typeof node === 'object' ? [node, ...flat(node.props?.children)] : [])
const drawn = (index, lit) => flat(ringArt(ringModels(snap).main[index], snap, NOW * 1000, undefined, lit).svg)
const arcs = nodes => nodes.filter(n => String(n.key ?? '').startsWith('a'))
const strokes = index => new Set(arcs(drawn(index)).map(n => n.props.stroke))

// the order is the person's; the 1st and the 5th wear one colour and nobody else does
const models = ringModels(snap).main
assert.deepEqual(models.map(m => m.identity), snap.fallback.entries.map(e => e.identity))
const looks = screenLooks(snap)
assert.deepEqual(Object.values(looks).map(l => l.name), ['OpenRouter', 'Google', 'Ollama', 'Groq'])
assert.equal(new Set(Object.values(looks).map(l => l.colour)).size, 4)
assert.ok(strokes(0).has(looks.openrouter.colour) && strokes(4).has(looks.openrouter.colour))
assert.ok(strokes(1).has(looks.google.colour) && !strokes(1).has(looks.openrouter.colour))
// a resting key stays orange whoever its provider is
assert.ok(strokes(0).has('#f59e0b') && strokes(1).has('#f59e0b'))

// one piece when the limit is shared, one slice a key when it is not
assert.deepEqual(ringSegments(snap.pools[0].key_states, true).map(s => [s.code, s.count]), [['r', 3], ['s', 2]])
assert.equal(arcs(drawn(0)).length, 2)
assert.equal(arcs(drawn(1)).length, 3)
assert.equal(arcs(drawn(4)).length, 1)
assert.equal(arcs(drawn(4))[0].type, 'circle', 'all ready and shared: a closed ring, no slit')
assert.equal(drawn(0).some(n => n.key === 'lit'), false)
assert.equal(drawn(0, true).some(n => n.key === 'lit'), true)

// Ollama: its own colour, and words that are true for a model with no key
const local = models[2]
assert.equal(modelState(local, snap, NOW * 1000).word, 'local model · no key to rotate')
const rows = chipMenuModel(snap, NOW * 1000).rows
assert.equal(rows[2].name, 'llama3:8b')
assert.equal(rows[2].status, 'local model')
assert.equal(rows[2].title, 'local model · no key to rotate')
assert.equal(drawn(2).find(n => n.key === 'hollow').props.stroke, looks.ollama.colour)
assert.match(rows[0].title, /one limit per key/)
assert.doesNotMatch(rows[1].title, /one limit per key/)

// no provider wears a colour that means something else; two that wish the same one get two; unknown names read well
for (const [name, slot] of Object.values(PROVIDER_LOOK)) assert.ok(name && PROVIDER_PALETTE[slot])
for (const meaning of ['#f59e0b', '#22c55e', '#ef4444']) assert.ok(!PROVIDER_PALETTE.includes(meaning))
const two = providerLooks(['groq:a', 'openai:b', 'my_company-ai:c'])
assert.equal(new Set(Object.values(two).map(l => l.colour)).size, 3)
assert.equal(two['my-company-ai'].name, 'My company ai')
assert.equal(Object.keys(providerLooks(Array.from({ length: 12 }, (_, i) => `p${i}:m`))).length, 12)
assert.deepEqual(providerLooks([]), {})
console.log('ok')
