/**
 * 1.9.1.4 (owner, 2026-12-17): on the mini menu's Auxiliary switch, "Last replies" lists the background jobs' own
 * answers (the model, the model it stood in for, the task, its time); on Main, the conversation's, as before. Run
 * directly or through `tests/test_1_9_1_4_aux_replies.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { chipMenuModel, menuReplies } = panelHelpers

const NOW = 1_765_000_000
const keys = n => Array.from({ length: n }, (_, i) => [`k${i}`, 'r', null])
const snap = {
  fallback: { entries: [{ identity: 'gemini:gemini-4-hydrogen', role: 'primary' }], state: 'on' },
  installed: true,
  lanes: {
    head: 'gemini:gemini-4-hydrogen', main: [], no_fallback: [], presets: [],
    secondary: [{ task: 'title_generation', model: 'gemini:gemini-3.5-flash-lite', list: [] }]
  },
  pools: [{ identity: 'gemini:gemini-4-hydrogen:global', key_states: keys(4), keys: 4 }],
  replies: [{ at: NOW - 5, model: 'gemini-4-hydrogen', for: '', first_s: 1.2, total_s: 6.4 }],
  aux_replies: [
    { at: NOW - 2, model: 'gemini-3.5-flash', for: 'gemini-3.5-flash-lite', first_s: null, total_s: 2.1, task: 'title_generation' },
    { at: NOW - 9, model: 'gemini-3.5-flash-lite', for: '', first_s: null, total_s: null, failed: true,
      reason: 'the provider answered 503', task: 'compression' }
  ],
  totals: { keys: 4, ready: 4 },
  updated_at: NOW,
  version: '1.9.1.4'
}

const main = chipMenuModel(snap, NOW * 1000, 'main')
assert.equal(main.replies.length, 1)
assert.equal(main.replies[0].model, 'gemini-4-hydrogen')
assert.equal(main.replies[0].job, '')
assert.match(main.keysLine, /last reply 0 · 6\.4 s/)

const aux = chipMenuModel(snap, NOW * 1000, 'aux')
assert.equal(aux.replies.length, 2)
assert.equal(aux.replies[0].model, 'gemini-3.5-flash')
assert.equal(aux.replies[0].forName, 'gemini-3.5-flash-lite')
assert.ok(aux.replies[0].job.length > 0, 'the task is named')
assert.equal(aux.replies[0].times, '2.1 s')
assert.equal(aux.replies[1].failed, true)
assert.equal(aux.replies[1].times, 'the provider answered 503')
// the keys line names the job's last model, never a number on the chat's list
assert.match(aux.keysLine, /last reply gemini-3\.5-flash · 2\.1 s/)

// an older backend without the field: an empty list, nothing borrowed from the chat
const older = { ...snap }
delete older.aux_replies
assert.deepEqual(chipMenuModel(older, NOW * 1000, 'aux').replies, [])
assert.deepEqual(menuReplies(older), menuReplies(older, 'main'))

console.log('ui_mini_menu_1914: ok')
