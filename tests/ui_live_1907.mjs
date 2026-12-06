/**
 * 1.9.0.7 (H13) - the live line names the model answering and why it moved.
 *
 * Every `live_1907` row of `fixtures/live_words_1831.json` (byte-identical in the Agent Zero port) goes through the
 * page's own `liveLineText` with no running time. Run by `tests/test_1_9_0_7_live_line.py` (skipped without node).
 */
import assert from 'node:assert/strict'

import { loadPlugin, readFixture } from './ui_harness.mjs'

const { panelHelpers } = await loadPlugin()
const { liveLineText } = panelHelpers
const table = readFixture()

assert.equal(table.live_1907.length, 5)
for (const row of table.live_1907) {
  assert.equal(liveLineText(row.activity, row.activity.eta_s ?? null, null), row.line, `${row.kind}`)
  assert.ok(!row.line.includes('did not answer in time'))
}
console.log('ok')
