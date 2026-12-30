# 🐢⚡ KAME for Hermes: every detail

Nothing here is needed to use KAME. The short page is the [README](README.md); versions and tests are in the [history](HISTORY.md).

[🔧 Install by hand, and your keys](#install) · [🖥️ Every screen](#screens) · [🔬 Each step of a reply](#how) · [🆚 KAME vs round-robin, point by point](#vs) · [🧠 How KAME reads every error](#errors) · [⚙️ Settings](#settings) · [💬 Commands](#commands) · [🏎️ How fast? Measured live](#fast) · [🧭 KAME and the big gateways](#gateways) · [🤖 What your agent knows](#agents) · [🔒 Privacy, in full](#privacy) · [❓ More questions](#faq)

---

<a id="install"></a>
## 🔧 Install by hand, and your keys

### Install from the command line

```bash
hermes plugins install Kame696/kame-api-rotation-for-hermes/hermes-kame-api-rotation
hermes plugins enable hermes-kame-api-rotation
```

API Rotation does the rotation, the commands, the panel and the status-bar chip, for every provider, Gemini too. One install is enough on Hermes 1.1 or newer.

**Only on Hermes 1.0:** there Gemini is a plugin of its own, and Hermes lets only another plugin of that kind take its profile. Update Hermes, or install the small companion `hermes-kame-provider`:

```bash
hermes plugins install Kame696/kame-api-rotation-for-hermes/hermes-kame-provider
```

Without it every other provider still rotates and Gemini uses Hermes' own client; `/kame` says so with this command. From Hermes 1.1 on, a companion you already have does no harm and can be removed (`hermes plugins remove hermes-kame-provider`). One from 1.9.0.4 or older must be updated or removed. Both folders are also in the release zip.

Then **restart Hermes** once. For the Desktop panel and the status-bar chip, turn on **KAME API Rotation** in **Hermes Market → Plugins**, called **Capabilities** in older versions (the panel ships inside the package at `desktop/plugin.js`; Desktop keeps it off until you say so — [step by step, with a screenshot](#panel)).

| | |
|---|---|
| **Needs** | Hermes 0.21.6 or newer, and nothing else — no third-party package |
| **Works without the Desktop** | yes; rotation is CLI- and gateway-safe, the panel is extra |
| **Turn it off without uninstalling** | `KAME_ROTATION_DISABLED=1`, or the first switch in the panel |

<a id="keys"></a>

### Add your keys

Open the place where your provider's key already is: the Hermes dashboard, or the file `~/.hermes/.env`. **Delete the key that is there** and paste **all your keys for that provider, separated by commas**, in that same field. Do the same for every provider you use, save, and restart Hermes once.

```
GOOGLE_API_KEY=AIza...key1,AIza...key2,AIza...key3
NVIDIA_API_KEY=nvapi-...key1,nvapi-...key2
```

That is all KAME needs. One key works too: a stalled reply is asked again on it and a busy model hands the reply to your next one; more keys add rotation.

KAME keeps such a list as one pool entry per key on its own, at every start, and follows the variable when you edit it (turn off with `resolver_disabled`). It writes through Hermes' own pool API, suppresses the comma source, backs up `auth.json` first, and never rewrites `.env`. `/kame-keys split` does the same once by hand.

<details>
<summary><b>Bulk import from any chat, including the Android app</b></summary>

```
/kame-keys add AIza...,AIza...,AIza...
/kame-keys add openrouter sk-or-...,sk-or-...
/kame-keys import ~/keys.txt
/kame-keys                       show pooled keys and their health
/kame-keys reset                 clear exhaustion, re-enable every key
```

Commas, spaces, newlines, semicolons and pipes all separate keys. Keys already pooled are skipped. A key is never echoed back — every message shows it as `AIzaSy…q7R8`. Pasting keys into a chat puts them in that chat's transcript; `import <file>` avoids that.

`add`, `import` and `split` write the new keys to `~/.hermes/auth.json` (Hermes' own credential store). Before each write KAME saves a plaintext copy of the previous file beside it as `auth.json.kame-<timestamp>.bak`, keeping the last 5 — those backups hold your keys in plain text, like `auth.json` itself.
</details>

<a id="panel"></a>

### Turn on the panel (optional)

Rotation works as soon as your keys are in. The Desktop panel and the sidebar entry are extra, and Desktop keeps them **off until you turn them on**:

1. In Hermes Desktop open **Hermes Market → Plugins** (older versions: **Capabilities → Plugins**).
2. Find **KAME API Rotation** and switch on **Desktop** (the *Agent* switch is the rotation itself).
3. **API Rotation** appears in the left sidebar, with the status chip in the bar.

<p align="center"><img src="assets/panel-enable.png" alt="Hermes Desktop, Capabilities → Plugins: KAME API Rotation with both switches on" width="90%" /></p>

<a id="screens"></a>
## 🖥️ Every screen

**The page** (`/kame`, or *API Rotation* in the left menu): one ring per model in its provider's colour, one slice per key, in the order your models are asked:

<p align="center"><img src="assets/panel-overview.png" alt="KAME in Hermes, Overview: one ring per model, one slice per key, and the order the models are asked" width="90%" /></p>

<table><tr><td width="38%" valign="top"><img src="assets/panel-menu.png" alt="KAME's small menu in the status bar: models, free keys, fallback switch, presets and the last replies" /></td><td valign="top">

**The small menu**, one click on the status bar: every model with its free keys, the fallback switch, your presets and how long the last replies took.

</td></tr></table>

**The status-bar chip**, always on screen — the pool being called first. Hover for one line; **click** it for the small menu:

```
●  KAME  gemini:gemini-3.8-flash 4/5 4s   openrouter:deepseek/deepseek-v4 3/3
```

**The in-chat line** above the Desktop message box while a call waits or is being continued — `⏳ waiting on gemini:gemini-3.8-flash — API Rotation 4/5 keys ready`. (CLI, TUI and gateway clients have no plugin channel for it; the chip, `/kame` and `/kame-quota` show the same state.)

<details>
<summary><b>Fallback models: your list in order, and presets</b></summary>

<p align="center"><img src="assets/panel-fallback.png" alt="KAME in Hermes, Fallback models: the list in order, one switch, saved presets" width="90%" /></p>
</details>

<details>
<summary><b>Settings: works without touching them, live, no restart</b></summary>

<p align="center"><img src="assets/panel-settings.png" alt="KAME in Hermes, Settings" width="90%" /></p>
</details>

<sub>Rendered from the plugin's own panel code with sample data. Keys appear only as fingerprints, so every screen is safe to share.</sub>

<a id="how"></a>
## 🔬 Each step of a reply

<table>
<tr><th>Step</th><th>What KAME does</th></tr>
<tr><td>🔑 Pick</td><td>The key with the fewest requests in the last 60 s; a key is marked busy the moment it is handed out, so parallel agents spread across keys.</td></tr>
<tr><td>🏁 Race</td><td>Silent at about 2× its usual first word: your next model gets the request too (another key of the same model when no other can answer), and a third one if both stay silent. On keys whose provider stated a free daily limit it may leave earlier, to the model or key expected to answer sooner, while the day has requests to spare. A reply that thinks and then goes quiet is asked again; one that stops half-way is continued. First to answer wins.</td></tr>
<tr><td>💤 Rest</td><td>As long as the provider says, never more than an hour. A spent key still works on your other models.</td></tr>
<tr><td>🔀 Fallback</td><td>Your Hermes fallback list (<code>hermes fallback add</code>). Only models <b>you</b> listed, never after part of the reply is on screen, for any model a reply starts on (that model, then your main model, then the rest of the list), and the model you picked comes back as soon as it answers well.</td></tr>
</table>

<a id="vs"></a>
## 🆚 KAME vs round-robin, point by point

**Hermes alone already changes keys.** It moves to another key, often after one more try, and then to your fallback list. But when one model runs out it rests the whole key (except on Anthropic), when a model is slow you wait, and when your list is over you get an error.

<sub>Hermes read at its source on 2026-12-24 (1.1.0); it also drops a dead stream after 3 minutes. The ten projects in the [comparison picture](README.md#why) were read the same day, their pages and a code search: "none" is what that found, not a proof that none exists.</sub>

Most key rotators cycle keys in order and retry on a timer. KAME decides from the refusal itself.

| | Round-robin rotator | **KAME** |
|---|---|---|
| Which key is next | the next one in the list | **the least-loaded healthy key** (60-second window) |
| After a 429 | retry on a fixed backoff | **the provider's own `retryDelay` / `Retry-After`, to the second** |
| Per-minute vs daily quota | same treatment | **told apart** (`quotaId`, reset headers, the pool's own behaviour) |
| Gemini bare `RESOURCE_EXHAUSTED` | fixed backoff or hammering | **your next key at once; the refused one rests 30 s, longer only if it keeps refusing** |
| Outage (5xx) | punishes every key | **1s, never escalates** — the key was never at fault |
| A key spent on one model | benched everywhere | **still used on your other models** |
| All keys resting | error, turn over | **waits for the first one back, and says so** |
| Longest a healthy key can be lost | whatever the provider claimed | **1 hour** (`max_hold_seconds`) |

<a id="errors"></a>
## 🧠 How KAME reads every error

Every refusal is sized from what the provider actually sent. Decisions are made on the payload, never on the provider's name, so a provider that did not exist when this was written is covered by the same rules.

| The provider says | KAME does |
|---|---|
| **429 with a stated wait** (`retryDelay`, `Retry-After`, a reset header or time) | rests that key **exactly that long**, up to the 1-hour ceiling |
| **Gemini `429 RESOURCE_EXHAUSTED`, no number at all** | rests it **30 s**, then 32 and 64 s from the sixth refusal in a row; an answer clears it. With `unsized_throttle_rest_seconds` at 0: 1, 2, 4, 8 … 64 s |
| **Any other throttle with no number** | a short flat rest, **20–30s** — measured: retried within 30s, a refused key answered 0 of 73 times |
| **A daily quota** (e.g. `PerDay` in `quotaId`) | re-probes in **5 minutes** while other keys still answer; rests **1 hour** once the whole pool has been silent for 20 minutes |
| **An account-wide limit** (a subscription cap) | benches that credential on **every model** of the provider, up to the ceiling |
| **Out of credit** | **1 hour** — a person has to top it up |
| **5xx / overloaded** | **1 second**, never escalates — an outage is not the key's fault |
| **Timeout / dropped connection** | moves to the next key; the key is not rested at all |
| **Bare 401** | 20s, offered last, out of rotation after 3 in a row |
| **"This key is invalid / revoked"** | out of rotation at once — replace it and it comes back by itself |
| **403 for one model only** | that key skips that model and keeps working on the others |
| **An answer cut mid-stream** | continued on another key, or on another model of your list when its own does not go on within 5 seconds, and joined back into one reply |
| **Anything it cannot size** | left to Hermes' own classifier, unchanged |

<a id="settings"></a>
## ⚙️ Settings

Nothing needs changing. Every setting is on the **API Rotation** page, tab **Settings**, in `/kame set`, and as an environment variable. When the same setting is set in more than one place, the environment variable wins.

| Setting | Default | What it does |
|---|---|---|
| `max_hold_seconds` | `3600` | No key sits out longer than this, whatever caused the hold |
| `max_total_wait_seconds` | unset | *Give up after* (advanced). Unset: a chat waits for as long as it takes, and a cron run stops after 300 s with the provider's refusal. Set it to `0` for no bound anywhere, or to a number to bound both |
| `unsized_throttle_backoff` | on | A key that keeps answering Gemini's bare `RESOURCE_EXHAUSTED` rests longer than the usual 30 s |
| `unsized_backoff_max_seconds` | `64` | The longest of those rests, in seconds |
| `unsized_throttle_rest_seconds` | `30` | Rest after any other throttle that names no wait |
| `daily_quota_cooldown_seconds` | `3600` | Rest once a daily quota is confirmed by a silent pool |
| `model_switch` | `auto` | *Fallback*. With a fallback list in Hermes, one pool with your best model first: your next model is asked at once when your model is busy, out of today's quota or has every key resting, and beside a reply that is late (about twice your model's usual first word, at most 22 s, 30 s for a thinking model; learned). The first to answer is shown; the next reply starts on your best model again while it answers well. `never` waits for your keys. On screen it is the on/off switch of your list; an older `timed` still loads and works as `auto` |
| `failover_after_seconds` | `60` | No longer used and on no screen. Kept for an older configuration with `model_switch: timed`, where `0` still turns fallback off |
| Reserve (the **R** beside a model of your list) | none | A marked model answers only when the models without the mark all have a problem at that moment: they refused, or stay silent past 5 seconds. A saved preset keeps its marks |
| `reply_notice` | `always` | After each reply, a Desktop notice naming the model and its time; `switches` only when a fallback model answered; `never` |
| `never_fall_back_to_another_model` | off | On: ignore your Hermes fallback list and always wait for your keys |
| `share_pool_health` | on | Several Hermes profiles with the same keys share one health file |
| `stream_resume_limit` | `-1` (automatic) | Continue while new answer content arrives; `0` disables recovery, `1`–`10` set an explicit ceiling |
| `first_token_wait` | `auto` | Wait for the first token: `auto` never cuts a silent request on a timer: a second request races it (your next model at about twice your model's usual first word, 6 s before it is measured, 12 s for a thinking model; alone, another key of the same model after 6 s, 30 s for thinking models, then at its slowest usual first word) and a request still silent after 600 s at least ends as a dead connection; never a local model; `timed` uses the number below; `off` |
| `stream_silence_timeout_seconds` | `0` | With `first_token_wait: timed`: seconds a key may stay silent |
| `hedging_disabled` | off | Stop every request beside a reply, everywhere (chat and background calls): one request at a time, as "Save requests" |
| `hedge_mode` | `adaptive` | "Save requests (one at a time)" — off (`adaptive`, the default): a late reply is asked on your next model too (another key of the same model when no other model can answer) and the first answer is shown; on free keys (the provider told their daily limit), when your model is sometimes very late and the day has requests to spare, one or two requests to your list leave with the reply; on (`off`): one request at a time. A saved `max` reads as off. The panel's counter shows the extra requests really sent |
| `hedge_budget_pct` | `10` | Not read since 1.9.0.7 (when a reply is late is learned from each model's own first words); kept so an older configuration still loads |
| `hedge_max_legs` | `3` | 1 = no request beside a reply, 2 = one, 3 = a reply still silent may ask a third (your next models first) |
| `probe_burst_max_legs` | `16` | Not read since 1.9.0.7: a model out of quota is walked one key at a time beside your next model, never in a burst |
| `disabled` | off | Turn KAME off without uninstalling (`KAME_ROTATION_DISABLED=1`) |

The panel explains every one of them in full, with its environment variable.

<a id="commands"></a>
## 💬 Commands

| Command | What it answers |
|---|---|
| `/kame` | Pool health, this process's counters, what is resting and until when, and the build fingerprint |
| `/kame doctor` | Is it rotating correctly? Every kind of refusal beside the rest it got, and anything only a person can fix |
| `/kame get` · `/kame set <key> <value>` · `/kame reset <key>` | Read and change settings, live |
| `/kame events` | The latest rotations, rests and cut streams |
| `/kame-quota` | The quota picture per key and per model |
| `/kame-keys` | Add and inspect pooled keys in bulk; `split` gives each key of a comma list its own pool entry |

<a id="fast"></a>
## 🏎️ How fast? Measured live

On the author's own Gemini free-tier keys (four models of one provider, several keys), November 2026:

| Situation | What happens |
|---|---|
| Your **two best models overloaded** (503) | the next model answers: first sign of work **2.7 s** median, none over 20 s (10 live replies) |
| A 503 storm, **Hermes alone** | no answer in 200 s; **with KAME, 14–20 s** |
| A model **stops mid-thought** | asked again on another key once it is quiet past its own limit (8–20 s), then on your next model or provider |
| An answer **goes silent half-way** | continued after 45 s; when its own model does not go on within 5 seconds more, another model of your list does |
| A key **out of quota** | the next key or model at once; the spent key still works on your other models |

<sub>Live numbers from the author's install; the rows without a number are rules, each tested in the plugin's suite. See <a href="VALIDATION.md">validation and limits</a>.</sub>

<a id="gateways"></a>
## 🧭 KAME and the big gateways

LiteLLM, CLIProxyAPI, new-api, Portkey and Bifrost are **gateways**: a server you run, which any client then
calls through one URL. KAME is a **plugin**: it lives inside Hermes, so there is nothing else to start, and it
sees what only the agent sees — the model you picked, your fallback list, the reply already on screen.

| | Gateways | **KAME** |
|---|---|---|
| Runs inside the agent, nothing else to start | no | **yes** |
| Tells throttle, daily quota, outage, dead key and no credit apart | partly (cooldowns in LiteLLM and Mirrowel's key proxy) | **yes, 76 providers mapped from their own docs** |
| Waits the provider's own retry time | yes in CLIProxyAPI, LiteLLM and new-api | **yes** |
| Races a second key when the first word is late | none found by a search of their code (Nov 2026) | **yes** |
| Tokens and cost per key | **yes** | no |
| Any client, through one URL | **yes** | no: Agent Zero and Hermes only |

<sub>Where they are ahead, the table says so. Searched in the public repositories of LiteLLM, Bifrost, Portkey,
CLIProxyAPI, new-api and Mirrowel's LLM-API-Key-Proxy in November 2026; "none found" means the search found none, not
that none can exist.</sub>

<a id="agents"></a>
## 🤖 What your agent knows

Your agent is a user of KAME too:

- **It knows its own state.** Each message brings it one short line: how many keys are free, which models are overloaded, how long the last reply took. About 100 tokens, never a key.
- **It can look closer.** A read-only tool, `kame_state`, answers by subject: what is free now, which model wrote each step, why that one answered, what is left before a long task, how KAME decides, your lists and settings, today's numbers, what you changed lately, and what KAME does not know. It changes nothing.
- **You can just ask:** "how are my keys?", "do I have room for a long task?", "why did that model answer?"

An agent that is setting this up for someone finds the short version in [`llms.txt`](https://raw.githubusercontent.com/Kame696/kame-api-rotation/main/llms.txt).

<a id="privacy"></a>
## 🔒 Privacy, in full

- **KAME never prints, logs or sends a key.** Screens and files carry fingerprints and counts only.
- **No telemetry, no third-party package.** The only call of its own: `/kame-keys add` checks each new Gemini key with one request to Google.
- **It asks Hermes for no special permission** — no tool override, no model override, nothing to grant.
- **What your agent is told:** the one line above goes to your provider with the message and never holds a key; `kame_state` gives it tool names, never their arguments. When the agent asks, the answer (model and list names, settings, counts, refusals and times, which can include other chats and jobs of the same profile) goes to your provider as part of the chat. `KAME_NO_AGENT_LINE=1` in the environment turns the line off.
- **Voice** (only when you choose `kame-gemini` for `stt.provider` or `tts.provider` in Hermes): the recording, or the text to speak, goes to Google; when one key is silent, to a second key too.
- Its local logs (`refusals.jsonl`, `calls.jsonl`) hold provider refusals and timings with keys redacted, and each can be switched off.

<a id="faq"></a>
## ❓ More questions

<a id="setup"></a>
### Can you show me a complete setup?

This is the author's own, on Gemini's free tier (models offered in December 2026):

| | Model | Fallback list, in this order |
|---|---|---|
| Chat | `gemini-helium` | `gemini-4-hydrogen` → `gemini-3.8-flash` → `gemini-3.7-flash` → `gemini-3.6-flash` → `gemini-3.5-flash` |
| Auxiliary tasks (titles, compression) | `gemini-3.5-flash-lite` | `gemini-3.1-flash-lite` |

Where: the **Fallback** tab of the API Rotation page, one list for each role (`hermes fallback add` edits the chat's). An auxiliary task left on *auto* follows the chat's model: give it the Lite model in Hermes to use the second list.

- **Every model you add brings its own allowance:** Google counts the free daily limit per model. It also counts per project, so two keys of one project share it. AI Studio shows your numbers.
- **Auxiliary tasks on the Lite models** never spend the allowance of the chat's models.
- **Want the chat to go on even when all six are used up or busy?** Put the two Lite models at the end of the first list. Their answers are simpler, and a model in both lists has one allowance for the two.
- **Only two models?** That works too: one as the model, the other alone in its list.

The order is a matter of taste: put the model you like best first.

### Does it work with OpenAI, Anthropic, OpenRouter — not just Gemini?

Yes. KAME decides from the refusal — retry timing, rate-limit headers, the shape of the error body — never from who the provider is.

The whole carousel runs inside the call on every API-key wire: chat completions (Gemini, OpenRouter, NVIDIA, DeepSeek, custom OpenAI-compatible endpoints and the rest), the Responses API (`api.openai.com`, xAI) and Anthropic Messages (Anthropic, MiniMax, Kimi coding). Least-loaded key first, waits, continuation of a cut answer (except on the Responses API, as in 1.8.1.8). Anthropic Messages needs a Hermes that offers `create_messages_client`; an older one builds its own Messages client, and KAME still sizes every refusal there.

### Why does Gemini say <code>RESOURCE_EXHAUSTED</code> on every key at once?

Gemini's quotas are per Google Cloud project, and a bare `429 RESOURCE_EXHAUSTED` with no `quotaId` and no `retryDelay` often arrives on many keys at the same moment and clears on all of them together — which points at a busy model rather than at your quota. KAME asks your next key at once and rests the refused one for 30 seconds (up to 64 while it keeps refusing), instead of benching it for the day; an answer clears it.

### A key was rested for an hour. Is that a bug?

Only a confirmed daily quota or an empty balance rests a key that long. A daily label alone buys a 5-minute re-probe; the hour applies once the whole pool has gone 20 minutes without a single answer. Nothing is ever held longer than `max_hold_seconds`.

### Does KAME send extra requests to make replies faster?

While a reply keeps you waiting, and on free keys sometimes with the reply itself. A reply silent for about twice its model's usual first word is also asked on your next model (another key of the same model when no other can answer), and on a third if it is still silent. On keys whose provider stated a free daily limit the extra request may leave earlier, to the model or key expected to answer sooner, and only while the day has requests to spare; when your model is sometimes very late (one reply in ten), one or two leave together with the reply. A reply that thinks and then goes quiet is asked at most twice more (another key, or the same key when it is your only one, then your next model). An answer that goes silent half-way costs one continuation, and one more on another model of your list when that stays silent too. The first that works wins and the others are cut. A subscription login (Anthropic, ChatGPT) is never asked twice. Every reply has a ceiling of extra requests; turn them off with `hedging_disabled`.

### Do I need to restart Hermes?

Once, after installing. After that every setting — panel, `/kame set` or a `KAME_*` variable — applies on the next call.

### I only have one key. Does KAME help?

Yes: the right wait for each error, stream continuation, the live countdown and the one-hour ceiling all apply. A reply that says nothing or stops mid-thought is asked again on the same key (your next model first), a 503 moves the reply to your next model at once, and an answer that goes silent half-way is continued.

### How do I know it is actually running?

`/kame` and the panel header show a 12-character build fingerprint computed from the files on disk. If a part of the plugin is missing, the panel says so in the loudest line on the page.
