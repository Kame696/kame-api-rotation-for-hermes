/**
 * 1.9.1.6 (seen in the owner's Hermes, 2026-12-23): the first line of the Overview named the model with Hermes' routing
 * suffix, "Answering with gemini-helium:global". A model's own tag (`llama3:8b`, `:free`) stays.
 * Run directly or through `tests/test_1_9_1_6_now_line.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const NOW = 1_765_000_000
const line = activity =>
  panelHelpers.nowSentences({ activity: { attempt: 1, kind: 'calling', started_at: NOW - 2, ...activity }, installed: true, pools: [], updated_at: NOW }, NOW * 1000).line1

assert.equal(line({ key: 'key:6e98e0', model: 'gemini-helium:global' }), 'Answering with gemini-helium — key 6e98e0 — 2.0 s')
assert.equal(line({ model: 'gemini-helium:global', probe: 'gemini-3.8-flash:global' }), 'Answering with gemini-helium — asking gemini-3.8-flash again beside it — 2.0 s')
assert.equal(line({ model: 'gemini-helium:global', racing: ['gemini-3.8-flash:global'] }), 'gemini-helium is late — gemini-3.8-flash races it — 2.0 s')
assert.equal(line({ model: 'llama3:8b' }), 'Answering with llama3:8b — 2.0 s')
assert.equal(line({ model: 'model-a:free' }), 'Answering with model-a:free — 2.0 s')

// a job of Hermes' own (a compression before the reply) is not an answer (test_1_9_1_6_title_job_line.py)
assert.equal(line({ background: true, model: 'gemini-3.5-flash-lite:global' }), 'Background job on gemini-3.5-flash-lite — 2.0 s')

// 1.9.1.9 (seen in the owner's Hermes, 2026-12-30 08:07): a stand-in's line kept the suffix the activities had lost
const stoodIn = reply => panelHelpers.nowSentences({ installed: true, pools: [], replies: [{ at: NOW - 9, total_s: 7.4, ...reply }], updated_at: NOW }, NOW * 1000).line1
assert.equal(stoodIn({ for: 'gemini-4-neon:global', model: 'gemini-3.5-flash-lite:global' }), 'gemini-3.5-flash-lite answered for gemini-4-neon — 7.4 s.')
assert.equal(stoodIn({ for: 'claude-sonnet-5', model: 'llama3:8b' }), 'llama3:8b answered for claude-sonnet-5 — 7.4 s.')

// the "Right now" card further down says the same names
const card = activity => panelHelpers.RightNow({ snap: { activity: { attempt: 1, healthy: 3, keys: 4, ...activity } } }).props.children
assert.equal(card({ kind: 'calling', model: 'gemini-helium:global' }), 'Calling gemini-helium, with 3 of 4 keys ready.')
assert.equal(card({ attempt: 2, kind: 'calling', model: 'gemini-helium:global' }), 'Rotated. Attempt 2 on gemini-helium, with 3 of 4 keys still ready.')
assert.match(card({ kind: 'recovered', model: 'gemini-helium:global', waited_s: 5 }), /on gemini-helium\.$/)
// seen in the owner's Hermes, 2026-12-23 09:26: helium was asked beside 3.6-flash, every model of the list marked busy (three
// of them not called since Hermes started, so with no pool). The page said "Nothing is ready right now" and "No model
// can answer right now - API Rotation waits for the first key to come back", with 12 of 14 keys free.
const at = NOW * 1000
const pool = id => ({ healthy: 12, identity: `gemini:${id}:global`, key_states: Array.from({ length: 14 }, (_, i) => [`key:${i}`, 'r', null, '']), keys: 14 })
const storm = activity => ({
  activity,
  fallback: {
    entries: ['gemini-helium', 'gemini-4-hydrogen', 'gemini-3.8-flash'].map((id, i) => ({ busy_kind: 'busy', busy_until: NOW + 22, identity: `gemini:${id}`, marked: true, probe_at: NOW + 22, role: i ? 'fallback' : 'primary' })),
    state: 'on'
  },
  installed: true,
  pools: [pool('gemini-helium'), pool('gemini-4-hydrogen')],
  updated_at: NOW
})
const said = activity => panelHelpers.nowSentences(storm(activity && { attempt: 2, started_at: NOW - 3, ...activity }), at)
const beside = said({ kind: 'beside', main: 'gemini-3.6-flash:global', model: 'gemini-helium:global' })
assert.equal(beside.line1, 'Asking gemini-helium beside gemini-3.6-flash — 3.0 s')
assert.match(beside.line2, /^Every model is busy — API Rotation keeps asking/)
assert.equal(said({ kind: 'overloaded', main: 'gemini-helium:global', model: 'gemini-3.6-flash:global' }).line1, 'gemini-helium is overloaded - gemini-3.6-flash is answering — 3.0 s')
assert.equal(said({ kind: 'slower', main: 'gemini-helium:global', model: 'gemini-3.6-flash:global' }).line1, 'gemini-helium is slower than gemini-3.6-flash right now - gemini-3.6-flash is answering — 3.0 s')
assert.equal(said({ kind: 'out_of_day', model: 'gemini-helium:global', next: 'gemini-3.6-flash:global' }).line1, "gemini-helium is out of today's quota - gemini-3.6-flash is answering — 3.0 s")
assert.match(said({ eta_s: 9, kind: 'locked', model: 'gemini-helium:global' }).line1, /^Waiting: Google is refusing repeated copies of this conversation - asking again in 9s — 3\.0 s$/)
assert.equal(said(null).line1, 'Nothing is ready right now — see the models below.')
// a key that rests is not a busy model: the other sentence stays
const resting = storm(null)
resting.fallback.entries = resting.fallback.entries.slice(0, 2).map(e => ({ identity: e.identity, role: e.role }))
resting.pools.forEach(p => { p.healthy = 0; p.key_states = p.key_states.map(r => [r[0], 'w', NOW + 30, '']) })
assert.match(panelHelpers.nowSentences(resting, at).line2, /^No model can answer right now — API Rotation waits for the first key/)
// 1.9.1.9 (seen in the owner's Hermes, 2026-12-30 11:24): the chat's account had just answered and the first line of the menu
// said "gemini-3.5-flash-lite is slow to start - your next model answers meanwhile": the last of the list, a background
// job's. Only a model the reply has to pass over is worth that sentence; the others have it on their own row.
const list = busy => ({ ...storm(null), fallback: { entries: ['gemini-helium', 'gemini-4-hydrogen'].map((id, i) => ({ identity: `gemini:${id}`, role: i ? 'fallback' : 'primary',
  ...(id === busy ? { busy_kind: 'slow', busy_until: NOW + 90, marked: true, probe_at: NOW + 90 } : {}) })), state: 'on' } })
assert.equal(panelHelpers.nowSentences(list('gemini-4-hydrogen'), at).line2, 'Nothing wrong.')
assert.match(panelHelpers.nowSentences(list('gemini-4-hydrogen'), at).line1, /^Ready — your next reply goes to gemini-helium/)
assert.match(panelHelpers.nowSentences(list('gemini-helium'), at).line2, /^gemini-helium is slow to start .* — your next model answers meanwhile\.$/)
// 1.9.1.9 (seen in the owner's Hermes, 2026-12-30 12:38): Hermes had just opened. Only the two models of the last storm had a
// pool, so the menu said "No model can answer right now" above a main with 14 of its 14 keys ready. A model not asked since
// the start is ready when its provider's keys are, and the first of the list leads, not the first with a pool.
const opened = (poolOnly, marked, providers = [{ keys: 14, provider: 'gemini' }]) => ({ ...storm(null), credentials: { providers },
  fallback: { entries: ['gemini-helium', 'gemini-4-hydrogen', 'gemini-3.6-flash', 'gemini-3.5-flash-lite'].map((id, i) => ({ identity: `gemini:${id}`,
    role: i ? 'fallback' : 'primary', ...(marked.includes(id) ? { marked: true } : {}) })), state: 'on' }, pools: poolOnly.map(pool) })
const fresh = panelHelpers.nowSentences(opened(['gemini-3.6-flash'], ['gemini-3.6-flash']), at)
assert.equal(fresh.line1, 'Ready — your next reply goes to gemini-helium (14 of 14 keys ready).')
assert.equal(fresh.line2, 'Nothing wrong.')
assert.match(panelHelpers.nowSentences(opened(['gemini-3.5-flash-lite'], []), at).line1, /goes to gemini-helium \(14 of 14/)
assert.match(panelHelpers.nowSentences(opened(['gemini-3.6-flash'], ['gemini-3.6-flash', 'gemini-helium']), at).line1, /goes to gemini-4-hydrogen /)
// no key ready, or none known: still not a model that can answer; and nothing asked at all reads as before
assert.match(panelHelpers.nowSentences(opened(['gemini-3.6-flash'], ['gemini-3.6-flash'], [{ benched: 14, keys: 14, provider: 'gemini' }]), at).line2, /^No model can answer right now/)
assert.match(panelHelpers.nowSentences(opened(['gemini-3.6-flash'], ['gemini-3.6-flash'], []), at).line2, /^No model can answer right now/)
assert.match(panelHelpers.nowSentences(opened([], []), at).line1, /^Ready — nothing has been asked yet/)
// the same start with every unmarked model held busy by the ledger on disk, its wait over: the reply asks the main first
// (the core's `next_lead`), not the one in reserve; and their rows say why instead of "14 of 14 ready"
const night = opened(['gemini-3.6-flash'], ['gemini-helium', 'gemini-4-hydrogen', 'gemini-3.6-flash'])
const tired = { ...night, lanes: { reserve: ['gemini:gemini-3.5-flash-lite'] } }
assert.match(panelHelpers.nowSentences(tired, at).line1, /goes to gemini-helium /)
assert.match(panelHelpers.nowSentences(night, at).line1, /goes to gemini-3\.5-flash-lite /, 'with nothing in reserve the free one leads, as before')
const waiting = { ...tired, fallback: { ...tired.fallback, entries: tired.fallback.entries.map(e => (e.marked ? { ...e, busy_until: NOW + 20 } : e)) } }
assert.match(panelHelpers.nowSentences(waiting, at).line1, /goes to gemini-3\.5-flash-lite /, 'all of them refuse now: the reserve is asked at once')
const row = entry => panelHelpers.chipRowStatus({ entry, identity: 'gemini:gemini-helium' }, tired, at).text
assert.match(row({ marked: true }), /^overloaded earlier/)
assert.match(row({ busy_until: NOW + 20 }), /^overloaded \(the provider said so\)/)
assert.equal(row({}), '14 of 14 ready')
assert.match(row({ account: true, marked: true }), /^your account/)

// 1.9.1.9 (seen in the owner's Hermes, 2026-12-30 13:48): the Events tally of a fresh list read "in the last just now"
assert.deepEqual(['', 'just now', 'a minute ago', '4m ago', '3h ago'].map(panelHelpers.tallyLabel),
  ['recorded', 'in the last minute', 'in the last minute', 'in the last 4m', 'in the last 3h'])
console.log('ok')
