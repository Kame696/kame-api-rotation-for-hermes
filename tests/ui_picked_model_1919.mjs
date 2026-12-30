/**
 * 1.9.1.9 (the owner, 2026-12-29 21:58): in a new chat Hermes' button had a model of no list here; the mini menu
 * named Helium as the main and the preset "in use", with nothing to click. His rule: the main of the menu is what Hermes'
 * button says, always; in a chat on another model every preset offers "Use", and "Use" moves the open chat too.
 * Run by test_1_9_1_9_picked_model.py.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers: P } = await loadPlugin()
const host = globalThis.__KAME_SDK__.host
const box = value => ({ get: () => value, set: next => { value = next } })
const NOW = 1_798_592_000
const keys = n => Array.from({ length: n }, (_, i) => [`k${i}`, 'r', null])
const g = model => ({ model, provider: 'gemini' })
const HELIUM = 'gemini:gemini-helium'
const LIST = ['gemini-4-hydrogen', 'gemini-3.8-flash', 'gemini-3.5-flash-lite']
const SONNET = 'anthropic/claude-sonnet-5.6'
const preset = (name, active, fallbacks) => ({ active, fallbacks: fallbacks.map(g), model: g('gemini-helium'), modified: false, name, secondary: {} })
const snap = {
  chats: { models: {}, rows: {} },
  credentials: { providers: [{ benched: 0, keys: 14, provider: 'gemini' }] },
  fallback: { entries: [{ identity: HELIUM, role: 'primary' }, ...LIST.map(m => ({ identity: `gemini:${m}`, role: 'fallback' }))], state: 'on' },
  installed: true,
  lanes: { main: LIST.map(g), no_fallback: [], presets: [preset('Gemini', false, LIST.slice(0, 2)), preset('Gemini lite', true, LIST)], secondary: [] },
  next_model: HELIUM,
  pools: [HELIUM, ...LIST.map(m => `gemini:${m}`)].map(id => ({ identity: `${id}:global`, key_states: keys(14), keys: 14 })),
  totals: { keys: 14, physical_keys: 14, physical_ready: 14, ready: 14 },
  updated_at: NOW,
  version: '1.9.1.9'
}
const button = box(SONNET), active = box(null), focused = box(null), stored = box(null)
host.state = { activeSessionId: active, focusedSessionId: focused, focusedStoredSessionId: stored, model: button }
P.$snapshot.set(snap)
const menu = () => P.chipMenuModel(P.chatSnapNow(), NOW * 1000)
const names = () => menu().rows.map(r => r.name)
const states = () => P.presetRowsOf(P.chatSnapNow()).map(r => r.state)

// -- his case: a new chat, a model KAME never met ------------------------------------------------------------------------------
assert.equal(names()[0], SONNET, "the main of the menu is the button's model, not the settings'")
assert.match(menu().sentence, /claude-sonnet-5\.6/)
assert.deepEqual(states(), ['', 'fallbacks in use'], 'no preset is in use beside another main: each offers "Use"')
assert.equal(P.chipLanesModel(P.chatSnapNow()).preset, '', "the chip does not carry a preset's name then")

// -- Hermes' own list says whose it is, asked once --------------------------------------------------------------------------------
const asks = []
const heard = []
const watched = { ...button, subscribe: fn => (heard.push(fn), fn(), () => heard.splice(heard.indexOf(fn), 1)) }
let catalog = [{ auth_type: 'oauth_device_code', authenticated: true, models: ['Anthropic/Claude-Sonnet-5.6'], slug: 'nous' }, { authenticated: true, models: ['gemini-helium'], slug: 'gemini' }]
const door = { request: async (method, params) => (asks.push([method, params]), { providers: catalog }), state: { model: watched } }
const stop = P.watchPickedRoute(door)
await new Promise(done => setTimeout(done, 5))
heard.forEach(fn => fn())
assert.deepEqual(asks, [['model.options', {}]])
assert.equal(menu().head, `nous:${SONNET}`)
assert.deepEqual(names(), [SONNET, 'gemini-helium', ...LIST], 'an account: the main it had is its first fallback (the owner, 2026-12-30)')
assert.equal(menu().rows[0].status, 'your account')
assert.equal(menu().fallbackOn, null, 'no switch KAME could not keep')
assert.deepEqual(states(), ['', 'fallbacks in use'])
stop()
assert.equal(heard.length, 0)
P.$pickedRoutes.set({})
catalog = [...catalog, { authenticated: true, models: [SONNET], slug: 'openrouter' }]
P.watchPickedRoute(door)
await new Promise(done => setTimeout(done, 5))
assert.deepEqual(P.$pickedRoutes.get(), {}, 'two providers have it: only the name is certain')
assert.equal(names()[0], SONNET)
P.watchPickedRoute({ request: async () => { throw new Error('no') }, state: { model: watched } })
assert.equal(typeof P.watchPickedRoute({}), 'function', 'a host without the door')

// -- every kind of chat: the button wins -------------------------------------------------------------------------------------------
const cases = [
  ['the main itself', 'gemini-helium', null, null, HELIUM, ['', 'in use']],
  ['a model of the list', 'gemini-3.8-flash', null, null, 'gemini:gemini-3.8-flash', ['', 'fallbacks in use']],
  ['an open chat KAME knows nothing of', SONNET, 'r1', 's1', `:${SONNET}`, ['', 'fallbacks in use']],
  ['the button not painted yet', '', 'r1', 's1', HELIUM, ['', 'in use']]
]
for (const [what, model, run, saved, head, want] of cases) {
  button.set(model); active.set(run); focused.set(run); stored.set(saved)
  assert.equal(menu().head, head, what)
  assert.deepEqual(states(), want, what)
}
P.$chatModels.set({ r1: `nous:${SONNET}` })
button.set(SONNET)
assert.equal(menu().head, `nous:${SONNET}`, 'an open chat: Hermes said its provider')
button.set('gemini-helium')
assert.equal(menu().head, HELIUM, 'changed on the button a moment ago: the older word does not win')
focused.set('r2'); stored.set('s2'); button.set(SONNET)
assert.equal(menu().head, HELIUM, "a chat opened beside it is not on the main chat's button")

// -- "Use" moves the open chat too ---------------------------------------------------------------------------------------------------
const main = g('gemini-helium')
const calls = []
const kept = new Map([['hermes.desktop.composer.model', SONNET], ['hermes.desktop.composer.provider', 'nous'], ['hermes.desktop.composer.model-source', 'manual'],
  ['hermes.desktop.composer.model.registry.local.work', 'glm-5'], ['hermes.desktop.composer.model-source.registry.local.work', 'manual']])
const store = { getItem: k => kept.get(k) ?? null, key: i => [...kept.keys()][i], get length() { return kept.size }, setItem: (k, v) => kept.set(k, v) }
const move = (run, saved, model) => P.moveChatTo({
  composer: { getDraft: async () => 'half a question', setDraft: async (id, text) => calls.push(['draft', id, text]) },
  newChat: async () => calls.push(['new chat', kept.get('hermes.desktop.composer.model')]),
  request: async (method, params) => calls.push([method, params]),
  state: { activeSessionId: box(run), focusedSessionId: box(run), focusedStoredSessionId: box(saved), model: box(model) }
}, main, store)
await move('r1', 's1', SONNET)
assert.deepEqual(calls.splice(0), [['config.set', { key: 'model', session_id: 'r1', value: 'gemini-helium --provider gemini --session' }]], 'a chat begun: for it alone')
await move('r1', 's1', 'gemini-helium')
assert.deepEqual(calls.splice(0), [], 'already on it')
await move(null, 's1', SONNET)
assert.deepEqual(calls.splice(0), [], 'a chat still opening is left alone')
await move(null, null, SONNET)
assert.deepEqual(calls.splice(0), [['new chat', 'gemini-helium'], ['draft', 'new', 'half a question']], 'a new chat: opened once more, its text kept')
assert.equal(kept.get('hermes.desktop.composer.provider'), 'gemini')
assert.equal(kept.get('hermes.desktop.composer.model-source'), 'default')
assert.equal(kept.get('hermes.desktop.composer.model.registry.local.work'), 'glm-5', "another profile's pick is not touched")
console.log('ui_picked_model_1919: ok')
