/**
 * 1.9.1.8 block A (the owner, 2026-12-27): with another model picked in the chat, the mini menu, its switch and "next reply"
 * went on naming the settings' main; with a Codex account they named a model of the list. Run by test_1_9_1_8_chats.py.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers: P } = await loadPlugin()
const NOW = 1_797_000_000
const keys = n => Array.from({ length: n }, (_, i) => [`k${i}`, 'r', null])
const H = 'gemini:gemini-4-hydrogen'
const LITE = 'gemini:gemini-3.6-flash'
const CODEX = 'openai-codex:gpt-6.1-sol'
const snap = {
  chats: { models: { s1: LITE, s2: CODEX }, rows: { [CODEX]: { account: true, identity: CODEX, role: 'primary' } } },
  credentials: { providers: [{ benched: 0, keys: 14, provider: 'gemini' }] },
  fallback: { entries: [{ identity: H, role: 'primary' }, { identity: 'gemini:gemini-3.8-flash', role: 'fallback' }], state: 'on' },
  installed: true,
  lanes: { main: [{ model: 'gemini-3.8-flash', provider: 'gemini' }], no_fallback: [], presets: [{ active: true, fallbacks: [], model: { model: 'gemini-4-hydrogen', provider: 'gemini' }, name: 'Mine' }], secondary: [] },
  next_model: H,
  pools: [H, LITE, 'gemini:gemini-3.8-flash'].map(id => ({ identity: `${id}:global`, key_states: keys(14), keys: 14 })),
  totals: { keys: 14, physical_keys: 14, physical_ready: 14, ready: 14 },
  updated_at: NOW,
  version: '1.9.1.8'
}
const menu = s => P.chipMenuModel(s, NOW * 1000)
const names = s => menu(s).rows.map(r => r.name)

// -- which model the chat on screen runs on --------------------------------------------------------------------------------
assert.equal(P.chatModelOf(snap, { stored: 's1' }), LITE, 'what KAME saw this chat ask')
assert.equal(P.chatModelOf(snap, { runtime: 'r1', stored: 's1', told: { r1: 'gemini:gemini-3.8-flash' } }), 'gemini:gemini-3.8-flash', 'a pick made since then')
assert.equal(P.chatModelOf(snap, { runtime: 'r1', stored: 's1', told: { r1: 'google:gemini-3.6-flash' } }), LITE, "the same model: KAME's own name for it")
assert.equal(P.chatModelOf(snap, { stored: 'other' }), '', 'a chat nobody spoke of: the main')
assert.equal(P.chatModelOf(snap, { picked: 'gemini-3.6-flash' }), LITE, 'a chat not begun: the model of the composer')
assert.equal(P.chatModelOf(snap, { picked: 'gemini-3.6-flash', stored: 'other' }), LITE, "Hermes' button always wins (the owner, 2026-12-29)")
assert.equal(P.chatModelOf(snap, { picked: 'never-seen' }), ':never-seen', 'a model of no list here is still the one of the chat')
assert.equal(P.chatModelOf(null, {}), '')

// -- a chat on the main model: the very same snapshot -----------------------------------------------------------------------
assert.equal(P.forChat(snap, ''), snap)
assert.equal(P.forChat(snap, H), snap)
assert.equal(P.forChat(null, CODEX), null)

// -- another model picked in the chat ---------------------------------------------------------------------------------------
const lite = P.forChat(snap, LITE)
assert.deepEqual(names(lite), ['gemini-3.6-flash', 'gemini-4-hydrogen', 'gemini-3.8-flash'], "the chat's model, the main, the list")
assert.equal(menu(lite).sentence, 'Ready, next reply: gemini-3.6-flash')
assert.equal(menu(lite).head, LITE, 'the switch acts on the model of the chat')
assert.equal(menu(lite).fallbackOn, true)
assert.equal(menu(P.forChat({ ...snap, lanes: { ...snap.lanes, no_fallback: [LITE] } }, LITE)).fallbackOn, false)
assert.equal(menu(P.forChat({ ...snap, lanes: { ...snap.lanes, no_fallback: [H] } }, LITE)).fallbackOn, true, "the main's own switch is not this chat's")
assert.equal(P.pillLabel(lite, 'gemini-3.6-flash'), 'gemini-3.6-flash →2')
assert.deepEqual(P.menuBadge(lite, { model: 'gemini-3.6-flash', provider: 'gemini' }), { badge: 'fallback →2' })
assert.deepEqual(P.chipLanesModel(lite).rows[0].chain, [LITE, H, 'gemini:gemini-3.8-flash'])
assert.equal(P.presetRowsOf(lite)[0].state, 'fallbacks in use', 'a chat on another model is not on the preset (the owner, 2026-12-29)')
assert.deepEqual(P.currentPresetOf(lite).model, { model: 'gemini-4-hydrogen', provider: 'gemini' })
const third = P.forChat(snap, 'gemini:gemini-3.8-flash')
assert.deepEqual(names(third), ['gemini-3.8-flash', 'gemini-4-hydrogen'], 'a model of the list: once')

// -- an account -------------------------------------------------------------------------------------------------------------
for (const s of [P.forChat(snap, CODEX), P.forChat({ ...snap, chats: undefined }, CODEX)]) {
  assert.deepEqual(names(s), ['gpt-6.1-sol', 'gemini-4-hydrogen', 'gemini-3.8-flash'], 'the account, then the main it had, then the list (the owner, 2026-12-30)')
  assert.equal(menu(s).sentence, 'Ready, next reply: gpt-6.1-sol')
  assert.equal(menu(s).rows[0].status, 'your account')
  assert.equal(menu(s).fallbackOn, null, 'no switch KAME could not keep')
}
// where the main it had cannot answer it is not shown: a local one or an account ('', from the backend), another wire ('own')
const mainIs = stands_in => ({ ...snap, fallback: { ...snap.fallback, entries: [{ ...snap.fallback.entries[0], stands_in }, snap.fallback.entries[1]] } })
assert.deepEqual(names(P.forChat(mainIs(''), CODEX)), ['gpt-6.1-sol', 'gemini-3.8-flash'])
assert.deepEqual(names(P.forChat(mainIs('all'), CODEX)), ['gpt-6.1-sol', 'gemini-4-hydrogen', 'gemini-3.8-flash'])
assert.deepEqual(names(P.forChat(mainIs('own'), CODEX)), ['gpt-6.1-sol', 'gemini-3.8-flash'])
assert.deepEqual(names(P.forChat(mainIs('own'), LITE)), ['gemini-3.6-flash', 'gemini-4-hydrogen', 'gemini-3.8-flash'], 'a chat on its own provider')
const bare = { ...snap, fallback: { ...snap.fallback, entries: [snap.fallback.entries[0]] }, lanes: { ...snap.lanes, main: [] } }
for (const id of [CODEX, LITE]) assert.equal(names(P.forChat(bare, id)).length, 1, 'no list: nothing follows the model of the chat')
const own = { ...snap, fallback: { ...snap.fallback, entries: [{ identity: CODEX, role: 'primary' }, snap.fallback.entries[1]] }, next_model: null }
assert.equal(menu(P.forChat(own, '')).sentence, 'Ready, next reply: gpt-6.1-sol', 'an account as the main itself')

// -- Hermes says the model of a chat ------------------------------------------------------------------------------------------
let say = null
const stop = P.watchChatModels({ onEvent: (type, fn) => { assert.equal(type, 'session.info'); say = fn; return () => { say = null } } })
say({ payload: { model: 'Gemini-3.6-flash', provider: 'gemini', stored_session_id: 's9' }, session_id: 'r9', type: 'session.info' })
assert.deepEqual(P.$chatModels.get(), { r9: LITE, s9: LITE })
const before = P.$chatModels.get()
say({ payload: { model: 'gemini-3.6-flash', provider: 'gemini' }, session_id: 'r9' })
say({ payload: { running: false }, session_id: 'r9' })
say(undefined)
assert.equal(P.$chatModels.get(), before, 'nothing new: nothing drawn again')
stop()
assert.equal(say, null)
assert.equal(typeof P.watchChatModels({}), 'function', 'a host without events')

// -- the selector goes back per chat (1.9.1.8, block F 2) ----------------------------------------------------------------------
const DONE = { session_id: 'r1', type: 'message.complete' }
const row = { at: NOW - 1, back_to: { model: 'gemini-4-hydrogen', provider: 'gemini' }, chat: 's1', for: 'gemini-4-hydrogen', model: 'glm-5', switched: true }
const other = { ...row, at: NOW, back_to: { model: 'elsewhere', provider: 'x' }, chat: 's2' }
const plan = (replies, more) => P.pillRestorePlan({ replies }, DONE, 0, NOW, more)
assert.equal(plan([other, row], { stored: 's1' }).value, 'gemini-4-hydrogen --provider gemini --session', "never another chat's reply")
assert.equal(plan([other], { stored: 's1' }), null)
assert.equal(plan([row], { stored: 's1', told: 'zai:glm-5' }).value, 'gemini-4-hydrogen --provider gemini --session')
assert.equal(plan([row], { stored: 's1', told: 'gemini:gemini-3.6-flash' }), null, 'the user picked a third model: it stays')

// -- the "Reserve" mark (block C) -----------------------------------------------------------------------------------------------
const marked = { ...snap, lanes: { ...snap.lanes, reserve: ['gemini:gemini-3.8-flash'] } }
assert.deepEqual(menu(marked).rows.map(r => r.reserve), [false, true])
assert.deepEqual(P.currentPresetOf(marked).reserve, ['gemini:gemini-3.8-flash'])
assert.deepEqual(P.currentPresetOf(snap).reserve, [])
assert.equal(menu(P.forChat(marked, 'gemini:gemini-3.8-flash')).rows[0].reserve, false, 'the model of the chat is never one')

// -- the green halo is of the chat on screen (block F) --------------------------------------------------------------------------
const two = { replies: [{ at: 100, chat: 'telegram', model: 'gemini-3.8-flash' }, { at: 95, chat: 'mine', model: 'gemini-4-hydrogen' }] }
assert.equal(P.justAnswered({ ...two, chat_id: 'mine' }, 'gemini:gemini-3.8-flash', 101000), false)
assert.equal(P.justAnswered({ ...two, chat_id: 'mine' }, 'gemini:gemini-4-hydrogen', 101000), true)
assert.equal(P.justAnswered(two, 'gemini:gemini-3.8-flash', 101000), true, 'no chat known: the newest reply, as before')

// -- the pill follows a preset change (the owner, 2026-12-29: it said \u21926 with a preset of five picked) -------------------------
// Hermes keeps the pill's text until the model changes or the contribution is registered again.
const heard = []
const set = P.$snapshot.set
P.$snapshot.subscribe = fn => (heard.push(fn), () => heard.splice(heard.indexOf(fn), 1))
const show = next => { set(next); [...heard].forEach(fn => fn(next)) }
const registered = []
set(snap)
const unwatch = P.keepLabelsTrue({ registerMany: items => registered.push(items) }, { menuRowArea: 'row', pillArea: 'pill' })
const pill = () => registered.at(-1).find(i => i.id === 'model-pill').data.label({ model: 'gemini-4-hydrogen' })
assert.equal(pill(), 'gemini-4-hydrogen \u21921')
assert.deepEqual(registered[0].map(i => i.area), ['pill', 'row'])
show({ ...snap, updated_at: NOW + 1 })
assert.equal(registered.length, 1, 'nothing it reads changed: Hermes is left alone')
const GLM = { model: 'glm-5', provider: 'zai' }
show({ ...snap, fallback: { ...snap.fallback, entries: [...snap.fallback.entries, { identity: 'zai:glm-5', role: 'fallback' }] }, lanes: { ...snap.lanes, main: [...snap.lanes.main, GLM] } })
assert.equal(registered.length, 2, 'the list changed: registered again, or the pill keeps the old number')
assert.notEqual(registered[1][0].data, registered[0][0].data)
assert.equal(pill(), 'gemini-4-hydrogen \u21922')
show({ ...snap, lanes: { ...snap.lanes, no_fallback: [H] } })
assert.equal(pill(), 'gemini-4-hydrogen \u2298', 'its fallback switched off')
unwatch()
assert.equal(heard.length, 0)
assert.equal(P.keepLabelsTrue({ registerMany: () => assert.fail('a Desktop without the slots') }, {})(), undefined)

console.log('ui_chat_model_1918: ok')
