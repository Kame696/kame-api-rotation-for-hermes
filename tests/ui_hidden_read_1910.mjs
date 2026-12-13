/**
 * 1.9.1.0 defect C (owner point 112, 2026-12-13): "Turn on API Rotation in Capabilities -> Plugins..." showed in his
 * window while KAME was on. The Desktop read `/state` only while the window was shown; the backend stamps each read
 * (dashboard/plugin_api.py `_stamp_read`) and posts that notice when the stamp is older than DESKTOP_READ_FRESH_S
 * (600 s, chat_line.py). A window hidden for 10 minutes therefore read as "plugin off".
 *
 * Now a hidden window still reads every HIDDEN_READ_MS, well inside the 600 s. Run directly or through
 * `tests/test_1_9_1_0_hidden_read.py`.
 */
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { loadPlugin } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { readsNow, HIDDEN_READ_MS } = panelHelpers
assert.equal(typeof readsNow, 'function', 'the read rule is exported for this check')

const here = path.dirname(fileURLToPath(import.meta.url))
const chatLine = fs.readFileSync(path.join(here, '..', 'hermes-kame-api-rotation', 'chat_line.py'), 'utf8')
const fresh = Number(/DESKTOP_READ_FRESH_S = ([\d.]+)/.exec(chatLine)[1]) * 1000
assert.ok(HIDDEN_READ_MS * 2 <= fresh, `a hidden window reads at least twice inside the backend's ${fresh} ms`)

const T = 1_765_000_000_000
assert.equal(readsNow(true, T - 1, T), true, 'a shown window reads on every tick')
assert.equal(readsNow(false, 0, T), true, 'a hidden window that never read reads at once')
assert.equal(readsNow(false, T - 5000, T), false, 'a hidden window does not read on every tick')
assert.equal(readsNow(false, T - HIDDEN_READ_MS, T), true, 'a hidden window reads again after HIDDEN_READ_MS')

console.log('ui_hidden_read_1910: ok')
