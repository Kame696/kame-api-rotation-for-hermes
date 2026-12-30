/**
 * 1.9.1.9 (seen in the owner's Hermes, 2026-12-30 11:12): the Events page said "rested 1s" beside the refusal of an account
 * that Hermes asked itself; 0.8 s is how long the refusal took. Only a key that rests is "rested".
 * Run directly or through `tests/test_1_9_1_9_events_say_what_they_are.py`.
 */
import assert from 'node:assert/strict'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const time = (kind, seconds) => panelHelpers.eventTime({ kind, seconds })

assert.match(time('surfaced', 0.8), /^after /)
assert.match(time('answered', 8), /^in /)
assert.match(time('recovery', 7), /^after /)
assert.match(time('wait', 30), /^for /)
assert.match(time('handover', 90), /^back in /)
for (const kind of ['rotation', 'quarantine', 'denied_model', 'stream_drop']) assert.match(time(kind, 30), /^rested /)
assert.equal(time('surfaced', null), '')
assert.equal(time('rotation', 0), '')
