/**
 * KAME API Rotation — the Desktop half.
 *
 * The Python plugin knows everything worth knowing about the pool and could,
 * until 1.1.0, say none of it. A plugin slash command returns a string
 * (`hermes_cli/plugins.py`), and Desktop paints that string with
 * `pretty={false}` — so `/kame` is text, and text is the wrong shape for
 * "is my pool healthy right now". This file is the right shape: a status-bar
 * chip that is on screen at all times, and a real page at `/kame` with a row
 * in the sidebar, both built out of the app's own components so they look
 * like Hermes rather than like a plugin's idea of Hermes.
 *
 * HOW THE DATA GETS HERE. The Python half writes a small JSON document to
 * `<hermes home>/plugin-data/hermes-kame-api-rotation/state.json` (see
 * `state.py`) — fingerprints and counts, never key material. This file reads
 * it on a one-second tick through `ctx.rest('/state')`, the SDK's door to the
 * plugin's own backend (`dashboard/plugin_api.py`). Until 1.8.2.0 it used the
 * raw preload bridge (`window.hermesDesktop.readFileText`); the catalog asks
 * plugins to stay on `@hermes/plugin-sdk`, and `ctx.rest` is also
 * profile-scoped, so the panel now reads the profile it is looking at instead
 * of the base home.
 *
 * HOW A SWITCH GETS BACK (1.1.1). The same way, mirrored. This page posts
 * `ctx.rest('/control')`, the route writes `control.json` next to the snapshot,
 * and the Python half applies it on its own heartbeat, then reports the outcome in the
 * next snapshot — see `control.py`. The page never edits configuration itself:
 * it asks, and the process that owns the settings decides. That is why every
 * value here is validated twice, once for a readable message before the write
 * and once for real on the other side.
 *
 * WHY THE COUNTDOWN IS COMPUTED HERE. The snapshot carries `soonest_s` at
 * `updated_at`, not a wall-clock deadline. The Python side publishes when
 * something happens and on a slow heartbeat, so between publishes the number
 * on disk is stale by exactly the snapshot's age — which is why every ETA on
 * screen is `soonest_s - (now - updated_at)`, clamped at zero. A countdown
 * that freezes for twenty seconds and then jumps is the same freeze the whole
 * feature exists to remove.
 *
 * WHERE IT LIVES ON DISK. `<hermes home>/plugins/hermes-kame-api-rotation/desktop/plugin.js`
 * — the unified-package door, since 1.8.1.0. Desktop lists it in Settings >
 * Plugins, off until the user turns it on; how far Desktop trusts a plugin is
 * the app's decision, not this plugin's (NousResearch/hermes-agent#117966).
 * Releases before 1.8.1.0 copied it into `desktop-plugins/` instead.
 *
 * This file is plain ESM. It may import `@hermes/plugin-sdk` and `react` and
 * nothing else — the loader rewrites those two specifiers and rejects the
 * rest.
 */

import {
  atom,
  Button,
  cn,
  ConfirmDialog,
  host,
  Input,
  PALETTE_AREA,
  ROUTES_AREA,
  SIDEBAR_NAV_AREA,
  STATUSBAR_AREAS,
  StatusDot,
  Switch,
  Tip,
  useValue
} from '@hermes/plugin-sdk'
// Read as a namespace, not named, on purpose: a Desktop older than the
// composer slots must still load the rest of this file, and a named import of
// an export the shim lacks fails the whole module at link time.
import * as sdk from '@hermes/plugin-sdk'
import { useEffect, useState } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'

const PLUGIN_ID = 'hermes-kame-api-rotation'
const ROUTE = '/kame'

/** The name in the sidebar, the page heading and the chip's tooltip. One
 *  constant so the three can never drift apart. */
const PRODUCT = 'KAME API Rotation'
/** 1.9.0.3 (C4): what the sentences on screen call the product; PRODUCT stays the title of the page and the plugin. */
const NAME = 'API Rotation'
/** 1.9.0.9 (owner, 2026-12-12): the heading of KAME's page spells the name out. 1.9.1.0 (owner point 114): the
 *  sidebar's menu button says NAME. */
const PAGE_TITLE = 'Key-Aware Management Engine - API Rotation'

/** A small gear (14 px, the line icons' stroke), for the mini menu's way to KAME's page. */
function GearIcon() {
  return h(
    'svg',
    { 'aria-hidden': 'true', fill: 'none', height: 14, stroke: 'currentColor', strokeLinecap: 'round', strokeLinejoin: 'round', strokeWidth: 2, viewBox: '0 0 24 24', width: 14 },
    h('path', {
      d: 'M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z',
      key: 'cog'
    }),
    h('circle', { cx: 12, cy: 12, key: 'hub', r: 3 })
  )
}

/** Schema of `state.json` this UI understands. A document from a newer Python
 *  half is refused with a readable reason rather than half-rendered.
 *
 *  6 (1.6.0.1): the document carries a `processes` section per Hermes sharing
 *  this home. A machine running the Desktop and the gateway has two, they both
 *  load this plugin, and until this schema they overwrote each other's whole
 *  document several times a second — which defeated the byte comparison below
 *  and rebuilt the Settings form under the cursor once a second. */
const SCHEMA = 6

/** Schema of the `control.json` this UI writes. Read by `control.py`, which
 *  refuses a number it does not know rather than guessing. */
const CONTROL_SCHEMA = 1

/** How often the snapshot is re-read, and how often the countdowns move.
 *  One second because that is the resolution of a countdown a person reads;
 *  the read is a few hundred bytes off a local disk. */
const TICK_MS = 1000

/** Older than this and the reading is presented as stale rather than as
 *  truth. The Python half republishes at least every 45s (`_REST_WRITE_S`), so
 *  more than that means the process is gone, wedged, or was never there. */
const STALE_AFTER_S = 75

/** How long a request may go unanswered before the page says so. The backend
 *  looks for one every second, so five is already six chances missed. */
const CONTROL_TIMEOUT_MS = 5000

/** How long a control that has been written keeps its value on screen while
 *  the snapshot catches up. Longer than `CONTROL_TIMEOUT_MS`, on purpose: the
 *  backend acknowledges a request in one document and may publish the new
 *  settings in the next, and a field that let go on the acknowledgement would
 *  show the old number for exactly one frame — which is the flicker this
 *  exists to end. If the value never arrives, the control gives up and shows
 *  the truth, because a page that keeps displaying a setting nothing holds is
 *  worse than one that flickers. */
const SETTLE_GRACE_MS = 8000

/** How many pools the chip shows in full before the rest collapse into `+N`.
 *  Two, because the status bar is shared with every other contribution in the
 *  app and a third pool is exactly where a chip starts pushing its neighbours
 *  off the end of the row. */
const CHIP_POOLS = 2

/** A pool untouched for longer than this is not what the user is doing now,
 *  so it stays off the chip and waits on the page. Ten minutes is long enough
 *  to cover a pause for thought and short enough to drop yesterday's model. */
const CHIP_IDLE_AFTER_S = 600

// -- state ------------------------------------------------------------------

/** The parsed document, or null when there is nothing to show. */
/** 1.9.0.9 (seen in his real Hermes 1.0.0, 2026-12-11): the Desktop's stylesheet holds only the utility classes its
 *  own code uses, so a class KAME uses and Hermes does not (an amber, an emerald, a knob's offset) drew nothing: the
 *  mini menu's switch had no track and the ready counts no green. KAME carries the rules for those classes itself,
 *  so a smaller host stylesheet after an update cannot take KAME's colours away. Checked against the installed CSS
 *  with every class-like token of this file; selectors are escaped as Tailwind writes them.
 *  The last rule: the mini menu is drawn inside the composer, where Hermes 1.0.0's portal shell gives every button a
 *  negative `margin-block` (`:root[data-shell=portal] [data-redesigned-composer] :is(...trailing-actions) button`),
 *  which squeezed the menu's switch to 4 px and put the last row under its button (seen in its DevTools). */
const KAME_CSS = `
.bg-\\(--ui-text-primary\\){background-color:var(--ui-text-primary)}
.bg-amber-500{background-color:#f59e0b}
.bg-amber-500\\/5{background-color:rgb(245 158 11/.05)}
.bg-black\\/50{background-color:rgb(0 0 0/.5)}
.bg-emerald-500{background-color:#10b981}
.border-\\(--ui-border-secondary\\){border-color:var(--ui-border-secondary)}
.border-\\(--ui-text-primary\\){border-color:var(--ui-text-primary)}
.border-amber-500\\/40{border-color:rgb(245 158 11/.4)}
.border-amber-500\\/50{border-color:rgb(245 158 11/.5)}
.border-destructive\\/50{border-color:color-mix(in oklab,var(--dt-destructive,#ef4444) 50%,transparent)}
.border-destructive\\/60{border-color:color-mix(in oklab,var(--dt-destructive,#ef4444) 60%,transparent)}
.border-emerald-500\\/40{border-color:rgb(16 185 129/.4)}
.decoration-dotted{text-decoration-style:dotted}
.gap-x-6{column-gap:1.5rem}
.grid-cols-\\[8rem_1fr_6rem_5rem\\]{grid-template-columns:8rem 1fr 6rem 5rem}
.hover\\:bg-\\(--ui-bg-quinary\\)\\/40:hover{background-color:color-mix(in oklab,var(--ui-bg-quinary) 40%,transparent)}
.hover\\:bg-\\(--ui-bg-quinary\\)\\/50:hover{background-color:color-mix(in oklab,var(--ui-bg-quinary) 50%,transparent)}
.left-0\\.5{left:.125rem}
.left-3\\.5{left:.875rem}
.max-w-\\[12rem\\]{max-width:12rem}
.max-w-\\[14rem\\]{max-width:14rem}
.ml-4{margin-left:1rem}
@keyframes kame-pulse{50%{opacity:.5}}
@media (prefers-reduced-motion:no-preference){.motion-safe\\:animate-pulse{animation:kame-pulse 2s cubic-bezier(.4,0,.6,1) infinite}}
.shadow-xl{box-shadow:0 20px 25px -5px rgb(0 0 0/.25),0 8px 10px -6px rgb(0 0 0/.2)}
.size-20{width:5rem;height:5rem}
.size-28{width:7rem;height:7rem}
.text-\\(--ui-bg-elevated\\){color:var(--ui-bg-elevated)}
.text-amber-500{color:#f59e0b}
.text-emerald-500{color:#10b981}
.w-6{width:1.5rem}
.kame-chip-menu button{margin-block:0!important}
.kame-chip-menu button.mt-3{margin-top:.75rem!important}
`

/** Puts KAME_CSS in the page once (the renderer only; the node checks have no document). */
function ensureKameCss() {
  const doc = globalThis.document
  if (!doc?.head || doc.getElementById('kame-api-rotation-css')) return
  const style = doc.createElement('style')
  style.id = 'kame-api-rotation-css'
  style.textContent = KAME_CSS
  doc.head.appendChild(style)
}

ensureKameCss()

const $snapshot = atom(null)

/** Why there is nothing to show. Empty while the snapshot is readable. */
const $problem = atom('')

/** A one-second clock, so countdowns move between snapshot reads. */
const $now = atom(Date.now())

/** The request waiting for the backend to pick it up, or null. */
const $pending = atom(null)

/** What became of the last request: `{ ok, detail }`, or null. */
const $notice = atom(null)

/** Which page of the panel is showing. */
const $tab = atom('overview')

/** The failure whose raw payload is open in the inspector, or null.
 *
 *  Module-level rather than component state on purpose: the overlay is drawn
 *  once at the page root, so it is not clipped by the scroll container the
 *  event list lives in, and it survives the list re-rendering under it when a
 *  new snapshot lands mid-read. */
const $inspect = atom(null)

/** Whether the Settings page shows the settings a first-time reader can skip
 *  (1.8.2.7). Module-level so it survives switching tabs. */
const $advanced = atom(false)

/** 1.9.1.6 (owner point 278): "+ Create a preset" was clicked in a menu; the Fallback tab puts the cursor in the name. */
const $newPreset = atom(false)

// -- helpers ----------------------------------------------------------------

/**
 * `jsx`/`jsxs` with a children-shaped call signature.
 *
 * Hand-written runtime JSX is easy to get subtly wrong — `jsx` for one child,
 * `jsxs` for several, and `key` as the third argument rather than a prop.
 * Wrapping it once means the rest of this file reads like markup.
 */
function h(type, props, ...rest) {
  const children = rest.flat().filter(child => child !== null && child !== undefined && child !== false)
  const { key, ...attrs } = props ?? {}

  if (children.length === 0) {
    return jsx(type, attrs, key)
  }

  if (children.length === 1) {
    return jsx(type, { ...attrs, children: children[0] }, key)
  }

  return jsxs(type, { ...attrs, children }, key)
}

/** `1h 02m`, `4m 12s`, `38s`. Matches the Python side's `format_duration`, so
 *  the chip and `/kame` never disagree about the same number. */
function duration(seconds) {
  const total = Math.max(0, Math.round(seconds ?? 0))

  if (total < 60) {
    return `${total}s`
  }

  const minutes = Math.floor(total / 60)

  if (minutes < 60) {
    return `${minutes}m ${String(total % 60).padStart(2, '0')}s`
  }

  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}m`
}

/** Seconds since the snapshot was written, from the app's own clock. */
function ageSeconds(snap, now) {
  if (!snap?.updated_at) {
    return Number.POSITIVE_INFINITY
  }

  return Math.max(0, now / 1000 - snap.updated_at)
}

/**
 * The live countdown to the first key coming back, or null when a key is
 * usable now.
 *
 * `value` is what the Python half measured at `updated_at`; the age is
 * subtracted here so the number on screen is the number right now.
 */
function countdown(value, snap, now) {
  if (value === null || value === undefined) {
    return null
  }

  return Math.max(0, value - ageSeconds(snap, now))
}

/**
 * How many keys the whole install has had refused as credentials.
 *
 * Mirrors `carousel.REFUSALS_BEFORE_RETIRING`, so the banner can say how many
 * more refusals a key has before it leaves rotation. Checked by a test rather
 * than trusted, because a number repeated in two languages drifts.
 */
const REFUSALS_BEFORE_RETIRING = 3

function invalidCount(snap) {
  return (snap?.pools ?? []).reduce((total, pool) => total + (pool.invalid ?? 0), 0)
}

/** Of those, the ones KAME has stopped offering altogether. */
function retiredCount(snap) {
  return (snap?.pools ?? []).reduce((total, pool) => total + (pool.retired ?? 0), 0)
}

/**
 * "1 key has" / "2 keys have".
 *
 * The rest of this file writes `key(s)`, which is fine in a tally line nobody
 * reads twice. These two banners are the most-read sentences on the panel and
 * are about somebody's own broken credential, so they get written properly.
 */
function count(n, one, many, verbOne = '', verbMany = '') {
  return `${n} ${n === 1 ? one : many}${verbOne ? ' ' + (n === 1 ? verbOne : verbMany) : ''}`
}

function toneFor(snap, now) {
  if (!snap || ageSeconds(snap, now) > STALE_AFTER_S) {
    return 'muted'
  }

  if (!snap.installed) {
    return 'muted'
  }

  const totals = snap.totals ?? {}

  // 1.8.4.0 (U3): a dot only means something when there is something. At 0 of 0 keys there is
  // nothing to be well or unwell, so it is the neutral grey, never a live colour.
  if (!(totals.physical_keys ?? totals.keys)) {
    return 'muted'
  }

  if (!totals.healthy) {
    return 'bad'
  }

  // An invalid key is not a resting key: no amount of waiting repairs it, so
  // it colours the chip even when the pool is otherwise serving.
  return totals.healthy < totals.keys || invalidCount(snap) ? 'warn' : 'good'
}

/**
 * The pools worth putting on a status bar, most relevant first.
 *
 * The pool being called right now leads, because that is the one the user is
 * waiting on. Everything else follows by how recently it was used, and a pool
 * nothing has touched in ten minutes is left off entirely — a chip showing
 * yesterday's model beside today's is a chip nobody can read at a glance.
 */
function chipPools(snap) {
  const pools = (snap?.pools ?? []).filter(pool => pool.keys > 0 && pool.idle_for_s !== null && pool.idle_for_s !== undefined)
  const current = snap?.activity?.identity ?? ''

  return pools
    .filter(pool => pool.identity === current || pool.idle_for_s <= CHIP_IDLE_AFTER_S)
    .sort((left, right) => {
      if (left.identity === current) {
        return -1
      }

      if (right.identity === current) {
        return 1
      }

      return (left.idle_for_s ?? 0) - (right.idle_for_s ?? 0)
    })
}

/** `default` / `environment` / `config`, said the way a person would. */
function sourceLabel(source) {
  if (source === 'environment') {
    return 'set in the environment'
  }

  if (source === 'config') {
    return 'set in config.yaml'
  }

  return 'default'
}

/**
 * The same rules `settings.parse` applies, so a bad number is refused before
 * it is written rather than three seconds later in a status line.
 *
 * Deliberately a copy and not a guess: every bound here arrives in the
 * snapshot from the Python side (`settings.describe`), so this validates
 * against what that release actually allows rather than against what this file
 * was written believing.
 */
function validateNumber(setting, raw) {
  const text = String(raw ?? '').trim()

  if (!text) {
    return `Enter a number of ${setting.units || 'seconds'}.`
  }

  const value = Number(text)

  if (!Number.isFinite(value)) {
    return `${setting.title} takes a number of ${setting.units || 'seconds'}; "${text}" is not one.`
  }

  if (setting.min !== null && setting.max !== null && (value < setting.min || value > setting.max)) {
    return `Accepts ${setting.min} to ${setting.max}.`
  }

  if (setting.step === 1 && !Number.isInteger(value)) {
    return 'This one counts whole things, so it takes a whole number.'
  }

  if (setting.off_or_at_least && value > 0 && value < setting.off_or_at_least) {
    return `Either 0 (off) or at least ${setting.off_or_at_least} — anything shorter fires while a healthy provider is still connecting.`
  }

  return ''
}

// -- the reader -------------------------------------------------------------

/**
 * The plugin's own backend door, `ctx.rest`, captured at `register`.
 *
 * Routes live in `dashboard/plugin_api.py` (`/state`, `/control`). They are
 * mounted only when the plugin is in `plugins.enabled` and the backend has
 * restarted since it was installed, so a missing route is reported as that,
 * not as an error.
 */
let rest = null

/** 1.8.2.7: Hermes' OS door (`ctx.os`), for opening the project's links in
 *  the system browser. `null` on a Desktop that has none. */
let os = null

function restProblem(error) {
  const text = error instanceof Error ? error.message : String(error ?? '')

  if (/\b404\b/.test(text)) {
    return /no snapshot/i.test(text)
      ? 'No snapshot yet. API Rotation writes one as soon as the backend loads it.'
      : "API Rotation's panel route is not mounted yet. Restart Hermes once after installing or updating API Rotation."
  }

  return `The snapshot could not be read: ${text || 'unknown error'}`
}

/** The exact bytes behind the reading currently on screen.
 *
 *  The backend rewrites `state.json` when something happens and otherwise once
 *  every twenty seconds; this file reads it once a second, which is the
 *  resolution a countdown needs. Those two rates are not the same rate, and
 *  until 1.2.3 the difference was paid by the whole panel: every read parsed
 *  the document and handed `$snapshot` a brand-new object, so every subscriber
 *  re-rendered once a second over bytes that had not changed. On the Settings
 *  tab that is a form rebuilding itself under the cursor. */
let lastText = ''

/** When the backend last answered, and how long a run of failed reads may
 *  last before the page admits it (1.8.2.2). */
let lastGoodReadAt = 0
const READ_GRACE_MS = 15000

async function readSnapshot() {
  if (!rest) {
    $snapshot.set(null)
    $problem.set('This Hermes has no plugin backend door (ctx.rest), so the pool cannot be read.')

    // Settling here too: this branch can hold for as long as the
    // condition does, and a Save in flight would otherwise stay "Saving..."
    // for ever with every control disabled. settle() only ever clears a
    // request already past CONTROL_TIMEOUT_MS, so it cannot cut one short.
    settle($snapshot.get())

    return
  }

  let text

  try {
    const body = await rest('/state')

    text = typeof body === 'string' ? body : JSON.stringify(body)
    lastGoodReadAt = Date.now()
  } catch (error) {
    // A backend busy for a moment is not a missing pool (1.8.2.2): keep the
    // last good reading on screen for READ_GRACE_MS of failures instead of
    // blanking the page and rebuilding it — which remounted the settings form.
    if ($snapshot.get() && Date.now() - lastGoodReadAt < READ_GRACE_MS) {
      settle($snapshot.get())

      return
    }

    // Absent is the ordinary case on a fresh install — say which, rather
    // than "error".
    $snapshot.set(null)
    $problem.set(restProblem(error))

    // Settling here too: this branch can hold for as long as the
    // condition does, and a Save in flight would otherwise stay "Saving..."
    // for ever with every control disabled. settle() only ever clears a
    // request already past CONTROL_TIMEOUT_MS, so it cannot cut one short.
    settle($snapshot.get())

    return
  }

  // Deliberately *not* an early return on `text === lastText` any more. Since
  // schema 6 the file holds a section per Hermes sharing this home, and on a
  // machine running the Desktop and the gateway the bytes change every time
  // either of them writes — so comparing the file would re-render this panel
  // once a second over news that belongs to a different process. The
  // comparison moved below, onto the one section this panel actually shows.
  let document

  try {
    document = JSON.parse(text)
  } catch {
    // A torn read should be impossible (the writer is atomic), so this is a
    // real corruption — but it is also self-healing, so it stays quiet and
    // waits for the next tick rather than clearing a good reading.
    $problem.set('The snapshot could not be parsed. Waiting for the next write.')

    // Settling here too: this branch can hold for as long as the
    // condition does, and a Save in flight would otherwise stay "Saving..."
    // for ever with every control disabled. settle() only ever clears a
    // request already past CONTROL_TIMEOUT_MS, so it cannot cut one short.
    settle($snapshot.get())

    return
  }

  if (document?.schema !== SCHEMA) {
    $snapshot.set(null)
    $problem.set(
      `The installed API Rotation writes snapshot schema ${document?.schema ?? '?'}; this panel reads ${SCHEMA}. ` +
        'The two halves ship together, so restarting Hermes usually settles it.'
    )

    // Settling here too: this branch can hold for as long as the
    // condition does, and a Save in flight would otherwise stay "Saving..."
    // for ever with every control disabled. settle() only ever clears a
    // request already past CONTROL_TIMEOUT_MS, so it cannot cut one short.
    settle($snapshot.get())

    return
  }

  const snap = ownSection(document)

  if (!snap) {
    $snapshot.set(null)
    $problem.set('The snapshot names no Hermes process. Waiting for the next write.')
    settle($snapshot.get())

    return
  }

  // Everything below this panel renders comes from one process's section, so
  // that is what is compared. Byte-identical to what is already on screen
  // means nothing is published and nothing re-renders — but a pending request
  // is still given its chance to time out, because a backend that has stopped
  // writing is exactly the case where the section never changes and "Saving…"
  // would otherwise stay for ever.
  const mineText = JSON.stringify(snap)

  if (mineText === lastText && $snapshot.get()) {
    settle($snapshot.get())

    return
  }

  lastText = mineText
  $snapshot.set({ ...snap, neighbours: neighboursOf(document, snap) })
  $problem.set('')
  settle(snap)
}

/** A section still being written by a process that is alive.
 *
 *  The writer prunes sections older than this whenever it saves, but only a
 *  *live* process saves — so after every Hermes on a home has exited, its
 *  section stays on disk until one of them comes back. Nothing here should
 *  ever choose one of those. Mirrors `state._PROCESS_STALE_S`. */
const SECTION_STALE_S = 120

/** How much of the document this panel is looking at, and why that one.
 *
 *  Sticky, so the same process keeps the screen between ticks. */
let chosenPid = null

/** The section this panel is a part of.
 *
 *  This is harder than it looks, and 1.6.0.2 is the release that found out
 *  how. The panel reads a file, not its own backend — it has no way to ask
 *  "which process am I attached to?" — and the file holds a section per
 *  Hermes sharing the home.
 *
 *  **The bug this replaces.** The old rule was "the one whose role is
 *  `desktop`, else the freshest". `role` is read off `sys.argv`
 *  (`state.role()`), and the Desktop on this machine starts its backends in a
 *  way that matches neither `serve` nor `--profile`, so all of them report the
 *  generic `hermes` and the first half never matched. That left the second
 *  half deciding — *the freshest* — with **three live sections** in the file:
 *
 *      pid=13496  role='hermes'  events=150
 *      pid=16048  role='hermes'  events=0
 *      pid=6780   role='hermes'  events=3
 *
 *  Each writes on its own heartbeat, so "the freshest" named a different
 *  process every second or so, and the Events tab showed 150 rows, then none,
 *  then three, then none. Reported as the events freezing and then not coming
 *  back — which is exactly what it looks like from the outside, and no
 *  restart or new session could clear it, because nothing was stuck.
 *
 *  **The rule now**, in order:
 *
 *  1. Only sections still being written. A dead process's section lingers on
 *     disk until some Hermes starts again, and the old rule would happily
 *     have picked one.
 *  2. Keep the section already on screen while it stays alive. Stickiness is
 *     the whole fix for the flicker: whatever is chosen, it must not change
 *     because somebody else saved.
 *  3. Choosing fresh: prefer the process that most recently *routed a call*,
 *     not the one that most recently wrote. `last_call_at` moves only when
 *     there is real traffic, so it identifies the Hermes actually serving
 *     this chat and does not change on a heartbeat. A `desktop` outranks a
 *     `hermes`, and both outrank a `gateway` — the gateway serves the phone
 *     and its pools are not what this screen is about.
 *  4. `updated_at` only as the last tie-break, for a home where nothing has
 *     been asked of any process yet. */
function ownSection(document, now = Date.now()) {
  const live = Object.values(document?.processes ?? {}).filter(
    section =>
      section &&
      typeof section === 'object' &&
      now / 1000 - (section.updated_at ?? 0) <= SECTION_STALE_S
  )

  if (!live.length) {
    chosenPid = null

    return null
  }

  const sticky = live.find(section => String(section.pid) === String(chosenPid))

  // Stickiness holds against heartbeats, and yields to traffic. If another
  // live process has routed a call more recently than the one on screen, the
  // conversation has moved — a different model, a different profile, a
  // backend that was restarted under you — and following it is the whole
  // point. `last_call_at` changes only when a call is actually made, so this
  // cannot fire on a timer the way "the freshest section" did.
  if (sticky) {
    const mineCall = sticky.counters?.last_call_at ?? 0
    const busier = live.some(
      section =>
        section.pid !== sticky.pid && (section.counters?.last_call_at ?? 0) > mineCall
    )

    if (!busier) {
      return sticky
    }
  }

  const rank = section => (section.role === 'desktop' ? 0 : section.role === 'gateway' ? 2 : 1)
  const best = live.reduce((a, b) => {
    if (rank(a) !== rank(b)) return rank(a) < rank(b) ? a : b
    const callA = a.counters?.last_call_at ?? 0
    const callB = b.counters?.last_call_at ?? 0
    if (callA !== callB) return callA > callB ? a : b

    return (a.updated_at ?? 0) >= (b.updated_at ?? 0) ? a : b
  })

  chosenPid = best.pid

  return best
}

/** The other Hermes processes using these same keys, newest first.
 *
 *  Not a diagnostic curiosity: they share the credential pool. A key the
 *  gateway is resting is a key this Hermes cannot use either, and a gateway
 *  running last month's build is why a fix that is definitely installed is
 *  definitely not working on half the traffic. */
function neighboursOf(document, mine, now = Date.now()) {
  return Object.values(document?.processes ?? {})
    .filter(
      section =>
        section &&
        typeof section === 'object' &&
        section.pid !== mine.pid &&
        // A process that has stopped leaves its section on disk until some
        // Hermes writes again. Listing it as a live neighbour was the same
        // mistake `ownSection` was making, and here it would claim your keys
        // are being shared with something that exited an hour ago.
        now / 1000 - (section.updated_at ?? 0) <= SECTION_STALE_S
    )
    .sort((a, b) => (b.updated_at ?? 0) - (a.updated_at ?? 0))
}

/** Close the loop on a request once the backend has reported what it did. */
function settle(snap) {
  const pending = $pending.get()

  if (!pending) {
    return
  }

  const result = snap?.control ?? {}

  if (result.id && result.id === pending.id) {
    $pending.set(null)
    $notice.set({ detail: String(result.detail ?? ''), ok: Boolean(result.ok) })

    return
  }

  if (Date.now() - pending.at > CONTROL_TIMEOUT_MS) {
    $pending.set(null)
    $notice.set({
      detail: 'The backend has not picked that up. It reads requests once a second, so Hermes may be busy or stopped.',
      ok: false
    })
  }
}

/**
 * Ask the Python half to do one thing.
 *
 * Everything the page can change goes through here, and the list of actions is
 * closed on the other side. Nothing about keys is in it: this page cannot read
 * a credential, write one, or name one — the closest it comes is a
 * fingerprint, which is a hash and not a prefix.
 */
async function request(action, key = '', value = null) {
  if (!rest) {
    $notice.set({ detail: 'This Hermes has no plugin backend door, so settings are read-only here. Use /kame set instead.', ok: false })

    return
  }

  const id = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`

  $notice.set(null)
  $pending.set({ action, at: Date.now(), id, key })

  try {
    await rest('/control', { body: { action, id, key, schema: CONTROL_SCHEMA, value }, method: 'POST' })
  } catch (error) {
    $pending.set(null)
    // The route writes only into the directory the snapshot already lives
    // in, so a refusal here means the backend never started KAME in this
    // profile, or the route is not mounted yet.
    $notice.set({
      detail: `The request could not be written: ${error instanceof Error ? error.message : 'unknown error'}`,
      ok: false
    })
  }
}

/** The one live timer, so a second `register()` cannot add a second reader. */
let activeTimer = null

/** 1.9.1.0 defect C (owner point 112): a hidden window still reads now and then. Each read tells the backend that the
 *  Desktop plugin is on; with none for `DESKTOP_READ_FRESH_S` (600 s, chat_line.py) the backend posts "Turn on API
 *  Rotation in Capabilities -> Plugins", which his window showed while KAME was on, after it had been hidden. */
const HIDDEN_READ_MS = 120000

/** Whether this tick reads: always when the window is shown, every HIDDEN_READ_MS when it is hidden. */
function readsNow(visible, lastReadAt, now) {
  return visible || !lastReadAt || now - lastReadAt >= HIDDEN_READ_MS
}

/** Start the tick. Returns a disposer, so a reload of this plugin leaves no
 *  timer behind. */
function startReading() {
  if (activeTimer !== null) {
    // Registering twice without a dispose in between is the shape a hot reload
    // has. One reader is the correct number: two would read, parse and publish
    // twice a second, and the panel would flicker at a rate nothing on the
    // backend is producing.
    return () => {}
  }

  let stopped = false

  const tick = () => {
    if (stopped) {
      return
    }

    $now.set(Date.now())

    // A hidden window has nothing to render, but the clock keeps running so the
    // first frame after a focus is already correct, and a slow read goes on so
    // the backend knows the panel is on (readsNow, defect C).
    const visible = typeof document === 'undefined' || document.visibilityState === 'visible'
    if (!readsNow(visible, lastReadAt, Date.now())) {
      return
    }

    // One read at a time (1.8.2.2). Over `ctx.rest` a read can take longer
    // than the tick; overlapping reads then resolve out of order and the
    // panel flips between an older and a newer snapshot — the "refreshing by
    // itself" a file read never produced.
    if (reading) {
      return
    }

    reading = true
    lastReadAt = Date.now()

    // Returned so a caller that wants to wait for this read can.
    return readSnapshot().finally(() => {
      reading = false
    })
  }

  let reading = false
  let lastReadAt = 0

  tick()

  const timer = window.setInterval(tick, TICK_MS)

  activeTimer = timer

  return () => {
    stopped = true
    window.clearInterval(timer)

    if (activeTimer === timer) {
      activeTimer = null
    }
  }
}

// -- the status bar chip ----------------------------------------------------

/** One pool on the chip: `provider:model 14/15`, truncated, never wrapped. */
function ChipPool({ pool, snap, now }) {
  const eta = countdown(pool.soonest_s, snap, now)

  return h(
    'span',
    { className: 'flex min-w-0 items-center gap-1', key: pool.identity },
    pool.invalid
      ? h('span', {
          className: 'size-1.5 shrink-0 rounded-full bg-destructive',
          title: `${pool.invalid} key(s) refused as credentials`
        })
      : null,
    h('span', { className: 'max-w-[9rem] truncate' }, pool.identity),
    h('span', { className: 'shrink-0 tabular-nums' }, `${pool.healthy}/${pool.keys}`),
    eta === null ? null : h('span', { className: 'shrink-0 text-(--ui-text-quaternary)' }, duration(eta))
  )
}

/** How long the "back after ..." sentence stays on the chip once the answer has come (1.9.0.5, C5). */
const CHIP_RECOVERED_HOLD_MS = 6000

/**
 * The id of the chat on screen, as the transport names it: Hermes' STORED session id (`focusedStoredSessionId`; the
 * runtime `activeSessionId` is a different id space and never matches what KAME reads, 1.9.0.6 C11), else the
 * selected stored one. `null` when the host exposes neither.
 */
function openSessionId() {
  try {
    const state = host?.state

    return state?.focusedStoredSessionId?.get?.() ?? state?.selectedStoredSessionId?.get?.() ?? null
  } catch {
    return null
  }
}

/**
 * The activity of the open chat (1.9.0.6, C11). A snapshot with `activities` is read per conversation: the open chat's
 * entry, nothing when it has none - never another chat's. A snapshot without them (an older plugin) or a host that
 * does not tell which chat is open falls back to the latest activity of all, as before.
 */
function activityOf(snap, sessionId = openSessionId(), nowMs = Date.now()) {
  const all = snap?.activities
  let found

  if (all && typeof all === 'object' && sessionId != null && sessionId !== '') {
    found = all[String(sessionId)] ?? null
  } else {
    found = snap?.activity ?? null
  }

  // 1.9.0.6 (C21): a reply that ended without an answer shows its end line for ENDED_HOLD_S, then the line clears.
  if (found && found.kind === 'ended' && nowMs / 1000 - Number(found.ended_at ?? 0) > ENDED_HOLD_S) {
    return null
  }

  return found
}

/**
 * What holds the open chat's reply when no model of the list can be asked now (1.9.0.7, H11): the snapshot's
 * `blockings`, keyed like `activities` - `{kind, text, clear_pool_helps, until}` in the words of
 * `tests/fixtures/blocking_words_1907.json` - or `null`. Never another chat's.
 */
function blockingOf(snap, sessionId = openSessionId()) {
  const all = snap?.blockings

  if (!all || typeof all !== 'object' || sessionId == null || sessionId === '') return null
  const found = all[String(sessionId)]

  return found && typeof found.text === 'string' && found.text ? found : null
}

/** How long `✕ no answer - <reason>` stays on screen (1.9.0.6, C21). */
const ENDED_HOLD_S = 10

/**
 * Seconds the reply has been running, counted by the page's own tick from the activity's `started_at` (epoch
 * seconds, 1.9.0.6 C21); a row of the shared table carries `elapsed_s` instead. `null` = unknown, no suffix.
 */
function elapsedOf(activity, nowMs) {
  if (!activity || typeof activity !== 'object') return null

  if (activity.started_at != null) return Math.max(0, nowMs / 1000 - Number(activity.started_at))

  return activity.elapsed_s ?? null
}

/** What the chip last said about a recovery, so it can stay a few seconds after the activity is gone. */
const chipMemory = { text: '', until: 0 }

/**
 * The sentence the chip shows after "API Rotation" while KAME is acting on a reply (1.9.0.5, C5), or `''` when
 * it has nothing to add and the pool counts show as before.
 *
 * Acting = the live line is one of retrying (a key was refused, or some keys rest), racing, standin, waiting,
 * stitching, recovered; NOT plain `calling` on the first attempt with every key ready. The words are
 * `liveLineText`'s (the composer line's, `tests/fixtures/live_words_1831.json`); the waiting countdown is the
 * page's own. A `recovered` sentence stays `CHIP_RECOVERED_HOLD_MS` from the first moment it is seen (kept in
 * `memory`, a plain `{ text, until }` object; the chip's own by default), then the counts come back. Pure
 * apart from that memory; `now` in milliseconds, like `$now`.
 */
function chipText(snap, now, memory = chipMemory, sessionId = openSessionId()) {
  const activity = snap?.installed && ageSeconds(snap, now) <= STALE_AFTER_S ? activityOf(snap, sessionId, now) : null
  const kind = String(activity?.phase || activity?.kind || '')
  let text = ''

  if (activity && kind) {
    const ready = activity.ready ?? activity.healthy
    const keys = activity.keys

    const acting =
      kind !== 'calling' ||
      (activity.attempt ?? 1) > 1 ||
      (ready != null && keys != null && Number(ready) < Number(keys))

    if (acting) {
      text = liveLineText(activity, kind === 'waiting' ? countdown(activity.eta_s, snap, now) : null, elapsedOf(activity, now))
    }
  }

  if (text && kind === 'recovered') {
    if (memory.text !== text) {
      memory.text = text
      memory.until = now + CHIP_RECOVERED_HOLD_MS
    }

    return now < memory.until ? text : ''
  }

  if (text) {
    memory.text = ''
    memory.until = 0

    return text
  }

  return memory.text && now < memory.until ? memory.text : ''
}

/**
 * Always on screen: which pools are in use, how healthy each one is, and the
 * countdown when one is resting.
 *
 * The ask this answers: knowing at a glance that nothing is frozen — pool
 * health visible whenever the app is not obviously working, and the ETA on
 * screen whenever one exists. So it renders between turns too, not only while
 * a request is in flight.
 *
 * 1.1.1 names the pool rather than the model, because `gemini-3.7-flash` and
 * `openai:gemini-3.7-flash` are two different pools of two different keys and
 * the shorter label made them look like one. Everything else here exists to
 * keep that longer label from pushing the status bar around: at most two pools
 * in full, the rest as `+N`, each name truncated with the whole picture in the
 * tooltip.
 */
function KameChip() {
  const snap = useChatSnap()
  const problem = useValue($problem)
  const now = useValue($now)

  const totals = snap?.totals ?? {}
  const activity = snap?.activity ?? null
  const age = ageSeconds(snap, now)
  const stale = age > STALE_AFTER_S
  const tone = toneFor(snap, now)
  const one = oneCount(snap, now)
  const pools = snap?.installed ? chipPools(snap) : []
  const shown = pools.slice(0, CHIP_POOLS)
  const hidden = pools.length - shown.length
  const saying = chipText(snap, now)

  const lines = []

  if (problem) {
    lines.push(problem)
  } else if (!snap?.installed) {
    lines.push(`${NAME} is loaded but not rotating: ${snap?.reason ?? 'unknown'}`)
  } else if (!totals.keys) {
    lines.push(`${NAME} is running. No pooled key has been used yet.`)
  } else {
    const where = one.model ? `for ${modelOnly(one.model)}` : 'across every model'

    lines.push(
      totals.rejected
        ? `${one.ready} of ${one.total} keys ready ${where} ` +
            `(${totals.rejected} the provider rejected — replace them, waiting will not help)`
        : `${one.ready} of ${one.total} keys ready ${where}`
    )

    for (const pool of snap.pools ?? []) {
      const eta = countdown(pool.soonest_s, snap, now)
      const parts = [`${pool.identity}: ${pool.healthy}/${pool.keys} ready`]

      if (pool.invalid) {
        parts.push(`${pool.invalid} refused as credentials`)
      }

      if (eta !== null) {
        parts.push(`next key in ${duration(eta)}`)
      }

      lines.push(parts.join(' · '))
    }

    if (activity?.kind === 'calling') {
      lines.push(`Calling ${activity.model} on attempt ${activity.attempt}`)
    } else if (activity?.kind === 'waiting') {
      lines.push('Every key is resting — waiting rather than failing the turn')
    } else if (activity?.kind === 'stitching') {
      lines.push(`The answer was cut off — continuing it on another key (${resumeProgress(activity)})`)
    }

    lines.push(`${snap.counters?.rotations ?? 0} rotations, ${snap.counters?.recovered ?? 0} recovered`)
  }

  if (stale && snap) {
    lines.push(`Last reading ${duration(age)} old — the backend may be down.`)
  }

  // 1.8.3.1 (D3): hovering says one line; the click opens the popover (models, last replies, the button).
  const tip = `${saying || lines[0]}\nClick for details`
  // 1.9.0.9: two chips share one popover (the status bar's and the composer's): the atom says which one opened it
  const me = useChipId('status')
  const open = useValue($chipOpen) === me

  return h(
    'span',
    { className: 'relative inline-flex h-full min-w-0', 'data-kame-chip': '1' },
    ...chipWithMenu(me, open, snap, tip, h(
        'button',
        {
          'aria-expanded': open,
          className: cn(
            'inline-flex h-full min-w-0 max-w-[22rem] items-center gap-1.5 overflow-hidden rounded-none px-1.5',
            'text-[0.6875rem] tabular-nums whitespace-nowrap transition-colors',
            'text-(--ui-text-tertiary) hover:bg-(--chrome-action-hover) hover:text-foreground',
            stale && 'opacity-60'
          ),
          onClick: event => {
            anchorFrom(event)
            if (!HOST_POPOVER) $chipOpen.set(open ? false : me)
          },
          type: 'button'
        },
        h(StatusDot, { tone }),
        h('span', { className: 'shrink-0' }, 'API Rotation'),
        saying
          ? h('span', { className: 'min-w-0 truncate', key: 'saying' }, saying)
          : shown.length
          ? shown.map(pool => h(ChipPool, { key: pool.identity, now, pool, snap }))
          : h(
              'span',
              { className: 'shrink-0 text-(--ui-text-quaternary)' },
              snap?.installed ? (one.total ? `${one.ready}/${one.total}` : 'ready') : '—'
            ),
        !saying && hidden > 0 ? h('span', { className: 'shrink-0 text-(--ui-text-quaternary)' }, `+${hidden}`) : null
      ))
  )
}

/** 1.9.0.9 (his Hermes 2026-12-12): Hermes' own Popover (SDK, Radix, drawn in a portal on the page's body) when this
 *  Hermes has it. A menu drawn inside the composer opened nowhere on a new chat's first screen, where Hermes centres
 *  the composer; Hermes' radio plugin opens its panel the same way (side top, align end). Older Hermes: the menu is
 *  drawn beside the chip as before (chipMenuPlace). */
const HOST_POPOVER = Boolean(sdk.Popover && sdk.PopoverTrigger && sdk.PopoverContent)

/** Each chip on screen has its own id: Hermes can draw a composer twice (the centred one of a new chat and the docked
 *  one), and one shared 'composer' value opened the menu in both. */
let chipSerial = 0
function useChipId(kind) {
  const [id] = useState(() => `${kind}-${++chipSerial}`)

  return id
}

/** 1.9.1.0 (owner point 112): the menu takes the focus when it opens, on its own box (not its first button, so no
 *  focus ring shows). Hermes 1.0.0 gives the composer's text box the focus on every mouse move over the composer
 *  unless the focus is inside a dialog or popper; with the focus left on the chip, the first real mouse move closed
 *  the menu (tests/ui_menu_focus_1910.mjs). */
function menuOpenFocus(event) {
  event.preventDefault()
  event.currentTarget?.focus?.({ preventScroll: true })
}

/** The chip's button with its tooltip, and the menu: `[tooltip+button, menu]` for the chip's span. */
function chipWithMenu(id, open, snap, label, button) {
  if (!HOST_POPOVER) {
    return [h(Tip, { key: 'tip', label }, button), open ? h(KameChipPopover, { key: 'popover', snap }) : null]
  }

  return [
    h(
      sdk.Popover,
      { key: 'popover', onOpenChange: value => $chipOpen.set(value ? id : false), open },
      h(Tip, { key: 'tip', label }, h(sdk.PopoverTrigger, { asChild: true }, button)),
      open
        ? h(
            sdk.PopoverContent,
            {
              align: 'end',
              className: 'w-auto border-0 bg-transparent p-0 shadow-none backdrop-blur-none',
              onOpenAutoFocus: menuOpenFocus,
              side: 'top',
              sideOffset: 6,
              variant: 'menu'
            },
            h(KameChipPopover, { inPortal: true, snap })
          )
        : null
    )
  ]
}

/**
 * 1.9.0.9 (decisions/0009): KAME's chip beside the composer, as Agent Zero has it in its model strip. A small status
 * chip - the live dot, the name, the preset in use - never a second model button: Hermes' own pill picks the model.
 * One click opens the same popover as the status bar's chip (live models, lanes, presets, the fallback switch).
 */
function KameComposerChip() {
  const snap = useChatSnap()
  const now = useValue($now)
  const me = useChipId('composer')
  const open = useValue($chipOpen) === me
  const lanes = chipLanesModel(snap)
  const tone = toneFor(snap, now)
  const saying = chipText(snap, now)

  return h(
    'span',
    { className: 'relative inline-flex min-w-0 items-center', 'data-kame-chip': '1' },
    ...chipWithMenu(me, open, snap, `${saying || 'API Rotation'}\nClick for lanes, presets and the fallback switch`, h(
      'button',
      {
        'aria-expanded': open,
        className: cn(
          'inline-flex h-7 min-w-0 max-w-[12rem] items-center gap-1.5 rounded-md px-1.5 text-xs whitespace-nowrap',
          'text-(--ui-text-tertiary) hover:bg-(--chrome-action-hover) hover:text-foreground'
        ),
        onClick: event => {
          anchorFrom(event)
          if (!HOST_POPOVER) $chipOpen.set(open ? false : me)
        },
        type: 'button'
      },
      h(StatusDot, { key: 'dot', tone }),
      lanes && lanes.preset
        ? h('span', { className: 'min-w-0 truncate', key: 'preset', title: `Preset: ${lanes.preset}` }, lanes.preset)
        : h('span', { className: 'shrink-0', key: 'name' }, 'API Rotation'),
      lanes && lanes.mainOff ? h('span', { className: 'shrink-0 text-amber-500', key: 'nofb', title: 'Fallback off for this model' }, '⊘') : null
    ))
  )
}

/** 1.9.0.9: the native model pill's label with the chain's length, `gemini-4-hydrogen →3` - only for the main
 *  model when it has a list and fallback is on for it; `null` lets Hermes draw its own label. */
function pillLabel(snap, model) {
  const lanes = snap?.lanes
  const name = String(model || '')
  if (!lanes || !name) return null
  const head = mainModelOf(snap)
  if (!head || head.split(':').slice(1).join(':') !== name.toLowerCase()) return null
  if (mainFallbackOff(snap)) return `${name} ⊘`
  const below = chainBelow(snap, head).length

  return below ? `${name} →${below}` : null
}

/** 1.9.1.8 (the owner, 2026-12-29): the pill still said →6 with a preset of five picked. Hermes keeps the pill's text and
 *  the menu's badges until the model changes or their contribution is registered again, so both are registered again
 *  when what they read of KAME changes - never on every snapshot. Returns what stops the watch. */
function keepLabelsTrue(ctx, { menuRowArea, pillArea } = {}) {
  const items = [
    ...(pillArea ? [{ area: pillArea, data: { label: pill => pillLabel(chatSnapNow(), pill?.model) }, id: 'model-pill' }] : []),
    ...(menuRowArea ? [{ area: menuRowArea, data: { decorate: row => menuBadge(chatSnapNow(), row) ?? menuBadge($snapshot.get(), row) }, id: 'model-menu-row' }] : [])
  ]
  if (!items.length) return () => {}

  let shown = null
  const refresh = () => {
    const snap = chatSnapNow()
    const reads = JSON.stringify([mainModelOf(snap), chainBelow(snap, mainModelOf(snap)), mainFallbackOff(snap), snap?.lanes?.no_fallback, snap?.lanes?.secondary])

    if (reads === shown) return
    shown = reads
    ctx.registerMany(items.map(item => ({ ...item, data: { ...item.data } })))
  }
  const state = host?.state
  const atoms = [$snapshot, $chatModels, $pickedRoutes, state?.focusedSessionId ?? state?.activeSessionId, state?.focusedStoredSessionId, state?.model]
  const stops = atoms.filter(one => typeof one?.subscribe === 'function').map(one => one.subscribe(refresh))

  refresh()

  return () => stops.forEach(stop => typeof stop === 'function' && stop())
}

/** 1.9.0.9: the badge on a model's row in Hermes' model menu -"fallback →N" when that model has a list here.
 *  The words, not the product's name: on-screen text never says KAME (1.9.0.3, tests/ui_1903.mjs). */
function menuBadge(snap, row) {
  const lanes = snap?.lanes
  if (!lanes || !row) return null
  const id = `${row.provider ?? ''}:${row.model ?? ''}`.toLowerCase()
  if ((lanes.no_fallback ?? []).includes(id)) return { badge: 'fallback off' }
  if (id === mainModelOf(snap)) {
    const n = chainBelow(snap, id).length

    return n ? { badge: `fallback →${n}` } : null
  }
  for (const task of lanes.secondary ?? []) {
    if (!task.default && id.split(':').slice(1).join(':') === String(task.model).toLowerCase() && (task.list ?? []).length) {
      return { badge: `fallback →${task.list.length}` }
    }
  }

  return null
}

/*
 * 1.8.1.9. The live line above the composer.
 *
 * Until 1.8.1.8 this sentence was written into Hermes' own spinner
 * (`agent._emit_wait_notice`, the `thinking.delta` status line), from inside
 * the wrapped dispatch functions. 1.8.1.9 wraps nothing of Hermes' (plugin
 * catalog rule 9) and the carousel now runs inside the model client, where
 * there is no agent to write to. The words are the same — the backend still
 * publishes every state the spinner used to show — and they are drawn here,
 * in a slot the Desktop SDK gives plugins for exactly this, above the box the
 * user is looking at while the turn runs. Shown only while a call is in
 * flight, gone the moment it answers.
 */
/**
 * The one live sentence for an activity (1.8.3.1, PLAN_1.8.3.1 D2) - the words of
 * `tests/fixtures/live_words_1831.json`, the same in the Agent Zero port and in `state.live_line` (Python).
 * Seven states, icons included: calling, retrying (a key was refused, or some keys rest), racing (a backup
 * key asks beside the first), standin (a ladder model answers for the reply's model), waiting, stitching,
 * recovered. `phase` (`racing` / `standin`) rides beside `kind: 'calling'`, so every reader of the old kinds
 * keeps working. `etaSeconds` is the time left as the page counts it (`countdown`); `null` = no estimate.
 * 1.9.0.6 (C21): every in-flight state ends with the reply's running time (` · 23s`, `elapsedSeconds`, counted by
 * the page; `null` = unknown, no suffix) and `ended` is `✕ no answer - <reason>`.
 * `''` when there is nothing to say. Pure: the node check runs the shared table through it.
 */
function liveLineText(activity, etaSeconds, elapsedSeconds = null) {
  if (!activity || typeof activity !== 'object') return ''

  const kind = String(activity.phase || activity.kind || '')

  if (kind === 'ended') {
    const why = String(activity.reason ?? '').trim()

    return why ? `✕ no answer - ${why}` : '✕ no answer'
  }

  const words = liveWords(activity, kind, etaSeconds)

  return words && elapsedSeconds != null ? `${words} · ${duration(elapsedSeconds)}` : words
}

function liveWords(activity, kind, etaSeconds) {
  activity = { ...activity, main: shownName(activity.main ?? ''), model: shownName(activity.model ?? ''), next: shownName(activity.next ?? ''), other: shownName(activity.other ?? '') }
  const model = activity.model
  const ready = activity.ready ?? activity.healthy
  const keys = activity.keys
  const count = `${ready ?? '?'} of ${keys ?? '?'} keys ready`

  if (kind === 'calling') {
    const resting = (activity.attempt ?? 1) > 1 || (ready != null && keys != null && Number(ready) < Number(keys))

    return resting ? `↻ ${model}: trying another key · ${count}` : `⏳ Asking ${model} · ${count}`
  }

  if (kind === 'racing') return `⚡ ${model} is slow to start - a backup key is asking too`

  if (kind === 'standin') return `↪ ${model} can't answer now - ${activity.other ?? ''} is answering instead`

  if (kind === 'waiting') {
    return etaSeconds == null
      ? `⏳ Every key of ${model} is resting - waiting for one to come back`
      : `⏳ Every key of ${model} is resting · next key in ${duration(etaSeconds)}`
  }

  if (kind === 'stitching') {
    const done = activity.n ?? activity.resume
    const limit = activity.max ?? activity.budget

    return `↻ The answer was cut off - continuing it on another key${done != null && limit != null ? ` (${done} of ${limit})` : ''}`
  }

  // 1.9.0.7 (H13): the line names the model answering and why it moved (`live_1907` rows of the fixture)
  const main = activity.main ?? ''

  if (kind === 'overloaded') return `${main} is overloaded - ${model} is answering`

  if (kind === 'locked') {
    const left = etaSeconds ?? activity.eta_s

    return `waiting: Google is refusing repeated copies of this conversation - asking again in ${duration(left ?? 0)}`
  }

  if (kind === 'out_of_day') return `${model} is out of today's quota - ${activity.next ?? ''} is answering`

  if (kind === 'beside') return `asking ${model} beside ${main}`

  if (kind === 'slower') return `${main} is slower than ${model} right now - ${model} is answering`

  if (kind === 'recovered') return `↻ ${model} is back after ${duration(activity.duration_s ?? activity.waited_s ?? 0)}`

  return ''
}

function KameComposerLine() {
  const snap = useValue($snapshot)
  const now = useValue($now)
  const activity = activityOf(snap, undefined, now)

  // Hermes draws the same line on its own spinner when it offers
  // notify_turn_status (1.8.1.9); one line on screen, as in 1.8.1.8.
  if (!snap?.installed || snap?.status_rail || !activity || ageSeconds(snap, now) > STALE_AFTER_S) {
    return null
  }

  // 1.8.3.1: the words are the shared table's (see `liveLineText`).
  const text = liveLineText(
    activity,
    activity.kind === 'waiting' ? countdown(activity.eta_s, snap, now) : null,
    elapsedOf(activity, now)
  )

  if (!text) {
    return null
  }

  return h(
    'div',
    {
      className: 'truncate px-3 pb-1 text-[0.6875rem] tabular-nums text-(--ui-text-tertiary)',
      title: text
    },
    // 1.9.0.6 (C21): a small pulsing dot while a call is in flight (off under prefers-reduced-motion, none when the
    // reply ended or nothing is in flight)
    activity.kind === 'ended'
      ? null
      : h('span', {
          'aria-hidden': 'true',
          className: 'mr-1.5 inline-block size-1.5 rounded-full bg-current align-middle motion-safe:animate-pulse',
          key: 'dot'
        }),
    text
  )
}

// -- small pieces of the page -----------------------------------------------

function Card(props, ...children) {
  return h(
    'section',
    {
      className: cn(
        'rounded-lg border border-(--ui-stroke-tertiary) bg-(--ui-bg-tertiary)/40 p-4',
        props?.className
      ),
      key: props?.key
    },
    // Keyed, like every other variadic child list in this file. `h` drops a
    // falsy child, so a card that gains or loses its note shifts everything
    // after it by one — and React, reconciling a keyless list by position,
    // reads that shift as "different element here" and remounts the subtree.
    // For a card full of text that is invisible. For a card full of text
    // *inputs* it is the bug 1.2.3 exists to fix.
    props?.title && props?.action
      ? h(
          'div',
          { className: 'flex flex-wrap items-center justify-between gap-2', key: 'title' },
          h('h2', { className: 'text-xs font-medium tracking-wide text-(--ui-text-secondary) uppercase', key: 'h' }, props.title),
          props.action
        )
      : props?.title &&
        h(
          'h2',
          { className: 'text-xs font-medium tracking-wide text-(--ui-text-secondary) uppercase', key: 'title' },
          props.title
        ),
    props?.note && h('p', { className: 'mt-1 text-xs text-(--ui-text-quaternary)', key: 'note' }, props.note),
    h('div', { className: 'mt-3', key: 'body' }, ...children)
  )
}

function Field(label, value, hint) {
  return h(
    'div',
    { className: 'flex items-baseline justify-between gap-3 py-1', key: label },
    h('span', { className: 'text-xs text-(--ui-text-tertiary)', key: 'label' }, label),
    h(
      'span',
      { className: 'text-right text-xs tabular-nums text-(--ui-text-primary)', key: 'value' },
      value,
      hint && h('span', { className: 'ml-2 text-(--ui-text-quaternary)', key: 'hint' }, hint)
    )
  )
}

function Note(text, tone = 'plain', key = undefined) {
  return h(
    'p',
    {
      className: cn(
        'rounded-md border p-3 text-sm',
        tone === 'bad'
          ? 'border-destructive/40 bg-destructive/5 text-(--ui-text-secondary)'
          : 'border-(--ui-stroke-tertiary) text-(--ui-text-secondary)'
      ),
      key
    },
    text
  )
}

/** One pool, with the bar that makes "12 of 15" readable without arithmetic.
 *
 *  Subscribes to the clock itself rather than being handed it. Every component
 *  that reads `$now` re-renders once a second, which is right for a countdown
 *  and wrong for everything else on the page — so the subscription lives on the
 *  countdown and not on the page that happens to contain one. */
function PoolRow({ pool, snap, compact = false }) {
  const now = useValue($now)
  // A credential the provider rejected is not benched after its hour is up, so
  // it counts as healthy again — while the line at the bottom of this very row
  // says it has to be replaced. The bar and the count take the rejected ones
  // out; the row still names them, which is the part that is actionable.
  const ready = Math.max(0, pool.healthy - (pool.invalid ?? 0))
  const ratio = pool.keys ? ready / pool.keys : 0
  const eta = countdown(pool.soonest_s, snap, now)

  return h(
    'div',
    { className: 'py-2', key: pool.identity },
    h(
      'div',
      { className: 'flex items-baseline justify-between gap-3', key: 'head' },
      h('span', { className: 'font-mono text-xs break-all text-(--ui-text-primary)', key: 'identity' }, pool.identity),
      h(
        'span',
        { className: 'shrink-0 text-xs tabular-nums text-(--ui-text-tertiary)', key: 'ready' },
        `${ready}/${pool.keys} ready`,
        // Comes and goes with the cooldown, so it needs a key of its own.
        eta !== null &&
          h('span', { className: 'ml-2 text-(--ui-text-quaternary)', key: 'eta' }, `next in ${duration(eta)}`)
      )
    ),
    // 1.8.2.9: the ring above says the same thing; the bar stays where there is no ring.
    compact
      ? null
      : h(
          'div',
          { className: 'mt-1.5 h-1 w-full overflow-hidden rounded-full bg-(--ui-bg-quinary)', key: 'bar' },
          h('div', {
            className: cn(
              'h-full rounded-full transition-[width] duration-500',
              ratio === 1 ? 'bg-primary' : ratio > 0 ? 'bg-amber-500' : 'bg-destructive'
            ),
            style: { width: `${Math.round(ratio * 100)}%` }
          })
        ),
    Boolean(pool.kinds?.length || pool.successes || pool.failures) &&
      h(
        'div',
        { className: 'mt-1 flex flex-wrap gap-x-3 text-[0.6875rem] text-(--ui-text-quaternary)', key: 'tally' },
        h('span', { key: 'counts' }, `${pool.successes} answered · ${pool.failures} refused`),
        pool.kinds?.length ? h('span', { key: 'kinds' }, pool.kinds.join(', ')) : null
      ),
    // Two sentences, because they ask the reader for different things. A key
    // that is merely benched will be tried again on its own; a key that has
    // left rotation will not, until it is replaced. Saying "refused, retry in
    // 20s" about the second one is what had the owner watching the same error
    // come round for an hour.
    pool.retired
      ? h(
          'p',
          { className: 'mt-1 text-[0.6875rem] text-destructive', key: 'retired' },
          `${pool.retired} key(s) are out of rotation — the provider refused ${
            pool.retired === 1 ? 'it' : 'them'
          } as ${pool.retired === 1 ? 'a credential' : 'credentials'}. ` +
            `Replace ${pool.retired === 1 ? 'it' : 'them'} in Hermes\u2019 own provider/key settings and ${
              pool.retired === 1 ? 'it comes' : 'they come'
            } back on its own: ${(pool.retired_keys ?? []).join(', ')}`
        )
      : null,
    pool.invalid > (pool.retired ?? 0)
      ? h(
          'p',
          { className: 'mt-1 text-[0.6875rem] text-amber-500', key: 'invalid' },
          `${pool.invalid - (pool.retired ?? 0)} more just refused — still being tried, ` +
            'because one refusal can be a token that was a second from refreshing'
        )
      : null,
    // Not a fault, and deliberately not styled as one. The carousel uses the
    // key the agent already carries when the credential pool does not know it,
    // because dropping it would narrow what Hermes would have sent. Saying so
    // is the point: a key nobody remembers configuring is a key nobody can
    // fix, and on this machine it was the only NVIDIA key that authenticated
    // while the two in the pool were being refused.
    pool.outside_pool?.length
      ? h(
          'p',
          { className: 'mt-1 text-[0.6875rem] text-(--ui-text-quaternary)', key: 'outside' },
          `${pool.outside_pool.length} key(s) here are not in the credential pool — ` +
            `Hermes resolved ${pool.outside_pool.length === 1 ? 'it' : 'them'} from this model's own ` +
            `settings: ${pool.outside_pool.join(', ')}`
        )
      : null
  )
}

/** What KAME is doing this second — the whole point of the page being live. */
function RightNow({ snap }) {
  const now = useValue($now)
  const activity = shownActivity(snap.activity)
  const totals = snap.totals ?? {}

  if (!activity) {
    const eta = countdown(totals.soonest_s, snap, now)

    return h(
      'p',
      { className: 'text-sm text-(--ui-text-secondary)' },
      eta === null
        ? 'Idle. A key is ready, so the next call goes straight out.'
        : `Idle, and every key is resting. The first one comes back in ${duration(eta)}.`
    )
  }

  if (activity.kind === 'calling') {
    return h(
      'p',
      { className: 'text-sm text-(--ui-text-secondary)' },
      activity.attempt > 1
        ? `Rotated. Attempt ${activity.attempt} on ${activity.model}, with ${activity.healthy} of ${activity.keys} keys still ready.`
        : `Calling ${activity.model}, with ${activity.healthy} of ${activity.keys} keys ready.`
    )
  }

  if (activity.kind === 'waiting') {
    const eta = countdown(activity.eta_s, snap, now)

    return h(
      'p',
      { className: 'text-sm text-(--ui-text-secondary)' },
      `Every key is resting. Waiting ${eta === null ? 'for one to come back' : duration(eta)} rather than failing the turn — press Esc to stop.`
    )
  }

  if (activity.kind === 'stitching') {
    return h(
      'p',
      { className: 'text-sm text-(--ui-text-secondary)' },
      `The provider cut the answer after ${activity.characters} characters. Continuing it on another key ` +
        `(${resumeProgress(activity)}) — you should see one unbroken reply.`
    )
  }

  if (activity.kind === 'recovered') {
    return h(
      'p',
      { className: 'text-sm text-(--ui-text-secondary)' },
      `Answered after ${duration(activity.waited_s)} of waiting, on ${activity.model}.`
    )
  }

  return h('p', { className: 'text-sm text-(--ui-text-secondary)' }, 'Working.')
}

// -- 1.8.2.9: the rotation page (decisions/0031, job 2) ----------------------------------------
//
// The owner: "poorly made, cannot be understood as a user". The Overview used to be eight cards of
// equal weight; what a person wants - which model is answering, is anything wrong, what happens
// next - was one sentence in the second card. Now: three sentences on top, one ring per model in
// the order of YOUR fallback list (one segment per key), what KAME just did, the three controls
// that change every conversation, and the old details folded underneath. Nothing of the old page
// is lost except the thin bar the ring replaces (PARITY_LEDGER, decisions/0031 2.5).

/** Every snapshot path the rotation page reads. tests/test_1_8_2_9_panel_contract.py checks this
 *  list against a real snapshot AND against this file, so it cannot fall behind the code. */
const PANEL_READS = [
  'activity.attempt',
  'activity.eta_s',
  'activity.healthy',
  'activity.identity',
  'activity.key',
  'activity.keys',
  'activity.kind',
  'activity.model',
  'activity.probe',
  'activity.racing',
  'activity.started_at',
  'aux_replies[].at',
  'aux_replies[].failed',
  'aux_replies[].first_s',
  'aux_replies[].for',
  'aux_replies[].model',
  'aux_replies[].reason',
  'aux_replies[].task',
  'aux_replies[].total_s',
  'credentials.providers[].benched',
  'credentials.providers[].keys',
  'credentials.providers[].provider',
  'events[].at',
  'events[].kind',
  'fallback.entries[].busy_kind',
  'fallback.entries[].busy_until',
  'fallback.entries[].identity',
  'fallback.entries[].marked',
  'fallback.entries[].probe_at',
  'fallback.missing',
  'fallback.state',
  'fallback.warning',
  'fallback.why',
  'lifetime.replies',
  'lifetime.saved',
  'lifetime.since',
  'next_model',
  'pools[].daily_limit',
  'pools[].daily_scope',
  'pools[].healthy',
  'pools[].identity',
  'pools[].idle_for_s',
  'pools[].in_flight',
  'pools[].key_states',
  'pools[].keys',
  'pools[].limit_group',
  'pools[].reserve_keys',
  'pools[].sent_24h',
  'pools[].soonest_s',
  'quota_use.models',
  'quota_use.since',
  'quota_use.stopped',
  'quota_use.suggestion',
  'replies[].at',
  'replies[].attempts',
  'replies[].back_to',
  'replies[].backup',
  'replies[].cut',
  'replies[].failed',
  'replies[].first_s',
  'replies[].for',
  'replies[].main',
  'replies[].model',
  'replies[].reason',
  'replies[].total_s',
  'replies[].waited_s',
  'replies[].why',
  'speed.cap_pct',
  'speed.hour.extra_pct',
  'speed.hour.replies',
  'speed.hour.rescue',
  'speed.hour.rescue_won',
  'speed.mode',
  'speed.paused_until',
  'speed.since_start.extra_pct',
  'totals.physical_keys',
  'totals.physical_ready'
]

/** Which model's key table is open. A module atom, like the tab: it survives a re-render. */
const $openRing = atom('')

/** 1.9.1.6: the shared limit under the pointer; the rings that share it light up together. */
const $litGroup = atom('')

/** Whether the old detail cards (neighbours, what KAME can see, this process) are unfolded. */
const $detailsOpen = atom(true)

const RING_COLOUR = {
  answered: '#22c55e',
  bad: 'var(--ui-red, #ef4444)',
  day: 'var(--ui-text-quaternary, #6f655a)',
  ready: '#38bdf8',
  rest: '#f59e0b'
}

/** Per key state: how it is drawn (colour AND shape, so nobody needs to tell colours apart) and
 *  how it reads. `width` is the stroke; `dash` makes a dotted arc. */
const KEY_STATE = {
  d: { colour: RING_COLOUR.day, dash: '1.2 2.6', glyph: '┈', label: 'out for today', width: 6 },
  f: { colour: RING_COLOUR.ready, dash: null, glyph: '◉', label: 'answering now', width: 9 },
  o: { colour: RING_COLOUR.bad, dash: '1.2 2.6', glyph: '×', label: 'out of rotation — replace it', width: 6 },
  r: { colour: RING_COLOUR.ready, dash: null, glyph: '●', label: 'ready', width: 9 },
  s: { colour: RING_COLOUR.rest, dash: null, glyph: '◦', label: 'resting', width: 4.5 },
  x: { colour: RING_COLOUR.bad, dash: null, glyph: '×', label: 'refused — still being tried', width: 4.5 }
}

const KEY_ORDER = ['f', 'r', 's', 'd', 'x', 'o']

/** 1.9.1.6 (owner points 216-224): a ready key's colour is its provider's, close to the brand, never orange, red or the
 *  answered green (those say resting, refused, answered). `[name, slot of the palette]`; two providers on one screen
 *  never share a colour while the palette lasts, and the name beside the dot says it without colours. */
const PROVIDER_PALETTE = ['#38bdf8', '#8b7cf6', '#14b8a6', '#ec6fb1', '#84cc16', '#4f7cff', '#c65cf0']
const PROVIDER_LOOK = {
  'a0-venice': ['Agent Zero API', 0],
  alibaba: ['Alibaba', 1],
  anthropic: ['Anthropic', 3],
  arcee: ['Arcee', 2],
  azure: ['Azure', 5],
  bedrock: ['Bedrock', 3],
  cerebras: ['Cerebras', 3],
  cohere: ['Cohere', 2],
  cometapi: ['CometAPI', 6],
  commandcode: ['Command Code', 1],
  deepinfra: ['DeepInfra', 5],
  deepseek: ['DeepSeek', 5],
  fireworks: ['Fireworks', 1],
  github: ['GitHub', 6],
  gmi: ['GMI', 2],
  google: ['Google', 0],
  groq: ['Groq', 2],
  huggingface: ['Hugging Face', 4],
  kilocode: ['Kilo Code', 4],
  llamacpp: ['llama.cpp', 6],
  lmstudio: ['LM Studio', 1],
  'meta-ai': ['Meta AI', 5],
  minimax: ['MiniMax', 3],
  mistral: ['Mistral', 6],
  moonshot: ['Moonshot', 5],
  nebius: ['Nebius', 4],
  nous: ['Nous', 1],
  novita: ['Novita', 2],
  nvidia: ['NVIDIA', 4],
  ollama: ['Ollama', 4],
  omlx: ['oMLX', 0],
  openai: ['OpenAI', 2],
  'opencode-zen': ['OpenCode Zen', 2],
  openrouter: ['OpenRouter', 1],
  perplexity: ['Perplexity', 2],
  sambanova: ['SambaNova', 3],
  stepfun: ['StepFun', 0],
  'tencent-tokenhub': ['Tencent', 0],
  together: ['Together', 5],
  upstage: ['Upstage', 1],
  venice: ['Venice', 6],
  vercel: ['Vercel', 5],
  vllm: ['vLLM', 0],
  xai: ['xAI', 6],
  xiaomi: ['Xiaomi', 3],
  zai: ['Z.ai', 5]
}
/** Other names the two apps give the same provider. */
const PROVIDER_SAME = {
  'ai-gateway': 'vercel',
  'alibaba-coding-plan': 'alibaba',
  'azure-foundry': 'azure',
  gemini: 'google',
  'github-copilot': 'github',
  'google-gemini': 'google',
  'hosted-vllm': 'vllm',
  'kimi-coding': 'moonshot',
  'llama-cpp': 'llamacpp',
  'llama.cpp': 'llamacpp',
  'lm-studio': 'lmstudio',
  'nebius-token-factory': 'nebius',
  'nvidia-nim': 'nvidia',
  'ollama-cloud': 'ollama',
  'openai-codex': 'openai',
  'qwen-oauth': 'alibaba',
  veniceai: 'venice',
  vertex: 'google',
  'x-ai': 'xai',
  'z-ai': 'zai',
  'zai-coding': 'zai'
}

function providerIdOf(identity) {
  const id = String(identity || '').toLowerCase().split(':')[0].replace(/_/g, '-')

  return PROVIDER_SAME[id] ?? id
}

/** Models on the person's own machine (`core/fallback_chain.LOCAL_PROVIDERS`): no key, so nothing to rotate or count. */
const LOCAL_PROVIDERS = new Set([
  'ollama', 'llama-cpp', 'llamacpp', 'llama.cpp', 'lmstudio', 'lm-studio', 'vllm', 'sglang', 'localai', 'koboldcpp',
  'tabbyapi', 'oobabooga', 'text-generation-webui', 'jan', 'gpt4all', 'mlx', 'local'
])
const NO_KEY_WORD = identity =>
  LOCAL_PROVIDERS.has(String(identity || '').toLowerCase().split(':')[0].replace(/_/g, '-')) ? 'local model · no key to rotate' : 'not used yet'

/** `{ provider: { colour, name } }` for these models, in their order. Pure. */
function providerLooks(identities) {
  const ids = [...new Set((identities ?? []).map(providerIdOf).filter(Boolean))]
  const slots = {}
  const free = () => PROVIDER_PALETTE.findIndex((_, slot) => !Object.values(slots).includes(slot))

  for (const id of ids) {
    const wish = PROVIDER_LOOK[id]?.[1]

    if (wish !== undefined && !Object.values(slots).includes(wish)) slots[id] = wish
  }

  ids.forEach((id, index) => {
    if (slots[id] === undefined) slots[id] = free() < 0 ? index % PROVIDER_PALETTE.length : free()
  })

  return Object.fromEntries(
    ids.map(id => {
      const words = id.replace(/[-_]+/g, ' ')

      return [id, { colour: PROVIDER_PALETTE[slots[id]], name: PROVIDER_LOOK[id]?.[0] ?? words.charAt(0).toUpperCase() + words.slice(1) }]
    })
  )
}

/** The looks of every model the panel draws, so the Overview and the mini menu give a provider one colour. */
function screenLooks(snap) {
  const { also, main } = ringModels(snap)

  return providerLooks([...main, ...also].map(model => model.identity))
}

/** The limit these models share, or '': only when the provider's own refusal said it is the whole key's. */
function limitGroup(model) {
  return String(model?.pool?.limit_group || '')
}

const SHARED_LIMIT = "The provider counts one limit per key for these models, not one per model."

/** The dots that name each provider's colour. */
function ProviderDots({ className, looks }) {
  return h(
    'span',
    { className: cn('inline-flex flex-wrap items-center gap-x-3 gap-y-1', className) },
    ...Object.entries(looks).map(([id, look]) =>
      h(
        'span',
        { className: 'inline-flex items-center gap-1', key: id },
        h('span', {
          'aria-hidden': 'true',
          key: 'dot',
          style: { backgroundColor: look.colour, borderRadius: '9999px', display: 'inline-block', height: '8px', width: '8px' }
        }),
        look.name
      )
    )
  )
}

/** What tripped a key, in two or three words - the long sentences live in the Events tab. */
const KIND_SHORT = {
  auth: 'refused as a credential',
  billing: 'out of credit',
  daily: 'daily quota spent',
  denied: 'refused',
  empty: 'empty answer',
  insufficient_quota: 'out of credit',
  other: 'refused',
  per_minute: 'per-minute limit',
  rate_limit: 'rate limit',
  revoked: 'key revoked',
  server: 'provider error',
  timeout: 'timed out'
}

/** Seconds from now to an epoch deadline, never negative; null when there is no deadline. */
function untilEpoch(epoch, nowMs) {
  return typeof epoch === 'number' && Number.isFinite(epoch) ? Math.max(0, epoch - nowMs / 1000) : null
}

/** 1.9.1.0 defect E (owner point 112): the model the next chat reply starts on. The backend's `next_model` is the
 *  decision core's own rank; an older backend has none, and Hermes just opened neither: then the first model that reads
 *  good is taken (a model the core still holds busy reads busy: `modelState`, `marked`). 1.9.1.9: one not asked since the
 *  start has no pool and is good when its provider's keys are ready; the small menu said "No model can answer right now"
 *  above 14 ready keys. `undefined` when no model is usable, or nothing at all was asked yet. */
function nextReplyOf(snap, models, nowMs) {
  const named = String(snap?.next_model || '').toLowerCase()

  if (named) {
    // the core names a chain entry in lower case (core/walk.py); KAME may add a region to an identity
    const same = id => id === named || id.startsWith(`${named}:`) || named.startsWith(`${id}:`)
    const hit = models.find(m => same(String(m.identity || '').toLowerCase()))

    if (hit) return hit
  }

  const begun = models.some(model => model.pool)
  const unasked = ({ entry, identity }) =>
    begun && !entry?.account && !entry?.marked && !untilEpoch(entry?.busy_until, nowMs) && providerKeysOf(snap, identity)?.ready > 0
  const lead = models.find(model => (model.pool ? modelState(model, snap, nowMs).tone === 'good' : unasked(model)))

  if (!lead || lead === models[0] || !isReserve(snap, lead.identity)) return lead

  // as the core's `next_lead`: a model in reserve comes after one whose old overload is over
  return models.find(({ entry, identity, pool }) => entry?.marked && !untilEpoch(entry.busy_until, nowMs) && !isReserve(snap, identity) &&
    poolKeyCount(pool, snap, identity).ready > 0) ?? lead
}

/** The pool a list entry (or an activity identity) belongs to: KAME suffixes some identities. */
function poolOf(snap, identity) {
  return (snap?.pools ?? []).find(
    pool => pool.identity === identity || pool.identity.startsWith(`${identity}:`) || identity?.startsWith(`${pool.identity}:`)
  )
}

/** 1.9.1.3 (owner point 138): the models being asked right now. The backend lists them in `activity.asking` (the
 *  open requests; only the winner once one answered); `activity.identity` is the request sent LAST, which is a probe
 *  or a model asked beside the lead while the lead still answers. An older backend has no list: its identity. */
function askingNow(snap) {
  const activity = snap?.activity

  if (!activity) return []
  if (Array.isArray(activity.asking)) return activity.asking.map(id => String(id || '')).filter(Boolean)

  return activity.identity ? [String(activity.identity)] : []
}

/** 1.9.1.3: whether a ring's model is one being asked now (its pool, or its name when it has no pool yet). */
function isAsked(snap, model) {
  const plain = id => String(id || '').toLowerCase().replace(/:global$/, '')

  return askingNow(snap).some(id =>
    model?.pool ? poolOf(snap, id)?.identity === model.pool.identity : Boolean(model?.identity) && plain(id) === plain(model.identity)
  )
}

/** The arcs of one ring: one per key (in the stable order the backend gives), or - past 40 keys,
 *  where a ring of slivers is noise - one proportional arc per state. Angles are degrees from
 *  12 o'clock, clockwise. `whole` (1.9.1.6): the limit is the key's, shared by its models, so no slices.
 *  Pure; exported for the node checks. */
function ringSegments(keyStates, whole = false) {
  const states = Array.isArray(keyStates) ? keyStates : []
  const total = states.length

  if (!total) {
    return []
  }

  if (total > 40 || whole) {
    const counts = {}

    for (const row of states) {
      counts[row[1]] = (counts[row[1]] ?? 0) + 1
    }

    let at = 0

    return KEY_ORDER.filter(code => counts[code]).map(code => {
      const span = (counts[code] / total) * 360
      const out = { code, count: counts[code], end: at + span - 1, start: at + 1 }

      at += span

      return out
    })
  }

  const slot = 360 / total
  const gap = total === 1 ? 0 : Math.min(2, slot / 3)

  return states.map((row, index) => ({
    code: row[1],
    count: 1,
    end: (index + 1) * slot - gap / 2,
    fingerprint: row[0],
    start: index * slot + gap / 2,
    until: row[2]
  }))
}

/** SVG path of an arc on the ring (radius `r`, centre 50,50). */
function arcPath(r, from, to) {
  const point = angle => {
    const a = (angle * Math.PI) / 180

    return [50 + r * Math.sin(a), 50 - r * Math.cos(a)].map(n => n.toFixed(2)).join(' ')
  }

  return `M ${point(from)} A ${r} ${r} 0 ${to - from > 180 ? 1 : 0} 1 ${point(to)}`
}

/** The models to draw, in the order of the user's fallback list; pools KAME served that are not in
 *  the list go in `also`. Without a list: the pools seen, the freshest first. */
function ringModels(snap) {
  const entries = snap?.fallback?.entries ?? []
  const pools = snap?.pools ?? []
  const used = new Set()
  const main = []

  entries.forEach((entry, index) => {
    const pool = poolOf(snap, entry.identity)

    if (pool) {
      used.add(pool.identity)
    }

    main.push({ entry, identity: entry.identity, pool, rank: index + 1 })
  })

  const rest = pools.filter(pool => !used.has(pool.identity))

  if (!entries.length) {
    return {
      also: [],
      main: [...rest]
        .sort((a, b) => (a.idle_for_s ?? 1e12) - (b.idle_for_s ?? 1e12))
        .map((pool, index) => ({ entry: null, identity: pool.identity, pool, rank: index + 1 }))
    }
  }

  return { also: rest.map(pool => ({ entry: null, identity: pool.identity, pool, rank: 0 })), main }
}

/** How many keys of a pool are in each state: `{ r, f, s, d, x, o }`. */
function keyCounts(pool) {
  const out = { d: 0, f: 0, o: 0, r: 0, s: 0, x: 0 }

  for (const row of pool?.key_states ?? []) {
    out[row[1]] = (out[row[1]] ?? 0) + 1
  }

  return out
}

/**
 * 1.8.4.0 (U1). The ONE fraction the header, the chip and the strip all say: the keys of the model
 * the next reply goes to. When there is no such model (nothing ready, or nothing asked yet), the
 * physical keys over all models, each key counted once. Pure; exported for the node checks.
 */
function oneCount(snap, nowMs) {
  const totals = snap?.totals ?? {}
  const models = snap?.installed ? ringModels(snap).main : []
  const usable = nextReplyOf(snap, models, nowMs)

  // 1.9.1.6: a model with no pool yet counts its provider's keys, never the keys of the models beside it
  const { ready, total } = usable ? poolKeyCount(usable.pool, snap, usable.identity) : { ready: 0, total: 0 }

  if (total) return { model: usable.identity, ready, total }

  // 1.9.0.9: no pool row yet (just restarted, nothing asked) but the binding already saw the keys: count those, less
  // any the host benched (his Hermes after its update, 2026-12-11, read "0 of 0 keys ready" with 14 keys seen)
  const seen = (snap?.credentials?.providers ?? []).filter(p => Number(p?.keys) > 0)
  if (!(totals.physical_keys ?? totals.keys) && seen.length) {
    const total = seen.reduce((sum, p) => sum + Number(p.keys), 0)

    return { model: null, ready: Math.max(0, total - seen.reduce((sum, p) => sum + (Number(p.benched) || 0), 0)), total }
  }

  return {
    model: null,
    ready: totals.physical_ready ?? totals.ready ?? totals.healthy ?? 0,
    total: totals.physical_keys ?? totals.keys ?? 0
  }
}

/**
 * 1.9.0.3 (C5). The hover of a model that is skipped for a while: what "slow to start" and "overloaded" mean.
 * `undefined` for every other state. Pure; exported for the node checks.
 */
function modelStateTitle(model, nowMs) {
  const entry = model.entry
  const busy = untilEpoch(entry?.busy_until, nowMs)

  if (!model.pool || !busy) return undefined

  return entry?.busy_kind === 'slow'
    ? 'This model did not say its first word within the wait limit, so the next replies start on another model ' +
        `of your list for a while. It is asked again after ${duration(busy)}.`
    : "The provider answered 'overloaded' or timed out on several keys. Each key rests 1 s; the model is skipped for a while."
}

/** What a model is doing, in a few words: `{ word, tone }`. Pure; exported for the node checks. */
function modelState(model, snap, nowMs) {
  const { entry, pool } = model
  const busy = untilEpoch(entry?.busy_until, nowMs)

  // 1.9.1.9: a model the ledger on disk still holds busy says so, asked since the start (a pool) or not
  if (!pool && (entry?.account || !(busy || entry?.marked))) {
    return { tone: 'quiet', word: entry?.account ? 'your account · no key to rotate' : NO_KEY_WORD(model.identity) }
  }

  if (busy) {
    const again = untilEpoch(entry?.probe_at, nowMs)

    return entry?.busy_kind === 'slow'
      // 1.9.0.3 (C5): "slow today" and "busy" said little; the words now say what happened.
      ? { tone: 'warn', word: `slow to start (no first word in time) — skipped for ${duration(busy)}` }
      : {
          tone: 'warn',
          word: again
            ? `overloaded (the provider said so) — asked again in ${duration(again)}`
            : 'overloaded (the provider said so) — asked again soon'
        }
  }

  if (entry?.marked) {
    // 1.9.1.0 defect E: the core still holds it busy (its wait is over, it is not asked until a probe or a leg
    // asks it). 1.9.1.3: it says "overloaded" in yellow, as while its wait ran, in both ports alike.
    return { tone: 'warn', word: 'overloaded earlier — asked again before it is used' }
  }

  const counts = keyCounts(pool)
  const ready = counts.r + counts.f
  const total = pool.keys ?? 0

  if (total && counts.d >= total - counts.o - counts.x && !ready && counts.d) {
    return { tone: 'bad', word: 'out for today' }
  }

  if (!ready && total) {
    const soonest = Math.min(
      ...(pool.key_states ?? []).filter(row => row[2]).map(row => untilEpoch(row[2], nowMs) ?? Infinity),
      Infinity
    )

    return {
      tone: 'bad',
      word: Number.isFinite(soonest) ? `resting — first key back in ${duration(soonest)}` : 'resting'
    }
  }

  return { tone: 'good', word: 'ready' }
}

/** 1.9.0.9: whether `identity`'s model wrote the newest reply in the last 20 s (the ring's green halo). Pure. */
function justAnswered(snap, identity, nowMs) {
  // 1.9.1.8: of the chat on screen, when Hermes says which that is (`chat_id`, `chatSnapNow`)
  const row = (snap?.replies ?? []).find(one => !snap.chat_id || !one?.chat || one.chat === snap.chat_id)
  if (!row || row.failed || typeof row.at !== 'number') return false
  if (nowMs / 1000 - row.at > 20) return false

  return String(row.model ?? '').toLowerCase() === modelOnly(identity).toLowerCase()
}

/** The sentence a screen reader gets for a ring (the SVG itself is hidden from it). */
function ringAria(model, snap, nowMs) {
  const { counts, ready, total } = poolKeyCount(model.pool, snap, model.identity)
  const state = modelState(model, snap, nowMs)
  const parts = [
    `${modelOnly(model.identity)}${model.rank === 1 ? ', your model (0)' : model.rank ? `, number ${model.rank - 1} in your fallback list` : ''}`,
    total ? `${ready} of ${total} keys ready` : 'no key used yet',
    counts.s ? `${counts.s} resting` : '',
    counts.d ? `${counts.d} out for today` : '',
    counts.x + counts.o ? `${counts.x + counts.o} to replace` : '',
    state.word,
    isAsked(snap, model)
      ? 'Answering now'
      : ''
  ]

  return parts.filter(Boolean).join(', ')
}

/** The activities that say why the reply is not simply asking its own model (`core/walk.py` `_why_moved`, `locked`). */
const MOVED_KINDS = ['beside', 'locked', 'out_of_day', 'overloaded', 'slower']

/** The three lines at the top of the Overview: what is happening, anything wrong, what is next.
 *  Pure (the node checks call it with fixtures). `icon` is a character, never colour alone. */
function nowSentences(snap, nowMs) {
  const nowSec = nowMs / 1000
  const activity = shownActivity(snap?.activity)
  const entries = snap?.fallback?.entries ?? []
  const models = ringModels(snap).main
  const usable = nextReplyOf(snap, models, nowMs)
  const usableKeys = usable ? poolKeyCount(usable.pool, snap, usable.identity) : null
  const first = models[0]

  // -- line 1: what is happening --------------------------------------------------------
  let icon = '●'
  // Nothing has been asked yet (first run): not a fault, so it must not read like one.
  const untouched = models.every(model => !model.pool)
  let line1 = usable
    ? `Ready — your next reply goes to ${modelOnly(usable.identity)}` +
      (usableKeys.total ? ` (${usableKeys.ready} of ${usableKeys.total} keys ready).` : '.')
    : untouched
      ? `Ready — nothing has been asked yet.${first ? ` Your first reply goes to ${modelOnly(first.identity)}.` : ''}`
      : 'Nothing is ready right now — see the models below.'
  const lastReply = (snap?.replies ?? [])[0]

  if (activity?.kind === 'calling' && Array.isArray(activity.racing) && activity.racing.length) {
    // decisions/0032 B5: the best model is silent and others of the list joined the reply.
    icon = '◐'
    const started = typeof activity.started_at === 'number' ? Math.max(0, nowSec - activity.started_at) : null
    const joined = activity.racing
    const last = joined[joined.length - 1]
    const earlier = joined.slice(0, -1)

    line1 =
      (earlier.length
        ? `${activity.model} and ${earlier.join(' and ')} are slow to start — ${last} joined`
        : `${activity.model} is late — ${last} races it`) +
      (started !== null ? ` — ${started.toFixed(1)} s` : '')
  } else if (activity?.kind === 'calling' && typeof activity.probe === 'string' && activity.probe) {
    // decisions/0032 C: the reply started on the next model; the best one, busy a moment ago, is
    // being asked again beside it. The home model is not late - say so.
    icon = '◐'
    const started = typeof activity.started_at === 'number' ? Math.max(0, nowSec - activity.started_at) : null

    line1 = `Answering with ${activity.model} — asking ${activity.probe} again beside it` + (started !== null ? ` — ${started.toFixed(1)} s` : '')
  } else if (activity?.kind === 'calling') {
    icon = '◐'
    const started = typeof activity.started_at === 'number' ? Math.max(0, nowSec - activity.started_at) : null

    line1 =
      `${activity.background ? 'Background job on' : 'Answering with'} ${activity.model}` +
      (activity.key ? ` — key ${String(activity.key).replace(/^key:/, '')}` : '') +
      (started !== null ? ` — ${started.toFixed(1)} s` : '') +
      (activity.attempt > 1 ? ` (try ${activity.attempt})` : '')
  } else if (activity?.kind === 'waiting') {
    icon = '⏸'
    const eta = untilEpoch(snap.updated_at + (activity.eta_s ?? 0), nowMs)

    line1 = `Every key is resting — back in ${eta === null ? 'a moment' : duration(eta)}. Nothing is spent while waiting. Esc stops.`
  } else if (activity?.kind === 'stitching') {
    icon = '◐'
    line1 = `The provider cut the answer after ${activity.characters} characters. Continuing it on another key — you should see one unbroken reply.`
  } else if (MOVED_KINDS.includes(activity?.kind)) {
    // 1.9.1.6 (seen in the owner's Hermes): these fell to "Ready" or "Nothing is ready" while the reply was awaited.
    icon = '◐'
    const started = typeof activity.started_at === 'number' ? Math.max(0, nowSec - activity.started_at) : null
    const words = liveWords(activity, activity.kind, null)

    // only the verb is raised: a sentence that starts with a model keeps the model's own name
    line1 = words.replace(/^(asking|waiting)\b/, verb => verb[0].toUpperCase() + verb.slice(1)) + (started !== null ? ` — ${started.toFixed(1)} s` : '')
  } else if (lastReply && lastReply.for && nowSec - lastReply.at < 120) {
    icon = '→'
    line1 = `${shownName(lastReply.model)} answered for ${shownName(lastReply.for)} — ${(lastReply.total_s ?? 0).toFixed(1)} s.`
  }

  // -- line 2: the worst thing wrong, only one --------------------------------------------
  const counts = (snap?.pools ?? []).reduce(
    (sum, pool) => {
      const c = keyCounts(pool)

      sum.replace += c.x + c.o
      if (c.d) sum.today.push(`${c.d} of ${pool.keys} keys of ${modelOnly(pool.identity)}`)

      return sum
    },
    { replace: 0, today: [] }
  )
  // 1.9.1.3: "overloaded earlier" (the wait is over) is the row's word, not a line of its own: it may stay for days
  // 1.9.1.9: and only of a model the next reply passes over; one further down the list has it on its own row
  const passed = models.includes(usable) ? models.slice(0, models.indexOf(usable)) : models
  const busyModel = passed.find(model => {
    const word = modelState(model, snap, nowMs).word

    return (word.startsWith('overloaded') && !word.startsWith('overloaded earlier')) || word.startsWith('slow')
  })
  const paused = Object.entries(snap?.speed?.paused_until ?? {}).find(([, until]) => until > nowSec)
  let line2 = 'Nothing wrong.'
  let tone = 'good'

  if (snap?.build?.complete === false) {
    line2 = 'This install is incomplete — API Rotation is not rotating.'
    tone = 'bad'
  } else if (ageSeconds(snap, nowMs) > STALE_AFTER_S) {
    line2 = `This reading is ${duration(ageSeconds(snap, nowMs))} old — Hermes may be restarting.`
    tone = 'warn'
  } else if (snap && snap.installed === false) {
    line2 = 'API Rotation is loaded but not rotating — see the note below.'
    tone = 'warn'
  } else if (models.length && !usable && !untouched) {
    // 1.9.1.6: a model held busy counts with no pool too (not called since Hermes started, its refusals are older)
    const everyoneBusy = models.every(model => untilEpoch(model.entry?.busy_until, nowMs) || model.entry?.marked)

    line2 = everyoneBusy
      ? 'Every model is busy — API Rotation keeps asking, your best first, until one answers.'
      : 'No model can answer right now — API Rotation waits for the first key to come back.'
    tone = 'bad'
  } else if (counts.replace > 0) {
    line2 = `${count(counts.replace, 'key', 'keys')} to replace — the provider refused ${counts.replace === 1 ? 'it' : 'them'} as credentials.`
    tone = 'bad'
  } else if (busyModel) {
    line2 = `${modelOnly(busyModel.identity)} is ${modelState(busyModel, snap, nowMs).word.split(' —')[0]} — your next model answers meanwhile.`
    tone = 'warn'
  } else if (counts.today.length) {
    // 1.9.1.6: a quota is a key's on one model; the old line added them up ("13 keys are out" of 14 with 9 ready)
    line2 = `${counts.today.length === 1 ? `${counts.today[0]} are` : `Some keys of ${counts.today.length} models are`} out of quota for today — the others carry on.`
    tone = 'warn'
  } else if (paused) {
    line2 = `Backup requests are paused on ${modelOnly(paused[0])} for ${duration(paused[1] - nowSec)} — a key hit a rate limit.`
    tone = 'warn'
  }

  // -- line 3: what happens next, unless line 1 has just named that model (owner point 280: nothing said twice) ----
  const named = usable && line1.split(' ').some(word => word.replace(/\.$/, '') === modelOnly(usable.identity))
  let line3 = usable && !named ? `Next reply: ${modelOnly(usable.identity)}.` : ''

  if (snap?.fallback && snap.fallback.state !== 'on' && snap.fallback.why) {
    line3 = snap.fallback.why
  } else if (first && entries.length > 1 && modelState(first, snap, nowMs).tone === 'warn') {
    const again = untilEpoch(first.entry?.probe_at, nowMs)
    const next = models.find(model => model !== first && model.pool && modelState(model, snap, nowMs).tone === 'good')

    line3 =
      `If ${modelOnly(first.identity)} stays busy, the next reply starts on ${next ? modelOnly(next.identity) : 'the next model'}` +
      (again ? `; ${modelOnly(first.identity)} is asked again in ${duration(again)}.` : '.')
  }

  // -- a quiet note: only when Hermes cannot reach the whole fallback list (decisions/0032 D) -----
  const note = typeof snap?.fallback?.warning === 'string' ? snap.fallback.warning : ''

  return { icon, line1, line2, line3, note, tone }
}

/** Three short lines. The first is the answer to "what is it doing"; the other two only matter if
 *  the first does not already say it. */
function NowStrip({ snap }) {
  const now = useValue($now)
  const said = nowSentences(snap, now)

  return h(
    'section',
    {
      className: cn(
        'rounded-lg border p-4',
        said.tone === 'bad'
          ? 'border-destructive/40 bg-destructive/5'
          : 'border-(--ui-stroke-tertiary) bg-(--ui-bg-tertiary)/40'
      ),
      key: 'now-strip'
    },
    h(
      'p',
      { className: 'flex items-baseline gap-2 text-base text-(--ui-text-primary)', key: 'line1' },
      h('span', { 'aria-hidden': 'true', className: 'text-(--ui-text-tertiary)', key: 'icon' }, said.icon),
      said.line1
    ),
    h(
      'p',
      {
        className: cn(
          'mt-1 text-sm',
          said.tone === 'bad' ? 'text-destructive' : said.tone === 'warn' ? 'text-amber-500' : 'text-(--ui-text-secondary)'
        ),
        key: 'line2'
      },
      said.line2
    ),
    said.line3
      ? h('p', { className: 'mt-0.5 text-sm text-(--ui-text-tertiary)', key: 'line3' }, said.line3)
      : null,
    said.note
      ? h('p', { className: 'mt-1 text-xs text-(--ui-text-quaternary)', key: 'note' }, said.note)
      : null
  )
}

/** Requests of the last day per model, chat vs background jobs, summed over the live Hermes
 *  processes of THIS profile (the Desktop and the gateway share the keys; the title that
 *  hammered the best model ran in the gateway). Pure: the document in, plain numbers out.
 *  `forEntry(identity)` matches a ring's chain entry to the pools' `:global`-style identities. */
function quotaShare(document, nowMs = Date.now()) {
  const live = Object.values(document?.processes ?? {}).filter(
    section => section && typeof section === 'object' && nowMs / 1000 - (section.updated_at ?? 0) <= SECTION_STALE_S
  )
  const models = new Map()
  const stopped = {}
  let since = 0
  let suggestion = null
  // A document with no live `processes` (an older build, a fixture): the top-level fields are the
  // one process that wrote it.
  const sections = live.length ? live : document && typeof document === 'object' && document.quota_use ? [document] : []

  for (const section of sections.sort((a, b) => (b.updated_at ?? 0) - (a.updated_at ?? 0))) {
    const use = section.quota_use

    if (!use || typeof use !== 'object') {
      continue
    }

    since = since ? Math.min(since, use.since || since) : use.since || 0
    suggestion = suggestion ?? (typeof use.suggestion === 'string' && use.suggestion ? use.suggestion : null)

    for (const [task, count] of Object.entries(use.stopped ?? {})) {
      stopped[task] = (stopped[task] ?? 0) + (Number(count) || 0)
    }

    for (const [identity, row] of Object.entries(use.models ?? {})) {
      const into = models.get(identity) ?? { main: 0, side: 0, tasks: {} }

      into.main += Number(row?.main) || 0
      into.side += Number(row?.side) || 0

      for (const [task, count] of Object.entries(row?.tasks ?? {})) {
        into.tasks[task] = (into.tasks[task] ?? 0) + (Number(count) || 0)
      }

      models.set(identity, into)
    }
  }

  const forEntry = identity => {
    const sum = { main: 0, side: 0, tasks: {} }

    for (const [name, row] of models) {
      if (name === identity || name.startsWith(`${identity}:`) || identity.startsWith(`${name}:`)) {
        sum.main += row.main
        sum.side += row.side

        for (const [task, count] of Object.entries(row.tasks)) {
          sum.tasks[task] = (sum.tasks[task] ?? 0) + count
        }
      }
    }

    const total = sum.main + sum.side

    return { ...sum, pct: total ? Math.round((100 * sum.side) / total) : 0, total }
  }

  return { forEntry, models, since, stopped, suggestion }
}

/** `08:10` from epoch seconds, in the viewer's own clock. */
function clockOf(epochSeconds) {
  try {
    return new Date(epochSeconds * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  } catch {
    return ''
  }
}

/** A model's side-job line under its ring: only when background jobs are a real share. */
function sideJobsLine(share, identity) {
  const row = share.forEntry(identity)

  return row.side >= 10 && row.pct >= 10
    ? `side jobs: ${row.pct}% of requests since ${clockOf(share.since)}`
    : null
}

/** One model as a ring: one segment per key. The SVG is decoration; the button carries the words. */
/** 1.9.1.1 (owner point 121): one model's ring as the Overview draws it - a segment per key, the halo while it is
 *  asked (pulsing), green just after it answered, dashed while busy - for the Overview and the mini menu alike.
 *  `size` is the svg's size class. 1.9.1.6: ready keys in the provider's colour, one piece when the limit is shared,
 *  and a thin outer line (`lit`) while a model of the same shared limit is under the pointer.
 *  Returns { svg, answering, answered }. */
function ringArt(model, snap, now, size, lit = false) {
  const small = !model.rank
  const whole = Boolean(limitGroup(model))
  const own = screenLooks(snap)[providerIdOf(model.identity)]?.colour ?? RING_COLOUR.ready
  const pool = model.pool ?? unaskedPool(snap, model.identity)
  const segments = ringSegments(pool?.key_states ?? [], whole)
  const counts = keyCounts(pool)
  const answering = isAsked(snap, model)
  const entry = model.entry
  const busy = untilEpoch(entry?.busy_until, now)
  const total = pool?.keys ?? 0
  const marks = []

  const arcs = segments.map((segment, index) => {
    const style = KEY_STATE[segment.code] ?? KEY_STATE.r
    const colour = style.colour === RING_COLOUR.ready ? own : style.colour
    const middle = (segment.start + segment.end) / 2

    if (segment.code === 'f' || segment.code === 'x' || segment.code === 'o') {
      const a = (middle * Math.PI) / 180

      marks.push(
        segment.code === 'f'
          ? h('circle', { cx: (50 + 47 * Math.sin(a)).toFixed(2), cy: (50 - 47 * Math.cos(a)).toFixed(2), fill: own, key: `m${index}`, r: 2.2 })
          : h('text', {
              fill: RING_COLOUR.bad,
              fontSize: 9,
              key: `m${index}`,
              textAnchor: 'middle',
              x: (50 + 47 * Math.sin(a)).toFixed(2),
              y: (53 - 47 * Math.cos(a)).toFixed(2)
            }, '×')
      )
    }

    if (segments.length === 1 && (segment.count === 1 || whole)) {
      return h('circle', {
        cx: 50,
        cy: 50,
        fill: 'none',
        key: `a${index}`,
        r: 40,
        stroke: colour,
        strokeDasharray: style.dash ?? undefined,
        strokeWidth: style.width
      })
    }

    return h('path', {
      d: arcPath(40, segment.start, segment.end),
      fill: 'none',
      key: `a${index}`,
      stroke: colour,
      strokeDasharray: style.dash ?? undefined,
      strokeWidth: style.width
    })
  })

  const haloColour = busy ? RING_COLOUR.rest : own
  // 1.9.0.9 (owner point 84): plain at a glance which model is being called (a thick pulsing halo) and which one
  // just answered (a green halo for a few seconds), without removing anything
  const answered = !answering && justAnswered(snap, model.identity, now)
  const halo = answering
    ? h('circle', { className: 'animate-pulse', cx: 50, cy: 50, fill: 'none', key: 'halo', r: 47, stroke: haloColour, strokeWidth: 3 })
    : answered
    ? h('circle', { cx: 50, cy: 50, fill: 'none', key: 'halo', r: 47, stroke: RING_COLOUR.answered, strokeWidth: 2.5 })
    : busy
      ? h('circle', {
          cx: 50,
          cy: 50,
          fill: 'none',
          key: 'halo',
          r: 47,
          stroke: haloColour,
          strokeDasharray: entry?.busy_kind === 'slow' ? '1 3' : '5 3',
          strokeWidth: 1.4
        })
      : null

  const svg = h(
      'svg',
      {
        'aria-hidden': 'true',
        className: cn('text-(--ui-text-primary)', size ?? (small ? 'size-20' : 'size-28'), !pool && 'opacity-50'),
        key: 'ring',
        viewBox: '0 0 100 100'
      },
      pool
        ? null
        : h('circle', { cx: 50, cy: 50, fill: 'none', key: 'hollow', r: 40, stroke: own, strokeWidth: 3 }),
      lit ? h('circle', { cx: 50, cy: 50, fill: 'none', key: 'lit', r: 49, stroke: own, strokeWidth: 1.6 }) : null,
      halo,
      arcs,
      marks,
      h(
        'text',
        { fill: 'currentColor', fontSize: 24, fontWeight: 600, key: 'ready', textAnchor: 'middle', x: 50, y: 56 },
        pool ? String(counts.r + counts.f) : '–'
      ),
      pool
        ? h('text', { fill: 'currentColor', fontSize: 9, key: 'total', opacity: 0.6, textAnchor: 'middle', x: 50, y: 69 }, `/${total}`)
        : null
    )

  return { answered, answering, svg }
}

function PoolRing({ model, snap, open, onToggle }) {
  const now = useValue($now)
  const sideLine = sideJobsLine(quotaShare(useValue($snapshot), now), model.identity)
  const state = modelState(model, snap, now)
  const small = !model.rank
  const group = limitGroup(model)
  const lit = useValue($litGroup)
  const light = on => () => {
    if (group || lit) $litGroup.set(on ? group : '')
  }
  const { answered, answering, svg } = ringArt(model, snap, now, undefined, Boolean(group) && lit === group)

  return h(
    'button',
    {
      'aria-expanded': open,
      'aria-label': ringAria(model, snap, now),
      className: cn(
        'flex flex-col items-center gap-1 rounded-lg border p-2 text-center transition-colors',
        small ? 'w-28' : 'w-40',
        open ? 'border-(--ui-stroke-secondary) bg-(--ui-bg-quinary)' : 'border-transparent hover:bg-(--ui-bg-quinary)/50'
      ),
      key: model.identity,
      onBlur: light(false),
      onClick: onToggle,
      onFocus: light(true),
      onMouseEnter: light(true),
      onMouseLeave: light(false),
      type: 'button'
    },
    svg,
    h(
      'span',
      { className: 'text-xs font-medium break-all text-(--ui-text-primary)', key: 'name', title: model.identity },
      // 1.9.0.9 (owner point 90): numbered as the Fallback tab, your model 0; pools seen without a list unnumbered
      `${model.rank && model.entry ? `${model.rank - 1} · ` : ''}${modelOnly(model.identity)}`
    ),
    h(
      'span',
      {
        className: cn(
          'text-[0.6875rem] leading-snug',
          state.tone === 'bad' ? 'text-destructive' : state.tone === 'warn' ? 'text-amber-500' : 'text-(--ui-text-tertiary)'
        ),
        key: 'state',
        title: modelStateTitle(model, now)      // 1.9.0.3 (C5)
      },
      answering && state.tone === 'good' ? 'answering now' : answered ? 'answered just now' : state.word
    ),
    group
      ? h('span', { className: 'text-[0.625rem] leading-snug text-(--ui-text-quaternary)', key: 'shared', title: SHARED_LIMIT }, 'shared limit')
      : null,
    sideLine
      ? h('span', { className: 'text-[0.625rem] leading-snug text-(--ui-text-quaternary)', key: 'side' }, sideLine)
      : null
  )
}

/** The key shapes, drawn small, so the colours are never the only code. */
function RingLegend({ ready, shared }) {
  const item = (code, text) =>
    h(
      'span',
      { className: 'inline-flex items-center gap-1', key: code },
      h(
        'svg',
        { 'aria-hidden': 'true', className: 'h-2 w-5', viewBox: '0 0 20 8' },
        h('line', {
          stroke: code === 'r' && ready ? ready : KEY_STATE[code].colour,
          strokeDasharray: KEY_STATE[code].dash ? '1.2 2.2' : undefined,
          strokeWidth: Math.min(7, KEY_STATE[code].width * 0.7),
          x1: 1,
          x2: 19,
          y1: 4,
          y2: 4
        })
      ),
      text
    )

  return h(
    'p',
    { className: 'flex flex-wrap gap-x-4 gap-y-1 text-[0.6875rem] text-(--ui-text-quaternary)', key: 'legend' },
    item('r', 'ready'),
    item('s', 'resting (thin)'),
    item('d', 'out for today (dotted)'),
    item('x', 'refused / replace (×)'),
    shared ? h('span', { key: 'whole', title: SHARED_LIMIT }, 'ring in one piece: models share each key’s limit') : null
  )
}

/** One model's keys, word for word what the old pool row said, plus one line per key and the two
 *  buttons that act on this model only. Keys are never added or removed from here. */
function KeyTable({ model, snap }) {
  const now = useValue($now)
  const [confirming, setConfirming] = useState(false)
  const busyRequest = Boolean(useValue($pending))
  const pool = model.pool
  const entry = model.entry
  const busy = untilEpoch(entry?.busy_until, now)

  if (!pool) {
    return h('p', { className: 'text-sm text-(--ui-text-tertiary)' }, `${modelOnly(model.identity)} has not been used yet — its keys show here after the first call.`)
  }

  const keys = pool.key_states ?? []
  const reserve = new Set(pool.reserve_keys ?? [])
  const sent = sentLine(pool)

  return h(
    'div',
    { className: 'rounded-lg border border-(--ui-stroke-tertiary) p-3', key: `keys-${model.identity}` },
    h(PoolRow, { compact: true, key: 'summary', pool, snap }),
    sent ? h('p', { className: 'mt-2 text-xs text-(--ui-text-secondary)', key: 'sent' }, sent) : null,
    keys.length
      ? h(
          'ul',
          { className: 'mt-2 grid gap-x-6 gap-y-0.5 sm:grid-cols-2', key: 'keys' },
          keys.map(([fingerprint, code, until, kind]) => {
            const style = KEY_STATE[code] ?? KEY_STATE.r
            const left = untilEpoch(until, now)

            return h(
              'li',
              { className: 'flex items-baseline justify-between gap-2 text-xs', key: fingerprint },
              h(
                'span',
                { className: 'font-mono text-(--ui-text-secondary)', key: 'fp' },
                h('span', { 'aria-hidden': 'true', className: 'mr-1.5', key: 'glyph', style: { color: style.colour } }, style.glyph),
                String(fingerprint).replace(/^key:/, '')
              ),
              h(
                'span',
                { className: 'text-right text-(--ui-text-tertiary)', key: 'word' },
                style.label,
                // a refused credential does not come back by waiting: no countdown for it
                left && code !== 'o' && code !== 'x' ? ` · back in ${duration(left)}` : '',
                kind && code !== 'r' && code !== 'f' ? ` · ${KIND_SHORT[kind] ?? kind}` : '',
                // 1.8.4.0 (E4): a key listed in "Reserve keys" is used last
                reserve.has(fingerprint) ? ' · reserve' : ''
              )
            )
          })
        )
      : null,
    h(
      'div',
      { className: 'mt-3 flex flex-wrap items-center gap-2', key: 'actions' },
      confirming
        ? [
            h(
              'span',
              { className: 'text-xs text-(--ui-text-secondary)', key: 'ask' },
              'Its keys start again as if never tried; a key that is really spent is refused again. No key is deleted.'
            ),
            h(
              Button,
              {
                disabled: busyRequest,
                key: 'yes',
                onClick: () => {
                  setConfirming(false)
                  void request('clear_pool', model.identity)
                },
                size: 'sm',
                variant: 'default'
              },
              'Wake it'
            ),
            h(Button, { key: 'no', onClick: () => setConfirming(false), size: 'sm', variant: 'ghost' }, 'Cancel')
          ]
        : h(
            Button,
            { disabled: busyRequest || !rest, key: 'wake', onClick: () => setConfirming(true), size: 'sm', variant: 'outline' },
            'Wake this model'
          ),
      busy && !confirming
        ? h(
            Button,
            {
              disabled: busyRequest || !rest,
              key: 'try',
              onClick: () => void request('forget_busy', model.identity),
              size: 'sm',
              variant: 'outline'
            },
            'Try this model now'
          )
        : null
    ),
    h(
      'p',
      { className: 'mt-2 text-[0.6875rem] text-(--ui-text-quaternary)', key: 'howto' },
      'Keys are added or removed with /kame-keys (or in Hermes’ own key settings); this page never touches one.'
    )
  )
}

/** The ring row: your models in the order of your list, then the pools only background jobs used. */
function ModelRings({ snap }) {
  const open = useValue($openRing)
  const { also, main } = ringModels(snap)
  const everything = [...main, ...also]
  const opened = everything.find(model => model.identity === open)
  const chain = snap?.fallback?.entries?.length > 1
  const looks = screenLooks(snap)
  const shared = everything.some(limitGroup)

  const row = (models, key, label) =>
    models.length
      ? h(
          'div',
          { key },
          label ? h('p', { className: 'mb-1 text-[0.6875rem] text-(--ui-text-quaternary)', key: 'label' }, label) : null,
          h(
            'div',
            { className: 'flex flex-wrap items-start gap-1', key: 'rings' },
            models.map((model, index) => [
              index > 0 && chain && model.rank
                ? h('span', { 'aria-hidden': 'true', className: 'self-center text-(--ui-text-quaternary)', key: `to-${model.identity}` }, '›')
                : null,
              h(PoolRing, {
                key: model.identity,
                model,
                onToggle: () => $openRing.set(open === model.identity ? '' : model.identity),
                open: open === model.identity,
                snap
              })
            ])
          )
        )
      : null

  return Card(
    {
      key: 'models',
      note: chain
        ? 'In the order of your fallback list: API Rotation starts on your model (0) while it answers well, and goes down the list when a model is busy, slow or out of quota.'
        : shared
          ? 'One ring per provider and model.'
          : 'One ring per provider and model. A key spent on one model keeps its allowance on another.',
      title: everything.length
        ? ['Your models', h(ProviderDots, { className: 'ml-3 font-normal tracking-normal normal-case text-(--ui-text-tertiary)', key: 'dots', looks })]
        : 'Your models'
    },
    everything.length
      ? [
          row(main, 'main'),
          row(also, 'also', 'Also used by background jobs'),
          h(RingLegend, { key: 'legend', ready: Object.values(looks)[0]?.colour, shared }),
          opened ? h(KeyTable, { key: `table-${opened.identity}`, model: opened, snap }) : null
        ]
      : h(
          'p',
          { className: 'text-sm text-(--ui-text-tertiary)', key: 'empty' },
          'Nothing recorded yet — no call has been made through a pooled key this session.'
        )
  )
}

/**
 * 1.8.4.0 (E6). The ring detail's one line about volume. Display only: no percentage and no "left"
 * number, because the moment the provider's day resets is not known. Empty for a snapshot that does
 * not carry the number (an older backend).
 */
function sentLine(pool) {
  if (typeof pool?.sent_24h !== 'number') {
    return ''
  }

  const limit = Number(pool.daily_limit)

  return (
    `Sent in the last 24 hours: ${pool.sent_24h.toLocaleString()}.` +
    (limit > 0 ? ` The provider's own limit: ${limit.toLocaleString()} a day per ${pool.daily_scope === 'key' ? 'key' : 'project'}.` : '')
  )
}

/** The last few moves KAME made, in plain words - the story the rings only point at. */
function Moves({ snap }) {
  const now = useValue($now)
  const moves = (snap?.events ?? [])
    .filter(event => ['handover', 'wait', 'switch', 'gave_up', 'surfaced'].includes(event.kind))
    .slice(0, 6)
  const lifetime = lifetimeLine(snap?.lifetime)

  return Card(
    { key: 'moves', title: 'What API Rotation did' },
    moves.length
      ? h(
          'ul',
          { className: 'flex flex-col gap-1', key: 'moves' },
          moves.map((event, index) =>
            h(
              'li',
              { className: 'flex items-baseline justify-between gap-3 text-sm', key: `${event.seq ?? index}` },
              h(
                'span',
                { className: 'text-(--ui-text-secondary)', key: 'text' },
                h('span', { 'aria-hidden': 'true', className: 'mr-2 text-(--ui-text-quaternary)', key: 'icon' }, MOVE_ICON[event.kind] ?? '·'),
                // a move already reads as a sentence; the arrow the Events tab adds would repeat the icon
                (event.kind === 'handover' ? reasonText(event) : eventSentence(event)) || event.kind
              ),
              h('span', { className: 'shrink-0 text-xs text-(--ui-text-quaternary)', key: 'ago' }, ago(now / 1000 - event.at))
            )
          )
        )
      : h('p', { className: 'text-sm text-(--ui-text-tertiary)', key: 'none' }, movesEmptyLine(snap)),
    lifetime
      ? h(
          'p',
          { className: 'mt-2 text-xs text-(--ui-text-tertiary)', key: 'lifetime' },
          lifetime.text,
          lifetime.star
            ? [
                ' ',
                h(
                  'button',
                  {
                    className: 'text-(--ui-text-secondary) underline decoration-dotted underline-offset-2 hover:text-(--ui-text-primary)',
                    key: 'star',
                    onClick: () => openLink(REPO_URL),
                    title: REPO_URL,
                    type: 'button'
                  },
                  lifetime.starText
                )
              ]
            : null
        )
      : null,
    h(
      Button,
      { key: 'all', onClick: () => $tab.set('events'), size: 'sm', variant: 'ghost' },
      'All events →'
    )
  )
}

/**
 * 1.8.4.0 (U2). What "What KAME did" says when there is no move to list. The state decides, so the
 * line is never a claim the screen contradicts. Pure; exported for the node checks.
 */
function movesEmptyLine(snap) {
  const totals = snap?.totals ?? {}
  const replied = (snap?.replies ?? []).length > 0 || Number(snap?.lifetime?.replies ?? 0) > 0

  if (!replied) {
    return 'No replies yet.'
  }

  if ((totals.physical_keys ?? 0) > 0 && !(totals.physical_ready ?? 0)) {
    return 'Waiting for your keys. Nothing went wrong on your side.'
  }

  return 'Nothing to report: every reply went straight out.'
}

/**
 * 1.8.4.0 (U6). The lifetime line under "What KAME did", or null before the first reply. `star` is
 * true from 10 saved replies on: the line then ends with a plain link, in this panel only.
 */
function lifetimeLine(lifetime, locale) {
  const replies = Number(lifetime?.replies ?? 0)

  if (!(replies >= 1)) {
    return null
  }

  const saved = Number(lifetime?.saved ?? 0)
  const since =
    typeof lifetime?.since === 'number' && lifetime.since > 0
      ? new Date(lifetime.since * 1000).toLocaleDateString(locale, { day: 'numeric', month: 'short' })
      : ''

  return {
    star: saved >= 10,
    starText: 'A star helps others find it.',
    text:
      `${since ? `Since ${since}: ` : ''}${replies.toLocaleString(locale)} ${replies === 1 ? 'reply' : 'replies'}, ` +
      `${saved.toLocaleString(locale)} saved from a provider error.`
  }
}

const MOVE_ICON = { gave_up: '■', handover: '→', surfaced: '!', switch: '↻', wait: '⏸' }

/**
 * 1.9.0.3 (C3), 1.9.0.7. What the Speed line says, in parts. Since 1.9.0.7 Speed holds no budget: the decision core
 * keeps the requests it sends for a late reply within a tenth of a model's own, and a reply may need more beside them
 * (a much faster model asked at its own time, a stalled reply asked again up to three times, a refused request replaced). So the
 * line says what was really spent, and how many of those requests went to other models of the list; Saver sends
 * none. Pure; exported for the node checks.
 */
function speedCostParts(speed) {
  // "Save requests" on, by its label: the page spells no stored value of its own (test_v1_2_0, the shelf ids)
  if (!speed || SPEED_LABEL[speed.mode] === 'Saving requests' || !speed.hour) return null

  const hour = speed.hour
  const sinceStart = speed.since_start
  const race = Number(hour.race ?? 0)
  const rescue = Number(hour.rescue ?? 0)

  return {
    main: hour.replies
      ? `Extra requests this hour: +${hour.extra_pct ?? 0}% (${hour.replies} replies).`
      : 'No replies this hour yet.',
    notLimited: race > 0 ? `${race} of them asked ${race === 1 ? 'another model' : 'other models'} of your list.` : '',
    // 1.8.4.3 (L7): a re-ask of a reply that stopped mid-thought is told, and how many paid off.
    rescue: rescue > 0 ? `${rescue} re-asked ${rescue === 1 ? 'a reply that stopped' : 'replies that stopped'} mid-thought.` : '',
    rescueWon: rescue > 0 && Number(hour.rescue_won ?? 0) > 0 ? `${hour.rescue_won} of the re-asks answered first.` : '',
    since:
      sinceStart?.replies && sinceStart.extra_pct !== null && sinceStart.extra_pct !== undefined
        ? `Since Hermes started: +${sinceStart.extra_pct}% extra requests.`
        : '',
    over: false
  }
}

/** What the speed mode has really cost, against what it may. */
function SpeedCost({ snap }) {
  const parts = speedCostParts(snap?.speed)

  if (!parts) {
    return null
  }

  return h(
    'p',
    { className: cn('mt-2 text-xs', parts.over ? 'text-amber-500' : 'text-(--ui-text-secondary)'), key: 'cost' },
    parts.main,
    parts.notLimited
      ? h('span', { className: 'text-(--ui-text-tertiary)', key: 'unlimited' }, ` ${parts.notLimited}`)
      : '',
    parts.rescue ? ` ${parts.rescue}` : '',
    parts.rescueWon ? ` ${parts.rescueWon}` : '',
    parts.since ? ` ${parts.since}` : ''
  )
}

/** Where the quota went: per model, requests since the window began, the share that were background
 *  jobs (titles, summaries...), the jobs KAME stopped early, and a read-only suggestion. */
function BackgroundUse({ snap }) {
  const share = quotaShare(useValue($snapshot), useValue($now))
  const rows = [...share.models.entries()]
    .map(([identity, row]) => ({ identity, ...row, total: row.main + row.side }))
    .filter(row => row.side > 0)
    .sort((a, b) => b.side - a.side)
  const stopped = Object.entries(share.stopped).filter(([, count]) => count > 0)

  if (!rows.length && !stopped.length && !share.suggestion) {
    return null
  }

  const clock = clockOf(share.since)
  const tasks = row =>
    Object.entries(row.tasks)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 3)
      .map(([task, count]) => `${task} ${count}`)
      .join(', ')

  return Card(
    {
      key: 'background-use',
      note: 'Titles, summaries and other side jobs spend the same per-model quota as your chats. Counts come from this profile.',
      title: 'Background jobs and your quota'
    },
    ...rows.map(row =>
      h(
        'p',
        { className: 'text-sm text-(--ui-text-secondary)', key: row.identity },
        `${modelOnly(row.identity)}: ${row.total} requests since ${clock}; ${row.side} (${Math.round((100 * row.side) / row.total)}%) were background jobs - ${tasks(row)}`
      )
    ),
    stopped.length
      ? h(
          'p',
          { className: 'text-sm text-(--ui-text-secondary)', key: 'stopped' },
          `Stopped early to save your keys: ${stopped.map(([task, count]) => `${task} ${count}`).join(', ')}`
        )
      : null,
    share.suggestion
      ? h('p', { className: 'text-sm text-(--ui-text-primary)', key: 'suggestion' }, share.suggestion)
      : null
  )
}

/** The settings that change every conversation, on the first page. The same components as the
 *  Settings tab, so a change here is the same request, validation and hold-what-was-sent. */
function QuickControls({ snap }) {
  const busy = Boolean(useValue($pending))
  const byKey = key => (snap?.settings ?? []).find(setting => setting.key === key)
  const speed = byKey('hedge_mode')
  const notice = byKey('reply_notice')

  // 1.9.1.6 (owner point 281): Fallback's one switch is on the Lanes card above
  return Card(
    { key: 'quick', note: 'The two you may want to change often. Everything else is in Settings.', title: 'Quick controls' },
    speed ? h(StringSetting, { busy, key: 'quick-speed', quick: true, setting: speed }) : null,
    speed ? h(SpeedCost, { key: 'quick-cost', snap }) : null,
    notice ? h(StringSetting, { busy, key: 'quick-notice', quick: true, setting: notice }) : null,
    h(Button, { key: 'all', onClick: () => $tab.set('settings'), size: 'sm', variant: 'ghost' }, 'All settings →')
  )
}

/** The cards the page used to start with, folded under one heading. */
function Details({ children }) {
  const open = useValue($detailsOpen)

  return h(
    'section',
    { className: 'flex flex-col gap-4', key: 'details' },
    h(
      'button',
      {
        'aria-expanded': open,
        className: 'self-start text-xs font-medium tracking-wide text-(--ui-text-secondary) uppercase hover:text-(--ui-text-primary)',
        key: 'toggle',
        onClick: () => $detailsOpen.set(!open),
        type: 'button'
      },
      `${open ? '▾' : '▸'} Details`
    ),
    open ? h('div', { className: 'flex flex-col gap-4', key: 'body' }, children) : null
  )
}

// -- settings ---------------------------------------------------------------

/** The source of a value, as a quiet badge beside it. */
function Source({ setting }) {
  return h(
    Tip,
    {
      label:
        setting.source === 'environment'
          ? `${setting.env} is set in the environment, which outranks everything else.`
          : setting.source === 'config'
            ? 'Set in config.yaml under this plugin. The environment would outrank it.'
            : 'Nothing anywhere mentions this one, so the built-in default is in force.'
    },
    h(
      'span',
      {
        className: cn(
          'rounded px-1.5 py-0.5 text-[0.625rem] whitespace-nowrap',
          setting.source === 'default'
            ? 'text-(--ui-text-quaternary)'
            : 'bg-(--ui-bg-quinary) text-(--ui-text-tertiary)'
        )
      },
      sourceLabel(setting.source)
    )
  )
}

/**
 * One setting, as a row.
 *
 * 1.6.0.1 halved its height. Thirteen settings each carrying a title, a
 * paragraph, two monospace names and a chip made a page that had to be
 * scrolled past to reach the buttons at the bottom, and the density was doing
 * nothing for anybody: the paragraph matters the first time and never again,
 * and the names matter only to somebody typing `/kame set`.
 *
 * So the paragraph is clamped to two lines with the whole of it on hover, the
 * names sit on one muted line beside the source chip, and a row whose value is
 * not the default is marked in the margin — which is the one thing a person
 * scanning this page is actually looking for.
 */
/** 1.9.0.9 (owner point 94): the short sentence of a one-line setting row - its own line, else the first sentence
 *  of its help. Pure. */
function settingLine(setting) {
  if (setting?.line) return setting.line
  const help = String(setting?.help ?? '')
  const end = help.search(/[.!?](\s|$)/)

  return end === -1 ? help : help.slice(0, end + 1)
}

function SettingShell({ setting, control, error, note, footnote, quick, row }) {
  const changed = setting.source !== 'default'
  // 1.8.4.0 (U5): a quick control shows its title, the buttons and ONE line; what it does and when to
  // change it open behind the "Why?" toggle, closed by default. No word is deleted, it moves behind the toggle. A
  // snapshot without the line shows all. 1.9.1.6 (owner point 280): the Settings tab folds its long text too, behind "i".
  const [why, setWhy] = useState(false)
  const compact = Boolean(quick && setting.line)
  const details = why || (quick && !compact)
  const about = h(
    'button',
    {
      'aria-expanded': why,
      'aria-label': `About ${setting.title}`,
      className: cn(
        'inline-flex size-5 shrink-0 items-center justify-center rounded-full border text-[0.625rem] italic',
        why ? 'border-(--ui-stroke-secondary) text-(--ui-text-primary)' : 'border-(--ui-stroke-tertiary) text-(--ui-text-tertiary) hover:text-(--ui-text-primary)'
      ),
      key: 'i',
      onClick: () => setWhy(!why),
      title: why ? 'Hide the explanation' : 'What this does and when to change it',
      type: 'button'
    },
    'i'
  )

  // 1.9.0.9 (owner point 94, mockup audit/2026-12-07-ui-review-mockups/hermes.png): on the Fallback tab one setting
  // is ONE line - its name, its control, a short sentence - and the long text opens behind "i". No word is deleted.
  if (row) {
    return h(
      'div',
      { className: 'border-b border-(--ui-stroke-tertiary) py-2 last:border-b-0', key: setting.key },
      h(
        'div',
        { className: 'flex flex-wrap items-center gap-x-4 gap-y-1', key: 'row' },
        h(
          'p',
          // the name never breaks in two; in a narrow window the sentence goes to its own line (owner point 280)
          { className: 'flex shrink-0 items-center gap-2 text-sm font-medium text-(--ui-text-primary)', key: 'title', style: { minWidth: '16rem', whiteSpace: 'nowrap' } },
          setting.title,
          changed
            ? h('span', { className: 'rounded bg-(--ui-bg-quinary) px-1.5 py-0.5 text-[0.625rem] font-normal text-(--ui-text-tertiary)', key: 'changed' }, 'changed')
            : null
        ),
        h('div', { className: 'flex shrink-0 items-center gap-2', key: 'control' }, control),
        h(
          'div',
          { className: 'flex flex-1 items-center gap-2', key: 'line', style: { minWidth: '15rem' } },
          h('p', { className: 'text-xs text-(--ui-text-tertiary)', key: 'text' }, settingLine(setting)),
          about
        )
      ),
      why
        ? h(
            'div',
            { className: 'mt-1.5 flex flex-col gap-0.5 rounded-md bg-(--ui-bg-quinary) p-2 text-xs leading-relaxed text-(--ui-text-tertiary)', key: 'details' },
            h('p', { key: 'help' }, setting.help),
            setting.when ? h('p', { className: 'text-(--ui-text-secondary)', key: 'when' }, `When to change it: ${setting.when}`) : null,
            note ? h('p', { className: 'text-(--ui-text-secondary)', key: 'note' }, note) : null,
            footnote ? h('p', { className: 'text-[0.6875rem]', key: 'footnote' }, footnote) : null,
            changed ? h('p', { className: 'font-mono text-[0.625rem] text-(--ui-text-quaternary)', key: 'names' }, h(Source, { key: 'source', setting })) : null
          )
        : null,
      error ? h('p', { className: 'mt-1 text-xs text-destructive', key: 'error' }, error) : null
    )
  }

  return h(
    'div',
    {
      className: cn(
        'border-l-2 py-2 pl-3 last:border-b-0',
        changed ? 'border-(--ui-stroke-secondary)' : 'border-transparent'
      ),
      key: setting.key
    },
    h(
      'div',
      // the control moves below the words in a narrow window, never squeezing them (owner point 280)
      { className: 'flex flex-wrap items-start justify-between gap-x-4 gap-y-1', key: 'row' },
      h(
        'div',
        { className: 'min-w-0 flex-1', key: 'text', style: { minWidth: '15rem' } },
        h(
          'p',
          { className: 'flex flex-wrap items-center gap-2 text-sm text-(--ui-text-primary)', key: 'title' },
          setting.title,
          IMPACT_TAG[setting.impact] && !compact
            ? h(
                'span',
                {
                  className: cn('rounded border px-1.5 py-0.5 text-[0.625rem]', IMPACT_TAG[setting.impact][1]),
                  key: 'impact',
                  title:
                    'Power: how much this changes what you notice. High = every conversation, ' +
                    'Medium = one situation, Low = fine-tuning.'
                },
                IMPACT_TAG[setting.impact][0]
              )
            : null,
          changed
            ? h(
                'span',
                {
                  className: 'rounded bg-(--ui-bg-quinary) px-1.5 py-0.5 text-[0.625rem] text-(--ui-text-tertiary)',
                  key: 'changed'
                },
                'changed'
              )
            : null,
          quick ? null : about
        ),
        !quick && !why ? h('p', { className: 'mt-0.5 text-xs text-(--ui-text-tertiary)', key: 'short', title: setting.detail || setting.help }, settingLine(setting)) : null,
        compact
          ? h(
              'p',
              { className: 'mt-0.5 text-xs leading-relaxed text-(--ui-text-tertiary)', key: 'line' },
              setting.line,
              ' ',
              h(
                'button',
                {
                  'aria-expanded': why,
                  className: 'text-(--ui-text-secondary) underline decoration-dotted underline-offset-2 hover:text-(--ui-text-primary)',
                  key: 'why',
                  onClick: () => setWhy(!why),
                  type: 'button'
                },
                'Why?'
              )
            )
          : null,
        details
          ? h(
              'p',
              {
                className: 'mt-0.5 text-xs leading-relaxed text-(--ui-text-tertiary)',
                key: 'help',
                title: setting.detail || setting.help
              },
              setting.help
            )
          : null,
        // 1.8.2.7: whether *you* need this one, in one sentence.
        details && setting.when
          ? h('p', { className: 'mt-0.5 text-xs text-(--ui-text-secondary)', key: 'when' }, `When to change it: ${setting.when}`)
          : null,
        // 1.8.2.7: the key and the environment name are for people who edit files;
        // they show with "Show advanced settings", or when the value was changed
        // (so the source of a change is never hidden).
        (details || !quick) && ($advanced.get() || changed)
          ? h(
              'p',
              { className: 'mt-1 flex flex-wrap items-center gap-2 font-mono text-[0.625rem] text-(--ui-text-quaternary)', key: 'names' },
              $advanced.get() ? h('span', { key: 'name' }, setting.key) : null,
              $advanced.get() && setting.env ? h('span', { key: 'env' }, setting.env) : null,
              h(Source, { key: 'source', setting })
            )
          : null
      ),
      h('div', { className: 'flex shrink-0 items-center gap-2', key: 'control' }, control)
    ),
    // 1.8.2.9: one plain sentence for the chosen answer, and what the percentages leave out.
    details && note ? h('p', { className: 'mt-1 text-xs text-(--ui-text-secondary)', key: 'note' }, note) : null,
    details && footnote ? h('p', { className: 'mt-0.5 text-[0.6875rem] text-(--ui-text-tertiary)', key: 'footnote' }, footnote) : null,
    error ? h('p', { className: 'mt-2 text-xs text-destructive', key: 'error' }, error) : null
  )
}

/** A switch. Turning off the plugin itself asks first. */
function FlagSetting({ setting, busy, row }) {
  const [confirming, setConfirming] = useState(false)
  const [sent, setSent] = useState(null)

  // Same rule as `NumberSetting`: a switch shows what was asked of it until
  // the snapshot says the same thing, so one click is one movement instead of
  // a flick back to the old position and a flick forward again a tick later.
  useEffect(() => {
    if (sent !== null && (Boolean(setting.value) === sent.value || Date.now() - sent.at > SETTLE_GRACE_MS)) {
      setSent(null)
    }
  }, [sent, setting.value])

  const apply = next => {
    setSent({ at: Date.now(), value: next })
    void request('set', setting.key, next ? 'true' : 'false')
  }

  return h(
    'div',
    { key: setting.key },
    h(SettingShell, {
      control: [
        setting.source === 'default'
          ? null
          : h(
              Button,
              {
                disabled: busy,
                key: 'reset',
                onClick: () => {
                  setSent({ at: Date.now(), value: Boolean(setting.default) })
                  void request('reset', setting.key)
                },
                size: 'sm',
                variant: 'ghost'
              },
              'Reset'
            ),
        h(Switch, {
          checked: sent === null ? Boolean(setting.value) : sent.value,
          disabled: busy,
          key: 'switch',
          onCheckedChange: next => {
            // Only turning one ON is consequential: that is the direction that
            // stops KAME doing the job it was installed for. Turning it back
            // off restores the plugin and needs no ceremony.
            if (next && setting.consequential) {
              setConfirming(true)

              return
            }

            apply(next)
          }
        })
      ],
      row,
      setting
    }),
    h(ConfirmDialog, {
      confirmLabel: 'Turn it on',
      key: 'confirm',
      description:
        `${setting.help} This is the switch people reach for when they suspect API Rotation of breaking something — ` +
        'it is reversible, and nothing is uninstalled.',
      destructive: true,
      onClose: () => setConfirming(false),
      onConfirm: () => apply(true),
      open: confirming,
      title: `${setting.title}?`
    })
  )
}

/** A number, checked here for a readable message and again on the other side. */
function NumberSetting({ setting, busy, row }) {
  const [draft, setDraft] = useState(String(setting.value ?? ''))
  const [dirty, setDirty] = useState(false)
  const [sent, setSent] = useState(null)
  const [error, setError] = useState('')

  // The snapshot is the truth. While the field is untouched it follows what
  // the backend says — including a change made from `/kame set` in the chat,
  // which would otherwise leave this page showing a value nothing holds.
  //
  // `sent` is the exception, and it is the whole of the 1.2.2 fix. Saving used
  // to clear `dirty` straight away, which handed the field back to a snapshot
  // that had not been written yet: the number flicked back to the old value
  // for a tick or two and then forward to the new one, so one save read on
  // screen as the setting changing twice by itself. While a write is in
  // flight the field holds what was written, and lets go the moment the
  // backend reports that value — or when the write has plainly not landed.
  useEffect(() => {
    const arrived = String(setting.value ?? '')

    if (sent !== null) {
      if (arrived === sent.value || Date.now() - sent.at > SETTLE_GRACE_MS) {
        setSent(null)
        setDraft(arrived)
      }

      return
    }

    if (!dirty) {
      setDraft(arrived)
    }
  }, [dirty, sent, setting.value])

  const save = () => {
    const problem = validateNumber(setting, draft)

    if (problem) {
      setError(problem)

      return
    }

    const value = String(draft).trim()

    setError('')
    setDirty(false)
    setSent({ at: Date.now(), value })
    setDraft(value)
    void request('set', setting.key, value)
  }

  const range =
    setting.min === null || setting.max === null
      ? ''
      : `${setting.min}–${setting.max} ${setting.units}${setting.off_or_at_least ? `, 0 or ${setting.off_or_at_least}+` : ''}`

  return h(SettingShell, {
    control: [
      range ? h('span', { className: 'text-[0.625rem] text-(--ui-text-quaternary)', key: 'range' }, range) : null,
      h(Input, {
        className: 'h-8 w-24 text-right tabular-nums',
        disabled: busy,
        inputMode: 'decimal',
        key: 'input',
        onChange: event => {
          setDirty(true)
          setError('')
          setDraft(event.target.value)
        },
        onKeyDown: event => {
          if (event.key === 'Enter') {
            event.preventDefault()
            save()
          }
        },
        value: draft
      }),
      h(
        Button,
        { disabled: busy || !dirty, key: 'save', onClick: save, size: 'sm', variant: 'default' },
        'Save'
      ),
      setting.source === 'default'
        ? null
        : h(
            Button,
            {
              disabled: busy,
              key: 'reset',
              onClick: () => {
                const value = String(setting.default ?? '')

                setDirty(false)
                setError('')
                setSent({ at: Date.now(), value })
                setDraft(value)
                void request('reset', setting.key)
              },
              size: 'sm',
              variant: 'ghost'
            },
            'Reset'
          )
    ],
    error,
    row,
    setting
  })
}

/**
 * A text setting: a choice (`hedge_mode`: off / adaptive / max) as one button
 * per value, or free text (`key_quota_groups`, `pacing_rpm_overrides`,
 * `key_region_overrides`) as a wide field.
 *
 * 1.8.2.7. The 1.8.2.3 panel referenced this component and never defined it,
 * so the Settings tab threw a ReferenceError the moment it reached the first
 * text setting — "Backups when slow", the one the owner wanted to be a single
 * click. Found by rendering the panel with the real settings list instead of
 * a six-row fixture. Same hold-what-was-sent rule as `NumberSetting`.
 */
const CHOICE_ORDER = { off: 0, adaptive: 1, max: 2 }

function StringSetting({ setting, busy, quick, row }) {
  const [draft, setDraft] = useState(String(setting.value ?? ''))
  const [dirty, setDirty] = useState(false)
  const [sent, setSent] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const arrived = String(setting.value ?? '')

    if (sent !== null) {
      if (arrived === sent.value || Date.now() - sent.at > SETTLE_GRACE_MS) {
        setSent(null)
        setDraft(arrived)
      }

      return
    }

    if (!dirty) {
      setDraft(arrived)
    }
  }, [dirty, sent, setting.value])

  const send = value => {
    setError('')
    setDirty(false)
    setSent({ at: Date.now(), value })
    setDraft(value)
    void request(value === '' ? 'reset' : 'set', setting.key, value === '' ? undefined : value)
  }

  const reset =
    setting.source === 'default'
      ? null
      : h(
          Button,
          {
            disabled: busy,
            key: 'reset',
            onClick: () => {
              setDirty(false)
              setError('')
              setSent({ at: Date.now(), value: String(setting.default ?? '') })
              setDraft(String(setting.default ?? ''))
              void request('reset', setting.key)
            },
            size: 'sm',
            variant: 'ghost'
          },
          'Reset'
        )

  // 1.9.1.1 (owner points 124, 125; mockup audit/2026-12-13-1.9.1.1-mockups): a choice the plugin shows as one switch
  // (`settings.SWITCH`: [value when on, value when off]) - Speed became "Save requests (one at a time)", off by default
  if (Array.isArray(setting.switch) && setting.switch.length === 2) {
    const [onValue, offValue] = setting.switch
    const on = draft === onValue

    return h(SettingShell, {
      control: [
        h(Switch, {
          'aria-label': setting.title,
          checked: on,
          disabled: busy,
          key: 'switch',
          onCheckedChange: next => send(next ? onValue : offValue)
        }),
        reset
      ],
      error,
      quick,
      row,
      footnote: !on && setting.choice_footnote ? setting.choice_footnote : '',
      note: setting.choice_help?.[draft] ?? '',
      setting
    })
  }

  if (Array.isArray(setting.choices) && setting.choices.length) {
    return h(SettingShell, {
      control: [
        h(
          'div',
          { className: 'flex overflow-hidden rounded-md border border-(--ui-stroke-secondary)', key: 'choices' },
          // From the least to the most extra requests, not alphabetical.
          (Array.isArray(setting.choice_order) && setting.choice_order.length
            ? [...setting.choice_order]
            : [...setting.choices].sort((a, b) => (CHOICE_ORDER[a] ?? 9) - (CHOICE_ORDER[b] ?? 9)))
            .map(choice =>
            h(
              'button',
              {
                className: cn(
                  'px-3 py-1 text-xs transition-colors',
                  draft === choice
                    ? 'bg-(--ui-bg-quinary) text-(--ui-text-primary)'
                    : 'text-(--ui-text-tertiary) hover:text-(--ui-text-primary)'
                ),
                disabled: busy,
                key: choice,
                onClick: () => (draft === choice ? undefined : send(choice)),
                type: 'button'
              },
              setting.choice_labels?.[choice] ?? choice
            )
          )
        ),
        reset
      ],
      error,
      quick,
      row,
      // The sentence for the answer in force; the footnote is not shown for the cheapest answer.
      footnote: setting.choice_footnote && draft !== setting.choice_order?.[0] ? setting.choice_footnote : '',
      note: setting.choice_help?.[draft] ?? '',
      setting
    })
  }

  return h(SettingShell, {
    control: [
      h(Input, {
        className: 'h-8 w-64',
        disabled: busy,
        key: 'input',
        onChange: event => {
          setDirty(true)
          setError('')
          setDraft(event.target.value)
        },
        onKeyDown: event => {
          if (event.key === 'Enter') {
            event.preventDefault()
            send(String(draft).trim())
          }
        },
        placeholder: 'empty = not used',
        value: draft
      }),
      h(
        Button,
        { disabled: busy || !dirty, key: 'save', onClick: () => send(String(draft).trim()), size: 'sm', variant: 'default' },
        'Save'
      ),
      reset
    ],
    error,
    row,
    setting
  })
}

/** One card per shelf, in the order the Python half listed them.
 *
 *  The titles and the sentence under each one arrive in the snapshot rather
 *  than living here: which settings are optional extras, which are tuning and
 *  which are escape hatches is a fact about the plugin, and a second copy of
 *  that judgement written in JavaScript is a copy that drifts. A setting whose
 *  group nobody claims still gets rendered, in a card of its own at the end —
 *  wrong shelf beats missing.
 */
/** 1.8.2.7: order and wording of the per-setting weight tag (`settings.IMPACT`). */
const IMPACT_RANK = { high: 0, medium: 1, low: 2, escape: 3, retired: 4 }
const IMPACT_TAG = {
  high: ['●●● High', 'border-amber-500/50 text-amber-500'],
  medium: ['●●○ Medium', 'border-(--ui-stroke-secondary) text-(--ui-text-secondary)'],
  low: ['●○○ Low', 'border-(--ui-stroke-tertiary) text-(--ui-text-quaternary)'],
  escape: ['Off switch', 'border-destructive/40 text-destructive']
}

/** The escape hatches, folded until asked for: thirteen "turn X off" switches
 *  read as a warning sign to someone who only came to change one number. A
 *  shelf with one of them already changed opens by itself. */
function EscapeHatches({ control, note, rows, title }) {
  const anyChanged = rows.some(setting => setting.source !== 'default')
  const [open, setOpen] = useState(anyChanged)
  const shown = open || anyChanged

  return Card(
    { note, title },
    h(
      'button',
      {
        className: 'self-start text-xs text-(--ui-text-tertiary) underline decoration-dotted underline-offset-2',
        key: 'toggle',
        onClick: () => setOpen(!shown),
        type: 'button'
      },
      shown ? 'Hide these switches' : `Show the ${rows.length} switches`
    ),
    shown ? rows.map(control) : null
  )
}

/** 1.9.0.9 (owner point 92): `only` 'fallback' gives the Fallback tab's cards (the groups that show the list), any
 *  other value the Settings tab's (every other group); a setting is claimed by its group either way. */
function settingCards({ busy, groups, only = 'settings', settings, showAdvanced }) {
  if (!settings.length) {
    return [
      Card(
        { key: '_empty', title: 'Settings' },
        h('p', { className: 'text-sm text-(--ui-text-tertiary)' }, 'This API Rotation reports no settings.')
      )
    ]
  }

  // 1.9.0.9 (owner point 94): on the Fallback tab each setting is one line, its long text behind "i"
  const row = only === 'fallback'
  const control = setting =>
    setting.kind === 'flag'
      ? h(FlagSetting, { busy, key: setting.key, row, setting })
      : setting.kind === 'string'
        ? h(StringSetting, { busy, key: setting.key, row, setting })
        : h(NumberSetting, { busy, key: setting.key, row, setting })

  // 1.8.2.7: the few settings that change what every conversation feels like
  // come first, together, on one card — thirty-three equal rows was a page
  // nobody could read. Turning KAME off is an escape hatch, not a first
  // choice, so it carries that weight (settings.impact) and stays folded.
  const byWeight = (a, b) => (IMPACT_RANK[a.impact] ?? 9) - (IMPACT_RANK[b.impact] ?? 9)
  const claimed = new Set()
  const cards = []
  // 1.8.2.7: the visible set IS the important set. A setting marked advanced
  // stays out of sight until "Show advanced settings" is on, and a changed one
  // is never hidden (the same rule the off switches follow).
  const hidden = setting =>
    (Boolean(setting.advanced) && setting.source === 'default' && !showAdvanced) ||
    // 1.8.2.8: a number that belongs to one answer of a choice ("Set time")
    // is shown only under that answer.
    (setting.depends_on != null && setting.depends_on.now !== setting.depends_on.value)
  for (const group of groups) {
    const all = settings.filter(setting => setting.group === group.id && !claimed.has(setting.key)).sort(byWeight)
    all.forEach(setting => claimed.add(setting.key))
    if ((only === 'fallback') !== Boolean(group.shows_fallback)) continue
    const rows = all.filter(setting => !hidden(setting))
    if (!rows.length && !group.shows_fallback && !group.shows_keys) continue
    const changed = rows.filter(setting => setting.source !== 'default').length
    const title = changed ? `${group.title} · ${changed} changed` : group.title
    if (group.folded) {
      cards.push(h(EscapeHatches, { control, key: group.id, note: group.note, rows, title }))
      continue
    }
    // The Fallback tab, 1.9.1.6 (owner point 279, 2026-12-24; it was presets, settings, list): the list with its one
    // switch, then the presets that save it, then the fine settings, one line each, the advanced ones behind a link.
    if (row && group.shows_fallback) {
      const folded = all.filter(setting => setting.advanced && setting.source === 'default').length
      cards.push(
        ...fallbackListsCards(),
        h(PresetsCard, { key: 'presets' }),
        Card(
          { key: group.id, title: changed ? `When your model cannot answer · ${changed} changed` : 'When your model cannot answer' },
          rows.map(control),
          folded || showAdvanced
            ? h(
                'button',
                {
                  'aria-expanded': showAdvanced,
                  className: 'mt-2 text-xs text-(--ui-text-tertiary) hover:text-(--ui-text-primary)',
                  key: 'advanced',
                  onClick: () => $advanced.set(!showAdvanced),
                  type: 'button'
                },
                showAdvanced ? 'Advanced ▾' : `Advanced (${folded}) ▸`
              )
            : null
        )
      )
      continue
    }
    cards.push(
      Card(
        { key: group.id, note: group.note, title },
        group.shows_keys ? h(KeysHowTo, { key: 'keys-how' }) : null,
        rows.map(control)
      )
    )
  }

  const rest = settings.filter(setting => !claimed.has(setting.key))
  if (rest.length && only !== 'fallback') {
    cards.push(
      Card(
        { key: '_rest', note: 'Not sorted into any of the groups above.', title: 'Other' },
        rest.map(control)
      )
    )
  }
  return cards
}

/** 1.9.0.9 (owner points 93, 94): the "Fallback models" card, first on its tab since 1.9.1.6, as in Agent Zero.
 *  The editor draws the card's own title row (the title, the Main | Auxiliary switch, the fallback switch). */
function fallbackListsCards() {
  return [Card({ key: 'fallback-models' }, h(LanesEditor, { key: 'lanes' }))]
}

/**
 * How to add keys (1.8.2.7). The panel cannot take a key itself - keys belong in
 * Hermes' own store - so it shows the one command that adds many at once.
 */
function KeysHowTo() {
  const line = (text, key) => h('li', { className: 'text-sm text-(--ui-text-secondary)', key }, text)
  const code = text => h('code', { className: 'rounded bg-(--ui-bg-quinary) px-1 font-mono text-xs', key: text }, text)

  return h(
    'div',
    { className: 'mb-2 flex flex-col gap-1 rounded-md border border-(--ui-stroke-tertiary) p-3', key: 'keys-how' },
    h('p', { className: 'text-sm text-(--ui-text-primary)', key: 'title' }, 'Add your keys:'),
    h(
      'ol',
      { className: 'mt-1 flex list-decimal flex-col gap-0.5 pl-5', key: 'steps' },
      line(
        ['Paste all your keys, separated by commas, into the key field of that provider in Hermes settings.'],
        'paste'
      ),
      line(['Or in any Hermes chat type ', code('/kame-keys add <provider> KEY1,KEY2'), '.'], 'add'),
      line(['API Rotation checks them. Type ', code('/kame-keys'), ' to see every key and how it is doing.'], 'list')
    ),
    h(
      'p',
      { className: 'mt-1 text-xs text-(--ui-text-quaternary)', key: 'where' },
      'Hermes keeps the keys (auth.json, backed up before every change). The Overview tab shows how each one is doing.'
    )
  )
}

// -- 1.9.0.9 (decisions/0009, RULES P17): one lane per role, edited here ---------------------------------------------

/** The endpoint a provider uses when a row names none: a row that names exactly this one reads without it (his
 *  Fallback tab, 2026-12-11: every Gemini row ended in "@ https://generativelanguage.googleapis.com/v1beta"). */
const DEFAULT_BASE = {
  gemini: 'https://generativelanguage.googleapis.com/v1beta',
  google: 'https://generativelanguage.googleapis.com/v1beta'
}

/** A saved row (`{provider, model, base_url?}`) as the text a person edits: `provider/model[ @ base_url]`; the
 *  provider's own default endpoint is left out. Saving the row without it changes nothing: Hermes 1.0.0 resolves a
 *  gemini row with no base_url to this same URL (agent/gemini_urls.py DEFAULT_GEMINI_BASE_URL,
 *  plugins/google/api_key.py base_url). */
function laneRowText(row) {
  if (!row) return ''
  const given = String(row.base_url ?? '').replace(/\/+$/, '')
  const base = given && given !== DEFAULT_BASE[String(row.provider ?? '').toLowerCase()] ? ` @ ${row.base_url}` : ''

  return `${row.provider ?? ''}/${row.model ?? ''}${base}`
}

/** `provider:model` (lower case) of a row's text, as the per-model switch names it; '' when it names no model. */
function laneIdentity(text) {
  const plainText = String(text || '').split(/\s+@\s*/)[0].trim()
  const head = plainText.split('/')[0]
  const cut = head.includes(':') ? plainText.indexOf(':') : plainText.indexOf('/')

  if (cut <= 0 || cut >= plainText.length - 1) return ''

  return `${plainText.slice(0, cut)}:${plainText.slice(cut + 1)}`.toLowerCase()
}

/** Every model this Hermes has seen, as `provider/model`, for the rows' model search (a datalist).
 *  1.9.1.3: a pool's identity ends in KAME's routing suffix (`gemini:gemini-3.5-flash-lite:global`); the suggestion
 *  is the model's own name, never `gemini/gemini-3.5-flash-lite:global` (Google does not know that name: 404). */
function knownModels(snap) {
  const out = new Set()
  const add = identity => {
    const text = String(identity || '').replace(/:global$/i, '')
    const cut = text.indexOf(':')

    if (cut > 0) out.add(`${text.slice(0, cut)}/${text.slice(cut + 1)}`)
  }

  for (const pool of snap?.pools ?? []) add(pool.identity)
  for (const entry of snap?.fallback?.entries ?? []) add(entry.identity)
  for (const row of snap?.lanes?.main ?? []) out.add(laneRowText(row))
  for (const task of snap?.lanes?.secondary ?? []) for (const row of task.list ?? []) out.add(laneRowText(row))

  return [...out].sort()
}

/** 1.9.0.9 (owner point 90): `provider/model` written in a row, split without changing its case. */
function splitModelText(text) {
  const plainText = String(text || '').split(/\s+@\s*/)[0].trim()
  const head = plainText.split('/')[0]
  const cut = head.includes(':') ? plainText.indexOf(':') : plainText.indexOf('/')

  return cut > 0 ? { model: plainText.slice(cut + 1), provider: plainText.slice(0, cut) } : null
}

/** 1.9.0.9 (owner point 90): row 0 of the main list - Hermes' own main model. The backend changes it as Hermes'
 *  `/model <model> --provider <provider> --global` does (`lanes.set_main_model`); Hermes refuses a model write
 *  through `config.set` (`use_session_mutation_model`). The result shows in the page's notice, as every edit's. */
async function setMainModel(text) {
  const parts = splitModelText(text)

  if (!parts || !PILL_MODEL_WORD.test(parts.model) || !PILL_PROVIDER_WORD.test(parts.provider)) {
    return { detail: 'Write it as provider/model, as in the list below.', ok: false }
  }
  await request('lanes', 'main_model', { model: parts.model, provider: parts.provider })

  return { detail: '', ok: true }
}

/** 1.9.0.9 (owner points 94, 100 e): one model's keys, on its row of a list: "14 keys ready", "8 of 14 ready",
 *  "resting · back in 2m 10s", "not used yet". An overload is the mini menu's short word (1.9.1.6: the whole sentence
 *  made each row three lines high), the sentence its tooltip. Pure on the snapshot. */
function laneKeysState(snap, identity, nowMs) {
  if (!identity) return { text: '', title: '', tone: 'quiet' }
  const id = String(identity).toLowerCase()
  const pool = poolOf(snap, id) ?? (snap?.pools ?? []).find(p => String(p.identity).toLowerCase().replace(/:global$/, '') === id)
  const entry = (snap?.fallback?.entries ?? []).find(e => String(e.identity).toLowerCase().replace(/:global$/, '') === id)
  const status = chipRowStatus({ entry, identity: id, pool }, snap, nowMs)
  const all = /^(\d+) of (\d+) ready$/.exec(status.text)

  const text = all && all[1] === all[2] ? `${all[1]} ${all[1] === '1' ? 'key' : 'keys'} ready` : /^(overloaded|slow)/.test(status.text) ? chipRowWord(status.text) : status.text

  return { text, title: status.text, tone: status.tone }
}

/** 1.9.0.9 (owner points 90, 94): row 0 - the lane's own model, marked, with its keys and "Change" (main lane). */
function HeadRow({ busy, head, id, noFallback, small, snap, now }) {
  const [text, setText] = useState(null)
  const [note, setNote] = useState('')
  const editing = text !== null
  const identity = laneIdentity(head.text)
  const off = Boolean(identity) && noFallback.has(identity)
  const keys = laneKeysState(snap, identity, now)

  return h(
    'div',
    // amber at 30 % / 5 % written as colours: the Desktop's stylesheet has no such fractions (checked 2026-12-11)
    { className: 'flex flex-col gap-1 rounded-md border px-2 py-1.5', key: 'head', style: { background: 'rgba(245, 158, 11, 0.05)', borderColor: 'rgba(245, 158, 11, 0.3)' } },
    h(
      'div',
      // 1.9.1.6 (owner point 280): in a narrow window the row takes two lines; before, the model's name was cut to nothing
      { className: 'flex flex-wrap items-center gap-2', key: 'row' },
      h('span', { className: 'w-4 shrink-0 text-right text-xs font-semibold text-amber-500', key: 'n' }, '0'),
      editing
        ? h('input', {
            'aria-label': head.label,
            className: 'min-w-0 flex-1 rounded border border-(--ui-stroke-secondary) bg-transparent px-1.5 py-0.5 font-mono text-xs',
            key: 'text',
            list: `${id}-models`,
            onChange: event => setText(event.target.value),
            placeholder: 'provider/model',
            style: { minWidth: '16rem' },
            value: text
          })
        : h(
            'span',
            {
              className: 'flex min-w-0 flex-1 items-center gap-2 rounded border border-(--ui-stroke-tertiary) px-1.5 py-0.5',
              key: 'text',
              style: { minWidth: '16rem' },
              title: head.text
            },
            h('span', { className: 'truncate font-mono text-xs text-(--ui-text-primary)', key: 't' }, shownName(head.text)),
            h('span', { className: 'shrink-0 rounded-full border px-1.5 text-[0.625rem] text-amber-500', key: 'tag', style: { borderColor: 'rgba(245, 158, 11, 0.6)' } }, head.label)
          ),
      keys.text ? h('span', { className: cn('w-32 shrink-0 text-xs tabular-nums', TONE_TEXT[keys.tone] ?? TONE_TEXT.good), key: 'keys', title: keys.title }, keys.text) : null,
      off ? h('span', { className: 'shrink-0 text-amber-500', key: 'no-fallback', title: 'No fallback: this model only rotates its own keys' }, '⊘') : null,
      !head.editable
        ? null
        : editing
          ? [
              h(
                'button',
                {
                  className: small,
                  disabled: busy || !text.trim() || text.trim() === head.text,
                  key: 'save',
                  onClick: async () => {
                    const result = await head.onSave(text.trim())

                    setNote(result.detail)
                    if (result.ok) setText(null)
                  },
                  type: 'button'
                },
                'Save model'
              ),
              h('button', { className: small, key: 'cancel', onClick: () => setText(null), type: 'button' }, 'Cancel')
            ]
          : h(
              'button',
              { className: cn(small, 'ml-auto'), disabled: busy, key: 'change', onClick: () => setText(head.text), title: "Change Hermes' main model", type: 'button' },
              'Change'
            )
    ),
    note ? h('p', { className: 'pl-6 text-xs text-(--ui-text-secondary)', key: 'note' }, note) : null
  )
}

/** One lane's list: numbered rows with a model search, up / down / remove, the per-model "no fallback", Save.
 *  1.9.0.9: `head` is row 0, the lane's own model. */
function LaneRows({ busy, head, id, idle, models, noFallback, note, onSave, readOnly, saved, title, extra, bare }) {
  const snap = useValue($snapshot)
  const now = useValue($now)
  const savedText = (saved ?? []).map(laneRowText)
  const pending = useValue($pending)
  const [rows, setRows] = useState(null)
  // 1.9.1.6: the rows just sent stay while Hermes writes them; the old order came back for a second or two after Save
  const [sent, setSent] = useState(null)
  const waiting = sent?.id && pending?.id === sent.id ? sent.rows : null
  const shown = rows ?? waiting ?? savedText
  const dirty = rows !== null && JSON.stringify(rows) !== JSON.stringify(savedText)
  const move = (index, by) => {
    const next = [...shown]
    const [row] = next.splice(index, 1)

    next.splice(index + by, 0, row)
    setRows(next)
  }
  const small = 'rounded border border-(--ui-stroke-tertiary) px-1.5 py-0.5 text-xs hover:bg-(--chrome-action-hover) disabled:opacity-40'

  return h(
    'div',
    { className: cn('flex flex-col gap-1.5', !bare && 'rounded-md border border-(--ui-stroke-tertiary) p-3'), key: id },
    title ? h('p', { className: 'text-sm font-medium text-(--ui-text-primary)', key: 'title' }, title) : null,
    note ? h('p', { className: 'text-xs text-(--ui-text-tertiary)', key: 'note' }, note) : null,
    head ? h(HeadRow, { busy, head, id, key: 'head', noFallback, now, small, snap }) : null,
    shown.length
      ? h(
          'ol',
          // `idle`: the lane's switch is off, so the list below model 0 is not used now
          { className: 'flex flex-col gap-1 px-2', key: 'rows', style: idle ? { opacity: 0.5 } : undefined },
          shown.map((text, index) => {
            const identity = laneIdentity(text)
            const off = identity && noFallback.has(identity)
            const held = isReserve(snap, identity)
            const keys = laneKeysState(snap, identity, now)

            return h(
              'li',
              { className: 'flex flex-wrap items-center gap-2', key: `${index}` },
              h('span', { className: 'w-4 shrink-0 text-right text-xs tabular-nums text-(--ui-text-quaternary)', key: 'n' }, `${index + 1}`),
              h('input', {
                'aria-label': 'provider/model',
                style: { minWidth: '13rem' }, // the row stays one line in a window of half the screen; a phone's takes two
                className: 'min-w-0 flex-1 rounded border border-(--ui-stroke-tertiary) bg-transparent px-1.5 py-0.5 font-mono text-xs',
                disabled: readOnly,
                key: 'text',
                list: `${id}-models`,
                onChange: event => {
                  const next = [...shown]

                  next[index] = event.target.value
                  setRows(next)
                },
                placeholder: 'provider/model',
                value: text
              }),
              h('span', { className: cn('w-32 shrink-0 text-xs tabular-nums', TONE_TEXT[keys.tone] ?? TONE_TEXT.good), key: 'keys', title: keys.title }, keys.text),
              h(
                'span',
                { className: 'ml-auto flex shrink-0 gap-1', key: 'tools' },
                readOnly
                  ? null
                  : [
                      h('button', { 'aria-label': 'Move up', className: small, disabled: index === 0, key: 'up', onClick: () => move(index, -1), title: 'Move up', type: 'button' }, '↑'),
                      h('button', { 'aria-label': 'Move down', className: small, disabled: index === shown.length - 1, key: 'down', onClick: () => move(index, 1), title: 'Move down', type: 'button' }, '↓')
                    ],
                identity
                  ? h(
                      'button',
                      {
                        'aria-pressed': off ? 'true' : 'false',
                        className: cn(small, off && 'text-amber-500'),
                        style: off ? { borderColor: 'rgb(245, 158, 11)' } : undefined,
                        disabled: busy,
                        key: 'nofb',
                        onClick: () => request('lanes', 'no_fallback', { model: identity, on: !off }),
                        title: off
                          ? 'No fallback: a reply on this model stays on it, rotating its keys (click to allow fallback)'
                          : 'Click so a reply on this model stays on it, rotating its keys (no fallback)',
                        type: 'button'
                      },
                      '⊘'
                    )
                  : null,
                identity
                  ? h(
                      'button',
                      {
                        'aria-label': 'Reserve',
                        'aria-pressed': held ? 'true' : 'false',
                        className: cn(small, held && 'text-amber-500'),
                        style: held ? { borderColor: 'rgb(245, 158, 11)' } : undefined,
                        disabled: busy,
                        key: 'reserve',
                        onClick: () => request('lanes', 'reserve', { model: identity, on: !held }),
                        title: RESERVE_TITLE + (held ? ' Click to take the mark away.' : ' Click to mark it.'),
                        type: 'button'
                      },
                      'R'
                    )
                  : null,
                readOnly
                  ? null
                  : h('button', { 'aria-label': 'Remove this model', className: small, key: 'x', onClick: () => setRows(shown.filter((_r, i) => i !== index)), title: 'Remove', type: 'button' }, '✕')
              )
            )
          })
        )
      : h('p', { className: 'px-2 text-xs text-(--ui-text-quaternary)', key: 'empty' }, 'No models in this list: it stays on its own model and keys.'),
    h('datalist', { id: `${id}-models`, key: 'models' }, models.map(m => h('option', { key: m, value: m }))),
    h(
      'div',
      { className: 'mt-1 flex flex-wrap items-center gap-2', key: 'actions' },
      readOnly
        ? null
        : [
            h('button', { className: cn(small, 'px-2 py-1'), disabled: shown.length >= 12, key: 'add', onClick: () => setRows([...shown, '']), type: 'button' }, '+ Add model'),
            h(
              'button',
              {
                className: cn(
                  'rounded px-3 py-1 text-xs font-medium disabled:opacity-40',
                  dirty ? 'bg-(--ui-text-primary) text-(--ui-bg-elevated)' : 'border border-(--ui-stroke-tertiary) text-(--ui-text-secondary)'
                ),
                disabled: busy || !dirty,
                key: 'save',
                onClick: () => {
                  const next = shown.filter(t => laneIdentity(t))

                  onSave(next)
                  setSent({ id: $pending.get()?.id, rows: next })
                  setRows(null)
                },
                type: 'button'
              },
              'Save'
            ),
            dirty ? h('button', { className: cn(small, 'px-2 py-1'), key: 'cancel', onClick: () => setRows(null), type: 'button' }, 'Cancel') : null
          ],
      ...(extra ?? []),
      shown.length
        ? h('span', { className: 'text-[0.6875rem] text-(--ui-text-quaternary)', key: 'legend' }, '⊘ = this model never passes to another, it only rotates its own keys · R = Reserve: a last resort')
        : null
    )
  )
}

/** 1.9.1.8 (owner point 401): the per-model "Reserve", in one sentence, the same in both ports. */
const RESERVE_TITLE = 'Reserve: answers only when the models without this mark fail or take more than 5 s.'

/** Whether a model of a list carries the "Reserve" mark. Pure. */
function isReserve(snap, identity) {
  const id = shownName(identity).toLowerCase()

  return Boolean(id) && (snap?.lanes?.reserve ?? []).some(one => shownName(one) === id)
}

/** The chat's model (its head) as the snapshot names it: the fallback view's "your model" row. */
function mainModelOf(snap) {
  const entry = (snap?.fallback?.entries ?? []).find(e => e.role === 'primary')

  return entry ? entry.identity : ''
}

/** 1.9.1.8: Hermes' own main model, whatever model the open chat runs on: what a preset and the Fallback tab are about. */
function settingsMainOf(snap) {
  return snap?.settings_main ?? mainModelOf(snap)
}

/** 1.9.1.8: the models of the list below `head`, in order: Hermes' list, or for a chat on another model the one it walks. */
function chainBelow(snap, head) {
  const ids = snap?.settings_main !== undefined
    ? (snap.fallback?.entries ?? []).map(e => String(e.identity).toLowerCase())
    : (snap?.lanes?.main ?? []).map(r => `${r.provider}:${r.model}`.toLowerCase())

  return ids.filter(id => id !== head)
}

/** Providers Hermes signs in to: an account, with no key KAME could rotate. The backend says the others (`account`). */
const LOGIN_PROVIDER = /codex|copilot|oauth/

const bareModel = id => String(id ?? '').replace(/:global$/i, '').split(':').slice(1).join(':').toLowerCase()

/** The model of the chat on screen as Hermes tells it, before KAME has seen a request of it: `{ session id: identity }`. */
const $chatModels = atom({})

/** 1.9.1.8: Hermes says a chat's model when it opens and at each change (`session.info`). A host without it: a no-op. */
function watchChatModels(door) {
  if (typeof door?.onEvent !== 'function') return () => {}

  const stop = door.onEvent('session.info', event => {
    const info = event?.payload ?? event ?? {}
    const ids = [event?.session_id ?? event?.sessionId, info.stored_session_id].filter(Boolean).map(String)

    if (!info.model || !info.provider || !ids.length) return
    const identity = `${info.provider}:${info.model}`.toLowerCase()
    const known = $chatModels.get()

    if (ids.every(id => known[id] === identity)) return
    $chatModels.set(Object.fromEntries([...Object.entries(known).filter(([id]) => !ids.includes(id)), ...ids.map(id => [id, identity])].slice(-64)))
  })

  return typeof stop === 'function' ? stop : () => {}
}

/** 1.9.1.9: whose model a name on Hermes' button is, for a name KAME never met: `{ name: { account, identity } }`. */
const $pickedRoutes = atom({})

/** 1.9.1.8: the model of the chat on screen, or '' for Hermes' own main. `picked` is the name on Hermes' own model button
 *  and it always wins (the owner's rule, 2026-12-29: with a model of no list here picked in a new chat, the menu named
 *  the main of the settings); its provider comes from what Hermes said of this chat, what KAME saw it ask, KAME's own rows, or `routes`; a
 *  name nobody can place keeps an empty provider. With no button: what was said, then what was seen. Pure. */
function chatModelOf(snap, { picked = null, routes = {}, runtime = null, stored = null, told = {} } = {}) {
  const seen = snap?.chats?.models?.[String(stored ?? '')] ?? ''
  const said = told[String(runtime ?? '')] ?? told[String(stored ?? '')] ?? ''
  const name = String(picked ?? '').trim().toLowerCase()

  if (!name) return said && bareModel(said) !== bareModel(seen) ? said : seen || said
  const rows = [...(snap?.fallback?.entries ?? []), ...(snap?.pools ?? [])].map(row => row.identity)
  // KAME's own name for it, unless Hermes says the chat went to another provider of the same model
  const known = [said && providerIdOf(said) !== providerIdOf(seen) ? said : seen, said, ...rows].map(id => String(id ?? '').replace(/:global$/i, ''))

  return known.find(id => id && (id.toLowerCase() === name || bareModel(id) === name)) ?? routes[name]?.identity ?? `:${name}`
}

/** 1.9.1.9: Hermes tells a plugin the name on the button, not its provider. A name new here is looked up once in Hermes'
 *  own list of models; two providers with the same model leave it without one. A host without the door: a no-op. */
function watchPickedRoute(door) {
  const button = door?.state?.model
  if (typeof door?.request !== 'function' || typeof button?.subscribe !== 'function') return () => {}
  const asked = new Set()

  const look = async () => {
    const name = String(button.get() ?? '').trim().toLowerCase()

    if (!name || asked.has(name) || !$snapshot.get() || !mainModelOf(chatSnapNow()).startsWith(':')) return
    asked.add(name)
    try {
      const all = (await door.request('model.options', {}))?.providers ?? []
      const own = all.filter(one => one?.slug && one.authenticated !== false && (one.models ?? []).some(id => String(id).toLowerCase() === name))

      if (own.length !== 1) return
      const account = /oauth|device|external|login/.test(String(own[0].auth_type ?? '').toLowerCase())

      $pickedRoutes.set({ ...$pickedRoutes.get(), [name]: { account, identity: `${own[0].slug}:${name}`.toLowerCase() } })
    } catch {
      // the name alone is shown
    }
  }
  const stops = [button, $snapshot].filter(one => typeof one.subscribe === 'function').map(one => one.subscribe(() => void look()))

  return () => stops.forEach(stop => typeof stop === 'function' && stop())
}

/** 1.9.1.8: the snapshot as the chat on screen sees it. Until 1.9.1.7 the menu, its switch and "next reply" named Hermes'
 *  own main in every chat. The chat's model leads, then the main, then the list; an account is itself the next reply. The
 *  main is left out only where it cannot answer (`stands_in`, `state._stands_in`), and with no list nothing follows the
 *  chat's model. The same snapshot when the chat runs on the main model. Pure. */
function forChat(snap, chat, signedIn = false) {
  const entries = snap?.fallback?.entries ?? []
  const main = mainModelOf(snap)
  const own = entries.find(e => bareModel(e.identity) === bareModel(chat) && providerIdOf(e.identity) === providerIdOf(chat))
  const head = !chat ? main : own ? own.identity : chat

  if (!head || !snap?.installed) return snap
  const row = own ?? entries.find(e => e.identity === head) ?? snap?.chats?.rows?.[head] ?? { identity: head }
  const account = Boolean(signedIn || row.account || snap?.chats?.rows?.[head]?.account || LOGIN_PROVIDER.test(providerIdOf(head)) || LOGIN_PROVIDER.test(head.split(':')[0]))

  if (head === main && !account) return snap
  // 1.9.1.9: a model KAME holds no key for goes the same way as an account: Hermes sends it
  const outside = account || !(own || poolOf(snap, head) || providerKeysOf(snap, head))
  const lead = { ...row, account, outside, role: 'primary' }
  // the main it had is its first fallback, an account's too (the owner, 2026-12-30)
  const follows = e => e.role !== 'primary' || (e.stands_in ?? 'all') === 'all' || (e.stands_in === 'own' && !outside && providerIdOf(e.identity) === providerIdOf(head))
  const listed = entries.some(e => e.role !== 'primary')
  const rest = entries.filter(e => listed && e.identity !== head && follows(e)).map(e => (e.role === 'primary' ? { ...e, role: 'main' } : e))

  return { ...snap, fallback: { ...(snap.fallback ?? {}), entries: [lead, ...rest] }, next_model: outside ? head : null, settings_main: main }
}

const $nothing = atom(null)

/** The snapshot for the chat on screen; `read` takes a value out of an atom. */
function chatSnapNow(read = atom => atom.get()) {
  const snap = read($snapshot)
  const state = host?.state
  const told = read($chatModels)
  const routes = read($pickedRoutes)
  const active = read(state?.activeSessionId ?? $nothing)
  const runtime = read(state?.focusedSessionId ?? state?.activeSessionId ?? $nothing)
  const stored = read(state?.focusedStoredSessionId ?? $nothing)
  const button = read(state?.model ?? $nothing)
  // `state.model` is the main chat's button; a chat opened beside it has its own, which Hermes does not tell plugins
  const chat = chatModelOf(snap, { picked: runtime === active ? button : null, routes, runtime, stored, told })
  const shown = forChat(snap, chat, Boolean(routes[bareModel(chat)]?.account && routes[bareModel(chat)].identity === chat))

  return stored && shown ? { ...shown, chat_id: String(stored) } : shown
}

/** The same in a component: drawn again when another chat opens or its model changes. */
const useChatSnap = () => chatSnapNow(useValue)

/** The edge of the fallback switch when it is off: its track has the page's own colour, so only the knob was seen. */
const SWITCH_OFF = { boxShadow: 'inset 0 0 0 1px var(--ui-stroke-secondary)' }

/** 1.9.1.6 (owner point 279): whether the main model stays off its list - by its own "no fallback", by "Fallback: Never"
 *  (or a set time of 0) or by "Ignore my fallback list". Until 1.9.1.5 the switch read only the first and showed ON
 *  while the others kept every reply on model 0. Pure. */
function mainFallbackOff(snap) {
  const head = shownName(mainModelOf(snap)).toLowerCase()

  return Boolean(snap?.fallback?.held) || (Boolean(head) && (snap?.lanes?.no_fallback ?? []).some(id => shownName(id) === head))
}

/** The main list's one switch, wherever it is drawn: off is the model's own "no fallback"; on also undoes the settings
 *  that hold it (`control._release_fallback`). */
function switchMainFallback(snap) {
  const off = mainFallbackOff(snap)

  return request('lanes', 'no_fallback', { model: mainModelOf(snap), on: !off, release: off })
}

/** The setup in use as a preset: the main model, its list, and each background job's own list. Pure. */
function currentPresetOf(snap) {
  const lanes = snap?.lanes ?? {}
  const head = settingsMainOf(snap)
  const cut = head.indexOf(':')
  const secondary = {}

  for (const task of lanes.secondary ?? []) if (!task.default) secondary[task.task] = task.list ?? []

  return {
    fallbacks: lanes.main ?? [],
    model: cut > 0 ? { model: head.slice(cut + 1), provider: head.slice(0, cut) } : null,
    // 1.9.1.8: the models of these lists that carry the "Reserve" mark
    reserve: [...new Set([...(lanes.main ?? []), ...Object.values(secondary).flat()].map(r => `${r.provider}:${r.model}`.toLowerCase()))].filter(id => isReserve(snap, id)),
    secondary
  }
}

/** 1.9.1.6 (owner point 276): a preset's models in order, "0 gemini-3.8-flash → 1 gemini-3.7-flash": 0 is the main model. */
function presetChain(preset) {
  const id = row => (row?.model ? shownName(`${row.provider}:${row.model}`) : '')
  const main = id(preset?.model)
  const ids = [main, ...(preset?.fallbacks ?? []).map(id).filter(one => one && one !== main)]
  const jobs = Object.keys(preset?.secondary ?? {}).length
  const line = ids.map((one, index) => (one ? `${index} ${one.split(':').slice(1).join(':')}` : '')).filter(Boolean).join(' → ')

  return {
    ids: ids.filter(Boolean),
    line: line + (jobs ? ` · ${jobs} background ${jobs === 1 ? 'list' : 'lists'}` : ''),
    main
  }
}

/** Each saved preset as the screens show it, with how the setup in use stands to it. Only KAME's own fallback presets:
 *  Hermes' model picker changes the main model alone, so the list of a preset can be in use beside another main. 1.9.1.9
 *  (the owner's rule, 2026-12-29): in a chat on another model no preset is in use, so each one offers "Use". Pure. */
function presetRowsOf(snap) {
  const head = shownName(mainModelOf(snap)).toLowerCase()

  return (snap?.lanes?.presets ?? []).map(preset => {
    const chain = presetChain(preset)
    const otherMain = Boolean(chain.main) && chain.main.toLowerCase() !== head

    return {
      ...chain,
      name: preset.name,
      preset,
      state: !preset.active ? '' : preset.modified ? 'changed' : otherMain ? 'fallbacks in use' : 'in use'
    }
  })
}

/** The saved fallback presets, one row each: use it, or only its fallbacks. `full` (the Fallback tab) also updates,
 *  renames and deletes. The name typed and the "really?" of a delete stay in the row they belong to. */
function PresetRows({ full = false, snap }) {
  const pending = useValue($pending)
  const [edit, setEdit] = useState(null)
  const rows = presetRowsOf(snap)
  const busy = Boolean(pending) || !rest
  // one main button a row ("Use"); what is used less is a quiet link, and rename and delete are icons
  const button = (label, title, onClick, { look = 'plain', name, off = false } = {}) =>
    h(
      'button',
      {
        'aria-label': name,
        className:
          look === 'link'
            ? 'px-1 py-0.5 text-xs text-(--ui-text-tertiary) underline decoration-dotted underline-offset-2 hover:text-(--ui-text-primary) disabled:opacity-40'
            : 'rounded border border-(--ui-stroke-tertiary) px-1.5 py-0.5 text-xs hover:bg-(--chrome-action-hover) disabled:opacity-40',
        disabled: busy || off,
        key: name ?? label,
        onClick,
        style: look === 'main' ? { borderColor: 'rgb(16, 185, 129)' } : undefined,
        title,
        type: 'button'
      },
      label
    )

  return h(
    'div',
    { key: 'preset-rows', style: full ? undefined : { maxHeight: '11rem', overflowY: 'auto' } },
    ...rows.map(row => {
      const { name, state } = row
      const own = edit?.name === name ? edit : null
      const typed = own?.kind === 'rename' ? own.text.trim() : ''
      const taken = rows.some(one => one.name !== name && one.name.toLowerCase() === typed.toLowerCase())
      const tools =
        own?.kind === 'rename'
          ? [
              button(
                'Save name',
                taken ? 'Another preset has this name' : `“${name}” takes this name`,
                () => {
                  request('lanes', 'save_preset', { name: typed, old_name: name, preset: row.preset })
                  setEdit(null)
                },
                { look: 'main', off: !typed || taken || typed === name }
              ),
              button('Cancel', 'Keep the name', () => setEdit(null))
            ]
          : own?.kind === 'delete'
            ? [
                button('Yes, delete', `Delete “${name}”; your main model and lists stay as they are`, () => {
                  request('lanes', 'delete_preset', { name })
                  setEdit(null)
                }),
                button('Keep it', 'Do not delete', () => setEdit(null))
              ]
            : [
                full && state && state !== 'in use'
                  ? button('Update', `Save the setup in use now into “${name}”`, () => request('lanes', 'save_preset', { name, preset: currentPresetOf(snap) }), { look: 'link' })
                  : null,
                !state || state === 'changed'
                  ? button('Fallbacks only', 'Sets the lists of this preset; your main model stays', () => applyPreset(name, true), { look: 'link' })
                  : null,
                state !== 'in use' ? button('Use', 'Sets your main model and every list of this preset', () => applyPreset(name), { look: 'main' }) : null,
                full ? button('✎', 'Rename', () => setEdit({ kind: 'rename', name, text: name }), { name: `Rename ${name}` }) : null,
                full ? button('✕', 'Delete', () => setEdit({ kind: 'delete', name }), { name: `Delete ${name}` }) : null
              ].filter(Boolean)

      return h(
        'div',
        { className: 'border-t border-(--ui-stroke-tertiary) py-2', key: name },
        h(
          'div',
          { className: 'flex flex-wrap items-center gap-1.5', key: 'head' },
          own?.kind === 'rename'
            ? h('input', {
                'aria-label': 'New name',
                className: 'w-40 rounded-md border border-(--ui-stroke-tertiary) bg-transparent px-1.5 py-0.5 text-xs',
                key: 'new-name',
                maxLength: 60,
                onChange: event => setEdit({ kind: 'rename', name, text: event.target.value }),
                value: own.text
              })
            : h('span', { className: 'min-w-0 truncate text-xs font-medium text-(--ui-text-primary)', key: 'name', title: name }, name),
          state
            ? h('span', { className: cn('shrink-0 text-[0.6875rem]', state === 'changed' ? 'text-amber-500' : 'text-emerald-500'), key: 'state' }, state)
            : null,
          h('span', { className: 'ml-auto flex shrink-0 flex-wrap gap-1.5', key: 'tools' }, ...tools)
        ),
        h(
          'p',
          { className: cn('mt-1 font-mono text-[0.6875rem] text-(--ui-text-tertiary)', !full && 'truncate'), key: 'chain', title: row.ids.join('\n') },
          row.line || 'no model'
        )
      )
    })
  )
}

/** The folded line's right side: the preset in use, or how many are saved. Pure. */
function presetNow(rows) {
  const used = rows.find(row => row.state)

  if (used) return used.state === 'in use' ? used.name : `${used.name} · ${used.state}`

  return rows.length ? `${rows.length} saved` : ''
}

/** The Fallback tab, on its presets card with the name field ready to type in. */
function openNewPreset() {
  $chipOpen.set(false)
  $newPreset.set(true)
  $tab.set('fallback')
  host.navigate(ROUTE)
}

/** The small menus' part (owner point 278, 2026-12-24): one line with the preset in use; a click opens the saved ones and
 *  the way to create another. Folded again each time the menu opens. */
function PresetMenu({ snap }) {
  const [open, setOpen] = useState(false)

  if (!Array.isArray(snap?.lanes?.presets)) return null

  return h(
    'div',
    { className: 'mt-3 border-t border-(--ui-stroke-tertiary) pt-3', key: 'presets' },
    h(
      'button',
      {
        'aria-expanded': open,
        className: 'flex w-full items-baseline gap-2 text-left text-xs text-(--ui-text-secondary) hover:text-(--ui-text-primary)',
        key: 'fold',
        onClick: () => setOpen(!open),
        type: 'button'
      },
      h('span', { className: 'shrink-0 text-[0.625rem] font-medium tracking-wide text-(--ui-text-quaternary) uppercase', key: 'l' }, 'Fallback presets'),
      h('span', { className: 'min-w-0 flex-1 truncate text-right', key: 'now' }, presetNow(presetRowsOf(snap))),
      h('span', { 'aria-hidden': 'true', className: 'shrink-0', key: 'mark' }, open ? '▾' : '▸')
    ),
    open
      ? h(
          'div',
          { className: 'mt-2', key: 'list' },
          h(PresetRows, { key: 'rows', snap }),
          h(
            'button',
            {
              className: 'mt-1 text-xs text-(--ui-text-secondary) underline underline-offset-2 hover:text-foreground',
              key: 'new',
              onClick: openNewPreset,
              title: 'Save your main model and its fallbacks under a name',
              type: 'button'
            },
            '+ Create a preset'
          )
        )
      : null
  )
}

/** 1.9.0.9 (owner point 94); 1.9.1.6 (owner points 275, 276, 279): its own card below the list it saves, every preset in
 *  sight with its models in order. */
function PresetsCard() {
  const snap = useValue($snapshot)
  const pending = useValue($pending)
  const asked = useValue($newPreset)
  const [name, setName] = useState('')
  const presets = snap?.lanes?.presets

  // "+ Create a preset" in a menu leads here, to the name field
  useEffect(() => {
    if (!asked) return
    $newPreset.set(false)
    const field = document.getElementById('kame-new-preset')
    field?.scrollIntoView?.({ block: 'center' })
    field?.focus?.()
  }, [asked])

  if (!Array.isArray(presets)) return null

  const typed = name.trim()
  const same = presets.find(p => p.name.toLowerCase() === typed.toLowerCase())
  return Card(
    { key: 'presets', note: 'Save your main model (0) and the lists above under a name; one click brings them back.', title: 'Fallback presets' },
    presets.length ? h(PresetRows, { full: true, key: 'rows', snap }) : null,
    h(
      'div',
      { className: cn('flex flex-wrap items-center gap-1.5', presets.length && 'border-t border-(--ui-stroke-tertiary) pt-3'), key: 'save' },
      h('input', {
        'aria-label': 'Preset name',
        className: 'w-40 rounded-md border border-(--ui-stroke-tertiary) bg-transparent px-1.5 py-1 text-xs',
        id: 'kame-new-preset',
        key: 'name',
        maxLength: 60,
        onChange: event => setName(event.target.value),
        placeholder: 'preset name',
        value: name
      }),
      h(
        'button',
        {
          className: 'rounded-md border border-(--ui-stroke-tertiary) px-2 py-1 text-xs hover:bg-(--chrome-action-hover) disabled:opacity-40',
          disabled: Boolean(pending) || !rest || !typed,
          key: 'go',
          onClick: () => {
            request('lanes', 'save_preset', { name: same ? same.name : typed, preset: currentPresetOf(snap) })
            setName('')
          },
          title: same ? `“${same.name}” takes the setup in use now` : 'Save the setup in use now under this name',
          type: 'button'
        },
        same ? `Replace “${same.name}”` : 'Save as preset'
      )
    )
  )
}

/** 1.9.0.9 (owner points 93, 94, 100; mockup audit/2026-12-07-ui-review-mockups/hermes.png): the "Fallback models"
 *  card. Its title row holds the Main model | Auxiliary models switch with counts and the main list's fallback switch;
 *  the main lane is row 0 (marked, "Change") and 1..n with their keys; the auxiliary lane is one row per background job. */
function LanesEditor() {
  const snap = useValue($snapshot)
  const pending = useValue($pending)
  // 1.9.0.9 (owner point 93): one lane at a time, as Agent Zero's "Main model | Utility model"; Hermes' own name for
  // the background roles' models is "Auxiliary models" (its Settings > Models)
  const [lane, setLane] = useState('main')
  const [open, setOpen] = useState('')
  const lanes = snap?.lanes

  if (!lanes || !Array.isArray(lanes.secondary)) return null

  const busy = Boolean(pending) || !rest
  const models = knownModels(snap)
  const noFallback = new Set(lanes.no_fallback ?? [])
  const head = settingsMainOf(snap)
  // 1.9.1.8: this card is about Hermes' own main model; a chat on another one is told, not shown as model 0
  const chat = mainModelOf(useChatSnap())
  const headId = laneIdentity(head.replace(':', '/'))
  const mainOff = mainFallbackOff(snap)
  const own = lanes.secondary.filter(task => !task.default)
  const mainRows = lanes.main ?? []
  const small = 'rounded-md border border-(--ui-stroke-tertiary) px-2 py-1 text-xs hover:bg-(--chrome-action-hover) disabled:opacity-40'
  const segment = (id, label, count) =>
    h(
      'button',
      {
        'aria-selected': lane === id,
        className: cn(
          'inline-flex items-center gap-1.5 px-2.5 py-1 text-xs',
          lane === id ? 'bg-(--chrome-action-hover) font-medium text-(--ui-text-primary)' : 'text-(--ui-text-secondary) hover:bg-(--chrome-action-hover)'
        ),
        key: id,
        onClick: () => setLane(id),
        role: 'tab',
        type: 'button'
      },
      label,
      h('span', { className: 'rounded-full bg-(--ui-bg-quinary) px-1.5 text-[0.625rem] tabular-nums text-(--ui-text-tertiary)', key: 'n' }, String(count))
    )
  const order = mainRows.length ? mainRows.map((_r, i) => String(i + 1)).join(' → ') : ''

  return h(
    'div',
    { className: 'flex flex-col gap-3', key: 'lanes' },
    h(
      'div',
      { className: 'flex flex-wrap items-center gap-3', key: 'title-row' },
      h('h2', { className: 'text-xs font-medium tracking-wide text-(--ui-text-secondary) uppercase', key: 'h' }, 'Fallback models'),
      h(
        'div',
        { className: 'flex w-fit overflow-hidden rounded-md border border-(--ui-stroke-tertiary)', key: 'lane-switch', role: 'tablist' },
        segment('main', 'Main model', (head ? 1 : 0) + mainRows.length),
        segment('auxiliary', 'Auxiliary models', own.length)
      ),
      lane === 'main' && headId
        ? h(
            'button',
            {
              'aria-checked': mainOff ? 'false' : 'true',
              className: 'ml-auto inline-flex items-center gap-2 text-xs text-(--ui-text-secondary) disabled:opacity-40',
              disabled: busy,
              key: 'fb',
              onClick: () => switchMainFallback(snap),
              role: 'switch',
              title: mainOff
                ? 'Off: model 0 never moves to the list; it still rotates its own keys'
                : 'On: when model 0 cannot answer, the list answers, in order',
              type: 'button'
            },
            'Fallback',
            h(
              'span',
              { className: cn('relative inline-block h-4 w-7 rounded-full transition-colors', mainOff ? 'bg-(--ui-bg-quaternary)' : 'bg-emerald-500'), key: 'track', style: mainOff ? SWITCH_OFF : undefined },
              h('span', { className: cn('absolute size-3 rounded-full bg-white transition-all', mainOff ? 'left-0.5' : 'left-3.5'), key: 'knob', style: { top: '2px' } })
            )
          )
        : null
    ),
    // 1.9.1.6: said here again; since 1.9.0.9 the screen that said them was no longer drawn
    ...(lane !== 'main' ? [] : [chat && chat !== head ? `The open chat runs on ${modelOnly(chat)}: that model answers first there, then this list.` : '', snap.fallback?.warning, ...(snap.fallback?.missing ?? [])].filter(Boolean)).map((line, index) =>
      h('p', { className: 'text-xs text-amber-500', key: `warn-${index}` }, line)
    ),
    lane !== 'main'
      ? null
      : h(LaneRows, {
          bare: true,
          busy,
          // 1.9.0.9 (owner point 90): your main model is row 0, changed here through Hermes' own `/model --global`
          head: head ? { editable: Boolean(host), label: 'main model · Hermes', onSave: setMainModel, text: head.replace(':', '/') } : null,
          id: 'kame-lane-main',
          idle: mainOff,
          key: 'main',
          models,
          noFallback,
          note: mainOff
            ? 'Fallback is off for this list: model 0 never moves to another model; it still rotates its own keys.'
            : `If 0 cannot answer${order ? `, ${order} answer in order` : ', it rotates its own keys (no list yet)'}. ${lanes.writable ? 'The same list as hermes fallback: change it here or there.' : 'Change it with hermes fallback add / remove (this Hermes has no config API to write through).'}`,
          onSave: rows => request('lanes', 'main_list', { rows, seen: lanes.main ?? [] }),
          readOnly: !lanes.writable,
          saved: lanes.main
        }),
    lane !== 'auxiliary'
      ? null
      : h(
          'p',
          { className: 'text-xs text-(--ui-text-tertiary)', key: 'tasks-note' },
          'Background jobs. A job that follows your main model uses the Main list; one with its own model gets its own list.'
        ),
    ...(lane !== 'auxiliary' ? [] : lanes.secondary).map(task => {
      const ownModel = !task.default && Boolean(task.model)
      const isOpen = open === task.task
      const list = task.list ?? []

      return h(
        'div',
        { className: 'flex flex-col gap-2 border-t border-(--ui-stroke-tertiary) pt-2', key: `task-${task.task}` },
        h(
          'div',
          { className: 'flex flex-wrap items-center gap-3', key: 'row' },
          h('span', { className: 'w-48 shrink-0 text-sm font-medium text-(--ui-text-primary)', key: 'l' }, taskLabel(task.task)),
          ownModel
            ? h(
                'span',
                { className: 'min-w-0 flex-1 truncate font-mono text-xs text-(--ui-text-primary)', key: 'c', title: [task.model, ...list.map(laneRowText)].join(' → ') },
                modelOnly(task.model),
                h('span', { className: 'text-(--ui-text-tertiary)', key: 'n' }, list.length ? ` → ${count(list.length, 'fallback', 'fallbacks')}` : ' (no list)')
              )
            : h('span', { className: 'min-w-0 flex-1 text-xs text-(--ui-text-tertiary)', key: 'c' }, 'follows your main model'),
          h(
            'button',
            { 'aria-expanded': isOpen, className: small, key: 'b', onClick: () => setOpen(isOpen ? '' : task.task), type: 'button' },
            ownModel ? (isOpen ? 'Edit list ▴' : 'Edit list ▾') : 'Own model…'
          )
        ),
        !isOpen
          ? null
          : ownModel
            ? h(LaneRows, {
                busy,
                extra: task.undo && !list.length
                  ? [h('button', { className: small, key: 'undo', onClick: () => request('lanes', 'undo_secondary', { task: task.task }), type: 'button' }, 'Restore its previous list')]
                  : [],
                // row 0: the task's own model, chosen in Hermes' auxiliary models (shown, not edited here)
                head: { editable: false, label: 'its own model · Hermes', switchable: false, text: task.model.replace(':', '/') },
                id: `kame-lane-${task.task}`,
                key: 'list',
                models,
                noFallback,
                note: 'When model 0 cannot answer, these are asked, in order.',
                onSave: rows => request('lanes', 'set_secondary', { rows, task: task.task }),
                saved: list
              })
            : h(
                'p',
                { className: 'rounded-md bg-(--ui-bg-quinary) p-2 text-xs text-(--ui-text-secondary)', key: 'how' },
                "Give it a model of its own in Hermes: Settings › Models › Auxiliary models. Its own list then shows here, and it never uses your main model's list.",
                task.undo ? ' Its own list was cleared when it went back to auto; once it has a model of its own, "Restore its previous list" brings it back.' : ''
              )
      )
    })
  )
}

/** A chain as the owner reads it: `gemini-4-hydrogen -> 3.8 -> 3.7 +2` (models after the fourth folded to "+N"). */
function chainText(identities, keep = 4) {
  const names = identities.map(id => String(id).split(':').slice(1).join(':') || String(id))
  const shown = names.slice(0, keep).map((name, index) => {
    if (index === 0) return name
    const shared = name.match(/^(gemini-)?(.*)$/)

    return names[0].startsWith('gemini-') && shared && shared[1] ? shared[2].replace(/-flash$/, '') : name
  })
  const more = names.length - shown.length

  return shown.join(' → ') + (more > 0 ? ` +${more}` : '')
}

function SettingsPage({ snap }) {
  const pending = useValue($pending)
  const notice = useValue($notice)
  const [confirming, setConfirming] = useState('')

  const showAdvanced = useValue($advanced)
  const settings = snap.settings ?? []
  const changedCount = settings.filter(setting => setting.source !== 'default').length
  const advancedCount = settings.filter(setting => setting.advanced && setting.source === 'default').length
  const busy = Boolean(pending)
  const writable = Boolean(rest)
  const stale = snap.settings_pending_restart ?? []

  // Every child below carries a key, and that is the whole of the 1.2.3 fix
  // for a saved number reverting to its old value.
  //
  // `h` drops a falsy child before handing the list to React, so this list
  // physically grows when "Saving…" appears and shrinks when it goes. React
  // reconciles a keyless child list by *position*: the settings cards used to
  // sit at index 4 and, the instant Save was pressed, at index 5 — where the
  // previous render had a paragraph. Different type at that position means
  // unmount and mount, so every card was rebuilt from scratch, and every
  // `NumberSetting` inside lost the `useState` holding what had just been
  // typed and the record that a write was in flight. The freshly mounted field
  // then initialised from the snapshot, which still carried the old value
  // because the backend had not published yet — so one Save read on screen as
  // the number jumping back to 0 on its own.
  //
  // With keys, position stops meaning anything and the cards keep their
  // identity through the appearing and disappearing paragraphs above them.
  return h(
    'div',
    { className: 'flex flex-col gap-4' },

    !writable &&
      Note(
        'This Hermes shell cannot write files, so nothing here can be changed from the panel. ' +
          '/kame set <key> <value> in the chat does the same job.',
        'plain',
        'read-only'
      ),

    // The one thing this page could not say before 1.2.2. KAME reads
    // config.yaml once, when Hermes starts, so an edit made since then is
    // sitting in the file doing nothing — and the page showed the old value
    // with no hint that it was old.
    stale.length > 0 &&
      Note(
        `config.yaml has been edited since Hermes started, so ${stale.join(', ')} ` +
          `${stale.length === 1 ? 'still holds the value it was read with' : 'still hold the values they were read with'}. ` +
          'Restart Hermes to apply the file, or set it here — a change made on this page takes effect on the next call.',
        'plain',
        'pending-restart'
      ),

    notice &&
      h(
        'p',
        {
          className: cn(
            'rounded-md border p-3 text-sm',
            notice.ok
              ? 'border-(--ui-stroke-tertiary) text-(--ui-text-secondary)'
              : 'border-destructive/40 bg-destructive/5 text-(--ui-text-secondary)'
          ),
          key: 'notice'
        },
        notice.detail || (notice.ok ? 'Done.' : 'That did not work.')
      ),

    pending && h('p', { className: 'text-xs text-(--ui-text-quaternary)', key: 'saving' }, 'Saving…'),

    // At the top since 1.6.0.1, so re-reading the environment is not behind a page of scrolling. 1.9.1.6 (owner point
    // 280): only that and "Show advanced settings"; what clears or resets is the Maintenance card after the settings.
    Card(
      {
        key: 'toolbar',
        note:
          'Everything works without changing anything here. Changes apply on the next message and ' +
          'survive restarts.',
        title: changedCount ? `API Rotation settings · ${changedCount} changed` : 'API Rotation settings · all at their defaults'
      },
      h(
        'div',
        { className: 'flex flex-wrap gap-2' },
        h(
          Tip,
          {
            key: 'refresh',
            label:
              "Reads Hermes' .env again and rebuilds this page on the spot. Use it after editing that " +
              'file by hand, or after adding a key somewhere else, instead of restarting.'
          },
          h(
            Button,
            { disabled: busy || !writable, onClick: () => void request('refresh'), size: 'sm', variant: 'outline' },
            'Refresh'
          )
        ),
        advancedCount || showAdvanced
          ? h(
              Tip,
              { key: 'advanced', label: 'Settings that are already tuned or only one unusual setup needs. Hidden unless you changed them.' },
              h(
                Button,
                { onClick: () => $advanced.set(!showAdvanced), size: 'sm', variant: 'ghost' },
                showAdvanced ? 'Hide advanced settings' : `Show advanced settings (${advancedCount})`
              )
            )
          : null
      )
    ),

    ...settingCards({ busy, groups: snap.setting_groups ?? [], settings, showAdvanced }),

    // 1.9.1.6 (owner point 280): the buttons that clear or reset come after the settings, not before them
    Card(
      { key: 'maintenance', note: 'Rarely needed. None of these deletes a key you added.', title: 'Maintenance' },
      blockingOf(snap)
        ? h('p', { className: 'mb-3 text-sm text-(--ui-text-secondary)', key: 'blocking' }, blockingOf(snap).text)
        : null,
      h(
        'div',
        { className: 'flex flex-wrap gap-2', key: 'buttons' },
        h(
          Tip,
          { key: 'clear-pool', label: 'Only clears rotation and quarantine; it does not delete any key.' },
          h(Button, { disabled: busy || !writable, onClick: () => setConfirming('clear_pool'), size: 'sm', variant: 'outline' }, 'Clear pool')
        ),
        h(
          Tip,
          { key: 'clear-events', label: 'Empties the event list on the Events page. Nothing else changes.' },
          h(Button, { disabled: busy || !writable, onClick: () => void request('clear_events'), size: 'sm', variant: 'outline' }, 'Clear events')
        ),
        h(
          Tip,
          { key: 'reset', label: 'Removes every KAME_ line from the .env and forgets the environment value, so every setting falls back to its built-in default.' },
          h(Button, { disabled: busy || !writable, onClick: () => setConfirming('reset_all'), size: 'sm', variant: 'outline' }, 'Reset to defaults')
        ),
        h(
          Tip,
          {
            key: 'remove-keys',
            label:
              "Takes back what API Rotation put in your key pool (its key rows). If a key variable in .env holds a list, " +
              'it tells you how to keep one key there (it never edits .env). Keys you added yourself stay. Use it before uninstalling.'
          },
          h(Button, { disabled: busy || !writable, onClick: () => setConfirming('undo_setup'), size: 'sm', variant: 'outline' }, "Remove API Rotation's keys")
        )
      )
    ),

    h(MadeBy, { key: 'made-by' }),

    h(ConfirmDialog, {
      confirmLabel: 'Reset everything',
      description:
        'Every API Rotation setting goes back to its built-in default, and the KAME_ lines are removed from the .env. ' +
        'Nothing else in that file is touched, and no key is affected.',
      destructive: true,
      key: 'confirm-reset',
      onClose: () => setConfirming(''),
      onConfirm: () => void request('reset_all'),
      open: confirming === 'reset_all',
      title: 'Reset every setting?'
    }),

    h(ConfirmDialog, {
      confirmLabel: 'Clear the pool',
      key: 'confirm-clear',
      description:
        'Every key starts again as if it had never been tried: cooldowns, quarantines and the request history are ' +
        'forgotten. This does not delete any key, and a key that is genuinely spent will simply be refused again.',
      onClose: () => setConfirming(''),
      onConfirm: () => void request('clear_pool'),
      open: confirming === 'clear_pool',
      title: 'Clear the pool?'
    }),

    h(ConfirmDialog, {
      confirmLabel: "Remove API Rotation's keys",
      description:
        "API Rotation's own key rows are removed from the pool. A key variable in .env that holds several keys is not " +
        'edited: the result says how to keep one key there. Keys you added yourself, in Hermes or with /kame-keys add, stay. ' +
        'Afterwards the plugin can be uninstalled.',
      destructive: true,
      key: 'confirm-remove-keys',
      onClose: () => setConfirming(''),
      onConfirm: () => void request('undo_setup'),
      open: confirming === 'undo_setup',
      title: "Remove API Rotation's keys?"
    })
  )
}

/** 1.9.0.9 (owner points 90, 92): the Fallback tab, as in Agent Zero - your model 0 and its list, each background
 *  task's model 0 and list, the presets, and the settings that say what fallback does. */
function FallbackPage({ snap }) {
  const pending = useValue($pending)
  const notice = useValue($notice)
  const showAdvanced = useValue($advanced)

  return h(
    'div',
    { className: 'flex flex-col gap-4' },
    notice
      ? h(
          'p',
          {
            className: cn(
              'rounded-md border p-3 text-sm',
              notice.ok
                ? 'border-(--ui-stroke-tertiary) text-(--ui-text-secondary)'
                : 'border-destructive/40 bg-destructive/5 text-(--ui-text-secondary)'
            ),
            key: 'notice'
          },
          notice.detail || (notice.ok ? 'Done.' : 'That did not work.')
        )
      : null,
    ...settingCards({
      busy: Boolean(pending),
      groups: snap.setting_groups ?? [],
      only: 'fallback',
      settings: snap.settings ?? [],
      showAdvanced
    }),
    h(MadeBy, { key: 'made-by' })
  )
}

// -- events -----------------------------------------------------------------

/** How each kind of event is said, and how loudly. */
const EVENT_LABELS = {
  answered: ['Answered', 'good'],
  denied_model: ['Not for this model', 'warn'],
  gave_up: ['Stopped waiting', 'bad'],
  invalid_key: ['Bad key', 'bad'],
  quarantine: ['Key benched', 'bad'],
  recovery: ['Answered on retry', 'good'],
  reset: ['Pool cleared', 'good'],
  retest: ['Asked again', 'good'],
  rotation: ['Key rests', 'plain'],
  sent: ['Asked', 'plain'],
  setting: ['Setting changed', 'good'],
  stitch: ['Answer continued', 'good'],
  storm: ['Provider outage', 'warn'],
  stream_drop: ['Answer cut', 'warn'],
  handover: ['Fallback', 'warn'],
  surfaced: ['Passed to Hermes', 'bad'],
  switch: ['Next key', 'good'],
  wait: ['All keys resting', 'warn']
}

/**
 * What each kind means, in a sentence, for somebody who did not write this.
 *
 * The tab used to be a list of nine words with no glossary anywhere on the
 * screen, which is a readout for the person who built it. These render as the
 * row's tooltip and as the legend under the filters.
 */
const EVENT_MEANING = {
  answered: 'The key this call went out on answered, first time. The time is the whole call; the reason says how long the first word took.',
  gave_up: 'Every key stayed resting past your \u201cStop waiting\u201d time, so API Rotation stopped waiting and handed Hermes the original refusal.',
  sent: 'A request went out on this key, so a slow answer is visible while it is still coming. Copies of it on other free keys share one line.',
  denied_model: 'The provider refused this key for THIS model only — a plan that does not include it, or an API not switched on. The key is fine everywhere else, and replacing it would change nothing.',
  invalid_key: 'The provider said this is not a valid credential. Replace it — waiting will not repair one.',
  quarantine: 'This key was rested for a minute or more before it will be offered again.',
  recovery: 'A key answered after API Rotation had already rotated at least once. The rotation worked.',
  reset: 'Clear pool ran. The row says how many keys were resting and for what, so a pool that came back after a reset can be told from one that was never broken.',
  retest: 'Every key was resting on a label (a daily or account word) with no time from the provider, so API Rotation sent the pending request to one of them again instead of waiting in silence. A refused request costs nothing.',
  rotation: 'This key was rested briefly and the next call went somewhere else.',
  setting: 'You changed one of API Rotation’s settings. Recorded here so a later question — “did that setting help?” — can be answered against what the pool did before and after it.',
  stitch: 'An answer that was cut short was continued on another key and joined back up.',
  storm: 'A lot of keys refused at once, which is usually the provider rather than your keys.',
  stream_drop: 'The provider stopped in the middle of an answer.',
  handover: 'Your model could not answer now \u2014 its provider said it is busy (overloaded, or timing out on several keys), it was far slower than usual, every key was resting, or your account was at its limit \u2014 so this reply fell back to the next model of your fallback list. The next reply starts on your best model again.',
  surfaced: 'API Rotation could not fix this one, so Hermes got the error and decides what to do next.',
  switch: 'The previous key did not answer, so API Rotation asked this one instead \u2014 or a slow reply got a backup key racing it.',
  wait: 'Every key was resting, so API Rotation waited instead of spending a request it knew would be refused.'
}

/**
 * The classifier's word for a refusal, in the reader's language.
 *
 * `reason` is written by `core.classify`, whose vocabulary is precise and
 * internal — `per_minute`, `insufficient_quota`, `auth_permanent`. Printing it
 * raw made the busiest column on the page the one nobody outside this codebase
 * can read. Anything not in here falls through unchanged, so a reason a future
 * release invents is still shown rather than swallowed.
 */
const REASON_WORDS = {
  auth: 'the provider refused this credential',
  auth_permanent: 'the provider says this is not a key',
  billing: 'the account is out of credit',
  daily: "the provider says today's quota is spent — re-probed until the whole pool goes quiet",
  denied: 'this key may not use this model',
  host_breaker: 'Hermes stopped the call itself',
  insufficient_quota: 'the account is out of credit',
  // 1.9.0.3 (C1): a refused request has its own words; an unknown error is no longer a dead end (its row opens).
  other: 'an error API Rotation does not recognise - click to read it',
  per_minute: 'a per-minute rate limit',
  rate_limit: 'a rate limit',
  refused: 'the provider refused the call',
  request: 'the provider refused the request itself, not a key - often a model name or address it does not know',
  server: 'the provider had a server error',
  timeout: 'the provider did not answer in time'
}

/**
 * 1.8.2.8. What KAME did next, said after the reason with an arrow, so every row
 * reads "what happened \u2192 what happened next" without a hover. Durations stay
 * in the muted tail. Empty where the reason already says it all.
 */
const EVENT_NEXT = {
  answered: '',
  denied_model: 'this key skips this model and keeps working on your others',
  gave_up: 'Hermes got the original error',
  invalid_key: 'out of rotation until you replace it (/kame-keys)',
  quarantine: 'the key sits out, the others carry on',
  recovery: '',
  reset: '',
  retest: 'if it answers, that is the reply; if not, the wait goes on',
  rotation: 'the next request uses another key',
  sent: 'waiting for the first word',
  setting: '',
  stitch: 'shown to you as one answer',
  storm: 'keys keep rotating; repeats are counted, not listed',
  stream_drop: 'continuing on another key from where it stopped',
  handover: 'the next model of your list answers this reply',
  surfaced: 'Hermes decides what to do next',
  switch: '',
  wait: 'no request is sent until a key is back'
}

function eventSentence(event) {
  const reason = reasonText(event)
  const next = EVENT_NEXT[event.kind] ?? ''
  if (!next) return reason
  return reason ? `${reason} \u2192 ${next}` : next
}

/**
 * The kinds that are KAME working, rather than a provider failing.
 *
 * Mirrors `core.events.GOOD_KINDS`, and the mirror is checked by a test. The
 * split is the whole point of the 1.6.0.1 tab: until this release the buffer
 * only ever recorded failures, so a rotation engine doing its job produced a
 * screen that read like a fault report.
 */
const GOOD_KINDS = new Set(['switch', 'recovery', 'stitch', 'wait', 'setting', 'sent', 'answered', 'handover', 'retest', 'reset'])

/** The three views. `id` is what the filter chip stores. */
const EVENT_VIEWS = [
  ['all', 'Everything', () => true],
  ['did', 'What API Rotation did', event => GOOD_KINDS.has(event.kind)],
  ['wrong', 'What went wrong', event => !GOOD_KINDS.has(event.kind)]
]

/**
 * `nvidia:moonshotai/kimi-k3` -> `moonshotai/kimi-k3`.
 *
 * The provider is already the first half of every fingerprint's story and it
 * repeats on every row of one incident; the model is what distinguishes two
 * pools on the same provider. The whole identity stays on the hover.
 */
function modelOnly(identity) {
  const text = String(identity ?? '')
  const at = text.indexOf(':')

  return shownName(at === -1 ? text : text.slice(at + 1))
}

/** 1.9.0.9 (owner point 100 d): a model's name on screen, without Hermes' routing suffix `:global`
 *  (`gemini-3.6-flash:global` -> `gemini-3.6-flash`); the full identity stays in the hover. */
function shownName(text) {
  return String(text ?? '').replace(/:global$/i, '')
}

/** 1.9.1.6: what KAME is doing now, with the models' own names; two sentences still said `gemini-helium:global`. */
function shownActivity(activity) {
  return (
    activity && {
      ...activity,
      model: shownName(activity.model),
      probe: activity.probe && shownName(activity.probe),
      racing: Array.isArray(activity.racing) ? activity.racing.map(shownName) : activity.racing
    }
  )
}

/** 1.9.1.9: what a list of events covers, from the age of its oldest: a fresh one read "in the last just now". */
function tallyLabel(covers) {
  if (!covers) return 'recorded'
  return `in the last ${/^(just now|a minute ago)$/.test(covers) ? 'minute' : covers.replace(' ago', '')}`
}

/** "4m ago" — the form that is actually useful on a screen that updates itself. */
function ago(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return ''
  if (seconds < 45) return 'just now'
  if (seconds < 90) return 'a minute ago'
  if (seconds < 3600) return `${Math.round(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.round(seconds / 3600)}h ago`

  return `${Math.round(seconds / 86400)}d ago`
}

// Where a cooldown came from, in one word, for the column that finally makes
// the difference visible. Nine days of telemetry said 67% of every bench in
// this pool was `dropped` — a guess — and nobody could see it, because the
// panel showed the number and never where it came from. A wrong cooldown and a
// well-sourced one look identical until this column exists.
const SIZED_BY_LABELS = {
  catalog: ['field', 'good'],
  header: ['header', 'good'],
  body: ['payload', 'good'],
  retryinfo: ['retryDelay', 'good'],
  anchor: ['reset time', 'good'],
  exception: ['sdk', 'good'],
  type: ['field', 'good'],
  verdict: ['evidence', 'good'],
  pattern: ['text', 'weak'],
  table: ['table', 'weak'],
  dropped: ['guess', 'weak'],
  // 1.7.0.2: a daily label whose only number was our own default. The rest is
  // a re-probe, and calling it 'window' would credit a source it did not have.
  reprobe: ['re-probe', 'weak'],
  retained: ['existing hold', 'weak'],
  // 1.8.1.0. The doubling-backoff experiment writes `backoff.N` for rung N of
  // its ladder (1, 2, 4, 8 ...) — the `.N` is dropped by `sizedByLabel`'s
  // split on `.`, the same way `verdict.source` already is, so this one entry
  // labels every rung. Weak, on purpose: it is KAME's own invented number,
  // not something a provider stated, and it is the row a reader watching the
  // experiment should trust least until the measurement says otherwise.
  backoff: ['bare-429 backoff', 'weak'],
  // 1.7.0.5. Both of these were reachable and neither had a label, so the chip
  // was skipped entirely — `SIZED_BY_LABELS[...] ?? null` and the row renders
  // without it. `window` is the one that hurt: it means *nobody stated this
  // number, it is ours*, which is exactly the row a reader should trust least
  // and it was the row showing no source at all.
  window: ['our default', 'weak'],
  // Distinct wording from `pattern`, which is also prose-derived: `pattern`
  // matched words to name the failure, `text` read a duration out of the
  // sentence. Two different claims, so two different chips.
  text: ['message', 'weak'],
  kame: ['ours', 'weak'],
  host: ['host', 'weak']
}

/**
 * 1.8.2.6. The sentence for a row, with two cases the bare reason told wrong.
 *
 * A 400 with nothing else recognised read "an error nothing recognised", and
 * on 2026-10-13 that was Gemini saying the request itself had an invalid
 * argument — not a key problem, and nothing another key would change. And a
 * bare 429 (no quota number, the 1–64 s ladder) read "a rate limit", which a
 * person watching fourteen keys reads as "my quota is gone"; on the same day
 * it came with 503s and timeouts from a busy Google, with every quota intact.
 */
function reasonText(event) {
  const reason = event.reason ?? ''
  if (event.kind === 'surfaced' && reason === 'timeout') {
    return 'the provider timed out twice in a row \u2014 Hermes takes over the retry'
  }
  if (event.code === 400 && (!reason || reason === 'other')) {
    return 'the provider rejected the request itself — another key would get the same answer'
  }
  if (String(event.sized_by ?? '').startsWith('backoff') && (reason === 'rate_limit' || reason === 'per_minute')) {
    return 'a rate limit with no quota number — usually the provider is busy, not your quota'
  }
  return REASON_WORDS[event.reason] ?? event.reason ?? EVENT_LABELS[event.kind]?.[0] ?? ''
}

/** 1.9.1.9: an event's time in words; only a key that rests is "rested" (mirror of `core.events.TIME_WORDS`). */
const TIME_WORDS = { answered: 'in', handover: 'back in', recovery: 'after', surfaced: 'after', wait: 'for' }
function eventTime(event) {
  return event.seconds ? `${TIME_WORDS[event.kind] ?? 'rested'} ${duration(event.seconds)}` : ''
}

/** `title_generation` -> `title generation`: Hermes' task ids, readable. */
/** Hermes' auxiliary slot ids (config_defaults `auxiliary`) in a person's words. */
const TASK_WORDS = {
  title_generation: 'Naming this chat',
  prompt_suggestion: 'Guessing your next message',
  compression: 'Shrinking a long conversation',
  vision: 'Looking at an image',
  web_extract: 'Summarising a web page',
  approval: 'Checking a command before it runs',
  mcp: 'Choosing a tool',
  skills_hub: 'Searching skills',
  session_search: 'Searching past chats',
  flush_memories: 'Saving memories',
  review: 'Reviewing a result',
  memory_query_rewrite: 'Looking up memories',
  tts_audio_tags: 'Preparing speech',
  voice_chat: 'Voice chat'
}

function taskLabel(task) {
  const id = String(task || 'other')

  return TASK_WORDS[id] ?? id.replace(/_/g, ' ')
}

function sizedByLabel(source) {
  if (!source) return null
  const family = String(source).split('.')[0]
  return Object.prototype.hasOwnProperty.call(SIZED_BY_LABELS, family)
    ? SIZED_BY_LABELS[family]
    : ['unknown source', 'weak']
}

/**
 * 1.9.0.3 (C1). Whether a row opens in the inspector. A bad row always does: the panel used to say
 * "an error nothing recognised" about a refused request and give no way to read it, because that row carried no
 * text. A good row stays closed (nothing to check); a plain row opens only with a text. 1.9.1.4: a warn row opens
 * only with something from the provider (a text, a status or an error type).
 */
function canInspectEvent(event) {
  const tone = (EVENT_LABELS[event.kind] ?? [event.kind, 'plain'])[1]
  if (tone === 'good') return false
  if (tone === 'bad') return true
  // 1.9.1.4: a warning row opens only when the provider said something (a text, a status, an error type).
  // A fallback for a slow main or every key resting is not an error, and opening it said "no text with this error".
  if (tone === 'warn') return Boolean(event.detail || event.code || event.error_type)

  return Boolean(event.detail)
}

/** 1.9.0.3 (C1). What the inspector shows: the provider's text, or - when it sent none - that fact and what is known. */
function inspectorText(event) {
  if (event.detail) return event.detail
  const lines = ['The provider sent no text with this error.']
  if (event.error_type) lines.push(`Error type: ${event.error_type}`)
  if (event.code) lines.push(`HTTP status: ${event.code}`)

  return lines.join('\n')
}

function EventRow({ event, now }) {
  const [label, tone] = EVENT_LABELS[event.kind] ?? [event.kind, 'plain']
  // 1.5.0: the payload opens in an inspector, and only for a failure.
  //
  // The history matters, because two of the three shapes were wrong. 1.2.9
  // used `window.alert()` — it stops the renderer, cannot be copied out of
  // comfortably, and shows one payload at a time; it also arrived beside a
  // mangled template literal, so the tab threw on the first event with a
  // status code and took the panel with it. 1.4.0 replaced it with an inline
  // expander, which fixed all of that and introduced a smaller problem: every
  // row with a `detail` was clickable, including the ones that succeeded,
  // where the thing revealed is not an error and there is nothing to check.
  //
  // So: an overlay rather than an alert (the renderer keeps running, the text
  // stays selectable, Escape closes it), and only on a row that represents a
  // failure. A recovery has nothing to inspect and no longer pretends to.
  const when = new Date((event.at ?? 0) * 1000)
  // 1.9.0.3 (C1): a bad row always opens - with no text from the provider it says so (1.9.1.4: a warn row only with one).
  const canInspect = canInspectEvent(event)
  const sized = sizedByLabel(event.sized_by)
  // Relative, because this list redraws itself once a second and "4m ago" is
  // the question a person is actually asking of it. The wall clock stays, on
  // the hover, for the one case relative time is no use: matching a row
  // against a log line.
  const elapsed = (now - (event.at ?? 0) * 1000) / 1000
  const clock = Number.isFinite(when.getTime()) ? when.toLocaleTimeString() : ''
  const meaning = EVENT_MEANING[event.kind] ?? ''

  return h(
    'div',
    {
      className: cn(
        'group flex gap-3 border-l-2 py-1.5 pl-3 transition-colors',
        tone === 'bad'
          ? 'border-destructive/60'
          : tone === 'warn'
            ? 'border-amber-500/50'
            : tone === 'good'
              ? 'border-emerald-500/40'
              : 'border-(--ui-stroke-tertiary)',
        'hover:bg-(--ui-bg-quinary)/40'
      ),
      key: event.seq
    },
    h(
      'div',
      {
        // 1.9.1.9: in a narrow window the tail goes below; the sentence was one syllable a line beside a long model name
        className: cn('flex min-w-0 flex-1 flex-wrap items-baseline gap-x-3 gap-y-0.5', canInspect && 'cursor-pointer'),
        onClick: canInspect ? () => $inspect.set(event) : undefined,
        title: canInspect ? `${meaning}

Click to see what the provider actually said.` : meaning,
        key: 'summary'
      },
      h(
        'span',
        {
          className: 'w-20 shrink-0 text-[0.6875rem] tabular-nums text-(--ui-text-quaternary)',
          key: 'when',
          title: clock
        },
        ago(elapsed) || clock || '—'
      ),
      h(
        'span',
        {
          className: cn(
            'w-24 shrink-0 text-xs',
            tone === 'bad'
              ? 'text-destructive'
              : tone === 'warn'
                ? 'text-amber-500'
                : tone === 'good'
                  ? 'text-emerald-500'
                  : 'text-(--ui-text-secondary)'
          ),
          key: 'label'
        },
        label
      ),
      // The reason leads, because it is the sentence. Until 1.6.0.1 the row
      // opened with `provider:model` and a fingerprint — two strings that are
      // the same on every row of an incident — and the one part that differed
      // was fourth. Everything that identifies rather than explains is now a
      // muted tail, right of the sentence and truncated before it.
      h(
        'span',
        { className: 'min-w-0 flex-1 break-words text-xs text-(--ui-text-secondary)', key: 'reason', style: { minWidth: '15rem' } },
        event.task ? `${taskLabel(event.task)} · ${eventSentence(event)}` : eventSentence(event)
      ),
      h(
        'span',
        { className: 'flex min-w-0 flex-wrap items-baseline gap-2 text-xs text-(--ui-text-quaternary)', key: 'detail' },
        h(
          'span',
          { className: 'max-w-[14rem] truncate font-mono', key: 'identity', title: event.identity || '' },
          modelOnly(event.identity)
        ),
        event.key ? h('span', { className: 'font-mono', key: 'fingerprint' }, event.key) : null,
        event.code ? h('span', { key: 'code' }, `HTTP ${event.code}`) : null,
        event.seconds
          ? h(
              'span',
              { key: 'rested' },
              eventTime(event)
            )
          : null,
        sized
          ? h(
              'span',
              {
                className: cn(
                  'rounded px-1 text-[0.625rem] uppercase tracking-wide',
                  sized[1] === 'good' ? 'text-(--ui-text-quaternary)' : 'text-amber-500'
                ),
                title:
                  sized[1] === 'good'
                    ? 'The provider said how long. This wait is its number, not ours.'
                    : 'Nothing in the response said how long. This wait is a fallback.',
                key: 'sized'
              },
              sized[0]
            )
          : null,
        canInspect
          ? h(
              'span',
              {
                className:
                  'rounded px-1 text-[0.625rem] uppercase tracking-wide text-(--ui-text-quaternary) ' +
                  'underline decoration-dotted underline-offset-2',
                key: 'inspect'
              },
              'see the error'
            )
          : null
      )
    ),
  )
}

/**
 * The raw provider payload for one failure, over the page.
 *
 * Already scrubbed by `core.redact` **before it was written to disk**, which is
 * the part that matters: redacting on the way to a screen would leave the
 * secret in `state.json`, in a screenshot of this panel, and in any support
 * bundle built from either. Nothing is redacted here, because nothing here
 * ever held a secret.
 *
 * Deliberately not `ConfirmDialog`: that renders a sentence and asks a
 * question, and this is neither — it is a block of machine output a person
 * needs to read, select and copy.
 */
function PayloadInspector() {
  const event = useValue($inspect)

  useEffect(() => {
    if (!event) {
      return undefined
    }
    const onKey = codes => {
      if (codes.key === 'Escape') {
        $inspect.set(null)
      }
    }
    window.addEventListener('keydown', onKey)

    return () => window.removeEventListener('keydown', onKey)
  }, [event])

  if (!event) {
    return null
  }

  const when = new Date((event.at ?? 0) * 1000)
  const [label] = EVENT_LABELS[event.kind] ?? [event.kind]

  return h(
    'div',
    {
      className: 'fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-6',
      // The backdrop closes; the card below stops the click so a drag that
      // ends outside a selection does not dismiss what is being read.
      onClick: () => $inspect.set(null)
    },
    h(
      'div',
      {
        // `--ui-bg-elevated` and not `--ui-bg-primary`. The fill ladder
        // (`--ui-bg-primary`, `-secondary`, `-tertiary` ...) is built for
        // tinting a surface that already exists: every rung ends in
        // `color-mix(in srgb, var(--ui-base) 10%, transparent)`, so it is a
        // 90%-transparent wash, not a background. Painted onto a floating
        // card it let the whole page through and the payload was read over
        // the events list behind it.
        //
        // `--ui-bg-elevated` is the one token in the family with no
        // `transparent` in it — `color-mix(in srgb, var(--theme-elevated-seed)
        // var(--theme-mix-elevated), var(--theme-neutral-card))` — and it is
        // what Hermes' own popovers use for exactly this job. Following the
        // host's recipe also means the card keeps tracking the user's theme
        // instead of hard-coding a colour that breaks on the next one.
        className:
          'flex max-h-[80vh] w-full max-w-3xl flex-col gap-3 rounded-lg border border-(--ui-stroke-secondary) ' +
          'bg-(--ui-bg-elevated) p-4 shadow-xl',
        onClick: codes => codes.stopPropagation()
      },
      h(
        'div',
        { className: 'flex items-baseline justify-between gap-3', key: 'head' },
        h(
          'div',
          { className: 'flex min-w-0 items-baseline gap-2', key: 'what' },
          h('span', { className: 'text-sm font-medium text-(--ui-text-primary)', key: 'label' }, label),
          h(
            'span',
            { className: 'truncate font-mono text-xs text-(--ui-text-quaternary)', key: 'identity' },
            event.identity || ''
          ),
          Number.isFinite(when.getTime())
            ? h(
                'span',
                { className: 'font-mono text-[0.6875rem] text-(--ui-text-quaternary)', key: 'when' },
                when.toLocaleTimeString()
              )
            : null
        ),
        h(Button, { onClick: () => $inspect.set(null), size: 'sm', variant: 'ghost', key: 'close' }, 'Close')
      ),
      h(
        'p',
        { className: 'text-xs text-(--ui-text-tertiary)', key: 'why' },
        'What the provider actually sent, with anything key-shaped removed before it was stored.'
      ),
      h(
        'pre',
        {
          // `--ui-bg-editor` for the same reason as the card above, and
          // because it is the token Hermes uses for a code surface. The
          // payload is the one thing in this dialog the user opened it to
          // read, so it gets the opaque one rather than a 93%-transparent
          // wash over it. `--ui-text-secondary` for the same reason:
          // `-tertiary` is the shade for labels nobody has to read closely.
          className:
            'min-h-0 flex-1 overflow-auto whitespace-pre-wrap break-all rounded bg-(--ui-bg-editor) p-3 ' +
            'font-mono text-[0.6875rem] leading-relaxed text-(--ui-text-secondary) select-text',
          key: 'payload'
        },
        inspectorText(event)
      )
    )
  )
}

/** One number and its word, for the strip above the list. */
/**
 * One line saying the plugin is alive, under a list that is allowed to be
 * empty.
 *
 * Events records failures and rotations. A day where nothing failed writes
 * nothing, which is the same screen a plugin that stopped running draws — and
 * the owner read one as the other, cleared the list, restarted twice, and
 * reported it as frozen. It was quiet. Nothing on the screen said so.
 *
 * `last_call_at` is the fact that separates them: a wall clock stamped every
 * time KAME had a call to route. Paired with `updated_at` it answers both
 * halves of the question — *is the panel reading a live process* and *is that
 * process being asked to do anything* — which are different failures and were
 * being reported as one.
 */
function Heartbeat({ snap, now }) {
  const counters = snap.counters ?? {}
  const calls = Number(counters.calls ?? 0)
  const lastCall = Number(counters.last_call_at ?? 0)
  const wrote = Number(snap.updated_at ?? 0)

  // Age of the document itself. A Hermes that died mid-turn leaves a snapshot
  // that still looks live, so this is the only way to catch a stale reader.
  const readAge = wrote ? (now - wrote * 1000) / 1000 : null
  const stale = readAge !== null && readAge > STALE_AFTER_S

  let sentence
  if (!snap.installed) {
    sentence = 'API Rotation is not installed in this Hermes process, so nothing will be recorded here.'
  } else if (stale) {
    sentence =
      `This reading is ${ago(readAge)} — the Hermes process that writes it may have stopped. ` +
      'Everything below is what it last knew, not what is happening now.'
  } else if (!calls) {
    sentence = 'API Rotation is running and has not been asked to route a call yet in this process.'
  } else if (lastCall) {
    sentence =
      `API Rotation is running. ${calls} call${calls === 1 ? '' : 's'} routed, the last one ` +
      `${ago((now - lastCall * 1000) / 1000)}. An empty list above means nothing failed.`
  } else {
    sentence = `API Rotation is running. ${calls} call${calls === 1 ? '' : 's'} routed. An empty list above means nothing failed.`
  }

  return h(
    'p',
    {
      className: `mt-3 border-t border-(--ui-border-secondary) pt-3 text-xs ${
        stale ? 'text-(--ui-text-warning)' : 'text-(--ui-text-tertiary)'
      }`
    },
    sentence
  )
}

function Tally({ count, label, tone, active, onClick, title }) {
  return h(
    'button',
    {
      className: cn(
        'flex min-w-0 flex-col items-start rounded-md border px-3 py-2 text-left transition-colors',
        active
          ? 'border-(--ui-stroke-secondary) bg-(--ui-bg-quinary)'
          : 'border-transparent hover:bg-(--ui-bg-quinary)/50'
      ),
      onClick,
      title,
      type: 'button'
    },
    h(
      'span',
      {
        className: cn(
          'text-lg leading-none font-medium tabular-nums',
          tone === 'bad'
            ? 'text-destructive'
            : tone === 'good'
              ? 'text-emerald-500'
              : 'text-(--ui-text-primary)'
        ),
        key: 'n'
      },
      count
    ),
    h('span', { className: 'mt-1 text-[0.6875rem] text-(--ui-text-tertiary)', key: 'l' }, label)
  )
}

/**
 * What happened, newest first — and, since 1.6.0.1, what KAME *did* about it.
 *
 * The tab shipped as a list of failures. That is half a story: a rotation
 * engine working perfectly produced a screen of red, because the rotation
 * itself was never recorded. `switch`, `recovery` and `wait` were in the
 * event vocabulary from 1.1.1 and not one of them was ever written.
 *
 * So the page is now built around the split rather than around the buffer:
 * three tallies that are also the filter, a legend, and rows whose left rail
 * says at a glance which half of the story they belong to.
 */
// -- secondary events (1.8.2.3) -------------------------------------------

/** The auxiliary tab: title, vision, compression and every other side
 *  channel, kept apart from the chat model's rotations. Same row shape as
 *  the Main tab, plus the task column that names which job sent the call. */
/** 1.8.2.6. How long the list may grow before it scrolls inside itself. The
 *  page used to stretch with every row, pushing everything under it away. */
const EVENT_LIST_CLASS = 'mt-3 flex max-h-[60vh] flex-col overflow-y-auto overflow-x-hidden pr-1'

/** Calls on `channel` waiting at least this long get a "still waiting" line. */
const STILL_WAITING_AFTER_S = 60

/**
 * 1.8.2.6. One sentence per call that has been running for a while:
 * "title generation · gemini-flash-lite-latest — no answer for 57m, 294
 * refusals so far; last: the provider had a server error". On 2026-10-13 a
 * background call waited 57 minutes through a Google overload and the only
 * trace was rows scrolling past one by one. It keeps waiting — that is the
 * owner's rule — the panel just says so.
 */
function StillWaiting({ snap, channel }) {
  const rows = (snap.inflight ?? []).filter(
    row => (row.channel || 'main') === channel && Number(row.waiting_s ?? 0) >= STILL_WAITING_AFTER_S
  )
  if (!rows.length) return null

  return h(
    'div',
    { className: 'mt-3 flex flex-col gap-1 rounded-md border border-amber-500/40 bg-amber-500/5 px-3 py-2', key: 'waiting' },
    rows.map((row, index) =>
      h(
        'p',
        { className: 'text-xs text-(--ui-text-secondary)', key: index },
        h('span', { className: 'text-amber-500', key: 'w' }, 'Still waiting '),
        `${channel === 'main' ? 'chat' : taskLabel(row.task)} · ${modelOnly(row.identity)} — no answer for ${duration(row.waiting_s)}` +
          (row.failures ? `, ${count(row.failures, 'refusal', 'refusals')} so far` : '') +
          (row.reason ? `; last: ${REASON_WORDS[row.reason] ?? row.reason}` : '') +
          '. API Rotation keeps trying, as configured.'
      )
    )
  )
}

function SecondaryPage({ snap }) {
  const now = useValue($now)
  const [task, setTask] = useState('all')
  const events = snap.secondary_events ?? []
  const byTask = {}
  for (const event of events) {
    const name = event.task || 'other'
    byTask[name] = (byTask[name] || 0) + 1
  }
  const tasks = Object.entries(byTask).sort((a, b) => b[1] - a[1])
  // A filter whose task scrolled out of the buffer falls back to everything
  // rather than to an empty list that looks like "nothing happened".
  const active = task !== 'all' && byTask[task] ? task : 'all'
  const shown = active === 'all' ? events : events.filter(event => (event.task || 'other') === active)

  return h(
    'div',
    { className: 'flex flex-col gap-4' },
    Card(
      {
        key: 'secondary',
        note:
          'The background calls Hermes makes on its own — titles, compression, vision, web summaries, ' +
          'approvals and the rest — kept apart from your conversation. They share the same keys and the ' +
          'same pools as the chat (one pool per provider and model), so this is only a separate view, ' +
          'never a separate rotation. Click a task to see only its calls.',
        title: 'Auxiliary model calls'
      },
      tasks.length
        ? h(
            'div',
            { className: 'flex flex-wrap items-stretch gap-1', key: 'tasks' },
            h(Tally, {
              active: active === 'all',
              count: events.length,
              key: 'all',
              label: 'all tasks',
              onClick: () => setTask('all'),
              title: 'Every background call in the buffer, newest first.',
              tone: 'plain'
            }),
            tasks.map(([name, n]) =>
              h(Tally, {
                active: active === name,
                count: n,
                key: name,
                label: taskLabel(name),
                onClick: () => setTask(name),
                title: `${count(n, 'row', 'rows')} from ${taskLabel(name)} — click to show only these`,
                tone: 'plain'
              })
            )
          )
        : null,
      h(StillWaiting, { channel: 'secondary', key: 'waiting', snap }),
      shown.length
        ? h(
            'div',
            { className: EVENT_LIST_CLASS, key: 'rows' },
            shown.map((event, index) => h(EventRow, { event, key: event.seq ?? index, now }))
          )
        : h(
            'p',
            { className: 'mt-3 text-sm text-(--ui-text-tertiary)', key: 'empty' },
            'No auxiliary model calls yet. Titles, compression, vision and the other auxiliary tasks appear here as Hermes runs them.'
          )
    )
  )
}


/**
 * 1.8.2.8 (decisions/0028 D6). Which model wrote each of the last replies, and
 * how long it took - the answer to "who answered me?" without reading Events,
 * where every attempt of every step is a row of its own.
 */
function Replies({ snap }) {
  const now = useValue($now)
  const rows = snap.replies ?? []
  if (!rows.length) return null
  const secs = value => (value == null ? '-' : value < 60 ? `${Number(value).toFixed(1)} s` : duration(value))

  return Card(
    {
      key: 'replies',
      note:
        'The model that wrote each of the last replies of your conversation (each step of a reply that uses ' +
        'tools is a reply of its own), the time to its first word and in total. A model from your fallback ' +
        'list says which model it answered for.',
      title: 'Last replies'
    },
    h(
      'div',
      { className: 'flex flex-col gap-0.5 text-sm', key: 'rows' },
      rows.map((row, index) =>
        h(
          'p',
          { className: 'flex flex-wrap gap-x-2 text-(--ui-text-secondary)', key: index },
          // 1.8.3.1 (review R16): the same sentence the chip popover says, as Agent Zero's Events tab does.
          h('span', { className: 'font-mono text-(--ui-text-quaternary)', key: 'c' },
            typeof row.at === 'number' ? clockTime(row.at) : ''),
          h('span', { className: row.failed ? 'text-destructive' : 'text-(--ui-text-primary)', key: 'l' },
            replyLineText(replyFromRow(row))),
          !row.failed && row.first_s != null
            ? h('span', { className: 'text-(--ui-text-quaternary)', key: 't' }, `first word ${secs(row.first_s)}`)
            : null,
          h('span', { className: 'text-(--ui-text-quaternary)', key: 'a' }, ago((now - row.at * 1000) / 1000))
        )
      )
    )
  )
}

function EventsPage({ snap }) {
  const now = useValue($now)
  const [view, setView] = useState('all')
  const events = snap.events ?? []

  const good = events.filter(event => GOOD_KINDS.has(event.kind))
  const bad = events.length - good.length
  const keep = EVENT_VIEWS.find(([id]) => id === view)?.[2] ?? (() => true)
  const shown = events.filter(keep)

  // The window the buffer actually covers, so the tallies are not read as
  // "since Hermes started" — which they are not, and which would make a quiet
  // afternoon look like a broken one.
  const oldest = events.length ? events[events.length - 1].at : null
  const covers = oldest ? ago((now - oldest * 1000) / 1000) : ''

  return h(
    'div',
    { className: 'flex flex-col gap-4' },
    h(Replies, { key: 'replies', snap }),
    Card(
      {
        key: 'events',
        note:
          'Every call your conversation sent and every decision it made about your keys, newest first ' +
          '(Hermes’ auxiliary models — titles, compression, vision — are on the Background jobs tab) — ' +
          'each answer, the failures and the rotations that answered them. Keys appear as fingerprints: a hash, never a prefix of the key ' +
          'itself. Provider error text is scrubbed before it is written down, because a provider can quote ' +
          'your own prompt back inside an error.',
        title: 'Events'
      },
      h(
        'div',
        { className: 'flex flex-wrap items-stretch gap-1', key: 'tallies' },
        h(Tally, {
          active: view === 'all',
          count: events.length,
          key: 'all',
          label: tallyLabel(covers),
          onClick: () => setView('all'),
          title: 'Everything in the buffer, newest first.',
          tone: 'plain'
        }),
        h(Tally, {
          active: view === 'did',
          count: good.length,
          key: 'did',
          label: 'API Rotation rotating',
          onClick: () => setView('did'),
          title: 'Rotations, recoveries, continued answers and waits — the plugin doing its job.',
          tone: 'good'
        }),
        h(Tally, {
          active: view === 'wrong',
          count: bad,
          key: 'wrong',
          label: 'providers refusing',
          onClick: () => setView('wrong'),
          title: 'What the providers said. A refusal here is not a fault in API Rotation; it is what API Rotation is for.',
          tone: bad ? 'bad' : 'plain'
        }),
        // 1.8.2.7: Hermes' background jobs are one click away, never mixed
        // into this list. Same keys, same pools — a separate view only.
        h(Tally, {
          count: (snap.secondary_events ?? []).length,
          key: 'background',
          label: 'auxiliary models →',
          onClick: () => {
            $inspect.set(null)
            $tab.set('secondary')
          },
          title: 'Titles, compression, vision and the other jobs Hermes runs on its own. Opens the Auxiliary models tab, where you can pick one task.',
          tone: 'plain'
        })
      ),
      h(StillWaiting, { channel: 'main', key: 'waiting', snap }),
      shown.length
        ? h(
            'div',
            { className: EVENT_LIST_CLASS, key: 'rows' },
            shown.map(event => h(EventRow, { event, key: event.seq, now }))
          )
        : h(
            'p',
            { className: 'mt-3 text-sm text-(--ui-text-tertiary)', key: 'empty' },
            events.length
              ? 'Nothing of that kind yet.'
              : 'Nothing recorded yet. Every rotation, refusal, cut answer and continuation appears here as it happens.'
          ),
      // Proof of life, and the reason it exists: this list records failures
      // and rotations, so a healthy stretch draws exactly what a broken plugin
      // draws — nothing. An empty screen was reported as a frozen one, and
      // nothing on the screen could contradict that. The counts alone cannot
      // either; "53 calls" reads the same a second later and an hour later.
      // What settles it is when the last call actually went out.
      h(Heartbeat, { key: 'heartbeat', now, snap })
    ),
    Card(
      { key: 'legend', note: 'Each word on this list, and what it means.', title: 'Reading this list' },
      h(
        'div',
        { className: 'grid gap-x-6 gap-y-2 sm:grid-cols-2' },
        Object.entries(EVENT_LABELS).map(([kind, [label, tone]]) =>
          h(
            'div',
            { className: 'flex gap-2 text-xs', key: kind },
            h(
              'span',
              {
                className: cn(
                  'w-24 shrink-0',
                  tone === 'bad'
                    ? 'text-destructive'
                    : tone === 'warn'
                      ? 'text-amber-500'
                      : tone === 'good'
                        ? 'text-emerald-500'
                        : 'text-(--ui-text-secondary)'
                ),
                key: 'l'
              },
              label
            ),
            h('span', { className: 'text-(--ui-text-tertiary)', key: 'm' }, EVENT_MEANING[kind] ?? '')
          )
        )
      )
    )
  )
}

// -- the page ---------------------------------------------------------------

/** 1.9.0.6: the "ⓘ How to install or configure" page, opened from the round i at the end of the tab bar.
 *  Static text: the five things a new user asks, in the order they ask them. No key, no snapshot value. */
const GUIDE_STEPS = [
  {
    title: '1 · Install',
    lines: [
      'In Hermes Desktop open Capabilities → Plugins and press Install on API Rotation. Restart Hermes once.',
      'Command line instead:'
    ],
    code: 'hermes plugins install Kame696/kame-api-rotation-for-hermes/hermes-kame-api-rotation\nhermes plugins enable hermes-kame-api-rotation'
  },
  {
    title: '2 · Add your keys',
    lines: [
      'Where your provider key already is (the Hermes dashboard, or ~/.hermes/.env), put ALL your keys for that provider in that one field, separated by commas. Save and restart Hermes once.',
      'From any chat (also the Android app): /kame-keys add gemini KEY1,KEY2,KEY3',
      'Google: make each key in its own Google Cloud project (AI Studio → Get API key → Create API key in new project). Keys of one project share one quota, so a second key there adds nothing.'
    ],
    code: 'GOOGLE_API_KEY=AIza...key1,AIza...key2,AIza...key3\nOPENROUTER_API_KEY=sk-or-...key1,sk-or-...key2'
  },
  {
    title: '3 · Add more models (optional)',
    lines: [
      'Your Hermes fallback list is API Rotation’s list of models, best first. The model you picked is asked first while it answers well; when it is busy, out of quota or slow, the next one answers - as many models as you like.',
      'Edit it in the Fallback tab or with hermes fallback add / remove: both change the same list.',
      'Background jobs never use it. A background task with a model of its own (Hermes’ auxiliary settings) gets its own list in the Fallback tab; a task on auto follows your chat model.',
      'The reply is never ended for it: when every key of every model rests, it waits until one is back and answers.'
    ],
    code: 'hermes fallback add'
  },
  {
    title: '4 · Turn on this page and the status chip (optional)',
    lines: [
      'Capabilities → Plugins → API Rotation → switch on Desktop. The page appears in the left menu and the live line in the status bar. Rotation works without it.'
    ]
  },
  {
    title: '5 · Choose how it behaves (optional)',
    lines: [
      'Overview → Quick controls: Save requests (one at a time) and Fallback. Everything else is already tuned; it lives in Settings.',
      'The chip beside the message box opens a small menu: each role with its chain, the fallback switch and your fallback presets.',
      'Fallback presets: save your main model and its fallbacks under a name on the Fallback models tab. One click uses all of it, or only the fallbacks.',
      'Check it any time with /kame (what it is doing) and /kame doctor (is anything only you can fix?).',
      'Turn it off without uninstalling: the first switch in Settings, or KAME_ROTATION_DISABLED=1.'
    ]
  }
]

function GuidePage() {
  return h(
    'div',
    { className: 'flex flex-col gap-4' },
    Card(
      {
        key: 'guide',
        note: 'Five steps; only the first two are needed. Keys are never shown, logged or sent anywhere but your provider.',
        title: 'How to install or configure'
      },
      h(
        'ol',
        { className: 'flex flex-col gap-4', key: 'steps' },
        ...GUIDE_STEPS.map(step =>
          h(
            'li',
            { className: 'flex flex-col gap-1', key: step.title },
            h('p', { className: 'text-sm font-medium text-(--ui-text-primary)', key: 'title' }, step.title),
            ...step.lines.map((line, i) =>
              h('p', { className: 'text-xs text-(--ui-text-secondary)', key: `l${i}` }, line)
            ),
            step.code
              ? h(
                  'pre',
                  {
                    className:
                      'mt-1 overflow-x-auto rounded bg-(--ui-bg-quinary) p-2 font-mono text-[11px] text-(--ui-text-primary) whitespace-pre',
                    key: 'code'
                  },
                  step.code
                )
              : null
          )
        )
      ),
      h(
        'p',
        { className: 'mt-4 text-xs text-(--ui-text-quaternary)', key: 'more' },
        'Every step in detail, with screenshots: ',
        h(
          'button',
          {
            className: 'text-(--ui-text-secondary) underline decoration-dotted underline-offset-2 hover:text-(--ui-text-primary)',
            key: 'link',
            onClick: () => openLink(REPO_URL + '#install'),
            title: REPO_URL + '#install',
            type: 'button'
          },
          REPO_URL.replace('https://', '')
        )
      )
    ),
    Card(
      { key: 'questions', title: 'Common questions' },
      h(
        'dl',
        { className: 'flex flex-col gap-3', key: 'q' },
        ...GUIDE_QUESTIONS.map(([q, a]) =>
          h(
            'div',
            { key: q },
            h('dt', { className: 'text-sm font-medium text-(--ui-text-primary)', key: 'q' }, q),
            h('dd', { className: 'text-xs text-(--ui-text-secondary)', key: 'a' }, a)
          )
        )
      )
    )
  )
}

/** 1.9.0.9 (decisions/0009): what people asked in the issues, in the same words in both ports. */
const GUIDE_QUESTIONS = [
  ['A model I never added is the first row of the list.',
    'That row is the model your chat is set to, read from Hermes’ own model settings. Change it there; API Rotation only adds the models after it.'],
  ['Will my local model be used as a fallback?',
    'Never, unless you put it in a list yourself. A model on your own machine or network is only used for the chats set to it.'],
  ['The chip says a model’s keys are not known yet.',
    'That model has not been called yet. Its keys show after its first reply.'],
  ['What does "fallback off" do?',
    'The model stays on its own keys: it rotates them, and waits for one when all rest, but never moves to the list.'],
  ['Does a background job use my chat’s list?',
    'No. Each role moves only along its own list. Two roles meet only on a model you put in both, and then they share what is known about its keys.']
]

function InfoTab({ active }) {
  return h(
    'button',
    {
      'aria-label': 'How to install or configure',
      className: cn(
        'ml-auto flex h-6 w-6 items-center justify-center rounded-full border text-xs font-semibold italic transition-colors',
        active
          ? 'border-(--ui-text-primary) bg-(--ui-bg-quinary) text-(--ui-text-primary)'
          : 'border-(--ui-stroke-tertiary) text-(--ui-text-tertiary) hover:text-(--ui-text-primary)'
      ),
      onClick: () => {
        $inspect.set(null)
        $tab.set('guide')
      },
      title: 'How to install or configure',
      type: 'button'
    },
    'i'
  )
}

function FirstRun() {
  return Card(
    { title: 'Getting started' },
    h(
      'div',
      { className: 'flex flex-col gap-3 text-sm text-(--ui-text-secondary)' },
      h(
        'p',
        null,
        'API Rotation is running, and no pooled key has been used yet. Nothing is wrong — this page fills in the first time ' +
          'a call goes out.'
      ),
      h(
        'ol',
        { className: 'ml-4 flex list-decimal flex-col gap-2 text-xs text-(--ui-text-tertiary)' },
        h(
          'li',
          null,
          'Open Settings and paste several keys into one provider key field, separated by commas. Hermes stores ' +
            'them as one credential; API Rotation reads them as the several keys they are.'
        ),
        h('li', null, '/kame-keys does the same thing in bulk, from the chat.'),
        h('li', null, 'Send a message. The status bar chip starts showing this pool from the first call.')
      ),
      h(
        'p',
        { className: 'text-xs text-(--ui-text-quaternary)' },
        'With one key there is nothing to rotate to, and what remains — backoff sized from what the provider ' +
          'actually said, and a failure that waits instead of ending the turn — still works.'
      )
    )
  )
}

// 1.6.0.0. The card that answers "is it even seeing my keys?".
//
// Every other card on this page describes what KAME *did*. None of them said
// what it is looking at, and that turned out to be the question behind every
// report: a profile where the key separation "doesn't seem to work", a
// provider that intermittently says the API key is wrong. Both are one line
// each — rows stored, keys after splitting, where they came from — and
// neither was anywhere on screen.
//
// Counts and origins only. The snapshot carries no key and no fragment of
// one, so there is nothing here that could leak by being rendered.
/** The other Hermes processes sharing this home, and this plugin.
 *
 *  A home is usually served by more than one: the Desktop you are looking at,
 *  and the gateway the phone app talks to. They load this plugin separately
 *  and they use the same credential pool — so a key the gateway is resting is
 *  a key this Hermes cannot use either, and a gateway still running an older
 *  build is why a fix that is definitely installed is definitely not working
 *  on half the traffic.
 *
 *  Renders nothing when this is the only one, which is the common case and
 *  should cost the page nothing. */
function Neighbours({ snap }) {
  // Subscribed before the early return so the hook order is stable — a
  // neighbour appearing must not change how many hooks this component ran.
  const now = useValue($now)
  const others = snap.neighbours ?? []

  if (!others.length) {
    return null
  }

  // `build` is an object — `{ version, fingerprint }` — so the fingerprint has
  // to be reached into on both sides. Comparing the objects rendered the
  // neighbour's build as "[object Object]" and made every neighbour look like
  // it was on a different build, which is the opposite of a useful warning.
  const mine = snap.build?.fingerprint
  const buildOf = other => other.build?.fingerprint ?? ''
  const behind = others.filter(other => buildOf(other) && mine && buildOf(other) !== mine)

  return Card(
    {
      key: 'neighbours',
      note:
        'They load this plugin separately and share your keys. A key one of them is resting is ' +
        'a key the others cannot use either.',
      title: `Also using these keys (${others.length})`
    },
    h(
      'div',
      { className: 'flex flex-col gap-2', key: 'rows' },
      ...others.map(other =>
        h(
          'div',
          {
            className:
              'flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 ' +
              'border-b border-(--ui-stroke-tertiary) pb-2 last:border-0 last:pb-0',
            key: String(other.pid)
          },
          h(
            'span',
            { className: 'text-xs text-(--ui-text-primary)', key: 'who' },
            other.role === 'gateway'
              ? 'the gateway — what the phone app talks to'
              : other.profile
                ? `another Desktop — profile ${other.profile}`
                : 'another Hermes'
          ),
          h(
            'span',
            { className: 'text-xs tabular-nums text-(--ui-text-tertiary)', key: 'keys' },
            `${other.totals?.ready ?? other.totals?.healthy ?? '?'} of ${
              other.totals?.keys ?? '?'
            } ready`
          ),
          // 1.6.0.2. Whether the plugin is doing anything over there.
          //
          // "5 of 5 ready" is a statement about keys, and it reads exactly the
          // same on a profile whose KAME never registered — the keys are fine
          // either way. A profile that would not answer was reported here, and
          // this row had no way to show that its plugin was inert. Calls, and
          // when the last one was, is the smallest fact that does.
          h(
            'span',
            {
              className: cn(
                'text-xs tabular-nums',
                other.installed === false ? 'text-amber-500' : 'text-(--ui-text-quaternary)'
              ),
              key: 'work'
            },
            other.installed === false
              ? 'API Rotation not installed there'
              : (() => {
                  const calls = Number(other.counters?.calls ?? 0)
                  const last = Number(other.counters?.last_call_at ?? 0)
                  if (!calls) return 'no calls yet'
                  const when = last ? `, last ${ago((now - last * 1000) / 1000)}` : ''
                  return `${calls} call${calls === 1 ? '' : 's'}${when}`
                })()
          ),
          h(
            'span',
            {
              className: cn(
                'font-mono text-[0.6875rem]',
                buildOf(other) && mine && buildOf(other) !== mine
                  ? 'text-amber-500'
                  : 'text-(--ui-text-quaternary)'
              ),
              key: 'build'
            },
            `v${other.build?.version ?? other.version ?? '?'} ${buildOf(other)}`
          )
        )
      )
    ),
    behind.length
      ? h(
          'p',
          { className: 'mt-2 text-xs text-amber-500', key: 'behind' },
          `${behind.length === 1 ? 'One of them is' : `${behind.length} of them are`} running a ` +
            'different build of API Rotation than this Hermes. They load the plugin at start-up, so the ' +
            'one that is behind will stay behind until it is restarted — and it is handling its ' +
            'own share of your traffic with the older code.'
        )
      : null
  )
}

function WhatItSees({ snap }) {
  const seen = snap.credentials ?? {}
  const rows = seen.providers ?? []
  return Card(
    {
      key: 'what-it-sees',
      note:
        'Rows are what Hermes stored; keys are what they turned out to be. More keys than rows means a field ' +
        'holding several keys was read as several keys.',
      title: 'What API Rotation can see'
    },
    !seen.readable
      ? h(
          'p',
          { className: 'text-sm text-(--ui-text-tertiary)', key: 'why' },
          seen.reason || 'The credential pool has not been read yet.'
        )
      : rows.length === 0
        ? h(
            'p',
            { className: 'text-sm text-(--ui-text-tertiary)', key: 'empty' },
            'No pool has been used yet this session. This fills in on the first call.'
          )
        : h(
            'div',
            { className: 'flex flex-col gap-2', key: 'rows' },
            rows.map(row =>
              h(
                'div',
                {
                  // A grid rather than a flex row with `justify-between`.
                  // The "resting" cell only exists on a provider that has one,
                  // so with flex the two rows below it had their columns in
                  // different places and the card read as a list of unrelated
                  // facts. Four fixed tracks; an absent cell leaves a gap
                  // instead of moving its neighbours.
                  className:
                    'grid grid-cols-[8rem_1fr_6rem_5rem] items-baseline gap-x-3 border-b ' +
                    'border-(--ui-stroke-tertiary) pb-2 last:border-0 last:pb-0',
                  key: row.provider
                },
                h(
                  'span',
                  { className: 'truncate font-mono text-xs text-(--ui-text-primary)', key: 'p' },
                  row.provider
                ),
                h(
                  'span',
                  { className: 'text-xs text-(--ui-text-secondary)', key: 'n' },
                  row.rows === row.keys
                    ? `${row.keys} key${row.keys === 1 ? '' : 's'}`
                    : `${row.rows} row${row.rows === 1 ? '' : 's'} → ${row.keys} keys`
                ),
                h(
                  'span',
                  { className: 'text-xs text-(--ui-text-tertiary)', key: 'b' },
                  row.benched ? `${row.benched} resting` : ''
                ),
                h(
                  'span',
                  {
                    className:
                      'truncate text-right font-mono text-[0.6875rem] text-(--ui-text-quaternary)',
                    key: 'o',
                    title: `from ${row.origin || '?'}`
                  },
                  `from ${row.origin || '?'}`
                )
              )
            )
          ),
    seen.readable && rows.length
      ? h(
          'p',
          { className: 'text-xs text-(--ui-text-quaternary)', key: 'note' },
          seen.splitting
            ? 'Splitting is on: a field holding a comma-separated list is read as the several keys it is.'
            : 'Splitting is off, so a field holding several keys is sent to the provider whole and refused.'
        )
      : null
  )
}

function Tab({ id, label, active }) {
  return h(
    'button',
    {
      className: cn(
        'rounded-md px-3 py-1 text-xs transition-colors',
        active
          ? 'bg-(--ui-bg-quinary) text-(--ui-text-primary)'
          : 'text-(--ui-text-tertiary) hover:text-(--ui-text-primary)'
      ),
      onClick: () => {
        // Changing tab closes the inspector: the row it belongs to is about to
        // leave the screen, and an overlay outliving its subject is a panel
        // the user has to dismiss before they can use what they clicked.
        $inspect.set(null)
        $tab.set(id)
      },
      type: 'button'
    },
    label
  )
}

/** The live reading beside the page title.
 *
 *  Its own component so that it, and not the page, is what the one-second clock
 *  re-renders. Before 1.2.3 `KamePage` read `$now` itself, which meant the
 *  Settings tab — which has no countdown anywhere on it — rebuilt its entire
 *  form once a second. */
function HeaderStatus({ snap }) {
  const now = useValue($now)

  const totals = snap.totals ?? {}
  const one = oneCount(snap, now)
  const age = ageSeconds(snap, now)
  const stale = age > STALE_AFTER_S

  return h(
    'div',
    { className: 'flex items-center gap-2 text-xs text-(--ui-text-tertiary)' },
    h(StatusDot, { key: 'dot', tone: toneFor(snap, now) }),
    h(
      'span',
      { key: 'ready' },
      // `ready`, not `healthy`. A credential the provider rejected stops being
      // benched after an hour and went back to counting as ready — on the same
      // screen as a banner saying waiting will not repair one. The two numbers
      // contradicted each other and the large one was wrong.
      snap.installed
        ? `${one.ready} of ${one.total} keys ready`
        : 'not rotating'
    ),
    totals.rejected
      ? h(
          'span',
          { className: 'text-(--ui-red)', key: 'rejected' },
          `${totals.rejected} to replace`
        )
      : null,
    h(
      'span',
      { className: cn('text-(--ui-text-quaternary)', stale && 'text-(--ui-red)'), key: 'age' },
      stale ? `reading ${duration(age)} old` : 'live'
    )
  )
}

/** The "nothing has been written for a while" warning, on the same reasoning:
 *  it is the only thing outside the header that needs the clock, so it keeps a
 *  stable slot in the page and decides for itself whether to show anything. */
function StaleNote({ snap }) {
  const now = useValue($now)
  const age = ageSeconds(snap, now)

  if (age <= STALE_AFTER_S) {
    return null
  }

  return Note(
    `Nothing has been written for ${duration(age)}. The numbers below are the last reading, not the current one — ` +
      'the backend is probably restarting.'
  )
}

function KamePage() {
  const settings = useValue($snapshot)
  const chat = useChatSnap()
  const problem = useValue($problem)
  const tab = useValue($tab)
  const snap = tab === 'overview' ? chat : settings       // 1.9.1.8: the other tabs are about the setup, not one chat

  // 1.9.1.6 (owner point 280): "All settings" and "All events" sit far down the page and opened the other tab half way;
  // the tabs come back in sight (no move when they already are), unless the name field was asked for
  useEffect(() => {
    if (document.activeElement?.id !== 'kame-new-preset') document.getElementById('kame-tabs')?.scrollIntoView?.({ block: 'nearest' })
  }, [tab])

  const header = right =>
    h(
      'header',
      { className: 'flex flex-wrap items-baseline justify-between gap-3', key: 'header' },
      h(
        'div',
        { className: 'flex items-baseline gap-2', key: 'title' },
        h('h1', { className: 'text-lg font-medium text-(--ui-text-primary)', key: 'name' }, PAGE_TITLE),
        snap?.version &&
          h('span', { className: 'text-xs text-(--ui-text-quaternary)', key: 'version' }, `v${snap.version}`),
        // The build fingerprint, beside the version and deliberately not
        // instead of it. A version string is written by whoever last edited
        // the manifest and survives a copy that dropped half the package —
        // that is exactly how an install claiming 1.3.3 ran for nine days with
        // no engine. This number is computed from the bytes on disk, so it
        // cannot describe a file that is not there, and it is the one a deploy
        // compares against what it just built.
        snap?.build?.fingerprint &&
          h(
            'span',
            {
              className: 'font-mono text-[0.625rem] text-(--ui-text-quaternary)',
              title: 'Fingerprint of the source actually installed. Compare it with the build you deployed.',
              key: 'build'
            },
            snap.build.fingerprint
          ),
        // 1.9.0.9 (decisions/0009): small and quiet, inside this page only (never on Hermes' own screens), never nags
        h(
          'button',
          {
            className: 'text-xs text-(--ui-text-tertiary) hover:text-(--ui-text-primary)',
            key: 'star',
            onClick: () => openLink(REPO_URL),
            title: REPO_URL,
            type: 'button'
          },
          '⭐ Like it? Star it on GitHub'
        )
      ),
      right
    )

  if (!snap) {
    return h(
      'div',
      { className: 'flex h-full w-full flex-col gap-4 overflow-y-auto p-6' },
      header(null),
      h('p', { className: 'text-sm text-(--ui-text-tertiary)', key: 'problem' }, problem || 'Reading the pool…'),
      h(
        'p',
        { className: 'text-xs text-(--ui-text-quaternary)', key: 'hint' },
        'This page reads a file the backend half of API Rotation writes. If Hermes has just started, give it a moment.'
      )
    )
  }

  const counters = snap.counters ?? {}
  const repair = snap.gemini_tool_call_fix ?? {}
  const invalid = invalidCount(snap)
  const retired = retiredCount(snap)
  const build = snap.build ?? {}

  return h(
    'div',
    { className: 'flex h-full w-full flex-col gap-4 overflow-y-auto p-6' },

    header(h(HeaderStatus, { key: 'status', snap })),

    // 1.4.0. The loudest thing on the page, and the only one that is allowed
    // to be, because it is the failure that cost the most: an install whose
    // `core/` package was not on disk registered cleanly, published
    // `installed: true, reason: "active"`, rotated nothing for nine days, and
    // showed a version number the whole time. Every counter on this page was
    // zero and none of them said why.
    //
    // A plugin cannot fix its own missing files. What it can do is refuse to
    // look healthy.
    build.complete === false
      ? h(
          'div',
          {
            className:
              'rounded border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive',
            key: 'incomplete'
          },
          h(
            'p',
            { className: 'font-medium', key: 'headline' },
            'This install is incomplete — API Rotation is not rotating.'
          ),
          h(
            'p',
            { className: 'mt-1 text-xs opacity-90', key: 'missing' },
            `Missing: ${(build.missing ?? []).join(', ') || 'unknown'}`
          ),
          h(
            'p',
            { className: 'mt-1 text-xs opacity-90', key: 'fix' },
            'Re-deploy the whole plugin directory. A copy that does not recurse drops core/ ' +
              'and leaves a plugin that registers, reports itself active, and does nothing.'
          )
        )
      : null,

    h(
      'nav',
      { className: 'flex gap-1', id: 'kame-tabs', key: 'tabs' },
      h(Tab, { active: tab === 'overview', id: 'overview', key: 'overview', label: 'Overview' }),
      h(Tab, { active: tab === 'settings', id: 'settings', key: 'settings', label: 'Settings' }),
      // 1.9.0.9 (owner point 92): the lists have their own tab, as in Agent Zero
      h(Tab, { active: tab === 'fallback', id: 'fallback', key: 'fallback', label: 'Fallback models' }),
      h(Tab, {
        active: tab === 'events',
        id: 'events',
        key: 'events',
        label: `Events${snap.events?.length ? ` (${snap.events.length})` : ''}`
      }),
      h(Tab, {
        active: tab === 'secondary',
        id: 'secondary',
        key: 'secondary',
        label: `Background jobs${snap.secondary_events?.length ? ` (${snap.secondary_events.length})` : ''}`
      }),
      h(InfoTab, { active: tab === 'guide', key: 'guide' })
    ),

    !snap.installed &&
      Note(`API Rotation is loaded but every call keeps the key Hermes resolved: ${snap.reason}`, 'plain', 'not-rotating'),

    h(StaleNote, { key: 'stale', snap }),

    // At the page root rather than inside the events list: an overlay drawn
    // inside a scrolling container is clipped by it, and this one has to sit
    // over the whole panel. It renders nothing until a row is opened.
    h(PayloadInspector, { key: 'inspector' }),

    // 1.6.0.1 split this in two, because the old wording ("until then every
    // turn spends an attempt discovering the same thing") stopped being true:
    // a key that has left rotation is not spending anything. What it is doing
    // is waiting for a person, and that is what the banner should say.
    retired > 0 &&
      Note(
        `${count(retired, 'key', 'keys', 'has', 'have')} left rotation — the provider refused ` +
          `${retired === 1 ? 'it' : 'them'} as ${retired === 1 ? 'a credential' : 'credentials'}, ` +
          `so API Rotation no longer offers ${retired === 1 ? 'it' : 'them'} and nothing is being spent on ` +
          `${retired === 1 ? 'it' : 'them'}. Nothing was deleted: paste the replacement over ` +
          `${retired === 1 ? 'it' : 'them'} in Hermes\u2019 own provider/key settings and ${retired === 1 ? 'it comes' : 'they come'} ` +
          'back by itself. Your other keys are carrying every turn meanwhile.',
        'bad',
        'retired'
      ),

    invalid > retired &&
      Note(
        `${count(invalid - retired, 'key was', 'keys were')} just refused and ${
          invalid - retired === 1 ? 'is' : 'are'
        } still being tried. ` +
          'One refusal is not proof — an expired token a second from refreshing sends the same thing — ' +
          `so it takes ${REFUSALS_BEFORE_RETIRING} in a row, with nothing working in between.`,
        'plain',
        'invalid'
      ),

    tab === 'settings'
      ? h(SettingsPage, { key: 'body', snap })
      : tab === 'fallback'
      ? h(FallbackPage, { key: 'body', snap })
      : tab === 'events'
        ? h(EventsPage, { key: 'body', snap })
        : tab === 'secondary'
        ? h(SecondaryPage, { key: 'body', snap })
        : tab === 'guide'
        ? h(GuidePage, { key: 'body' })
        : h(
            'div',
            { className: 'flex flex-col gap-4', key: 'body' },

            snap.first_run ? h(FirstRun, { key: 'first-run' }) : null,

            // 1.8.2.9 (decisions/0031): the five-second read first - three sentences, your models
            // as rings in the order of your list, what KAME just did, the controls you reach for.
            h(NowStrip, { key: 'now-strip', snap }),

            h(ModelRings, { key: 'models', snap }),

            // 1.9.0.9 (decisions/0009 item 6): the lanes that exist, each named with its chain, the model asked now marked
            chipLanesModel(snap) ? Card({ key: 'lanes', title: 'Lanes' }, h(ChipLanes, { snap, titled: false })) : null,

            h(Moves, { key: 'moves', snap }),

            h(QuickControls, { key: 'quick', snap }),

            // The old cards, unchanged, folded underneath. "Right now" kept its place in the
            // details: it is the long form of the first sentence.
            h(
              Details,
              { key: 'details' },
              Card({ key: 'right-now', title: 'Right now' }, h(RightNow, { snap })),

              h(BackgroundUse, { key: 'background-use', snap }),

              h(Neighbours, { key: 'neighbours', snap }),

              h(WhatItSees, { key: 'what-it-sees', snap }),

            Card(
              {
                key: 'process',
                note: 'Across every conversation it is serving, including subagents and the auxiliary lane.',
                title: 'This Hermes process'
              },
              Field('Calls', counters.calls ?? 0),
              Field('Rotations', counters.rotations ?? 0),
              Field('Recovered', counters.recovered ?? 0, 'answered after a rotation'),
              Field('Surfaced', counters.surfaced ?? 0, 'errors API Rotation let through'),
              counters.handed_over
                ? Field('Fallbacks', counters.handed_over, 'replies your fallback list answered: the model was busy, resting or too slow')
                : null,
              counters.budget_held
                ? Field('Kept in API Rotation', counters.budget_held, "replies API Rotation kept instead of handing them to Hermes: Hermes switches model only a few times per answer")
                : null,
              counters.probe_bursts
                ? Field('Keys asked together', counters.probe_bursts, 'quota ran out, so several keys were tried at once')
                : null,
              counters.waits ? Field('Waited', duration(counters.waited_s), `across ${counters.waits} pause(s)`) : null,
              counters.stream_drops
                ? Field('Answers cut', counters.stream_drops, 'the provider stopped mid-sentence')
                : null,
              counters.stitched ? Field('Continued', counters.stitched, 'finished on another key, as one reply') : null,
              counters.mid_stream_cuts
                ? Field('Handed back', counters.mid_stream_cuts, 'could not be continued')
                : null,
              counters.tool_call_retries
                ? Field(
                    'Tool call re-asked',
                    counters.tool_call_retries,
                    'the call was dropped before anything was shown, so another key was asked for it'
                  )
                : null,
              counters.tool_call_cuts
                ? Field('Cut in a tool call', counters.tool_call_cuts, 'a half-written call cannot be continued')
                : null,
              counters.blamed_another_key
                ? Field(
                    'Blamed another key',
                    counters.blamed_another_key,
                    'a cooldown was written against a key that was not the one the request carried — report this'
                  )
                : null
            ),

            Card(
              {
                key: 'gemini',
                note: 'Two parallel calls to one tool arrive under the same slot and their arguments are concatenated, which Hermes reports as "Response truncated due to output length limit".',
                title: 'Gemini parallel tool calls'
              },
              Field('Repair', repair.applied ? 'in place' : 'not applied', repair.applied ? null : repair.reason),
              repair.applied ? Field('Calls separated', repair.repaired ?? 0) : null
            )
            )
          ),

    h(
      'footer',
      { className: 'pb-2 text-[0.6875rem] text-(--ui-text-quaternary)', key: 'footer' },
      h('p', { key: 'pid' }, `Backend process ${snap.pid} · reading refreshed every second`),
      h(
        'p',
        { className: 'mt-1', key: 'commands' },
        '/kame for the same picture in the chat, /kame-quota per key and model, /kame-keys to add keys in bulk'
      ),
      h(MadeBy, { compact: true, key: 'made-by' })
    )
  )
}

// -- who made this (1.8.2.7) --------------------------------------------------

/** The author and the project's home. Written into the panel itself so the
 *  credit travels with every copy of the plugin. */
const AUTHOR = 'KAME'
const AUTHOR_GITHUB = 'https://github.com/Kame696'
const AUTHOR_DISCORD = 'https://discord.com/users/92623334981775360'
const REPO_URL = 'https://github.com/Kame696/kame-api-rotation-for-hermes'

/** Opens a link with the system browser through Hermes' own door
 *  (`ctx.os.openExternal`). Without that door (an older Desktop) the address
 *  is shown so it can be copied — the panel never opens anything by itself. */
function openLink(url) {
  if (os && typeof os.openExternal === 'function') {
    void os.openExternal(url).then(ok => {
      if (!ok) $notice.set({ detail: `Open this address in your browser: ${url}`, ok: true })
    })
    return
  }
  $notice.set({ detail: `Open this address in your browser: ${url}`, ok: true })
}

function MadeBy({ compact }) {
  const link = (label, url, key) =>
    h(
      'button',
      {
        className: 'text-(--ui-text-secondary) underline decoration-dotted underline-offset-2 hover:text-(--ui-text-primary)',
        key,
        onClick: () => openLink(url),
        title: url,
        type: 'button'
      },
      label
    )

  if (compact) {
    return h(
      'p',
      { className: 'mt-1 flex flex-wrap items-center gap-1' },
      `KAME API Rotation is made by ${AUTHOR} · `,
      link('github.com/Kame696', AUTHOR_GITHUB, 'profile'),
      ' · ',
      link('Discord', AUTHOR_DISCORD, 'discord'),
      ' · ',
      link('⭐ Star it on GitHub', REPO_URL, 'star')
    )
  }

  return Card(
    {
      key: 'made-by',
      note:
        `KAME API Rotation is designed and built by ${AUTHOR}. Free and MIT-licensed. If it saves your ` +
        'conversations from rate limits, a star on GitHub helps other people find it — it costs nothing.',
      title: 'Made by KAME'
    },
    h(
      'div',
      { className: 'flex flex-wrap gap-2', key: 'links' },
      h(Button, { key: 'star', onClick: () => openLink(REPO_URL), size: 'sm', variant: 'outline' }, '⭐ Star on GitHub'),
      h(Button, { key: 'profile', onClick: () => openLink(AUTHOR_GITHUB), size: 'sm', variant: 'ghost' }, 'KAME on GitHub (Kame696)'),
      h(Button, { key: 'discord', onClick: () => openLink(AUTHOR_DISCORD), size: 'sm', variant: 'ghost' }, 'Discord (kame055856)'),
      h(Button, { key: 'issues', onClick: () => openLink(`${REPO_URL}/issues`), size: 'sm', variant: 'ghost' }, 'Report a problem')
    )
  )
}

// -- settings, under Settings ▸ Plugins (1.8.2.0) ---------------------------

/** The same form, also under Settings ▸ Plugins (1.8.2.0).
 *
 *  Hermes keeps plugin preferences under Settings ▸ Plugins, so the form is
 *  registered there too. 1.8.2.1 keeps it on the panel's own Settings tab as
 *  well: the owner edits from the panel, and moving the form away was a loss
 *  of the 1.1.1 editable panel. Both are the same component, sending the same
 *  control requests. */
function KameSettingsEntry() {
  const snap = useValue($snapshot)
  const problem = useValue($problem)

  return snap
    ? h(SettingsPage, { snap })
    : h('p', { className: 'text-sm text-(--ui-text-tertiary)' }, problem || 'Waiting for the first snapshot…')
}

// -- the model selector goes back to the model the reply started on (1.8.3.0, 1.8.3.1) --------

/** How long after a reply the snapshot is looked at again for the "answered for" row, in
 *  milliseconds. KAME publishes the row a moment after the reply ends, so the first look can be early. */
const PILL_LOOKS_MS = [1500, 3000, 6000]

/** A reply older than this is not the one that just ended. */
const PILL_MAX_AGE_S = 120

/** A model or provider name that is safe to put in a `config.set` value: no spaces, no leading dash. */
const PILL_MODEL_WORD = /^[^\s-][^\s]*$/
const PILL_PROVIDER_WORD = /^[A-Za-z0-9][A-Za-z0-9._-]*$/

/** What to put back on the model selector after a reply, or `null` when nothing.
 *
 *  1.8.3.0 (decisions/0033 D2 b). When a model of the same provider answered in place of the main model,
 *  Hermes never switched, so the selector should not move. When Hermes itself switched (another provider),
 *  the selector shows the fallback until the user changes it; this puts the main model back for THIS
 *  conversation only (`--session`, never the profile default). Pure, so the node check can ask it
 *  questions: `snap` is KAME's snapshot, `event` the gateway's `message.complete`, `handledAt` the `at` of
 *  the last reply already put back, `nowS` the clock in seconds. */
function pillRestorePlan(snap, event, handledAt, nowS, { stored = null, told = '' } = {}) {
  if (!event || event.type !== 'message.complete') return null

  const sessionId = event.session_id ?? event.sessionId ?? null

  if (!sessionId) return null

  // 1.9.1.8: the last reply of THIS chat; another chat's that ended in the same moment moved this one's selector
  const reply = (snap?.replies ?? []).find(row => !stored || !row?.chat || row.chat === stored)

  // Only when Hermes itself moved off the model: a sibling KAME answered with left it in place.
  if (!reply || !reply.for || reply.switched !== true || typeof reply.at !== 'number') return null
  if (reply.at <= (handledAt ?? 0) || nowS - reply.at > PILL_MAX_AGE_S) return null

  // 1.8.3.1 (decisions/0034 D1): the model the reply STARTED on - the model the session was on, whichever
  // it is - never "the main model". `main` is the alias of 1.8.3.0, read for one more version.
  const back = reply.back_to || reply.main

  if (!back || !PILL_MODEL_WORD.test(String(back.model ?? '')) || !PILL_PROVIDER_WORD.test(String(back.provider ?? ''))) {
    return null
  }

  // 1.9.1.8: the user picked a third model meanwhile (Hermes says which this chat is on): their pick stays
  if (told && ![bareModel(`x:${reply.model}`), String(back.model).toLowerCase()].includes(bareModel(told))) return null

  return { at: reply.at, session_id: sessionId, value: `${back.model} --provider ${back.provider} --session` }
}

/** Listen for the end of each reply and, when KAME says a fallback model answered for the main one, put the
 *  main model back on the selector of that conversation. Returns the function that stops listening.
 *
 *  A Desktop without `host.onEvent` / `host.request` gets a no-op: the selector simply stays where Hermes
 *  left it. A refused request is not an error to show and is not retried. */
function watchPillRestore({
  activeSessionId = () => null,
  host: door,
  now = () => Date.now() / 1000,
  setTimer = (fn, ms) => setTimeout(fn, ms),
  snapshot,
  storedSessionId = () => null
}) {
  if (!door || typeof door.onEvent !== 'function' || typeof door.request !== 'function') return () => {}

  let handledAt = 0

  const look = (event, index) => async () => {
    const id = String(event.session_id ?? event.sessionId ?? '')
    // the stored id is the open chat's: it names the event's chat only when that one is open
    const stored = id && String(activeSessionId() ?? '') === id ? storedSessionId() : null
    const plan = pillRestorePlan(snapshot(), { type: 'message.complete', ...event }, handledAt, now(), { stored, told: $chatModels.get()[id] })

    if (!plan) {
      if (index + 1 < PILL_LOOKS_MS.length) setTimer(look(event, index + 1), PILL_LOOKS_MS[index + 1] - PILL_LOOKS_MS[index])

      return
    }

    handledAt = plan.at

    const open = activeSessionId()

    if (open && String(open) !== String(plan.session_id)) return

    try {
      await door.request('config.set', { key: 'model', session_id: plan.session_id, value: plan.value })
    } catch {
      // the selector stays where Hermes left it
    }
  }

  const stop = door.onEvent('message.complete', event => {
    setTimer(look(event ?? {}, 0), PILL_LOOKS_MS[0])
  })

  return typeof stop === 'function' ? stop : () => {}
}

// -- the chip popover (1.8.3.1, PLAN_1.8.3.1 D3) ---------------------------------------------------

/** "2nd", "3rd", "11th", "22nd". */
function ordinal(n) {
  const tens = n % 100
  const unit = n % 10
  const suffix = tens >= 11 && tens <= 13 ? 'th' : unit === 1 ? 'st' : unit === 2 ? 'nd' : unit === 3 ? 'rd' : 'th'

  return `${n}${suffix}`
}

/** One sentence for a reply, in the words of `tests/fixtures/live_words_1831.json` ("replies" rows):
 *  `reply` is the generic shape (`kind`, `model`, `other`, `seconds`, `key_index`, `waited_s`, `why`, `reason`).
 *  Pure; the node check runs the shared table through it. */
function replyLineText(reply) {
  if (!reply || typeof reply !== 'object') return ''

  reply = { ...reply, other: reply.other == null ? reply.other : shownName(reply.other) }
  const model = shownName(reply.model ?? '')
  const took = reply.seconds == null ? '' : ` in ${Number(reply.seconds).toFixed(1)}s`
  const kind = String(reply.kind ?? '')

  if (kind === 'answered') return `✓ ${model} answered${took}`
  if (kind === 'retried') return `↻ ${model} answered on the ${ordinal(Number(reply.key_index) || 2)} key${took}`
  if (kind === 'backup') return `⚡ a backup key of ${model} answered first${reply.seconds == null ? '' : ` (${Number(reply.seconds).toFixed(1)}s)`}`
  if (kind === 'standin') return `↪ ${model} answered for ${reply.other ?? ''}${reply.why ? ` (${reply.why})` : ''}${took}`
  if (kind === 'waited') return `⏳ waited ${duration(reply.waited_s ?? 0)} for a key, then ${model} answered${took}`
  if (kind === 'cut') return `↻ ${model}'s answer was cut off and finished on another key`
  if (kind === 'failed') return `✕ no answer: ${reply.reason ?? 'the request failed'}`

  return ''
}

/** A row of `snap.replies` (what KAME knows about one reply) in the generic shape `replyLineText` reads.
 *  The most telling thing wins: no answer, a stand-in, a cut answer, a wait, a backup key, a retry. */
function replyFromRow(row) {
  const seconds = row?.total_s ?? null
  const model = row?.model ?? ''

  if (row?.failed) return { kind: 'failed', model, reason: row.reason }
  if (row?.for) return { kind: 'standin', model, other: row.for, seconds, why: row.why }
  if (row?.cut) return { kind: 'cut', model }
  if (row?.waited_s) return { kind: 'waited', model, seconds, waited_s: row.waited_s }
  if (row?.backup) return { kind: 'backup', model, seconds }
  if ((row?.attempts ?? 1) > 1) return { kind: 'retried', model, key_index: row.attempts, seconds }

  return { kind: 'answered', model, seconds }
}

// 1.9.1.1 (owner points 124, 125): Speed is one switch, "Save requests"; only that mode is named on the keys line
const SPEED_LABEL = { off: 'Saving requests' }

/** How many models and replies the popover lists. */
const CHIP_MODELS_MAX = 6
const CHIP_REPLIES_MAX = 5

/** The keys the pool binding saw for a model's provider (`gemini:gemini-3.7-flash` -> `gemini`): `{ ready, total }`,
 *  or null when none is known. Pure on the snapshot. */
function providerKeysOf(snap, identity) {
  const provider = String(identity ?? '').split(':')[0].toLowerCase()
  const row = provider ? (snap?.credentials?.providers ?? []).find(p => String(p?.provider ?? '').toLowerCase() === provider) : null
  const total = Number(row?.keys) || 0

  return total > 0 ? { ready: Math.max(0, total - (Number(row?.benched) || 0)), total } : null
}

/** 1.9.1.6: the ring of a model not asked since the start: its provider's keys, as its row in the small menu counts
 *  them. It was a hollow ring with a dash beside "13 of 14" (his Hermes, 2026-12-24 13:47). Undefined with no key known. */
function unaskedPool(snap, identity) {
  const known = providerKeysOf(snap, identity)

  return known ? { key_states: Array.from({ length: known.total }, (_, i) => ['', i < known.ready ? 'r' : 's']), keys: known.total } : undefined
}

/** 1.9.1.0 defect D (owner point 112): a model's keys, ready and total. Its pool lists only the keys KAME has used on
 *  it (his hydrogen: 11 of his 14), so a provider key it has not used yet counts as ready (`credentials.providers`;
 *  tests/ui_key_count_1910.mjs). With no provider count known, the pool alone, as before. */
function poolKeyCount(pool, snap, identity) {
  const counts = keyCounts(pool)
  const poolTotal = pool?.keys ?? 0
  const known = providerKeysOf(snap, identity)
  const unseen = known ? Math.max(0, known.total - poolTotal) : 0
  const unseenReady = known ? Math.max(0, unseen - (known.total - known.ready)) : 0

  return { counts, ready: counts.r + counts.f + unseenReady, total: poolTotal + unseen }
}

/** One model's status, on the right of its row: `{ text, tone }`. Words of PLAN_1.8.3.1 D3. */
function chipRowStatus(model, snap, nowMs) {
  const { entry, pool } = model
  const busy = untilEpoch(entry?.busy_until, nowMs)

  if (!pool && (entry?.account || !(busy || entry?.marked))) {   // 1.9.1.9: "14 of 14 ready" beside a model held busy
    // 1.9.0.9 (seen in his Hermes 2026-12-12): a model not called yet has no pool of its own, but its provider's keys
    // are known (the binding's count, `credentials.providers`); the row says them, as the header does, instead of
    // "not used yet" on every row after a restart. Only a provider with no key known says "not used yet".
    const known = providerKeysOf(snap, model.identity)

    if (entry?.account) return { text: 'your account · no key to rotate', tone: 'plain' }

    return known ? { text: `${known.ready} of ${known.total} ready`, tone: known.ready === known.total ? 'good' : 'warn' } : { text: NO_KEY_WORD(model.identity), tone: 'quiet' }
  }

  if (busy) {
    const again = untilEpoch(entry?.probe_at, nowMs)

    return entry?.busy_kind === 'slow'
      ? { text: `slow to start (no first word in time) · skipped for ${duration(busy)}`, tone: 'warn' }
      : {
          text: again
            ? `overloaded (the provider said so) · asked again in ${duration(again)}`
            : 'overloaded (the provider said so) · asked again soon',
          tone: 'warn'
        }
  }

  if (entry?.marked) {
    return { text: 'overloaded earlier · asked again before it is used', tone: 'warn' }   // 1.9.1.0 defect E; 1.9.1.3 its word
  }

  const { counts, ready, total } = poolKeyCount(pool, snap, model.identity)
  const refused = counts.x + counts.o

  if (!ready && total) {
    if (refused) {
      return { text: `${count(refused, 'key', 'keys')} refused - replace ${refused === 1 ? 'it' : 'them'}`, tone: 'bad' }
    }

    const soonest = Math.min(
      ...(pool.key_states ?? []).filter(row => row[2]).map(row => untilEpoch(row[2], nowMs) ?? Infinity),
      Infinity
    )

    if (counts.d && !counts.s) return { text: 'out for today', tone: 'bad' }

    return { text: Number.isFinite(soonest) ? `resting · back in ${duration(soonest)}` : 'resting', tone: 'bad' }
  }

  return { text: `${ready} of ${total} ready`, tone: ready === total ? 'good' : 'warn' }
}

/** hh:mm of an epoch second, on the viewer's clock. */
function clockTime(epochSeconds) {
  const date = new Date(epochSeconds * 1000)

  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
}

/** Everything the chip's popover shows, as plain data (PLAN_1.8.3.1 D3): a header, one sentence with the
 *  state colour, the keys line, the models of the ladder (up to six), the last replies (up to five), the
 *  retired-key sentence when a key is retired, and the button. Pure: the node check calls it with fixtures. */
function chipPopoverModel(snap, nowMs) {
  const totals = snap?.totals ?? {}
  const activity = snap?.activity ?? null
  const said = nowSentences(snap, nowMs)
  const all = snap?.installed ? ringModels(snap).main : []
  const hasList = (snap?.fallback?.entries ?? []).length > 0
  const usable = nextReplyOf(snap, all, nowMs)
  const untouched = all.every(model => !model.pool)
  const stale = ageSeconds(snap, nowMs) > STALE_AFTER_S
  let sentence

  if (!snap) {
    sentence = `${NAME} has not been read yet.`
  } else if (!snap.installed) {
    sentence = `${NAME} is loaded but not rotating: ${snap.reason ?? 'unknown'}`
  } else if (said.tone !== 'good') {
    sentence = said.line2
  } else if (activity) {
    sentence = liveLineText(activity, activity.kind === 'waiting' ? untilEpoch((snap.updated_at ?? 0) + (activity.eta_s ?? 0), nowMs) : null, elapsedOf(activity, nowMs))
  } else if (usable) {
    sentence = `Ready - next reply: ${modelOnly(usable.identity)}`
  } else if (untouched) {
    sentence = 'Ready - nothing has been asked yet'
  } else {
    sentence = 'Every model is busy or resting - see the list below'
  }

  const speed = SPEED_LABEL[snap?.speed?.mode]
  const one = oneCount(snap, nowMs)
  const keysLine = one.total
    ? `${one.ready} of ${one.total} keys ready${speed ? ` · ${speed}` : ''}`
    : 'No pooled key has been used yet'

  const models = all.slice(0, CHIP_MODELS_MAX).map(model => {
    const status = chipRowStatus(model, snap, nowMs)
    const isMain = hasList && model.rank === 1
    const answering = isAsked(snap, model)

    return {
      identity: model.identity,
      name: modelOnly(model.identity),
      segments: ringSegments(model.pool?.key_states ?? []),
      status: status.text,
      tags: [...(isMain ? ['main'] : []), ...(answering && !isMain ? ['in use'] : [])],
      tone: status.tone
    }
  })

  const replies = (snap?.replies ?? []).slice(0, CHIP_REPLIES_MAX).map(row => ({
    at: row.at,
    line: replyLineText(replyFromRow(row)),
    time: typeof row.at === 'number' ? clockTime(row.at) : ''
  }))

  const retired = retiredCount(snap)

  return {
    button: 'Open API Rotation',
    emptyReplies: 'No reply yet in this session.',
    keysLine,
    models,
    more: Math.max(0, all.length - CHIP_MODELS_MAX),
    replies,
    retired: retired
      ? `${count(retired, 'key is', 'keys are')} out of rotation - the provider refused ${retired === 1 ? 'it' : 'them'} as ${retired === 1 ? 'a credential' : 'credentials'}. Replace ${retired === 1 ? 'it' : 'them'} in Hermes' key settings.`
      : '',
    sentence,
    stale,
    title: 'API Rotation',
    tone: toneFor(snap, nowMs),
    version: snap?.version ? `API Rotation ${snap.version}` : 'API Rotation'
  }
}

/** Whether the chip's popover is open. A module atom, like the open ring: it survives a re-render. */
const $chipOpen = atom(false)

/** 1.9.0.9 (owner point 100 a): where the chip that opened the menu is, so the menu opens just above it, inside the
 *  window, never over the composer's chip or Hermes' model pill. `{ top, right }` in viewport pixels, or null. */
const $chipAnchor = atom(null)

/** The lane the mini menu shows: 'main' or 'aux' (owner point 94: one switch, as Agent Zero's Main | Utility). */
const $chipLane = atom('main')

function anchorFrom(event) {
  try {
    const rect = event?.currentTarget?.getBoundingClientRect?.()
    const box = fixedBoxOf(event?.currentTarget?.closest?.('[data-kame-chip]'))

    $chipAnchor.set(rect ? { boxBottom: box?.bottom, boxRight: box?.right, right: rect.right, top: rect.top } : null)
  } catch {
    $chipAnchor.set(null)
  }
}

/** 1.9.0.9 (his Hermes 2026-12-12, a new chat's first screen): a `fixed` element is placed against the nearest
 *  ancestor with a transform, not the window. Hermes centres the composer with `-translate-x-1/2`, so the menu's
 *  window-based `bottom` was counted from the composer's bottom: in a chat (composer at the window's bottom) that is
 *  nearly the same, on an empty chat (composer in the middle) the menu opened above the window's top. Returns that
 *  ancestor's `{ bottom, right }` in viewport pixels, or null when the window is the box. */
function fixedBoxOf(el) {
  for (let node = el; node && node !== document.body && node !== document.documentElement; node = node.parentElement) {
    const s = getComputedStyle(node)

    if (
      (s.transform && s.transform !== 'none') || (s.filter && s.filter !== 'none') || (s.perspective && s.perspective !== 'none') ||
      /paint|layout|strict|content/.test(s.contain || '') || /transform|filter|perspective/.test(s.willChange || '')
    ) {
      const r = node.getBoundingClientRect()

      return { bottom: r.bottom, right: r.right }
    }
  }

  return null
}

/** Where the menu goes for an anchor and a window size: right-aligned with the chip, its bottom 6 px above the
 *  chip's top, never past the window's left or right edge, and never taller than the room above the chip
 *  (it scrolls inside instead). Pure; the node check asks it. */
const CHIP_MENU_REM = 23

function chipMenuPlace(anchor, width, height) {
  if (!anchor || !width || !height) return { bottom: 32, maxHeight: Math.max(200, (height || 800) - 48), right: 8 }
  const right = Math.min(Math.max(8, width - anchor.right), Math.max(8, width - CHIP_MENU_REM * 16 - 8))
  const bottom = Math.max(8, height - anchor.top + 6)
  // 1.9.0.9: counted from the transformed ancestor the menu is placed against (fixedBoxOf), when there is one
  const downBy = Number.isFinite(anchor.boxBottom) ? height - anchor.boxBottom : 0
  const leftBy = Number.isFinite(anchor.boxRight) ? width - anchor.boxRight : 0

  return { bottom: bottom - downBy, maxHeight: Math.max(160, anchor.top - 16), right: right - leftBy }
}

/** Everything the mini menu shows, in the approved order (owner points 94 and 100, mockup
 *  audit/2026-12-07-ui-review-mockups/mini.png): the state, the keys line, the Main | Auxiliary switch with its counts,
 *  the lane's rows numbered from 0 (main: the main model then its list; auxiliary: one row per background job), the
 *  preset and the button. Pure: the node check calls it with fixtures. */
function chipMenuModel(snap, nowMs, lane = 'main') {
  const base = chipPopoverModel(snap, nowMs)
  const lanes = chipLanesModel(snap)
  const secondary = Array.isArray(snap?.lanes?.secondary) ? snap.lanes.secondary : []
  const noFallback = new Set((snap?.lanes?.no_fallback ?? []).map(id => String(id).toLowerCase()))
  const all = snap?.installed ? ringModels(snap).main : []
  // 1.9.1.4 (owner, 2026-12-17): on Auxiliary, the last replies are the background jobs' own (no number: a job's
  // rows are tasks, not a numbered list)
  const last = laneReplies(snap, lane)[0]
  const lastIndex = last && lane !== 'aux' ? all.findIndex(model => modelOnly(model.identity) === shownName(last.model ?? '')) : -1
  const lastBits = last && !last.failed && last.total_s != null
    ? [`last reply ${lastIndex >= 0 ? lastIndex : shownName(last.model ?? '')}`, `${Number(last.total_s).toFixed(1)} s`]
    : []
  const one = oneCount(snap, nowMs)
  const keysLine = one.total
    ? [`${one.ready} of ${one.total} keys ready`, ...lastBits].join(' · ')
    : base.keysLine

  const mainRows = all.map((model, index) => {
    const status = chipRowStatus(model, snap, nowMs)
    const short = chipRowWord(status.text)

    return {
      identity: model.identity,
      index,
      model,                 // 1.9.1.1 (owner point 121): the render draws the Overview's ring of it (ringArt)
      name: modelOnly(model.identity),
      noFallback: noFallback.has(String(model.identity).toLowerCase()),
      reserve: index > 0 && isReserve(snap, model.identity),
      status: short,
      title: limitGroup(model) ? `${status.text} · ${SHARED_LIMIT}` : status.text,
      tone: status.tone
    }
  })

  const auxRows = secondary.map(task => {
    const list = Array.isArray(task.list) ? task.list : []
    const own = String(task.model || '')

    return {
      identity: task.task,
      index: null,
      name: taskLabel(task.task),
      status: task.default || !own
        ? 'follows your main model'
        : `${shownName(own.includes(':') ? own.slice(own.indexOf(':') + 1) : own)}${list.length ? ` → ${list.length}` : ''}`,
      title: task.default || !own ? 'Uses the main model and its list' : [own, ...list.map(r => `${r.provider}:${r.model}`)].join(' → '),
      // a job's own model is a name, not a state: plain text (green is for keys ready, seen in his Hermes 2026-12-11)
      tone: task.default || !own ? 'quiet' : 'plain'
    }
  })

  const head = lanes?.head || ''

  return {
    auxCount: auxRows.filter(row => row.tone !== 'quiet').length,
    button: 'Open Fallback models',
    // 1.9.1.8: no switch on an account: Hermes sends it and walks the list itself, KAME could not keep the promise
    fallbackOn: lane === 'main' && !lanes?.account ? !(lanes?.mainOff) : null,
    events: 'Open API Rotation (Events)',
    gear: 'Open API Rotation (Overview)',
    head,
    keysLine,
    lane,
    mainCount: mainRows.length,
    preset: lanes ? (lanes.presets.find(p => p.active) ?? {}).name ?? '' : '',
    presets: lanes ? lanes.presets : [],
    replies: menuReplies(snap, lane),
    rows: lane === 'aux' ? auxRows : mainRows,
    sentence: base.sentence.replace(/^Ready - next reply: /, 'Ready, next reply: '),
    stale: base.stale,
    title: 'API Rotation',
    tone: base.tone,
    version: snap?.version ? String(snap.version) : '',
    retired: base.retired
  }
}

/** 1.9.1.3 (owner point 137): the short word a menu row shows on the right of its model; the whole status is its
 *  tooltip. A long status took the row's width ("overloaded (the provider said so) · asked again in 30 s" was cut).
 *  "14 of 14 ready" reads "14 ready", "8 of 14 ready" reads "8 of 14". Pure. */
function chipRowWord(text) {
  const t = String(text || '')
  const all = /^(\d+) of (\d+) ready$/.exec(t)

  if (all) return all[1] === all[2] ? `${all[2]} ready` : `${all[1]} of ${all[2]}`

  const refused = /^(\d+) keys? refused\b/.exec(t)

  if (refused) return `${refused[1]} refused`

  return t.split(' · ')[0].replace(/\s*\(.*\)\s*$/, '').trim()
}

/** 1.9.1.1 (owner point 119): the menu's "Last replies" - the clock, the model, the model it answered for, the first
 *  word and the total (or why there was no answer). The newest first, up to MENU_REPLIES_MAX. Pure. */
const MENU_REPLIES_MAX = 4

/** 1.9.1.4 (owner, 2026-12-17): the rows a lane's "Last replies" lists - the conversation's on Main, the background
 *  jobs' on Auxiliary. Pure. */
function laneReplies(snap, lane = 'main') {
  return (lane === 'aux' ? snap?.aux_replies : snap?.replies) ?? []
}

function menuReplies(snap, lane = 'main') {
  const secs = v => (v === null || v === undefined || !Number.isFinite(Number(v)) ? null : Number(v))

  return laneReplies(snap, lane).slice(0, MENU_REPLIES_MAX).map(row => {
    const first = secs(row.first_s)
    const total = secs(row.total_s)

    return {
      failed: Boolean(row.failed),
      forName: row.for ? shownName(String(row.for)) : '',
      job: row.task ? taskLabel(row.task) : '',
      model: shownName(String(row.model ?? '')),
      time: typeof row.at === 'number' ? clockTime(row.at) : '',
      times: row.failed
        ? String(row.reason || 'no answer')
        : [first === null ? '' : first.toFixed(1), total === null ? '' : `${total.toFixed(1)} s`].filter(Boolean).join(' / ')
    }
  })
}

/** A small ring for the popover: one arc per key, the page's colours. */
function MiniRing({ segments }) {
  const arcs = segments.map((segment, index) => {
    const style = KEY_STATE[segment.code] ?? KEY_STATE.r

    if (segments.length === 1 && segment.count === 1) {
      return h('circle', { cx: 50, cy: 50, fill: 'none', key: `a${index}`, r: 38, stroke: style.colour, strokeWidth: 12 })
    }

    return h('path', {
      d: arcPath(38, segment.start, segment.end),
      fill: 'none',
      key: `a${index}`,
      stroke: style.colour,
      strokeDasharray: style.dash ?? undefined,
      strokeWidth: 12
    })
  })

  return h(
    'svg',
    { 'aria-hidden': 'true', className: 'size-4 shrink-0', viewBox: '0 0 100 100' },
    segments.length
      ? arcs
      : h('circle', { cx: 50, cy: 50, fill: 'none', key: 'none', r: 38, stroke: RING_COLOUR.day, strokeWidth: 12 })
  )
}

const TONE_TEXT = {
  bad: 'text-destructive',
  // 1.9.0.9 (mockups of 2026-12-07): every key ready reads green, as in both ports' approved menus
  good: 'text-emerald-500',
  plain: 'text-(--ui-text-secondary)',
  quiet: 'text-(--ui-text-quaternary)',
  warn: 'text-amber-500'
}

/** The popover itself: opens on a click on the chip, closes on a click anywhere else or Escape. */
/** 1.9.0.9 (decisions/0009): each lane with its chain - the main model and its list, each background task with a
 *  model of its own and its list - with the model being asked now marked; the main's fallback switch and the
 *  presets. Pure on the snapshot: `chipLanesModel` is what the node check asks. */
function chipLanesModel(snap) {
  const lanes = snap?.lanes
  if (!lanes || !Array.isArray(lanes.secondary)) return null
  const head = mainModelOf(snap)
  const asking = String(snap?.activity?.identity ?? '').toLowerCase()
  // 1.9.1.3: every model asked now, without KAME's `:global`, as the rows name them (`gemini:gemini-3.6-flash`)
  const asked = askingNow(snap).map(id => id.toLowerCase().replace(/:global$/, ''))
  const ids = rows => (rows ?? []).map(r => `${r.provider}:${r.model}`.toLowerCase())
  const rows = [{ chain: [head, ...chainBelow(snap, head)].filter(Boolean), id: 'main', label: 'Main' }]

  for (const task of lanes.secondary) {
    if (task.default) continue
    const own = String(task.model || '')
    rows.push({ chain: [own, ...ids(task.list)].filter(Boolean), id: task.task, label: taskLabel(task.task) })
  }

  const active = presetRowsOf(snap).find(row => row.preset.active)

  return {
    asked,
    account: Boolean((snap?.fallback?.entries ?? [])[0]?.account || (snap?.fallback?.entries ?? [])[0]?.outside),
    asking,
    head,
    mainOff: mainFallbackOff(snap),
    // 1.9.1.9: a chat on another model than the preset's main is not on the preset, so its name is not on the chip
    preset: !active || active.state === 'fallbacks in use' ? '' : active.state === 'changed' ? `${active.name} (modified)` : active.name,
    presets: lanes.presets ?? [],
    rows
  }
}

function ChipLanes({ snap, titled = true }) {
  const pending = useValue($pending)
  const model = chipLanesModel(snap)
  if (!model) return null
  const small = 'rounded border border-(--ui-stroke-tertiary) px-1.5 py-0.5 hover:bg-(--chrome-action-hover) disabled:opacity-40'
  const busy = Boolean(pending) || !rest

  return h(
    'div',
    { className: cn('text-xs', titled && 'mt-3'), key: 'lanes' },
    // the overview's card has its own "Lanes" title (seen rendered twice, 2026-12-07); the chip's popover has none
    titled ? h('h3', { className: 'text-[0.625rem] font-medium tracking-wide text-(--ui-text-quaternary) uppercase', key: 'h' }, 'Lanes') : null,
    ...model.rows.map(row =>
      h(
        'p',
        { className: 'mt-1 flex flex-wrap items-baseline gap-1', key: row.id },
        h('span', { className: 'shrink-0 text-(--ui-text-tertiary)', key: 'l' }, `${row.label}:`),
        ...row.chain.map((id, index) =>
          h(
            'span',
            {
              className: cn('font-mono', (model.asked ?? []).includes(id) ? 'font-medium text-(--ui-text-primary)' : 'text-(--ui-text-secondary)'),
              key: `${index}-${id}`,
              title: id
            },
            (index ? '→ ' : '') + ((model.asked ?? []).includes(id) ? '● ' : '') + (id.split(':').slice(1).join(':') || id)
          )
        ),
        row.chain.length <= 1 ? h('span', { className: 'text-(--ui-text-quaternary)', key: 'none' }, '(no list)') : null
      )
    ),
    h(
      'div',
      { className: 'mt-2 flex flex-wrap items-center gap-2', key: 'controls' },
      model.head && !model.account
        ? h(
            'button',
            {
              'aria-pressed': model.mainOff ? 'false' : 'true',
              className: cn(small, model.mainOff && 'text-amber-500'),
              style: model.mainOff ? { borderColor: 'rgb(245, 158, 11)' } : undefined,
              disabled: busy,
              key: 'fb',
              onClick: () => switchMainFallback(snap),
              title: 'Off: the chat stays on its model and still rotates its keys',
              type: 'button'
            },
            model.mainOff ? 'Fallback: off' : 'Fallback: on'
          )
        : null
    ),
    h(PresetMenu, { key: 'presets', snap })
  )
}

/** Use a preset: its main model and its lists, all through the backend (`lanes.apply_preset`). 2026-12-07: the
 *  model went through `config.set`, which Hermes refuses for a model, so it never moved (1.9.0.9's own code). */
async function applyPreset(name, listsOnly = false) {
  const main = ($snapshot.get()?.lanes?.presets ?? []).find(one => one.name === name)?.model

  await request('lanes', 'apply_preset', { lists_only: listsOnly, name })
  if (listsOnly || !main?.model || !main.provider) return
  // the backend answers with the next snapshot; a new chat reads the main model again, so it is saved first
  for (let waited = 0; $pending.get() && waited < 10000; waited += 200) await new Promise(done => setTimeout(done, 200))
  if ($pending.get() || $notice.get()?.ok === false) return
  await moveChatTo(host, main)
}

/** Where Hermes keeps the model picked for new chats (`store/composer-scope.ts`), a suffix a profile after each name. */
const NEW_CHAT_MODEL = 'hermes.desktop.composer.model'
const NEW_CHAT_PROVIDER = 'hermes.desktop.composer.provider'

/** 1.9.1.9 (the owner's rule, 2026-12-29): the main of the menu is never another than the chat's own button, so "Use" moves
 *  the open chat too. A chat begun: the switch Hermes' picker sends, for this chat alone. A chat not begun has no session
 *  to tell: its saved pick becomes the main model again and the new chat is opened once more, its text kept. */
async function moveChatTo(door, { model, provider }, store = globalThis.localStorage) {
  const state = door?.state
  const active = state?.activeSessionId?.get?.() ?? null
  const runtime = state?.focusedSessionId?.get?.() ?? active
  const button = String(state?.model?.get?.() ?? '')

  if (!PILL_MODEL_WORD.test(String(model)) || !PILL_PROVIDER_WORD.test(String(provider))) return
  if (runtime === active && (!button || button.toLowerCase() === String(model).toLowerCase())) return
  try {
    if (runtime) {
      await door.request('config.set', { key: 'model', session_id: runtime, value: `${model} --provider ${provider} --session` })

      return
    }
    if (state?.focusedStoredSessionId?.get?.() || typeof door.newChat !== 'function' || !store) return
    const source = `${NEW_CHAT_MODEL}-source`
    const scopes = Array.from({ length: store.length }, (_, i) => String(store.key(i))).filter(key => key.startsWith(source)).map(key => key.slice(source.length))

    for (const scope of scopes.filter(one => store.getItem(NEW_CHAT_MODEL + one) === button)) {
      store.setItem(NEW_CHAT_MODEL + scope, model)
      store.setItem(NEW_CHAT_PROVIDER + scope, provider)
      store.setItem(source + scope, 'default')
    }
    const text = await door.composer?.getDraft?.(null)

    await door.newChat()
    if (text) await door.composer.setDraft('new', text)
  } catch {
    // the button stays where it was, and the menu goes on naming what it says
  }
}

function KameChipPopover({ inPortal = false, snap }) {
  const now = useValue($now)
  const lane = useValue($chipLane)
  const anchor = useValue($chipAnchor)
  const pending = useValue($pending)
  const view = chipMenuModel(snap, now, lane)
  const place = chipMenuPlace(anchor, globalThis.innerWidth, globalThis.innerHeight)
  const busy = Boolean(pending) || !rest
  const laneButton = (id, label, count) =>
    h(
      'button',
      {
        'aria-pressed': lane === id ? 'true' : 'false',
        className: cn(
          'inline-flex shrink-0 items-center gap-1 whitespace-nowrap px-2 py-0.5',
          lane === id ? 'bg-(--ui-bg-quinary) font-medium text-(--ui-text-primary)' : 'text-(--ui-text-tertiary) hover:text-(--ui-text-primary)'
        ),
        key: id,
        onClick: () => $chipLane.set(id),
        type: 'button'
      },
      label,
      h('span', { className: 'rounded-full bg-(--ui-bg-tertiary) px-1 text-[0.625rem] text-(--ui-text-tertiary)', key: 'n' }, String(count))
    )

  useEffect(() => {
    const close = () => $chipOpen.set(false)
    const onKey = event => {
      if (event.key === 'Escape') close()
    }
    const onDown = event => {
      const inside = typeof event.target?.closest === 'function' && event.target.closest('[data-kame-chip]')

      if (!inside) close()
    }

    document.addEventListener('keydown', onKey)
    document.addEventListener('mousedown', onDown)

    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('mousedown', onDown)
    }
  }, [])

  return h(
    'div',
    {
      'aria-label': view.title,
      className: cn(
        'kame-chip-menu overflow-y-auto rounded-lg border border-(--ui-stroke-tertiary)',
        !inPortal && 'fixed z-50',
        'bg-(--ui-bg-primary) p-3 text-xs shadow-lg',
        view.stale && 'opacity-70'
      ),
      'data-kame-chip': '1',
      role: 'dialog',
      // 1.9.0.9 (his real Hermes 1.0.0, 2026-12-11): 23rem holds "Main model 5 | Auxiliary models 4 | Fallback" on one
      // line. The squeeze seen there (switch 4 px tall, last row under the button) came from the composer's negative
      // margin on every button, undone in KAME_CSS (its last rule).
      // In Hermes' Popover (inPortal) Radix places the box above the chip and keeps it inside the window.
      style: inPortal
        ? {
            display: 'block',
            // 1.9.1.6 (his Hermes 1.1.0, a new chat in a low window): the room Radix found on the side it chose. Counted
            // from the chip's top it was higher than that room, so the menu opened below and its end was cut off.
            maxHeight: `var(--radix-popover-content-available-height, ${place.maxHeight}px)`,
            maxWidth: 'calc(100vw - 1rem)',
            width: `${CHIP_MENU_REM}rem`
          }
        : {
            bottom: `${place.bottom}px`,
            display: 'block',
            maxHeight: `${place.maxHeight}px`,
            maxWidth: 'calc(100vw - 1rem)',
            right: `${place.right}px`,
            width: `${CHIP_MENU_REM}rem`
          }
    },
    h(
      'div',
      { className: 'flex items-center justify-between gap-2', key: 'head' },
      h('span', { className: 'text-sm font-medium text-(--ui-text-primary)', key: 'title' }, view.title),
      h(
        'span',
        { className: 'flex items-center gap-2', key: 'right' },
        view.version ? h('span', { className: 'font-mono text-[0.625rem] text-(--ui-text-quaternary)', key: 'version' }, view.version) : null,
        // 1.9.0.9 (owner, 2026-12-12): a small gear opens KAME's own page on its first tab, Overview
        h(
          'button',
          {
            'aria-label': view.gear,
            className: 'kame-gear inline-flex size-6 items-center justify-center rounded-md text-(--ui-text-tertiary) hover:bg-(--chrome-action-hover) hover:text-foreground',
            key: 'gear',
            onClick: () => {
              $chipOpen.set(false)
              $tab.set('overview')
              host.navigate(ROUTE)
            },
            title: view.gear,
            type: 'button'
          },
          h(GearIcon, null)
        )
      )
    ),
    h(
      'p',
      { className: 'mt-2 flex items-start gap-1.5 text-(--ui-text-primary)', key: 'sentence' },
      h(StatusDot, { key: 'dot', tone: view.tone }),
      h('span', { className: 'min-w-0', key: 'text' }, view.sentence)
    ),
    h('p', { className: 'mt-0.5 pl-4 text-(--ui-text-tertiary)', key: 'keys' }, view.keysLine),
    view.retired ? h('p', { className: 'mt-2 text-destructive', key: 'retired' }, view.retired) : null,
    h(
      'div',
      { className: 'mt-3 flex items-center justify-between gap-2 border-t border-(--ui-stroke-tertiary) pt-3', key: 'lanes' },
      h(
        'div',
        { className: 'inline-flex overflow-hidden rounded-md border border-(--ui-stroke-tertiary)', key: 'switch', role: 'group' },
        laneButton('main', 'Main model', view.mainCount),
        laneButton('aux', 'Auxiliary models', view.auxCount)
      ),
      view.fallbackOn != null && view.head
        ? h(
            'button',
            {
              'aria-checked': view.fallbackOn ? 'true' : 'false',
              className: 'inline-flex shrink-0 items-center gap-1.5 text-(--ui-text-secondary) disabled:opacity-40',
              disabled: busy,
              key: 'fb',
              onClick: () => switchMainFallback(snap),
              role: 'switch',
              title: 'Off: the chat stays on its model and still rotates its keys',
              type: 'button'
            },
            'Fallback',
            h(
              'span',
              {
                className: cn('relative inline-block h-4 w-7 rounded-full transition-colors', view.fallbackOn ? 'bg-emerald-500' : 'bg-(--ui-bg-quaternary)'),
                key: 'track',
                style: view.fallbackOn ? undefined : SWITCH_OFF
              },
              h('span', {
                className: cn('absolute size-3 rounded-full bg-white transition-all', view.fallbackOn ? 'left-3.5' : 'left-0.5'),
                key: 'knob',
                style: { top: '2px' }
              })
            )
          )
        : null
    ),
    h(
      'div',
      { className: 'mt-2', key: 'rows' },
      // 1.9.1.6: the providers' colours, named as on the Overview
      view.rows.some(row => row.model)
        ? h(ProviderDots, { className: 'text-[0.6875rem] text-(--ui-text-tertiary)', key: 'dots', looks: providerLooks(view.rows.map(row => row.identity)) })
        : null,
      ...(view.rows.length
        ? view.rows.map(row =>
            h(
              'div',
              { className: 'mt-1 flex items-center gap-2', key: row.identity, title: row.title },
              row.index != null
                ? h('span', { className: cn('w-3 shrink-0 text-right tabular-nums', row.index === 0 ? 'text-amber-500' : 'text-(--ui-text-quaternary)'), key: 'n' }, String(row.index))
                : null,
              row.model ? ringArt(row.model, snap, now, 'size-7 shrink-0').svg : null,
              h(
                'span',
                { className: cn('flex-1 truncate', row.index != null ? 'font-mono text-(--ui-text-primary)' : 'text-(--ui-text-secondary)'), key: 'name', style: { minWidth: '7rem' } },
                row.name
              ),
              row.reserve ? h('span', { className: 'shrink-0 text-amber-500', key: 'reserve', title: RESERVE_TITLE }, 'R') : null,
              row.noFallback ? h('span', { className: 'shrink-0 text-amber-500', key: 'nofb',title: 'No fallback: this model only rotates its own keys' }, '⊘') : null,
              h('span', { className: cn('min-w-0 shrink truncate text-right tabular-nums', TONE_TEXT[row.tone] ?? TONE_TEXT.good), key: 'status' }, row.status)
            )
          )
        : [h('p', { className: 'text-(--ui-text-quaternary)', key: 'none' }, view.lane === 'aux' ? 'No background job found.' : 'No model yet.')])
    ),
    h(PresetMenu, { key: 'presets', snap }),
    view.replies.length
      ? h(
          'div',
          { className: 'mt-3 border-t border-(--ui-stroke-tertiary) pt-3', key: 'replies' },
          h(
            'p',
            { className: 'flex items-baseline gap-1 text-[0.625rem] font-medium tracking-wide text-(--ui-text-quaternary) uppercase', key: 'h' },
            'Last replies ',
            h('span', { className: 'normal-case tracking-normal font-normal', key: 'n' }, '· first word / total'),
            // 1.9.1.3 (owner point 136): a small link beside "Last replies" opens the Events tab
            h(
              'button',
              {
                'aria-label': view.events,
                className: 'kame-events-link ml-auto normal-case tracking-normal font-medium underline underline-offset-2 hover:text-foreground',
                key: 'ev',
                onClick: () => {
                  $chipOpen.set(false)
                  $tab.set('events')
                  host.navigate(ROUTE)
                },
                title: view.events,
                type: 'button'
              },
              'Events ›'
            )
          ),
          ...view.replies.map((r, index) =>
            h(
              'div',
              { className: 'mt-1 flex items-baseline gap-2', key: index },
              h('span', { className: 'shrink-0 font-mono text-(--ui-text-quaternary)', key: 't' }, r.time),
              h(
                'span',
                { className: 'min-w-0 flex-1 truncate font-mono text-(--ui-text-primary)', key: 'm' },
                r.model,
                r.forName ? h('span', { className: 'text-(--ui-text-quaternary)', key: 'f' }, ` ↩ ${r.forName}`) : null,
                r.job ? h('span', { className: 'text-(--ui-text-quaternary)', key: 'j' }, ` · ${r.job}`) : null
              ),
              h('span', { className: cn('shrink-0 tabular-nums', r.failed ? 'text-destructive' : 'text-(--ui-text-secondary)'), key: 's' }, r.times)
            )
          )
        )
      : null,
    h(
      'button',
      {
        className: 'mt-3 w-full rounded-md border border-(--ui-stroke-tertiary) px-2 py-1 font-medium text-(--ui-text-primary) hover:bg-(--chrome-action-hover)',
        key: 'open',
        onClick: () => {
          $chipOpen.set(false)
          $tab.set('fallback')
          host.navigate(ROUTE)
        },
        type: 'button'
      },
      view.button
    )
  )
}

// -- registration -----------------------------------------------------------

export default {
  id: PLUGIN_ID,
  name: PRODUCT,
  description: 'Live key-pool health, rotation and recovery countdowns — a status-bar chip and a full panel.',
  register(ctx) {
    rest = typeof ctx.rest === 'function' ? (path, opts) => ctx.rest(path, opts) : null
    os = ctx.os && typeof ctx.os === 'object' ? ctx.os : null
    ctx.onDispose(() => {
      rest = null
      os = null
    })
    ctx.onDispose(startReading())
    ctx.onDispose(watchChatModels(host))
    ctx.onDispose(watchPickedRoute(host))
    // 1.8.3.0 (decisions/0033 D2 b): after a reply a fallback model answered, the selector goes back to the main one.
    ctx.onDispose(
      watchPillRestore({
        // `host.state.*` are nanostore atoms: read with `.get()`. (`host.state.model` is what the button shows, the
        // fallback after a switch, so it says nothing about what to put back.)
        activeSessionId: () => host.state?.activeSessionId?.get?.() ?? null,
        host,
        storedSessionId: () => host.state?.selectedStoredSessionId?.get?.() ?? host.state?.focusedStoredSessionId?.get?.() ?? null,
        snapshot: () => $snapshot.get()
      })
    )

    const settingsPage = {
      icon: 'sync',
      id: 'settings',
      order: 0,
      render: () => h(KameSettingsEntry, null),
      title: PRODUCT
    }

    if (typeof ctx.registerSettingsPage === 'function') {
      ctx.registerSettingsPage(settingsPage)
    } else if (sdk.SETTINGS_PLUGINS_AREA) {
      ctx.register({ area: sdk.SETTINGS_PLUGINS_AREA, data: { icon: 'sync' }, id: 'settings', render: settingsPage.render, title: PRODUCT })
    }

    const composerTop = sdk.COMPOSER_AREAS?.top
    // 1.9.0.9 (decisions/0009): KAME's chip beside the composer, the chain on Hermes' own model pill and a badge on
    // the models KAME has a list for. SDK slots only, each registered only on a Desktop that has it.
    const composerActions = sdk.COMPOSER_AREAS?.actions
    ctx.onDispose(keepLabelsTrue(ctx, { menuRowArea: sdk.MODEL_MENU_ROW_AREA, pillArea: sdk.COMPOSER_AREAS?.modelPill }))

    ctx.registerMany([
      ...(composerTop
        ? [
            {
              id: 'composer-line',
              area: composerTop,
              order: 90,
              render: () => h(KameComposerLine, null)
            }
          ]
        : []),
      ...(composerActions ? [{ id: 'composer-chip', area: composerActions, order: 90, render: () => h(KameComposerChip, null) }] : []),
      {
        id: 'chip',
        area: STATUSBAR_AREAS.right,
        order: 90,
        render: () => h(KameChip, null)
      },
      {
        id: 'page',
        area: ROUTES_AREA,
        title: PRODUCT,
        data: { path: ROUTE },
        render: () => h(KamePage, null)
      },
      {
        id: 'nav',
        area: SIDEBAR_NAV_AREA,
        order: 60,
        // 1.9.1.0 (owner point 114): the menu button says only API Rotation; inside, the page spells the name out.
        data: { codicon: 'sync', label: NAME, path: ROUTE }
      },
      {
        id: 'open',
        area: PALETTE_AREA,
        data: {
          id: 'kame.open',
          label: 'API Rotation: Open rotation panel',
          keywords: ['kame', 'rotation', 'keys', 'quota', 'pool', 'api'],
          run: () => host.navigate(ROUTE)
        }
      }
    ])
  }
}


/** Pure pieces of the rotation page, exported so the node checks can ask them questions without a
 *  browser (tests/ui_reconcile.mjs). The host reads only the default export. */
export const panelHelpers = { eventTime, tallyLabel, $chatModels, $pickedRoutes, $snapshot, chatSnapNow, moveChatTo, watchPickedRoute, keepLabelsTrue, chatModelOf, currentPresetOf, forChat, watchChatModels, RightNow, PROVIDER_LOOK, PROVIDER_PALETTE, PROVIDER_SAME, providerLooks, screenLooks, menuOpenFocus, chipRowWord, askingNow, isAsked, knownModels, readsNow, HIDDEN_READ_MS, activityOf, blockingOf, chainText, justAnswered, chipLanesModel, chipMenuModel, chipMenuPlace, menuReplies, laneKeysState, mainFallbackOff, presetNow, presetRowsOf, ringArt, shownName, laneIdentity, laneRowText, menuBadge, pillLabel, elapsedOf, GUIDE_STEPS, GuidePage, InfoTab, KEY_STATE, PANEL_READS, canInspectEvent, chipPopoverModel, chipRowStatus, chipText, duration, keyCounts, liveLineText, modelState, modelStateTitle, lifetimeLine, movesEmptyLine, nowSentences, oneCount, ordinal, sentLine, inspectorText, pillRestorePlan, quotaShare, reasonText, replyFromRow, replyLineText, ringAria, ringModels, ringSegments, SettingShell, sideJobsLine, speedCostParts, toneFor, watchPillRestore }

// A null budget is productive automatic continuation, not a literal denominator.
function resumeProgress(activity) {
  const count = activity.resume ?? 0
  return activity.budget == null ? `${count} (automatic)` : `${count} of ${activity.budget}`
}
