/**
 * The panel, rendered without a browser, to prove two things about its shape.
 *
 * 1.2.3 exists because a saved number reverted to its old value on screen. The
 * cause was not in the save path — that was correct and is covered by the
 * Python suite — but in how this file hands children to React. `h` drops a
 * falsy child before React sees the list, so a list containing a conditional
 * paragraph physically grows and shrinks; React reconciles a keyless list by
 * *position*; and a card that moves from index 4 to index 5 lands where the
 * previous render had a different element, which React resolves by unmounting
 * the old subtree and mounting a new one. Every `useState` inside it dies —
 * including the one holding the number that had just been typed.
 *
 * So the invariant worth testing is not "does saving work". It is: **no
 * variadic child list in this file may be keyless**, and **the settings cards
 * must keep their identity across the render where "Saving…" appears**. Both
 * are checked here against the real file, with the SDK and React stubbed down
 * to what the file actually uses.
 *
 * Run directly (`node tests/ui_reconcile.mjs`) or through
 * `tests/test_v1_2_3.py`, which skips when there is no node on the machine.
 */

import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const SOURCE = path.join(HERE, '..', 'hermes-kame-api-rotation', 'desktop', 'plugin.js')

// -- the fixture the panel is rendered against -------------------------------

const SNAPSHOT = {
  activity: { attempt: 1, healthy: 2, keys: 3, kind: 'calling', model: 'gemini-3.7-flash' },
  control: {},
  counters: { calls: 12, recovered: 1, rotations: 2, surfaced: 0 },
  // Two rows on purpose: one carrying a redacted payload and a sizing source
  // (1.4.0's expandable row), one without, so the keyed-list check sees the
  // conditional children actually appear and disappear.
  events: [
    { at: 1787580000, code: 429, identity: 'gemini:gemini-3.7-flash', kind: 'rotation', seq: 1,
      reason: 'rate_limit', seconds: 21, sized_by: 'retryinfo',
      detail: 'Gemini HTTP 429 (RESOURCE_EXHAUSTED): quota exceeded' },
    { at: 1787580005, code: 503, identity: 'gemini:gemini-3.7-flash', kind: 'rotation', seq: 2 }
  ],
  first_run: false,
  gemini_tool_call_fix: { applied: true, reason: '', repaired: 0 },
  installed: true,
  build: { complete: true, fingerprint: 'abc123def456', missing: [], guidance: 'host:2' },
  pid: 4242,
  pools: [
    {
      failures: 1,
      healthy: 2,
      idle_for_s: 3,
      identity: 'gemini:gemini-3.7-flash',
      invalid: 0,
      invalid_keys: [],
      keys: 3,
      kinds: ['per_minute'],
      soonest_s: null,
      successes: 11
    }
  ],
  reason: '',
  role: 'desktop',
  profile: 'default',
  updated_at: 1787580010,
  schema: 6,
  setting_groups: [
    { id: 'extra', note: 'Extras, each for one specific problem.', title: 'Optional' },
    { id: 'off', note: 'Escape hatches.', title: 'Turn parts of KAME off' }
  ],
  settings: [
    {
      consequential: false,
      default: 0,
      env: 'KAME_STREAM_SILENCE_TIMEOUT',
      group: 'extra',
      help: 'Wait for the first token this long.',
      key: 'stream_silence_timeout_seconds',
      kind: 'number',
      max: 3600,
      min: 0,
      off_or_at_least: 5,
      source: 'default',
      step: null,
      title: 'Wait for the first token',
      units: 'seconds',
      value: 0
    },
    {
      consequential: true,
      default: false,
      env: 'KAME_ROTATION_DISABLED',
      group: 'off',
      help: 'Every call keeps the key Hermes resolved.',
      key: 'disabled',
      kind: 'flag',
      max: null,
      min: null,
      off_or_at_least: null,
      source: 'default',
      step: null,
      title: 'Turn KAME off',
      units: '',
      value: false
    }
  ],
  settings_pending_restart: [],
  totals: { healthy: 2, keys: 3, soonest_s: null },
  updated_at: Date.now() / 1000,
  version: '1.2.3'
}

// -- the stubs ---------------------------------------------------------------

/** `atom` as the SDK provides it, reduced to what this file uses. */
function atom(initial) {
  let value = initial

  return {
    get: () => value,
    set: next => {
      value = next
    }
  }
}

/** `jsx`/`jsxs` recording the tree instead of rendering it. The third argument
 *  is the key, which is where React's runtime takes it and where `h` puts it. */
// Schema 6: the file holds one section per Hermes sharing the home. The panel
// is rendered against the case that broke — the Desktop and the gateway side
// by side, the gateway a whole release behind — because a single-process file
// is the case that already worked.
const DOCUMENT = {
  schema: 6,
  updated_at: 1787580010,
  processes: {
    4242: SNAPSHOT,
    1717: {
      build: { complete: true, fingerprint: '485bc4a5cf49', missing: [], guidance: 'host:2' },
      installed: true,
      pid: 1717,
      profile: '',
      reason: '',
      role: 'gateway',
      totals: { healthy: 3, keys: 3, resting: 0, soonest_s: null },
      updated_at: 1787580008,
      version: '1.5.0'
    }
  }
}

const jsx = (type, props, key) => ({ key: key === undefined ? null : key, props, type })
const jsxs = jsx

/** Hooks reduced to a single synchronous pass. Nothing here asserts on state,
 *  only on the shape of the tree, so an initial value and a no-op setter is the
 *  whole of what the render needs. */
const useState = initial => [typeof initial === 'function' ? initial() : initial, () => {}]
const useEffect = () => {}

const marker = name => {
  const component = () => ({ key: null, props: {}, type: name })
  Object.defineProperty(component, 'name', { value: name })

  return component
}

const SDK = {
  PALETTE_AREA: 'palette',
  ROUTES_AREA: 'routes',
  SIDEBAR_NAV_AREA: 'sidebar',
  STATUSBAR_AREAS: { right: 'statusbar.right' },
  atom,
  Button: marker('Button'),
  cn: (...parts) => parts.filter(Boolean).join(' '),
  ConfirmDialog: marker('ConfirmDialog'),
  host: { navigate: () => {} },
  Input: marker('Input'),
  StatusDot: marker('StatusDot'),
  Switch: marker('Switch'),
  Tip: marker('Tip'),
  useValue: source => source.get()
}

/** The file under test, with its three import specifiers pointed at the stubs.
 *  Rewriting the text rather than installing a loader keeps this runnable with
 *  a bare `node` and no package.json anywhere near it. */
async function loadPlugin() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'kame-ui-'))
  const source = fs
    .readFileSync(SOURCE, 'utf8')
    .replaceAll("from '@hermes/plugin-sdk'", "from './sdk.mjs'")
    .replace("from 'react/jsx-runtime'", "from './jsx.mjs'")
    .replace("from 'react'", "from './react.mjs'")

  // `ownSection` and `neighboursOf` decide *which process* the whole screen
  // describes, and 1.6.0.2 found that they were getting it wrong in a way no
  // render test could see. Exported into the temp copy only — the shipped file
  // keeps them private, and a test that cannot reach the function it is about
  // ends up asserting the source text instead, which is not the same thing.
  fs.writeFileSync(
    path.join(dir, 'plugin.mjs'),
    `${source}\nexport { ownSection as __ownSection, neighboursOf as __neighboursOf }\n`
  )
  fs.writeFileSync(
    path.join(dir, 'sdk.mjs'),
    `const S = globalThis.__KAME_SDK__\n` +
      Object.keys(SDK)
        .map(name => `export const ${name} = S.${name}`)
        .join('\n')
  )
  fs.writeFileSync(path.join(dir, 'react.mjs'), 'const S = globalThis.__KAME_REACT__\nexport const useState = S.useState\nexport const useEffect = S.useEffect\n')
  fs.writeFileSync(path.join(dir, 'jsx.mjs'), 'const S = globalThis.__KAME_JSX__\nexport const jsx = S.jsx\nexport const jsxs = S.jsxs\n')

  globalThis.__KAME_SDK__ = SDK
  globalThis.__KAME_REACT__ = { useEffect, useState }
  globalThis.__KAME_JSX__ = { jsx, jsxs }

  return import(pathToFileURL(path.join(dir, 'plugin.mjs')).href)
}

// -- the host the file expects ----------------------------------------------

let written = null
const timers = new Set()

// Swappable, so a check can change what the next poll reads. The panel is
// a poller, and the only way to observe what it does with a changed file
// is to change the file under it and let it read again.
let served = null
let poll = null

globalThis.document = { visibilityState: 'visible' }
// 1.8.2.0: the panel reaches its own backend through `ctx.rest` (the SDK's
// door to `dashboard/plugin_api.py`), not the preload file bridge. The stub
// answers the two routes that file declares.
// 1.8.2.2: a slow or failing backend, switchable per check.
let restDelayMs = 0
let restFails = false
let stateReads = 0

async function rest(path, opts = {}) {
  if (path === '/state') {
    stateReads += 1
    if (restDelayMs) {
      await new Promise(resolve => setTimeout(resolve, restDelayMs))
    }
    if (restFails) {
      throw new Error('HTTP 503 busy')
    }
    return structuredClone(served ?? DOCUMENT)
  }

  if (path === '/control' && opts.method === 'POST') {
    written = { body: JSON.stringify(opts.body), target: 'control' }

    return { id: opts.body?.id, ok: true }
  }

  throw new Error(`HTTP 404 ${path}`)
}

globalThis.window = {
  clearInterval: id => timers.delete(id),
  setInterval: fn => {
    // Kept rather than dropped: the reader installs itself here, and a
    // check that wants to see the second read has to be able to cause one.
    poll = fn

    const id = Symbol('timer')
    timers.add(id)

    return id
  }
}

// -- walking the tree --------------------------------------------------------

/** Render every function component in place, so what comes back is host nodes
 *  and the keys around them. */
function render(node) {
  if (node === null || node === undefined || typeof node !== 'object') {
    return node
  }

  if (Array.isArray(node)) {
    return node.map(render)
  }

  let current = node

  // A component that returns a component (KamePage -> SettingsPage -> ...) is
  // rendered all the way down, so one walk sees the whole page.
  while (typeof current?.type === 'function') {
    const produced = current.type(current.props ?? {})

    if (produced === null || produced === undefined) {
      return { children: [], key: current.key, type: 'null' }
    }

    current = { ...produced, key: current.key ?? produced.key }
  }

  const children = current?.props?.children

  return {
    children: Array.isArray(children) ? children.map(render) : children === undefined ? [] : [render(children)],
    key: current?.key ?? null,
    // Kept so a check can find a control and press it — the tab strip is how
    // this test reaches the Settings tree without the module exporting anything
    // it would not otherwise export.
    props: current?.props ?? {},
    type: String(current?.type ?? '?')
  }
}

/** Press the tab with this label, the way a person would. */
function openTab(pageContribution, label) {
  const button = walk(render(pageContribution.render())).find(
    node => typeof node.props?.onClick === 'function' && JSON.stringify(node.children ?? []).includes(label)
  )

  assert.ok(button, `there is a ${label} tab to open`)
  button.props.onClick()
}

/** Every node in the tree, flat. */
function walk(node, out = []) {
  if (!node || typeof node !== 'object') {
    return out
  }

  out.push(node)

  for (const child of node.children ?? []) {
    walk(child, out)
  }

  return out
}

// -- the checks --------------------------------------------------------------

const failures = []

async function check(name, run) {
  try {
    await run()
    console.log(`ok   ${name}`)
  } catch (error) {
    failures.push(`${name}: ${error.message}`)
    console.log(`FAIL ${name}\n     ${error.message}`)
  }
}

const plugin = await loadPlugin()

const contributions = []
const settingsPages = []
plugin.default.register({
  onDispose: () => {},
  register: entry => contributions.push(entry),
  registerMany: entries => contributions.push(...entries),
  registerSettingsPage: entry => settingsPages.push(entry),
  rest
})

const page = contributions.find(entry => entry.id === 'page')
const chip = contributions.find(entry => entry.id === 'chip')
// 1.8.2.0: the settings form lives under Settings ▸ Plugins.
const settingsPage = settingsPages.find(entry => entry.id === 'settings')

assert.ok(page, 'the plugin registers a page')
assert.ok(chip, 'the plugin registers a status-bar chip')
assert.ok(settingsPage, 'the plugin registers its Settings ▸ Plugins page')

// The reader ticks once on start; give the awaits in `readSnapshot` a turn.
await new Promise(resolve => setTimeout(resolve, 20))

await check('the snapshot reached the page', () => {
  const tree = render(page.render())
  const text = JSON.stringify(tree)

  assert.ok(text.includes('KAME API Rotation'), 'the page renders its own name')
  assert.ok(!text.includes('Reading the pool'), 'the page is past its empty state')
})

await check('every variadic child list is keyed, on every tab', () => {
  const seen = new Set()
  const offenders = []
  const surfaces = [chip.render(), page.render(), settingsPage.render()]

  assert.ok(
    JSON.stringify(render(settingsPage.render())).includes('Everything works without changing anything here'),
    'the Settings ▸ Plugins page did not render the form — this check would then prove nothing about it'
  )

  // The three tabs are three different trees, and the one that regressed in
  // 1.2.2 was the one holding the inputs — so all three are walked. Each is
  // checked for a landmark first, because a walk over a tab that never opened
  // is a check that passes by seeing nothing.
  // Landmarks are the tab's own furniture, not one row's label: 1.6.0.1
  // renamed 'Rotated' to 'Rested' and this check silently stopped opening the
  // Events tab, which is exactly the failure the assertion below exists for.
  const landmark = {
    Events: 'Reading this list',
    Overview: 'Your models',
    Settings: 'Everything works without changing anything here'
  }

  for (const label of ['Settings', 'Events', 'Overview']) {
    openTab(page, label)

    // Rendered now, while this tab is the open one. Until 1.8.2.0 the element
    // was kept and rendered after the loop, by which time every tab had been
    // swapped for Overview — so the Settings and Events trees were never
    // actually walked, and the keyless lists in the settings rows hid there.
    const tree = render(page.render())

    assert.ok(
      JSON.stringify(tree).includes(landmark[label]),
      `the ${label} tab did not open — this check would then prove nothing about it`
    )
    surfaces.push(tree)
  }

  for (const surface of surfaces) {
    for (const node of walk(render(surface))) {
      const children = (node.children ?? []).filter(child => child && typeof child === 'object')

      if (children.length < 2) {
        continue
      }

      for (const child of children) {
        if (child.key === null || child.key === undefined) {
          const where = `<${node.type}> holds a keyless <${child.type}>`

          if (!seen.has(where)) {
            seen.add(where)
            offenders.push(where)
          }
        }
      }
    }
  }

  assert.deepEqual(
    offenders,
    [],
    'a keyless child in a list React reconciles by position — one sibling appearing or ' +
      'disappearing remounts everything after it, and any input in there loses what was typed:\n       ' +
      offenders.join('\n       ')
  )
})

await check('the settings page renders an editable number field', () => {
  const nodes = walk(render(settingsPage.render()))
  const inputs = nodes.filter(node => node.type === 'Input')

  assert.ok(inputs.length > 0, 'the number setting rendered an input')
  assert.ok(
    nodes.some(node => node.key === 'toolbar'),
    'the settings body kept its stable slots'
  )
})

// 1.6.0.1. The fault the per-process schema exists for, reproduced rather
// than asserted about: the Desktop and the gateway share a home, and the
// gateway rewriting its own section must not disturb this panel. The old
// code compared the whole file, so it republished on every neighbour write
// and the Settings form rebuilt itself under the cursor once a second.
await check('a neighbour writing its own section does not re-render this panel', async () => {
  assert.ok(poll, 'the panel installed no reader, so nothing below proves anything')

  const first = JSON.stringify(render(page.render()))

  served = structuredClone(DOCUMENT)
  served.processes[1717].updated_at += 5
  served.processes[1717].totals.healthy = 1
  served.updated_at += 5
  await poll()

  const second = JSON.stringify(render(page.render()))
  // Compared as a boolean, not with assert.equal: these trees are tens of
  // thousands of characters and a diff of two of them is not a failure
  // message anybody can read.
  assert.ok(second === first, 'the page changed because a different process wrote')

  // And it does still follow its own process, or the assertion above would
  // pass just as well on a panel that had stopped reading altogether.
  served = structuredClone(served)
  served.processes[4242].totals.healthy = 0
  served.processes[4242].updated_at += 6
  await poll()

  const third = JSON.stringify(render(page.render()))
  assert.ok(third !== second, 'the page ignored a change to its own process')
  served = null
})

await check('the fixes that made this version are still in place', () => {
  // The structural guarantee, stated once more against the raw text: the two
  // lists that gained and lost siblings are the ones that regressed, so a
  // future edit that adds an unkeyed conditional child to either is caught
  // here even if the fixture stops reaching that branch.
  const source = fs.readFileSync(SOURCE, 'utf8')

  // 'preamble' became 'toolbar' in 1.6.0.1 — the paragraph moved into the
  // card that now carries the buttons. The name is not the point; every
  // conditional sibling of that list carrying *a* key is.
  for (const needle of ["key: 'saving'", "key: 'notice'", "key: 'toolbar'", "key: 'body'", "key: 'stale'"]) {
    assert.ok(source.includes(needle), `${needle} is missing — the settings page lost a stable slot`)
  }

  assert.ok(source.includes('let lastText'), 'the snapshot dedupe is gone: the panel will re-render once a second')
  assert.ok(source.includes('let activeTimer'), 'the single-reader guard is gone')
  assert.ok(
    !/function KamePage\(\)[\s\S]{0,400}useValue\(\$now\)/.test(source),
    'KamePage subscribes to the clock again — every tab re-renders once a second'
  )
})

// -- which process the screen is about ---------------------------------------
// 1.6.0.2. The bug these reproduce was reported as "the events stopped
// showing, and a new session did not fix it". Nothing was stuck. The home had
// three live Hermes processes, all reporting the generic role `hermes`
// (`state.role()` reads `sys.argv`, and the Desktop starts its backends in a
// way that matches neither `serve` nor `--profile`), so the old selector fell
// through to "the freshest section" — which named a different process on every
// heartbeat, and the tab showed 150 events, then none, then three.

const NOW_S = 1_800_000_000
const NOW_MS = NOW_S * 1000

/** A section, reduced to what `ownSection` actually reads. */
function proc(pid, { role = 'hermes', wrote = 0, called = 0, events = 0 } = {}) {
  return {
    counters: { calls: called ? 1 : 0, last_call_at: called ? NOW_S - called : 0 },
    events: Array.from({ length: events }, (_, i) => ({ seq: i })),
    pid,
    role,
    updated_at: NOW_S - wrote
  }
}

const three = {
  processes: {
    6780: proc(6780, { events: 3, wrote: 1 }),
    13496: proc(13496, { called: 4, events: 150, wrote: 3 }),
    16048: proc(16048, { events: 0, wrote: 2 })
  }
}

await check('one of several live processes is chosen, and it is the one doing the work', () => {
  const first = plugin.__ownSection(three, NOW_MS)
  assert.equal(first.pid, 13496, 'the process that routed a call most recently must win')
  assert.equal(first.events.length, 150)
})

await check('a heartbeat from another process does not move the screen', () => {
  // The exact failure: 6780 writes, becomes "the freshest", and under the old
  // rule the whole page switched to a section with three events in it.
  const later = structuredClone(three)
  later.processes[6780].updated_at = NOW_S
  later.processes[16048].updated_at = NOW_S

  assert.equal(
    plugin.__ownSection(later, NOW_MS).pid,
    13496,
    'the panel followed a heartbeat instead of the traffic'
  )
})

await check('the screen follows the traffic when the conversation moves', () => {
  // Stickiness must not become stubbornness: switch model or profile and a
  // different backend answers. `last_call_at` is the evidence, and it only
  // moves when a call is really made — so this cannot fire on a timer.
  const moved = structuredClone(three)
  moved.processes[16048].counters.last_call_at = NOW_S - 1
  moved.processes[16048].counters.calls = 1

  assert.equal(plugin.__ownSection(moved, NOW_MS).pid, 16048)
})

await check('a process that has exited is never chosen, nor listed as a neighbour', () => {
  // The writer prunes sections older than 120s, but only a *live* process
  // writes — so once every Hermes on a home has exited, all of them linger.
  // Read straight off the owner's file after the app was closed.
  const dead = {
    processes: {
      6780: proc(6780, { events: 3, wrote: 606 }),
      13496: proc(13496, { called: 600, events: 150, wrote: 651 }),
      16048: proc(16048, { events: 0, wrote: 618 })
    }
  }

  assert.equal(plugin.__ownSection(dead, NOW_MS), null, 'a dead process was put on the screen')

  const mixed = structuredClone(dead)
  mixed.processes[9999] = proc(9999, { called: 2, events: 7, role: 'desktop', wrote: 1 })
  const mine = plugin.__ownSection(mixed, NOW_MS)
  assert.equal(mine.pid, 9999)
  assert.deepEqual(
    plugin.__neighboursOf(mixed, mine, NOW_MS).map(section => section.pid),
    [],
    'three exited processes were listed as sharing your keys'
  )
})

await check('the gateway is never mistaken for this screen', () => {
  // It serves the phone. Its pools are the same keys and its events are not
  // this conversation, so it loses even when it is the busiest thing running.
  const withGateway = {
    processes: {
      100: proc(100, { called: 1, events: 40, role: 'gateway', wrote: 1 }),
      200: proc(200, { called: 90, events: 2, role: 'desktop', wrote: 1 })
    }
  }

  assert.equal(plugin.__ownSection(withGateway, NOW_MS).pid, 200)
})

// 1.8.2.2. The two causes of a panel that "refreshes by itself" over ctx.rest.
await check('a slow backend never gets two overlapping reads', async () => {
  assert.ok(poll, 'the panel installed no reader')
  restDelayMs = 50
  stateReads = 0
  const first = poll()
  await poll()
  await poll()
  await first
  restDelayMs = 0
  assert.equal(stateReads, 1, 'reads overlapped, so answers could land out of order')
})

await check('a backend busy for a moment does not blank the page', async () => {
  const before = JSON.stringify(render(page.render()))
  restFails = true
  await poll()
  restFails = false
  const during = JSON.stringify(render(page.render()))
  assert.ok(during === before, 'a single failed read rebuilt the page')
})

// -- 1.8.2.9: the rotation page (decisions/0031 job 2) ----------------------------------------

const P = plugin.panelHelpers
const PANEL_NOW_MS = 1_900_000_000_000
const PANEL_NOW_S = PANEL_NOW_MS / 1000
const keyRows = (codes, until = null) => codes.map((code, index) => [`key:${String(index).padStart(6, '0')}`, code, code === 's' || code === 'd' ? until : null, ''])
const model = (identity, codes, entry = {}) => ({ identity, ...entry, __pool: { identity, keys: codes.length, key_states: keyRows(codes, PANEL_NOW_S + 40) } })
const world = (models, extra = {}) => ({
  activity: null,
  fallback: { entries: models.map((m, i) => ({ identity: m.identity, role: i ? 'fallback' : 'primary', busy_kind: null, busy_until: null, probe_at: null, ...m.entry })), state: 'on', why: '' },
  installed: true,
  pools: models.map(m => ({ healthy: 0, idle_for_s: 5, identity: m.identity, key_states: m.__pool.key_states, keys: m.__pool.keys, soonest_s: null })),
  replies: [],
  speed: { cap_pct: 10, mode: 'adaptive', paused_until: {} },
  updated_at: PANEL_NOW_S,
  ...extra
})

await check('one segment per key up to forty, one proportional arc per state beyond', () => {
  assert.equal(P.ringSegments(keyRows(Array(14).fill('r'))).length, 14)
  const one = P.ringSegments(keyRows(['r']))
  assert.equal(one.length, 1)
  assert.ok(one[0].end - one[0].start > 350, 'a single key is the whole circle')
  const many = P.ringSegments(keyRows([...Array(40).fill('r'), ...Array(15).fill('s'), ...Array(5).fill('d')]))
  assert.deepEqual(many.map(s => [s.code, s.count]), [['r', 40], ['s', 15], ['d', 5]])
  const spans = many.reduce((sum, s) => sum + (s.end - s.start), 0)
  assert.ok(spans > 350 && spans <= 360, `the arcs add up to the circle (${spans})`)
  assert.deepEqual(P.ringSegments([]), [])
})

await check('every key state differs from every other by shape or by a mark, not only by colour', () => {
  const codes = Object.keys(P.KEY_STATE)
  const marked = new Set(['f', 'x', 'o'])
  for (const a of codes) {
    for (const b of codes) {
      if (a >= b) continue
      const A = P.KEY_STATE[a]
      const B = P.KEY_STATE[b]
      const shapeDiffers = A.width !== B.width || A.dash !== B.dash
      assert.ok(shapeDiffers || marked.has(a) || marked.has(b), `${a} and ${b} look alike without colour`)
    }
  }
})

await check('the sentence a screen reader gets names the model, its rank, its keys and its state', () => {
  const snap = world([model('gemini:gemini-3.8-flash', ['r', 'r', 's', 'd']), model('gemini:gemini-3.7-flash', ['r'])])
  const ring = P.ringModels(snap).main[0]
  const said = P.ringAria(ring, snap, PANEL_NOW_MS)
  assert.ok(said.includes('gemini-3.8-flash, your model'), said)
  assert.ok(said.includes('2 of 4 keys ready') && said.includes('1 resting') && said.includes('1 out for today'), said)
})

await check('the three sentences at the top say what is happening, what is wrong and what is next', () => {
  const idle = P.nowSentences(world([model('gemini:gemini-3.8-flash', ['r', 'r']), model('gemini:gemini-3.7-flash', ['r'])]), PANEL_NOW_MS)
  assert.ok(idle.line1.startsWith('Ready — your next reply goes to gemini-3.8-flash'), idle.line1)
  assert.equal(idle.line2, 'Nothing wrong.')
  // 1.9.1.6 (owner point 280): the first line has just named it; nothing is said twice
  assert.equal(idle.line3, '')

  const answering = P.nowSentences(world([model('gemini:gemini-3.8-flash', ['r'])], {
    activity: { attempt: 1, identity: 'gemini:gemini-3.8-flash', key: 'key:a1b2c3', kind: 'calling', model: 'gemini-3.8-flash', started_at: PANEL_NOW_S - 2.4 }
  }), PANEL_NOW_MS)
  assert.equal(answering.line1, 'Answering with gemini-3.8-flash — key a1b2c3 — 2.4 s')

  const busyEntry = { busy_kind: 'busy', busy_until: PANEL_NOW_S + 30, probe_at: PANEL_NOW_S + 14 }
  const busy = P.nowSentences(world([model('gemini:gemini-3.8-flash', ['r'], { entry: busyEntry }), model('gemini:gemini-3.7-flash', ['r'])]), PANEL_NOW_MS)
  assert.ok(busy.line2.startsWith('gemini-3.8-flash is overloaded (the provider said so)'), busy.line2)
  assert.ok(busy.line3.includes('the next reply starts on gemini-3.7-flash') && busy.line3.includes('asked again in 14s'), busy.line3)

  const everyone = P.nowSentences(world([model('gemini:gemini-3.8-flash', ['r'], { entry: busyEntry }), model('gemini:gemini-3.7-flash', ['r'], { entry: busyEntry })]), PANEL_NOW_MS)
  assert.ok(everyone.line2.startsWith('Every model is busy'), everyone.line2)
  assert.equal(everyone.tone, 'bad')

  const toReplace = P.nowSentences(world([model('gemini:gemini-3.8-flash', ['r', 'x', 'o'])]), PANEL_NOW_MS)
  assert.ok(toReplace.line2.startsWith('2 keys to replace'), toReplace.line2)

  const firstRun = P.nowSentences({ ...world([]), fallback: { entries: [{ identity: 'gemini:gemini-3.8-flash', role: 'primary' }], state: 'on', why: '' }, pools: [] }, PANEL_NOW_MS)
  assert.ok(firstRun.line1.startsWith('Ready — nothing has been asked yet'), firstRun.line1)
  assert.equal(firstRun.line2, 'Nothing wrong.')
})

await check('two raced models are named in the first sentence, and the retries note appears only when there is one', () => {
  const racing = P.nowSentences(world([model('gemini:gemini-3.8-flash', ['r'])], {
    activity: { attempt: 1, identity: 'gemini:gemini-3.8-flash', key: 'key:a1b2c3', kind: 'calling', model: 'gemini-3.8-flash', started_at: PANEL_NOW_S - 21, racing: ['gemini-3.7-flash', 'gemini-3.6-flash'] }
  }), PANEL_NOW_MS)
  assert.equal(racing.line1, 'gemini-3.8-flash and gemini-3.7-flash are slow to start — gemini-3.6-flash joined — 21.0 s')
  const one = P.nowSentences(world([model('gemini:gemini-3.8-flash', ['r'])], {
    activity: { attempt: 1, identity: 'gemini:gemini-3.8-flash', kind: 'calling', model: 'gemini-3.8-flash', started_at: PANEL_NOW_S - 9, racing: ['gemini-3.7-flash'] }
  }), PANEL_NOW_MS)
  assert.equal(one.line1, 'gemini-3.8-flash is late — gemini-3.7-flash races it — 9.0 s')
  const probing = P.nowSentences(world([model('gemini:gemini-3.7-flash', ['r'])], {
    activity: { attempt: 1, identity: 'gemini:gemini-3.7-flash', kind: 'calling', model: 'gemini-3.7-flash', started_at: PANEL_NOW_S - 0.8, racing: [], probe: 'gemini-3.8-flash' }
  }), PANEL_NOW_MS)
  assert.equal(probing.line1, 'Answering with gemini-3.7-flash — asking gemini-3.8-flash again beside it — 0.8 s')
  assert.equal(P.nowSentences(world([model('gemini:gemini-3.8-flash', ['r'])]), PANEL_NOW_MS).note, '')
  const warned = P.nowSentences(world([model('gemini:gemini-3.8-flash', ['r'])], { fallback: { entries: [], state: 'on', why: '', warning: 'Hermes switches model at most 3 times in one message' } }), PANEL_NOW_MS)
  assert.ok(warned.note.startsWith('Hermes switches model at most 3 times'), warned.note)
})

await check('an old reading says so, and an incomplete install is the loudest thing', () => {
  const old = P.nowSentences({ ...world([model('gemini:gemini-3.8-flash', ['r'])]), updated_at: PANEL_NOW_S - 200 }, PANEL_NOW_MS)
  assert.ok(old.line2.includes('old — Hermes may be restarting'), old.line2)
  const broken = P.nowSentences({ ...world([model('gemini:gemini-3.8-flash', ['r'])]), build: { complete: false } }, PANEL_NOW_MS)
  assert.ok(broken.line2.startsWith('This install is incomplete'), broken.line2)
})

// -- 1.8.2.9: background jobs and your quota (decisions/0032 A8) -------------------------------

const useOf = (models, extra = {}) => ({ models, since: PANEL_NOW_S - 3600, stopped: {}, suggestion: null, ...extra })
const process_ = (pid, role, quota, age = 5) => ({ pid, role, updated_at: PANEL_NOW_S - age, quota_use: quota })

await check('quotaShare sums the live processes of the profile and ignores a stale one', () => {
  const document = {
    processes: {
      a: process_(1, 'desktop', useOf({ 'gemini:gemini-3.8-flash:global': { main: 30, side: 10, tasks: { title_generation: 10 } } })),
      b: process_(2, 'gateway', useOf({ 'gemini:gemini-3.8-flash:global': { main: 20, side: 40, tasks: { title_generation: 40 } } }, { stopped: { title_generation: 3 } })),
      c: process_(3, 'hermes', useOf({ 'gemini:gemini-3.8-flash:global': { main: 999, side: 999, tasks: { x: 999 } } }), 9999)
    }
  }
  const share = P.quotaShare(document, PANEL_NOW_MS)
  const row = share.forEntry('gemini:gemini-3.8-flash')
  assert.equal(row.main, 50)
  assert.equal(row.side, 50)
  assert.equal(row.pct, 50)
  assert.equal(row.tasks.title_generation, 50)
  assert.equal(share.stopped.title_generation, 3)
  assert.equal(share.forEntry('gemini:gemini-3.7-flash').total, 0, 'another model is not counted')
})

await check('the line under a ring appears from ten side requests and ten percent, and not before', () => {
  const at = (main, side) => P.quotaShare({ processes: { a: process_(1, 'desktop', useOf({ 'gemini:gemini-3.8-flash:global': { main, side, tasks: {} } })) } }, PANEL_NOW_MS)
  const hidden = P.sideJobsLine(at(91, 9), 'gemini:gemini-3.8-flash')
  assert.equal(hidden, null, '9 side requests is not enough')
  assert.equal(P.sideJobsLine(at(100, 10), 'gemini:gemini-3.8-flash'), null, '9% is not enough')
  const shown = P.sideJobsLine(at(77, 23), 'gemini:gemini-3.8-flash')
  assert.ok(shown.startsWith('side jobs: 23% of requests since '), shown)
})

await check('the suggestion is taken from the newest live process that has one, and null when none does', () => {
  const none = P.quotaShare({ processes: { a: process_(1, 'desktop', useOf({})) } }, PANEL_NOW_MS)
  assert.equal(none.suggestion, null)
  const some = P.quotaShare({
    processes: {
      a: process_(1, 'desktop', useOf({}, { suggestion: 'old words' }), 30),
      b: process_(2, 'gateway', useOf({}, { suggestion: 'new words' }), 3)
    }
  }, PANEL_NOW_MS)
  assert.equal(some.suggestion, 'new words')
})

await check('a document with no quota_use at all (an older build) does not break the page', () => {
  const share = P.quotaShare({ processes: { a: { pid: 1, updated_at: PANEL_NOW_S - 2 } } }, PANEL_NOW_MS)
  assert.equal(share.forEntry('gemini:gemini-3.8-flash').total, 0)
  assert.equal(P.sideJobsLine(share, 'gemini:gemini-3.8-flash'), null)
})

if (failures.length) {
  console.error(`\n${failures.length} check(s) failed`)
  process.exit(1)
}

console.log('\nall checks passed')
