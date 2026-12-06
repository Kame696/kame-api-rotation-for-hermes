/** 1.9.0.7 (H11) - the panel says what holds the open chat's reply, never another chat's. */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { blockingOf } = panelHelpers

const lock = { kind: 'lock', clear_pool_helps: false, until: 1, text: 'Google is refusing repeated copies of this conversation for a moment - KAME asks again in 35s. Clear pool cannot help.' }
const snap = { blockings: { A: lock } }

assert.equal(blockingOf(snap, 'A').kind, 'lock')
assert.equal(blockingOf(snap, 'B'), null, 'another chat: nothing')
assert.equal(blockingOf(snap, null), null, 'a host that cannot say which chat is open: nothing')
assert.equal(blockingOf({}, 'A'), null, 'an older plugin without blockings: nothing')
assert.equal(blockingOf({ blockings: { A: { kind: 'lock', text: '' } } }, 'A'), null, 'no text: nothing')
console.log('ok')
