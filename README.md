https://github.com/user-attachments/assets/5829786c-0b1a-4499-9e5b-0bcb6b39388f

<div align="center">

# 🐢⚡ KAME: free API key rotation for Hermes Agent. When one key hits its limit, another answers

### Give it several API keys and models. When one is refused or slow, it uses another, by itself.

[![Version](https://img.shields.io/badge/version-1.9.1.7-blue.svg)](CHANGELOG.md)
[![Hermes](https://img.shields.io/badge/Hermes-0.21.6+-purple.svg)](#verified)
[![Tests](https://img.shields.io/badge/local_tests-4000%2B_passing-brightgreen.svg)](#verified)
[![Hermes catalog](https://img.shields.io/badge/Hermes_catalog-listed-brightgreen.svg)](https://github.com/NousResearch/hermes-agent/blob/main/plugin-catalog/hermes-kame-api-rotation.yaml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/Kame696/kame-api-rotation-for-hermes?style=social)](https://github.com/Kame696/kame-api-rotation-for-hermes/stargazers)

**Free · runs inside Hermes · no telemetry** · Gemini, OpenRouter, OpenAI, Anthropic, NVIDIA, DeepSeek and any other provider · made by **[KAME](https://github.com/Kame696)** · Discord [`kame055856`](https://discord.com/users/92623334981775360)

**[⚡ Install](#install-fast) · [🆚 vs round-robin](#vs) · [🤖 For your agent](#agents) · [🖥️ Screenshots](#screens) · [🔬 How it works](#how) · [❓ FAQ](#faq) · [Agent Zero version →](https://github.com/Kame696/kame-api-rotation-for-agent-zero)**

</div>

---

<a id="install-fast"></a>
## ⚡ Install in 3 steps

1. **Install.** In the Hermes app: **Capabilities → Plugins → API Rotation → Install**. That also turns on its page and status bar. (Installed another way? Switch **Desktop** on for it, in Capabilities → Plugins.)
2. **Add your keys.** Where your provider's key already is, paste all of them, separated by commas: `GOOGLE_API_KEY=key1,key2,key3`.
3. **Restart Hermes** once. Then type `/kame`: it shows your keys and which ones are ready.

That is all on Hermes 1.1 or newer. Still on Hermes 1.0? For **Gemini**, update Hermes or add [the small companion](#install).

**Worth one more minute: add a second model.** On the **KAME API Rotation** page, tab **Fallback models**. When your model is slow, busy or out of quota, the next one on your list answers. KAME only uses models you put there.

⭐ If KAME saved you a wait, a star helps others find it.

<a id="why"></a>
## 🧠 What happens when a key or a model fails

<p align="center"><img src="https://raw.githubusercontent.com/Kame696/kame-api-rotation/main/assets/kame-compare.png" alt="No rotation, plain round-robin and KAME, side by side. A key hits its limit: a healthy key answers and the other rests as long as the provider asks. Only one model ran out: the same key goes on with another model. The model is slow: KAME calls another model and the first to answer wins. Every key is at its limit: it waits for the first one back and goes on." width="640" /></p>

<sub>"No rotation" is an agent with one key and no second model. Hermes alone does more than that: see [the table below](#vs). The ten projects were read on 2026-12-24, their pages and a code search: "none" is what that found, not a proof that none exists.</sub>

## 🎯 Two jobs in one plugin

Most key rotators only do the first one.

<table>
<tr>
<td width="50%" valign="top">

### 🔁 Rotation: more quota
All your keys become **one pool**. When one hits its limit, the **next healthy key** answers at once, and the refused one rests **as long as the provider says**, never more than an hour.

</td>
<td width="50%" valign="top">

### ⚡ Racing: less waiting
A reply that is **late**, **stops mid-thought** or **goes silent half-way** is also asked on your **next model** or another key. **The first to answer is shown**, the rest is cut.

</td>
</tr>
</table>

<sub>Racing sends extra requests: while a reply keeps you waiting, or, on free keys with requests to spare today, together with a model that is sometimes very late. One switch, "Save requests", turns it off.</sub>

Also: 🔑 **one field for all your keys**, where Hermes alone wants a variable or a command for each · 🔀 **your model leads** — a reply starts on the model you picked while it answers well; your list takes over when it is busy, spent or slow · 🧠 **reads every error** — 76 providers learned from their own docs · 👀 **you see everything** — which model answered each reply, and how long it took.

<a id="vs"></a>
## 🆚 Hermes alone, plain round-robin, and KAME

| When… | Hermes alone | Plain round-robin | With KAME |
|---|---|---|---|
| **A key hits its limit** | Another key, often after one more try | Next key, healthy or not | **A healthy key; the other rests** |
| **One model ran out** | The whole key rests* | Swaps keys blindly | **Same key, next model** |
| **The model is slow** | You wait | You wait | **Asks another too; the first wins** |
| **Every key is at its limit** | Your list, then an error | An error | **Waits for the first one back** |

<sub>*Except on Anthropic. Plain round-robin: keys used in order, with no memory of which one was refused. Hermes read at its source on 2026-12-24 (1.1.0); it also drops a dead stream after 3 minutes.</sub>

<details>
<summary><b>KAME vs round-robin, point by point</b></summary>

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

</details>

## Is it for you?

- ✅ Free keys that hit limits (on Gemini, each project has its own quota).
- ✅ One key that sometimes stalls: it gets a second try.
- ✅ Several providers: your model leads, your list follows.
- ➖ Not needed with one paid key that never hits a limit and no second model.

<a id="agents"></a>
## 🤖 Made for you, and for your agent

Your agent is a user of KAME too:

- **It knows its own state.** Each message brings it one short line: how many keys are free, which models are overloaded, how long the last reply took. About 100 tokens, never a key; `KAME_NO_AGENT_LINE=1` turns it off.
- **It can look closer.** A read-only tool, `kame_state`, tells it which model gave each answer and which tools were used.
- **You can just ask:** "how are my keys?"

An agent that is setting this up for someone finds the short version in [`llms.txt`](https://github.com/Kame696/kame-api-rotation/blob/main/llms.txt).

## 🔧 Setup, in more detail

> **🔑 All your keys in one field, no command**
>
> 1. Open the place where you already set your provider's API key: the Hermes dashboard, or the file `~/.hermes/.env`.
> 2. **Delete the key that is there** and paste **all your keys for that provider, separated by commas**, in that same field.
> 3. Save and restart Hermes once. Do the same for every provider you use.
>
> ```
> GOOGLE_API_KEY=AIza...key1,AIza...key2,AIza...key3
> NVIDIA_API_KEY=nvapi-...key1,nvapi-...key2
> ```
>
> KAME turns that one line into one pooled key each, by itself. Prefer the chat? `/kame-keys add gemini KEY1,KEY2,KEY3` does the same.

> **🖥️ Optional: the KAME page in the left menu**
>
> Hermes Desktop keeps it off until you turn it on: open **Capabilities → Plugins**, find **KAME API Rotation** and switch on **Desktop**. **KAME API Rotation** then appears in the **left menu**, with the status chip in the bar. Rotation works without it.
>
> <img src="assets/panel-enable.png" alt="Hermes Desktop, Capabilities → Plugins: KAME API Rotation with the Desktop switch on" width="90%" />

<sub>Prefer the command line? <code>hermes plugins install Kame696/kame-api-rotation-for-hermes/hermes-kame-api-rotation</code>. Every step in detail just below.</sub>

<details>
<summary><b>Step by step — command line, keys, the Desktop panel</b></summary>
<a id="install"></a>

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

Then **restart Hermes** once. For the Desktop panel and the status-bar chip, turn on **KAME API Rotation** in Desktop **Settings → Plugins** (the panel ships inside the package at `desktop/plugin.js`; Desktop keeps it off until you say so — [step by step, with a screenshot](#panel)).

| | |
|---|---|
| **Needs** | Hermes 0.21.6 or newer, and nothing else — no third-party package |
| **Works without the Desktop** | yes; rotation is CLI- and gateway-safe, the panel is extra |
| **Turn it off without uninstalling** | `KAME_ROTATION_DISABLED=1`, or the first switch in the panel |
<a id="keys"></a>

### Add your keys

Paste them into **one** provider field, separated by commas — in the dashboard or in `~/.hermes/.env`:

```
GOOGLE_API_KEY=AIzaSy...aaa,AIzaSy...bbb,AIzaSy...ccc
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

1. In Hermes Desktop open **Capabilities → Plugins**.
2. Find **KAME API Rotation** and switch on **Desktop** (the *Agent* switch is the rotation itself).
3. **KAME API Rotation** appears in the left sidebar, with the status chip in the bar.

<p align="center"><img src="assets/panel-enable.png" alt="Hermes Desktop, Capabilities → Plugins: KAME API Rotation with both switches on" width="90%" /></p>

</details>

<a id="screens"></a>
## 🖥️ What you see

**The status-bar chip**, always on screen — the pool being called first. Hover for one line; **click** it for a
popover with the state in one sentence, your models, the last five replies and a button to the full page:

```
●  KAME  gemini:gemini-3.8-flash 4/5 4s   openrouter:deepseek/deepseek-v4 3/3
```

**The in-chat line** above the Desktop message box while a call waits or is being continued — `⏳ waiting on gemini:gemini-3.8-flash — API Rotation 4/5 keys ready`. (CLI, TUI and gateway clients have no plugin channel for it; the chip, `/kame` and `/kame-quota` show the same state.)

**The page** (`/kame`, or *KAME API Rotation* in the sidebar): one ring per model in its provider's colour, one slice per key, in the order your models are asked:

<p align="center"><img src="assets/panel-overview.png" alt="KAME in Hermes, Overview: one ring per model, one slice per key, and the order the models are asked" width="90%" /></p>

<table><tr><td width="38%" valign="top"><img src="assets/panel-menu.png" alt="KAME's small menu in the status bar: models, free keys, fallback switch, presets and the last replies" /></td><td valign="top">

**The small menu**, one click on the status bar: every model with its free keys, the fallback switch, your presets and how long the last replies took.

</td></tr></table>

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
## 🔬 How it works

```mermaid
flowchart TD
    A([🤖 Your agent asks for a reply]) --> B[🔑 Pick the healthiest key<br/>least loaded, not resting]
    B --> C{{📡 What happens?}}
    C -->|✅ first word in time| OK([✨ Reply shown<br/>with the model and the time])
    C -->|⏱ late| E[🏁 Race your next model<br/>or another key]
    E --> OK
    C -->|❌ 429| G[💤 Rest that key as long as the<br/>provider says, 1 hour at most]
    G -.->|next key| B
    C -->|❌ 503 or far too slow| I[🔀 Next model of your list]
    I --> J([🎯 Your model leads again<br/>when it answers well])

    style B fill:#10b981,color:#fff
    style OK fill:#10b981,color:#fff
    style E fill:#3b82f6,color:#fff
    style G fill:#f59e0b,color:#fff
    style I fill:#8b5cf6,color:#fff
    style J fill:#8b5cf6,color:#fff
```

<table>
<tr><th>Step</th><th>What KAME does</th></tr>
<tr><td>🔑 Pick</td><td>The key with the fewest requests in the last 60 s; a key is marked busy the moment it is handed out, so parallel agents spread across keys.</td></tr>
<tr><td>🏁 Race</td><td>Silent at about 2× its usual first word: your next model gets the request too (another key of the same model when no other can answer), and a third one if both stay silent. On keys whose provider stated a free daily limit it may leave earlier, to the model or key expected to answer sooner, while the day has requests to spare. A reply that thinks and then goes quiet is asked again; one that stops half-way is continued. First to answer wins.</td></tr>
<tr><td>💤 Rest</td><td>As long as the provider says, never more than an hour. A spent key still works on your other models.</td></tr>
<tr><td>🔀 Fallback</td><td>Your Hermes fallback list (`hermes fallback add`). Only models <b>you</b> listed, never after part of the reply is on screen, for any model a reply starts on (that model, then your main model, then the rest of the list), and the model you picked comes back as soon as it answers well.</td></tr>
</table>

<a id="privacy"></a>
## 🔒 Privacy

- **KAME never prints, logs or sends a key.** Screens and files carry fingerprints and counts only.
- **No telemetry, no third-party package.** The only call of its own: `/kame-keys add` checks each new Gemini key with one request to Google.
- **It asks Hermes for no special permission** — no tool override, no model override, nothing to grant.
- **What your agent is told (1.9.1.6).** Each message carries one line about KAME: how many keys are free, which models of your list are overloaded, how
  long the last reply took. It goes to your provider with the message (about 100 tokens) and never holds a key. `KAME_NO_AGENT_LINE=1` in the environment
  turns it off; the agent keeps the read-only tool `kame_state`, which also tells which model answered and which tools it used (the tools' names only,
  kept in memory).
- Its local logs (`refusals.jsonl`, `calls.jsonl`) hold provider refusals and timings with keys redacted, and each can be switched off.

<a id="faq"></a>
## ❓ FAQ

<details>
<summary><b>Is it free?</b></summary>

Yes, completely: MIT license, no account, no telemetry, nothing to upsell. You keep paying only your provider, as before — and it works on free tiers such as Gemini's.
</details>

<details>
<summary><b>Can you show me a complete setup?</b></summary>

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
</details>

<details>
<summary><b>Does it work with OpenAI, Anthropic, OpenRouter — not just Gemini?</b></summary>

Yes. KAME decides from the refusal — retry timing, rate-limit headers, the shape of the error body — never from who the provider is.

The whole carousel runs inside the call on every API-key wire: chat completions (Gemini, OpenRouter, NVIDIA, DeepSeek, custom OpenAI-compatible endpoints and the rest), the Responses API (`api.openai.com`, xAI) and Anthropic Messages (Anthropic, MiniMax, Kimi coding). Least-loaded key first, waits, continuation of a cut answer (except on the Responses API, as in 1.8.1.8). Anthropic Messages needs a Hermes that offers `create_messages_client`; an older one builds its own Messages client, and KAME still sizes every refusal there.
</details>

<details>
<summary><b>Why does Gemini say <code>RESOURCE_EXHAUSTED</code> on every key at once?</b></summary>

Gemini's quotas are per Google Cloud project, and a bare `429 RESOURCE_EXHAUSTED` with no `quotaId` and no `retryDelay` often arrives on many keys at the same moment and clears on all of them together — which points at a busy model rather than at your quota. KAME asks your next key at once and rests the refused one for 30 seconds (up to 64 while it keeps refusing), instead of benching it for the day; an answer clears it.
</details>

<details>
<summary><b>A key was rested for an hour. Is that a bug?</b></summary>

Only a confirmed daily quota or an empty balance rests a key that long. A daily label alone buys a 5-minute re-probe; the hour applies once the whole pool has gone 20 minutes without a single answer. Nothing is ever held longer than `max_hold_seconds`.
</details>

<details>
<summary><b>Does KAME send extra requests to make replies faster?</b></summary>

While a reply keeps you waiting, and on free keys sometimes with the reply itself. A reply silent for about twice its model's usual first word is also asked on your next model (another key of the same model when no other can answer), and on a third if it is still silent. On keys whose provider stated a free daily limit the extra request may leave earlier, to the model or key expected to answer sooner, and only while the day has requests to spare; when your model is sometimes very late (one reply in ten), one or two leave together with the reply. A reply that thinks and then goes quiet is asked at most twice more (another key, or the same key when it is your only one, then your next model). An answer that goes silent half-way costs one continuation. The first that works wins and the others are cut. A subscription login (Anthropic, ChatGPT) is never asked twice. Every reply has a ceiling of extra requests; turn them off with `hedging_disabled`.
</details>

<details>
<summary><b>Do I need to restart Hermes?</b></summary>

Once, after installing. After that every setting — panel, `/kame set` or a `KAME_*` variable — applies on the next call.
</details>

<details>
<summary><b>I only have one key. Does KAME help?</b></summary>

Yes: the right wait for each error, stream continuation, the live countdown and the one-hour ceiling all apply. A reply that says nothing or stops mid-thought is asked again on the same key (your next model first), a 503 moves the reply to your next model at once, and an answer that goes silent half-way is continued.
</details>

<details>
<summary><b>How do I know it is actually running?</b></summary>

`/kame` and the panel header show a 12-character build fingerprint computed from the files on disk. If a part of the plugin is missing, the panel says so in the loudest line on the page.
</details>

<details>
<summary><b>How is KAME different from LiteLLM or another gateway?</b></summary>

A gateway is a server you run in front of your clients. KAME is a plugin inside the agent: nothing else to start, and it knows the model you picked, your fallback list and the reply already on screen — so it can ask a second model only when the first is late. We found no gateway that does that (searched December 2026; some ask several models at once from the start). Gateways are ahead on cost tracking and on serving any client. The full comparison is under [More details](#gateways).
</details>

---

## 📚 More details

Optional reading — everything above is all you need. Click a line to open it.

<a id="fast"></a>
<details>
<summary><b>🏎️ How fast? Measured live</b></summary>

On the author's own Gemini free-tier keys (four models of one provider, several keys), November 2026:

| Situation | What happens |
|---|---|
| Your **two best models overloaded** (503) | the next model answers: first sign of work **2.7 s** median, none over 20 s (10 live replies) |
| A 503 storm, **Hermes alone** | no answer in 200 s; **with KAME, 14–20 s** |
| A model **stops mid-thought** | asked again on another key once it is quiet past its own limit (8–20 s), then on your next model or provider |
| An answer **goes silent half-way** | continued after 45 s, where it could sit for minutes before |
| A key **out of quota** | the next key or model at once; the spent key still works on your other models |

<sub>Live numbers from the author's install; the rows without a number are rules, each tested in the plugin's suite. See <a href="VALIDATION.md">validation and limits</a>.</sub>

</details>

<a id="gateways"></a>
<details>
<summary><b>🧭 KAME and the big gateways</b></summary>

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

</details>

<a id="errors"></a>
<details>
<summary><b>🧠 How KAME reads every error</b></summary>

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
| **An answer cut mid-stream** | continued on another key and joined back into one reply |
| **Anything it cannot size** | left to Hermes' own classifier, unchanged |

</details>

<a id="settings"></a>
<details>
<summary><b>⚙️ Settings</b></summary>

Nothing needs changing. Every setting is in Desktop **Settings ▸ Plugins ▸ KAME API Rotation**, in `/kame set`, and as an environment variable. When the same setting is set in more than one place, the environment variable wins.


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

</details>

<a id="commands"></a>
<details>
<summary><b>💬 Commands</b></summary>

| Command | What it answers |
|---|---|
| `/kame` | Pool health, this process's counters, what is resting and until when, and the build fingerprint |
| `/kame doctor` | Is it rotating correctly? Every kind of refusal beside the rest it got, and anything only a person can fix |
| `/kame get` · `/kame set <key> <value>` · `/kame reset <key>` | Read and change settings, live |
| `/kame events` | The latest rotations, rests and cut streams |
| `/kame-quota` | The quota picture per key and per model |
| `/kame-keys` | Add and inspect pooled keys in bulk; `split` gives each key of a comma list its own pool entry |

</details>

<a id="verified"></a>
<details>
<summary><b>✅ Verified — tests and live checks</b></summary>

**1.9.0.4** (2026-11-19), see the [changelog](CHANGELOG.md):

| Check | Result |
|---|---|
| Plugin suite (1.9.0.4) | **0 failing**, 4,415 passing (two timing tests that are slow only under load passed alone) |
| Live (1.9.0.4) | On a list whose first model thinks for ~22 s: the race asked the model that answers in ~6 s at 6.6 s and a second one at 12.6 s (1.9.0.3 asked a model that had not answered in ten days at 31 s); a model that keeps failing was left out; first-word times seeded from the call log and kept across Reset pool; Stop, Reset pool, Gemini and NVIDIA replies, chat titles; KAME's idle threads at 1.6% of one core; four Hermes profiles |

**1.9.0.3** (2026-11-18):

| Check | Result |
|---|---|
| Plugin suite (1.9.0.3) | **0 failing**, 4,371 passing (one timing test that is slow only under load passed alone) |
| Live (1.9.0.3) | Stop and Reset pool through the gateway; Gemini and NVIDIA replies; a request the provider refused (HTTP 410) shows the provider's own text in its row; transcription moved to the next Gemini model of the list when every key of the voice model was resting; chat titles made; KAME's idle threads at 1.3% of one core; four Hermes profiles, the daily live check in each |

**1.9.0.2** (2026-11-16):

| Check | Result |
|---|---|
| Plugin suite (1.9.0.2) | **0 failing**, 4,315 passing (one timing test that is slow only under load passed three times alone) |
| Live (1.9.0.2) | Stop through the gateway ends the rotation; Reset pool clears Hermes' own marks; a reply with the best model failing started on the healthy model while the model due a second look was asked beside it from the first instant; Gemini and NVIDIA keys checked; four Hermes profiles, the daily live check in each |

**1.9.0.1** (2026-11-14):

| Check | Result |
|---|---|
| Plugin suite | **0 failing**, 4,225 passing, including a matrix of user situations (a list with a second provider, one key, no list, "Never switch"; a reply that is silent, that stops mid-thought, that stops mid-answer, that meets a 503) |
| Host gates | `host_prose` ok; `host_assumptions` ok; `host_corpus` on the installed Hermes: only the verdicts KAME changes on purpose; Hermes' own provider and credential suites on v0.23.0 answer the same with KAME's client |
| Fault injection | 5,000 calls with random refusals, cuts and timeouts (`tools/chaos.py`), 150 raced replies in seven kinds of setup (`tools/race_chaos.py`): 0 defects; with the mid-thought hand-over removed it reports the reply left waiting |
| Live, a failing provider | 2026-11-14 11:18-11:31: one model timing out on every key, one answering 503, two out of their daily quota on most keys; every reply sent through the gateway was answered, each on the first model that could |
| Installed | four Hermes profiles, the daily live check 13 of 13 in each |

<details>
<summary><b>Earlier versions (click to open)</b></summary>

**1.9.0.0** (2026-11-14), see the [changelog](CHANGELOG.md):

| Check | Result |
|---|---|
| Plugin suite | **0 failing**, 4,143 passing |
| Host gates | `host_prose` ok; `host_assumptions` ok; `host_corpus` on the installed Hermes: only the verdicts KAME changes on purpose; Hermes' own provider and credential suites on v0.23.0 answer the same with KAME's client |
| Fault injection | 5,000 calls with random refusals, cuts and timeouts (`tools/chaos.py`) and 150 raced replies whose winner thinks and then hangs (`tools/race_chaos.py`): 0 defects |
| Live, thoughts | reasoning on screen 0.4 s after the request, before any text; a reply forced to look quiet after 0.5 s asked both rescues and answered, with no refused follow-up request |
| Live, a model left out | after an outage had left the fastest model out, the next replies looked at it again and started on it (1.8.4.2 had sent every reply to the slowest model, 10 to 19 s to a first sign) |
| Live, a slow provider | 2026-11-14 02:33-02:41, every Gemini model of the list slow at once (first sign 51 to 104 s, 503s): the replies answered, each on the model that spoke first; no rotation is faster than the fastest model of the list |
| Installed | four Hermes profiles, the daily live check passing in each (13 of 13), real replies through the gateway |

**1.8.4.2** (2026-11-11), see the [changelog](CHANGELOG.md):

| Check | Result |
|---|---|
| Plugin suite | **0 failing**, 4,034 passing |
| Host gates | `host_prose` ok; `host_assumptions` ok; `host_corpus` on the installed Hermes: 200 of 200 alone, 196 of 200 with KAME (the verdicts KAME changes on purpose); Hermes' own provider and credential suites on the installed Hermes and on v0.23.1 answer the same with KAME's client (56 clients built) |
| Live, main model failing | first reply after a restart: first text in 2.9 s on the next model, with no wait for a key, while the main model was asked beside it (1.8.4.1: about 20 s waiting on it first) |
| Live voice | a spoken Portuguese question transcribed word for word (18 of 18) on the Gemini keys; a voice turn through the gateway: first token in 7.6 s, 3.0 s of it the model |
| Fault injection | random refusals, cuts and timeouts (`tools/chaos.py`) and 150 raced replies (`tools/race_chaos.py`): 0 defects |
| Installed | four Hermes profiles, the daily live check passing in each |

**1.8.4.1** (2026-11-10):

| Check | Result |
|---|---|
| Plugin suite | **0 failing**, 3,910 passing, 4 expected failures |
| Host gates | `host_prose` ok; `host_assumptions` ok, and it now fails if Hermes adds a safety wording KAME does not know; `host_corpus` on Hermes v0.23.0 and v0.23.1: 200 of 200 alone, 196 of 200 with KAME (the verdicts KAME changes on purpose); Hermes' own provider and credential suites on v0.23.1 answer the same with KAME's client (56 clients built) |
| Live on Hermes v0.23.0 | real replies with real 503s on the main model: answered in 14 to 20 s; Hermes alone gave no answer in 200 s |
| Fault injection | 5,000 calls with random refusals, cuts and timeouts (`tools/chaos.py`) and 300 raced replies, some of them repeating text (`tools/race_chaos.py`): 0 defects |
| Installed | four Hermes profiles, the daily live check passing in each, real replies through the gateway |

**1.8.3.0** (2026-10-29):

| Check | Result |
|---|---|
| Plugin suite | **3,543 passing** in the development tree, 342 skipped, 1 failing that reads the author's own recorded evidence and fails the same way on 1.8.2.9 |
| Host gates | `host_prose` ok; `host_corpus` on a copy of the real Hermes: 200 of 200 alone, 196 of 200 with KAME = the same 4 intentional verdicts as 1.8.2.9, nothing new; `host_assumptions` unchanged |
| Fallback only for the main model | a reply that started on another model never uses the list; a reply Hermes walks down the list keeps its permission (25 checks) |
| Selector stays on the main model | a same-provider fallback answers inside KAME with no hand-over; the page sets the main model back for that conversation only (21 checks, run in node) |
| Request errors | four recorded NVIDIA "unsupported parameter" 400s are handed back after the first key with no rest; a 402 reads as a spent account |
| Logs | rotation checked through the real writers (current + one previous generation, first-word history across both) |

**1.8.2.9** (2026-10-24), see the [changelog](CHANGELOG.md):

| Check | Result |
|---|---|
| Plugin suite | **3,472 passing** in the development tree. Run from this repository, 19 tests fail because they read research data that is not published here (provider answer keys, build contracts); they fail the same way on 1.8.2.8 |
| `hermes plugins doctor` | **pass** for `hermes-kame-api-rotation` and `hermes-kame-bridge` on a stock Hermes |
| Host gates | `host_prose` ok; `host_corpus` on a copy of the real Hermes: 200 of 200 alone, 196 of 200 with KAME = the 4 intentional verdicts only; `host_assumptions` unchanged |
| Installed copy | four Hermes profiles, same build fingerprint, `live_daily` passes; real replies answered with the newest Gemini models busy |
| Idle CPU of the plugin's four heartbeats in one gateway | about 30% → about 6% of one core, measured per thread on the running process |
| Healthy reply speed vs 1.8.2.8 | within noise (alternating runs); the gains are in busy hours, not on a healthy reply |
| Side job budget | a title that made 167 attempts in 12 minutes now stops at 3 requests in 30 s (replayed from the recorded state) |

**1.8.2.8** (2026-10-17), see the [changelog](CHANGELOG.md):

| Check | Result |
|---|---|
| Plugin suite | **3285 passing**, 0 failing (the two load-sensitive gate tests pass alone) |
| The owner's case, end to end | a model answering 503 "overloaded" on two keys hands the call to the next model of the list after those two requests, not after the whole pool; without a list the keys keep rotating one at a time |
| Host assumptions | Hermes still reads the hand-over's `reset_at` as the cooldown and its retry backoff never does (4/4) |
| Expected-decision gate (real recorded traffic) | family agreement 99.76 %, unchanged |
| Live on the author's base profile, real Gemini free-tier keys, 4 fallback models, several keys (2026-10-18) | healthy first model: every reply on it, first word 2–4 s; first model out of quota: handed over in 0.2–0.3 s, reply in 6–7 s, and the next reply after it is back is its own again; first model slow (gemini-3.8-flash 1 m 46 s – 2 m 18 s for one word on every key, the next one 14–47 s): median reply **2.6 s** over 8 messages (7 of 8 at 2.2–2.8 s), was 46–120 s; a 503 "overloaded" storm: handed over in 6.3 s, answered at 8.3 s (1.8.2.7 never moved); no "⚠️ Model fallback" line in any reply |

**1.8.2.7** (2026-10-17):

| Check | Result |
|---|---|
| Plugin suite | **3,196 passing**, 0 failing |
| Provider answer keys | 82 providers, 774 documented error shapes; regression floors in the suite |
| Fallback list, live (Gemini 3.8 → 3.7 → 3.6 → 3.5 → 3, several real keys each) | one spent model: switched in 0.2 s; four spent: all skipped in 0.2 s, the fifth answered; keys back: the first model answered again |
| Dry pool, real refusal timings | first turn 58 → 27 s, hourly re-check 59 → 13 s, every next turn one request |
| Two independent adversarial reviews | every finding fixed and pinned by a test |
| Installed copies | four Hermes profiles, same build fingerprint, `live_daily` 13/13 on each |

**1.8.2.5** (2026-10-12):

| Check | Result |
|---|---|
| Plugin suite | **3,067 passing** (the two load-sensitive gate tests pass alone) |
| Stream race tests | 27, real threads, incl. the Anthropic Messages wire; stable over repeated runs |
| Concurrency stress | 1,080 streamed calls on 12 threads with slow, empty, 429, 503 and cut replies: no internal error, no thread left behind |
| Real keys, Gemini (several keys) | alternating raced / unraced replies: worst first word 7.4 s vs 33.0 s (forced triggers), 16.5 s vs 27.1 s (learned) |
| Real keys, NVIDIA (2 keys) | thinking replies are not raced; no slowdown |
| Installed copies | three Hermes profiles, same build fingerprint, `live_daily` 13/13 on each |

The section below is the 1.8.2.2 certification on a Hermes copy.

1.8.2.2, on a copy of Hermes `56f7986` (main of 2026-10-05). Local fake
providers, except the real-key row. Details in [VALIDATION.md](VALIDATION.md).

| Check | Result |
|---|---|
| `hermes plugins validate` (the two catalog packages) | **pass**, `no core override` and `desktop surface` included |
| Real Hermes turns vs 1.8.1.8, six scenarios × four wires | **every turn answered** on native Gemini, OpenAI chat and Responses, with faster steady turns. On the Anthropic Messages wire this needs `create_messages_client` (#133461 or the optional bridge); with it, every turn is answered |
| Live status | in the Desktop status bar and in the chat (1.9.0.5) |
| Real keys (NVIDIA, 2 keys) | 3 of 3 turns answered. One empty answer was rotated to the next key, and the live line showed on the spinner |
| Plugin suite | **2,851 passing** on Hermes `56f7986`, and on Hermes with each upstream seam applied |
| Host gates (classifier corpus, prose) | **pass**, with the corpus keeping its five documented intentional differences |

### Historical validation (not a new-build certification)

1.8.1.6 was installed in the author's running Hermes 0.21.3 gateway (all
three profiles): real agent turns on Gemini 3.8 and NVIDIA Kimi K3 answered
16 of 16, and a replay of 2,634 recorded refusals through 1.8.1.2 and 1.8.1.6
changed no decision. 1.8.1.2 was validated on the running Hermes gateway with real agent turns on
Gemini 3.8 and NVIDIA Kimi K3 across a real daily-quota wall and reset, with a
separate probe measuring how Gemini's per-minute and per-day limits behave.
Daily-traffic evidence and the 0.21.1 gate belong to earlier builds;
Agent Zero runtime validation remains separate. 1.8.1.3 re-ran every offline
host witness in `tools/` against Hermes 0.21.3, 0.21.4 and 0.21.5 installed
from their release tags; it changes no runtime behaviour, so the live-gateway
evidence above still describes what runs.

</details>

</details>

<a id="new"></a>
<details>
<summary><b>📣 What's new in 1.9.1.7</b></summary>

**1.9.1.7 — It keeps asking when every model is busy and spent:** when every model had answered "overloaded" and every key's day was over, a reply
could wait in silence for up to an hour. It now goes on asking, one key at a time, as a new message would.

**1.9.1.6 — The agent knows its keys:** ask it "how are my keys?" and it answers from KAME itself (a short line with each message and the read-only
tool `kame_state`). KAME reads in the provider's own words whether a limit closes one model, a key's free models or the whole key. With one key or one model a
reply no longer ends on a refusal that another model, or one more try, can answer (a model outside your plan, a busy host behind OpenRouter). A tool call that freezes no longer
holds the reply, a burst sends fewer wasted requests, and KAME writes almost nothing while nobody talks.

**1.9.1.5 — A reply no longer waits on one slow key:** when the provider said your keys have a free daily limit,
a silent reply also asks other models of your list, or other keys, as long as the day has requests to spare; the first
to speak is the answer. Every model gets its speed measured, and an answer cut by an overload goes
on at once. "Save requests" turns this off; paid keys are never used for it.

**1.9.1.4 — Gemini rotated through Hermes' public names only; Events lists only real errors.** API Rotation no
longer touches names Hermes keeps for itself; on Hermes 1.0 or newer Gemini is rotated by the companion
`hermes-kame-provider` (same zip, one command). A yellow Events row opens only when the provider said
something. With Aux selected, the mini menu's Last replies lists the background jobs' answers.

</details>

<a id="new-1913"></a>
<details>
<summary><b>📣 What's new in 1.9.1.3</b></summary>

**1.9.1.3 — the main model leads again only when it is as fast.** After a busy spell, a main model that answers
again but much slower than the model that took over waits behind it for a while instead of slowing every reply. Model
names are saved without `:global` (Google answered 404 to them). The mini menu says a word or two per row, has an
"Events ›" link beside Last replies, and its pulsing ring marks the model really being asked.

**1.9.1.2** carries Agent Zero's mini menu fix under the same number; nothing changes in this port.

**1.9.1.1 — an empty answer moves on, speed remembered, a clearer menu.** A model that answers with nothing is
passed over at once for the next model of your list, and waits behind in that conversation for a while. A model's
speed is remembered for a week, so a fast model is not put behind a slow one after a quiet night. The chip's menu shows
each model with the Overview's live ring and the last replies again, and Speed is one switch: "Save requests (one at a
time)", off by default. Released with Agent Zero 1.9.1.1.

**1.9.1.0 — the main model comes back, a menu that stays open.** After a busy night the main model is asked again
beside your replies, so it comes back as soon as it answers. The chip's menu stays open while the mouse moves, its
"next reply" names the model KAME will really use, every model counts all your keys, and a Hermes window left in the
background no longer shows a false "plugin off" notice. Released with Agent Zero 1.9.1.0.

**1.9.0.9 — one list per role, and a chip beside the message box.** A background task never moves to your chat's
fallback list any more: a task with a model of its own gets its own list in the Fallback tab, a task on auto follows
your chat model. The Fallback tab edits Hermes' own fallback list (the same one `hermes fallback add` edits), a model
can have fallback off, and presets save your setup. A chip beside the message box shows the live dot and opens each
role's chain, the fallback switch and your presets; the model pill shows the chain's length. The overview shows which
model is being called and which just answered. Released with Agent Zero 1.9.0.9.

**1.9.0.8 — one closing row per call.** Two threads ending the same call at once could both write its closing row
in `calls.jsonl`; now one does. Released with Agent Zero 1.9.0.8 so both versions carry one number; the decision
core is 1.9.0.7's.

**1.9.0.7 — your whole list, inside API Rotation, and nothing of Hermes replaced.** From the owner's logs of
2026-11-25 (storms of 503 on every Gemini model, Google's identical-request lock, a day of quota spent): two calls
waited ten minutes and were stopped by hand. Now every refusal leads to one decision, the same in both versions of
KAME, and the reply keeps moving.

- **API Rotation walks your whole list itself**, models of other providers included, inside its own call. Hermes
  never sees a failure, never spends one of its model switches and never shows its "Model fallback" line for a
  reply API Rotation carries. API Rotation no longer changes any part of Hermes (asked by the Hermes catalog
  review): the three pieces 1.9.0.6 put in place are gone.
- **An overloaded model (503) hands the reply to the next model at once.** On the model's first 503, one other
  key of it is asked once, beside the next model: in a storm another key of the same model answered 9 times in
  100, but a lone 503 is often one key's (on 2026-12-06 that key answered in seconds while the next models hung).
  After a second 503 no other key of it is asked. The busy model is asked again after 30 s, 1, 2, 4 and 8
  minutes: beside the reply when it comes before the model answering it, otherwise as the next request the reply
  needs, in its place in your list; when nothing else can answer (your only model too), every 10 s.
- **Google's identical-request lock holds one conversation, on one provider, for 40 s.** Models of other
  providers take the reply at once; no key is rested for it.
- **A day of quota spent moves to the next key at once.** That key rests on that model only, for one hour by
  default, and is then asked again; each model keeps its own daily count.
- **Calls without streaming are walked the same way**, and Hermes' own timer stays as Hermes set it. An answer
  that arrives after it is still used, never asked again.
- **Background jobs keep off the chat's daily quota.** A title runs on its own model and models off your chat's
  quota; it never waits for a busy or spent list. Vision and memory may use your chat's models only while those
  have half of their day left.
- **The panel says what blocks a waiting reply** (the identical-request lock, every model busy, the day spent,
  every key resting), under the Maintenance buttons, and whether Clear pool helps. Clear pool also forgets rests and
  busy marks, never the lock or the day's quota.
- **The live line names the model answering and why it moved there:** overloaded, locked, out of today's quota,
  asked beside the reply, or your main model is slower right now.
- **Voice:** when Hermes has no transcription language set, the language of your last messages is given to it
  (Portuguese, Spanish, English, French, German or Italian, only when clear). Every speech request writes one
  row in `calls.jsonl` with the time to its first audio.
- `calls.jsonl` has one row for every request, the ones asked beside a reply included.

</details>

<a id="new-1906"></a>
<details>
<summary><b>📣 What's new in 1.9.0.6</b></summary>

**1.9.0.6 — a reply is never ended on you.** From the owner's test: Hermes ended a reply after three model
switches and said to try again. Now a reply always comes back, however long it takes, with no setting of yours.

- **No "try again", no give-up.** Hermes ends a reply after a few model switches without an answer; while API
  Rotation carries a reply, Hermes has room to switch to every model of your list (in memory, nothing written to
  your config), API Rotation never spends the last switch, and answers with your other models itself or waits for
  a key - minutes or hours.
- **Your whole list, fast.** A model that refuses most of its keys moves the reply to the next one at once; a race
  whose raced models fail brings in the next model while your main model thinks.
- **Calls without streaming wait too.** Hermes' timer on them is off for calls API Rotation carries; a hung
  connection is still cut quickly, the key rests and the reply keeps waiting.
- **Many chats and sub-agents at once**, each with its own count and its own live line.
- **A refused request tries your other models** before the error reaches Hermes; a model your provider does not
  know (a typo in your list) is named once in `/kame doctor` and the panel.
- **The live line looks alive:** the reply's running time, a pulsing dot, and `✕ no answer - <reason>` for ten
  seconds when a reply ends without an answer. No "Model fallback" warning in the chat when API Rotation
  moves a reply to another model (the status bar says it).
- **A local main model** (Ollama, llama.cpp, LM Studio, a local address) is used for a switch only when it is
  in your list.
- **ⓘ How to install or configure:** the round "i" at the end of the panel's tabs opens a five-step guide.
- Chat titles are made by a free model while the best one is busy; Telegram and Discord post one short line only
  after a minute of waiting.

</details>

<a id="new-1905"></a>
<details>
<summary><b>📣 What's new in 1.9.0.5</b></summary>

**1.9.0.5 — one package, Gemini rotated again, and the chat shows what API Rotation does.** From the owner's test.

- **One package.** `hermes-kame-provider` is no longer needed: API Rotation does its work alone. If you still
  have it, it keeps working, and `/kame` says once that it can be removed (`hermes plugins remove hermes-kame-provider`).
- **Gemini's own client is rotated again**, key by key (Hermes' own Gemini client for each key; nothing re-written).
- **A live sentence where you look.** The status bar chip says what API Rotation is doing right now (a key
  replaced, every key resting with the countdown, another model answering); in the TUI and in messaging apps one
  line in the conversation says the same and is updated in place. A clean reply posts nothing. Turn it off with
  `live_chat_line`.
- **Desktop notice.** If the app's status bar and panel are off, one line tells you where to turn API Rotation on
  (Capabilities -> Plugins).
- **Keys.** Pasted keys are checked (empty items dropped, a key that does not look like the provider's is named, a
  Gemini key the provider rejects is named). `/kame-keys remove-all` (panel button "Remove API Rotation's keys") takes
  API Rotation's keys out of Hermes so the plugin can be uninstalled cleanly.
- **"Everything failing until Reset" is gone.** While every key rests, API Rotation sends the waiting request to
  one resting key after 20 s (then 40, 80, 160, at most every 300 s), so a provider that is already healthy
  answers at once. A refusal that holds the whole account needs a second refusal from another model before it
  holds every model, unless the provider stated a deadline or the account is out of credit.
- **Reset says what it cleared** (keys held, longest hold left, kinds of holds).

**Add your keys, in three lines**

1. Paste all your keys, separated by commas, into the key field of that provider in Hermes settings.
2. Or in any Hermes chat type `/kame-keys add <provider> KEY1,KEY2`.
3. API Rotation checks them. Type `/kame-keys` to see every key and how it is doing.

</details>

<a id="new-1904"></a>
<details>
<summary><b>📣 What's new in 1.9.0.4</b></summary>

**1.9.0.4 — the race asks the model that answers, when it usually answers.** From the owner's test with a thinking
model first in his list.

- **The race picks by record, not by place.** A model of your list that keeps failing is left out of the race
  (it is still looked at again when its retest is due), and the model that usually answers fastest goes first,
  even when it is lower in your list.
- **It joins when that model usually answers.** With a slow thinking model first, the next model used to join at
  three times the slow model's own time (31 s in the owner's test); now it joins at its own usual first word
  (6.6 s in the same list), never later than before.
- **What KAME learns is kept.** Each model's time to first word is kept on disk (last 20, seven days) and read
  after a restart; on the first start it is learned from the plugin's own call log.
- **A raced model that fails is replaced at once** by another key of that model (once per reply), and its key's
  rest is written at the moment it failed.
- **What it costs:** with a first model that usually takes longer than a model below it, most replies send one
  more request, to that faster model of your list; its answer is the reply when it comes first. Saver turns the
  race off.

**1.9.0.3 — the screen says what happened, voice is not lost.** From the first installed days of 1.9.0.2.

- **Every failure row in the panel opens** and shows the provider's own text and the error type. A request the
  provider refused (a model at its end of life, a wrong name) says so: it is the request, not a key.
- **While the model is silent, the status row keeps saying so** every 5 s ("no first word yet"), with the backup
  key or the other model racing it.
- **The Speed line counts only the backup requests your Speed setting allows**, so it no longer reads as "your
  setting is ignored" when the extra requests came from the provider refusing.
- **"API Rotation" on screen** instead of "KAME"; "slow to start" and "overloaded" say what they mean.
- **Voice is not lost when the voice model's keys rest:** transcription tries the Gemini models of your list
  (with "Never switch", only the chosen model), and a failure is written in the log.
- **"Never switch" also keeps Hermes' background requests on your model** (the title fallback after 30 s).
- "stopped before it was sent" instead of "timed out after 0 tries"; the first-word wait help gives the real
  numbers; the README says the wake word is Hermes' own setting.

**1.9.0.2 — Stop stops, Reset works again, the wait is said.** Fixes only, from one installed week of 1.9.0.1.

- **Stop reaches the key rotation:** after Stop, at most the request already on the wire finishes.
- **Reset pool clears Hermes' own marks again**, and when a part of the reset fails it names which one and why.
- **Chat titles are made again**, and one silent key no longer loses the title.
- **A reply starts on the first model of your list that is not failing.** A model due a second look is asked
  beside it from the first instant: if it answers first, the reply is its own and it is trusted again.
- **Voice and transcription share the chat's memory of each key.**
- **The wait is said in the provider's words**, and when every key refused naming no time, the line says so.
- **Every call that ends without an answer leaves one closing row** in `calls.jsonl`.

**1.9.0.1 — a reply is never left waiting when something else could answer.**

- **A reply that stops mid-thought moves on to the next provider** of your Hermes list once the two extra requests
  have had their turn, instead of waiting for the provider's timeout. With no later entry, or "Never switch", it
  keeps waiting as before.
- **One key, or no list, still gets its extra request:** the same key asked again, or another key of the same model.
- **The only key busy is the model busy:** one 503 on your only key sends the reply to the next provider or model
  at once.
- **An answer that starts and then goes silent for 45 s is cut and continued** like a dropped one, nothing
  repeated. `KAME_ANSWER_QUIET_S` sets the limit (`0` turns it off).

**1.9.0.0 — thoughts stay live, a stalled reply is raced again, a busy model is raced at once.**

- **A thinking reply is watched until it shows something; its thoughts keep showing live.** A reply that stops
  mid-thought with nothing shown no longer leaves you on the spinner: KAME asks another key of the same model
  beside it and, later, the next model of your list. The first one to show text or a tool call is the answer. At
  most two extra requests per reply, and one only when a healthy model is quiet past its limit, as when it writes
  a very large tool call in one piece (Gemini); they are counted in "Extra requests", with how many answered
  first. The limit is learned for each model (8 to 20 s, longer for a model that is quiet by nature, never above
  90 s; 20 s before it has learned). `KAME_THOUGHT_QUIET_S` sets one limit for all (`0` turns it off).
- **A model that says it is busy is raced at once.** When your model answers 503 ("high demand", "overloaded"),
  the retry on the next key no longer runs alone for 8 to 12 s: the next model of your list is asked beside it
  from the first instant and the first to answer is shown. One extra request for a reply that met a 503, counted
  in "Extra requests".
- **A model left out is looked at again.** A model of your list left out after failing is a candidate again 10
  minutes later (twice as long after each further failure, at most 2 hours), so one outage no longer keeps your
  fastest model out for days. A best model that keeps failing is asked beside your replies less often (at most
  every 5 minutes), and leads again the moment it answers.
- **A background title on a model that keeps failing or is busy** goes at once to the next healthy model of your
  list on the same provider.
- **Two honest limits.** A reply that stalls after its text has started is not raced: the read timeout (up to
  120 s) ends it and another key continues the cut answer, as before. In six weeks of the owner's log that was
  about four events; the rows now carry what is needed to size a watch for it later. And when a provider refuses
  every model of your list at once, nothing in a one-provider list can answer: KAME keeps asking and shows the
  first that does, and a model of another provider at the end of your list is what answers in that minute.

**1.8.4.2 — a model that keeps failing stops making you wait.**

- **Your best model still leads, unless it keeps failing.** KAME remembers, across restarts, the last outcomes
  of each model. When your main model's latest outcome is a failure and it failed at least twice in its last ten
  tries (seven days), a reply no longer waits on it: it starts on the next model of your list, and your main
  model is asked beside it. If your main model answers first, the reply is its own; if it speaks again while the
  other one answers, the next reply starts on it. While your main model is healthy nothing changes and nothing
  extra is sent. `KAME_NO_REMEMBERED_TROUBLE=1` turns it off.
- **A model refused busy is not handed the same reply again**, and a background job stopped once no longer
  keeps the provider out of background tasks for ten minutes.
- **A background title skips a model that keeps failing**, instead of waiting on it.
- **Listening with your Gemini keys.** Set `stt.provider: kame-gemini` and Hermes transcribes your voice through
  your Gemini keys, rotated like the chat's. Off until you set it.
- **Speech language.** `tts.kame-gemini.language` (for example `pt-BR`) sets the language of the spoken reply.

**1.8.4.1 — a blocked prompt stops at once, one number on the screen.**

- **A prompt no key can answer stops at once.** A provider's safety refusal used to be read as a refused
  key: every key was tried and rested, and two wordings never stopped at all. Now it goes straight back and no
  key is punished. The same for Anthropic's "extra usage is required for long context", which only a shorter
  request can cure.
- **A reply soon after your model was busy does not wait for it to refuse again.** It starts on the next model
  of your list and asks yours beside it; whichever starts answering first is shown, yours included.
- **One number on the screen.** The header, the chip and the sentence give the same count.
- **What KAME did for you, over time.** `Since 12 Oct: 1,240 replies, 96 saved from a provider error.` Kept on
  your machine; it survives a restart and Clear pool.
- **Sent in the last 24 hours**, beside the provider's own daily limit when it states one. Display only.
- **A very short cut answer is no longer repeated** ("Hello Hello world").
- **Subscriptions are never raced.** A backup request goes out only on a plain API key; the rule reads the
  credential's type, never the provider.
- **Speech with your Gemini keys.** Set `tts.provider: kame-gemini` and Hermes speaks through your Gemini
  keys, rotated like the chat's: a refused key rests and the same sentence goes to the next one. Off until you
  set it.

**1.8.3.1 — any model has a way down, one live line, a popover on the chip.**

- **Any model has a ladder.** A reply that starts on model X falls back X, then your main model, then
  the rest of your list. Picking a model by hand no longer switches the help off. Never switch forbids
  every switch; background jobs are never raced and never switch on their own account (a stopped
  important job goes down your list once, as before); and nothing moves once part of the reply is on screen.
- **One live line, the same words in both versions.** Asking, trying another key, a backup key is asking
  too, another model is answering instead, every key is resting (and for how long), the answer is being
  continued, back after a rest.
- **A popover on the chip.** Click the status-bar chip for one sentence with the state colour, your models
  with their rings, the last five replies in plain sentences, and a button to the full page.
- **A busy model is noticed at the first knock** after a busy window, not the second.
- **Host limits, on record.** The circle back and the start probe stay on one provider in the Hermes port
  (Hermes' host owns the move to another); the model selector goes back to the model the reply started on.
  Hermes' own walk is your fallback list only and never goes to your main model, so when you pick a model
  of one provider and your main model is of another, the main model is reached only when KAME answers
  inside; a hand-over to Hermes walks your list. Hermes' own spinner keeps its old words (the Desktop
  erases a line it does not recognise), so the new live line is the one above the message box. The chip
  says "Ready - next reply: <main model>" even in a chat on a model you picked: the page cannot read the
  model of the conversation in view reliably.

**1.8.3.0 — the fallback list belongs to your main model, and the selector stays on it.**

- **Fallback only for your main model.** The list is used only for a reply that started on the model
  in your Hermes configuration. Pick another model for a conversation (or a model that is itself in
  your list) and that reply stays on it: no switching, no racing, no stand-in.
- **The main model stays on the selector.** When the next model of your list is on the same
  provider, KAME answers with it itself (the notice says "X answered for Y") and Hermes never
  switches, so the selector never moves. For a model of another provider Hermes still switches; the
  desktop page then sets your main model back on that conversation's selector when the reply
  ends. It never changes your default model. Hermes keeps its own backoff (60 s, doubling) before
  it returns to the main model by itself, and KAME cannot shorten that.
- **Request errors are not blamed on your keys.** A "400 unsupported parameter" goes back to Hermes
  after the first key and rests nothing; an NVIDIA "402 credits exhausted" rests the key for the long
  window.
- **The logs rotate.** `calls.jsonl` and `refusals.jsonl` keep the current file and one previous one
  instead of going silent at 4 MB / 8 MB.

**1.8.2.9 — back to your best model, a quiet gateway, side jobs on a budget, a rotation page you can read.**

- **Back to your best model.** When the model in use is busy and nothing after it in your fallback
  list is free, KAME goes back up the list, best first, one request at a time, asking a busy model
  again at most every 20 s. The busy best model is also asked *beside* the reply (never delaying
  it): if it answers first, it is shown.
- **No reply behind two silent models.** The wait behind a silent best model plus a silent next
  model is shorter (24 s instead of 34 s, 56 s instead of 79 s in the bench), one more model of
  your list joins at the slow bound, and when nothing else could answer, nothing is cut.
- **Background jobs get a budget.** One title once made 167 attempts in 12 minutes on the best
  model. A title now sends at most 3 requests in 30 s, other side jobs at most 6 requests or 5
  minutes, and a stopped job moves down *your* list through Hermes. Your chat keeps its wait.
- **Where your quota went.** The panel shows how much of each model's requests were side jobs and
  says in words which job you could move to which model of your list. KAME never edits your config.
- **Nothing idle burns your CPU.** The four plugin copies a gateway loads re-parsed `config.yaml`
  every few seconds: about 30% of a core with nothing happening, about 6% now.
- **Speed in plain words.** Saver · 1x, Balanced · up to 1.1x, Faster · up to 1.3x. *Faster*
  replaces *Fastest*, which doubled the requests of every reply and could use up a whole pool.
- **A rotation page you can read.** Three sentences, one ring per model with a segment per key,
  what KAME did, the three controls you reach for, *Wake this model* and *Try this model now*.
- **Works on a stock Hermes.** The fallback list is read with Hermes' own YAML reader, then
  PyYAML; the reviewer-found `import yaml` defect is gone.

A healthy reply is not faster than in 1.8.2.8 (measured: within noise). The gains are in the
bad hours: fewer wasted requests, shorter waits behind silent models, a quieter machine.

**1.8.2.8 — speed first: median reply 2.6 s live on a day the newest Gemini took 2 minutes per word.**

- **A busy provider no longer holds your agent.** Two keys in a row answering "the model is
  overloaded" (or timing out) mean the model is busy, not your keys: the reply falls back to
  the next model of your list at once. Before, a 503 rested each key one second, the "every
  key resting" clock never moved, and the agent waited.
- **Your fallback list is one big pool, best model first.** Every reply starts on your best
  model and uses all of its keys; it goes down the list only when that model is busy, every
  key is resting, or nothing comes back in time — and the next reply starts at the top again.
  A model KAME knows is still busy or resting is passed down without spending a request.
- **Speed first: the next model races a late reply.** Silent past ~3 × its usual first word
  (8 s at least), a reply also asks the next model of your list; the first to answer is
  shown. Your best model sits out only 30 s after losing, so it leads again almost at once.
- **A slow model is passed on too.** A reply with no sign of work by the model's own slow
  bound (learned: 20–45 s, thinking models 25–60 s) falls back to the next model — live, the
  owner's gemini-3.8-flash took two minutes for one word while gemini-3.7-flash took three
  seconds. The last model of your list is always waited for.
- **Automatic by default.** *Fallback*, *Wait for the first token* and *Speed* are choices
  now, not numbers to guess — KAME learns each model's usual first-word time and sizes both
  waits from it. "Set time" is still there for anyone who wants a fixed number.
- **You see who answered.** After each reply the Desktop shows the model that wrote it and
  how long it took — "gemini-3.7-flash answered for gemini-3.8-flash" when a fallback
  model stood in — and the Events tab opens with your last replies.
- **Backups keep racing through an overload** — only keys resting for quota count as
  pressure now, not keys resting a second for a 503.

**1.8.2.7 — every provider learned, your fallback list used by itself, fast when quota runs dry.**

- **82 providers learned from their own documentation**, graded against answer keys written
  by reviewers who never saw the code (774 error shapes). Every provider native to Hermes
  (42) and to Agent Zero (29) is covered, plus the free and free-after-top-up ones
  (OpenRouter, AIHubMix, Groq, Cerebras, NVIDIA, Mistral, Cloudflare, SambaNova, …).
  Decisions read the response, never the provider's name.
- **Your Hermes fallback list works by itself.** Set fallback models with
  `hermes fallback add`; when every key of your model is resting for more than a minute,
  KAME hands the call over at once and Hermes answers with the next model — then comes
  back to your model as soon as its keys return. No list, no switching. Proven live:
  four spent models skipped in 0.2 s, the fifth answered.
- **Fast when quota runs dry.** When keys start refusing for a spent daily quota, KAME asks
  4, then 8, then 16 keys at once instead of one by one: the hourly re-check of a spent
  pool of many keys went from ~59 s to ~13 s on real refusal timings.
- **Honest timeouts.** A timeout says nothing about the key: no punishment, one quick
  rotation, then Hermes decides.
- **A panel anyone can read**, and one that no longer goes blank: four settings on show,
  the rest tuned automatically; your fallback list with each model's keys; how to add keys.

**Since 1.8.2.2 (the catalog version)** — 1.8.2.3 to 1.8.2.6, all included:
backup requests raced to the first word on the chat itself (worst first word 33 s → 7.4 s
on Gemini), pacing learned from real 429s, latency-aware key choice, a Background-jobs tab
so titles and compression no longer bury your conversation, and clear words for every
event.

**1.8.2.2 — the same carousel, with no runtime overrides of Hermes, and
nothing given up for it.** Hermes asks a provider profile for its model client
(`ProviderProfile.create_client`, the documented way to bring a transport), and
the companion package `hermes-kame-provider` answers with a client that rotates
your keys. No Hermes module, class or dict is rebound. The Desktop panel uses
only `@hermes/plugin-sdk`, through its own backend route.

Every rotation, wait, refusal-sizing and continuation decision is 1.8.1.8's.
The Events tab now shows every call and every answer, not only failures.
Multi-key variables sync on the newest Hermes, whose profile-scoped secrets
broke the sync in 1.8.1.9.

**No Hermes change needed.** KAME 1.9.0.5 shows its live line in the status bar and the chat, so it needs nothing
from Hermes beyond its public plugin API. On the Anthropic Messages wire (Anthropic, MiniMax, Kimi coding) Hermes
picks the key of each call; KAME still reads every refusal there and sizes each key's rest.

See [validation and limitations](VALIDATION.md) and [release notes](CHANGELOG.md).

</details>

<a id="history"></a>
<details>
<summary><b>🪪 Version history</b></summary>

In development since early 2026, and every release came from a real log, not from theory. One line per version here; the full notes are in [CHANGELOG.md](CHANGELOG.md). The 1.7.x and 1.8.0.x entries were development candidates, not public releases.


| Version | Focus | What changed |
|---|---|---|
| **1.9.1.7** | It keeps asking when every model is busy and spent | A reply whose models all said "overloaded" and whose keys' day is over goes on asking, one key at a time, instead of waiting up to an hour in silence |
| **1.9.1.6** | The agent knows its keys | A line with each message and the tool `kame_state`; how far a limit reaches read from the provider's words; a frozen tool call gives way after 6 s; fewer wasted copies in a burst; almost no writing at rest |
| **1.9.1.5** | No wait on one slow key | On free keys a silent reply also asks other models or keys while the day can spare it; every model gets its speed measured; an answer cut by an overload goes on at once |
| **1.9.1.4** | Public names only, Events errors (shipped in 1.9.1.5) | Gemini rotated on Hermes 1.0+ by the companion `hermes-kame-provider` through Hermes' public provider functions (no private names, for the plugin catalog); a yellow Events row opens only when the provider said something; Aux in the mini menu lists the background jobs' last replies |
| **1.9.1.3** | The main leads again only when as fast | A main model back from a busy spell but much slower than the model that answered waits behind it for 30 s to 5 min; names saved without `:global`; a shorter mini menu with an Events link; the ring marks the model really asked |
| **1.9.1.2** | Same number as Agent Zero | No change in this port (Agent Zero's mini menu fix). |
| **1.9.1.1** | Empty answers move on, speed remembered | An empty answer goes to the next model at once and that model waits behind in the chat; speed remembered for a week; token counts per request; the menu's live rings and last replies; Speed is one switch, "Save requests" |
| **1.9.1.0** | The main comes back, true menu | After a busy night the main model is asked again beside the reply; the chip's menu stays open while the mouse moves; "next reply" is KAME's own choice; every model counts all its provider's keys; no false "plugin off" notice |
| **1.9.0.9** | One list per role | A background task with its own model has its own list (never your chat's); the main list edited here and in Hermes is one list; fallback off per model; presets; a chip beside the message box; calling and answered shown on the rings; help and common questions |
| **1.9.0.8** | One closing row per call | Two threads ending one call at once write one closing row in `calls.jsonl`; released with Agent Zero 1.9.0.8, so both versions carry one number |
| **1.9.0.7** | Your whole list, inside API Rotation | One decision for every refusal, shared with the Agent Zero version: a 503 hands the reply to the next model at once (on a model's first 503, one other key of it beside) and the busy one is asked again beside it later; a silent reply is asked again, up to three times; Google's identical-request lock holds one conversation on one provider for 40 s while other providers answer; a spent day moves to the next key at once, that key resting on that model only; the whole list, other providers included, is walked inside API Rotation, so Hermes never spends a switch or shows "Model fallback", and no part of Hermes is replaced; background jobs keep off the chat's quota; the panel says what blocks a waiting reply; the live line says why the reply moved; the transcription language from your messages |
| **1.9.0.6** | A reply is never ended on you | No "try again": API Rotation never spends Hermes' last model switch and answers with your other models or waits for a key, as long as it takes; calls without streaming wait too; many chats and sub-agents each with their own count and line; a refused request tries your other models; a mistyped model is named once; the live line shows the running time and a pulsing dot; ⓘ How to install or configure in the panel |
| **1.9.0.5** | One package, Gemini rotated again, the chat shows what happens | `hermes-kame-provider` is no longer needed; Gemini's own client rotated key by key; a live sentence in the status bar chip and one line in the TUI/messaging chat; a Desktop notice when the status bar is off; keys checked on import and `/kame-keys remove-all`; live re-test while every key rests; an account-wide hold needs a second model unless the provider stated a deadline; Reset says what it cleared |
| **1.9.0.4** | The race asks the model that answers, when it usually answers | The race leaves out a model that keeps failing and asks the fastest model of your list first, when it usually answers (not at three times the first model's time); first-word times kept on disk and seeded from the call log; a raced model that fails is replaced by another of its keys at once |
| **1.9.0.3** | The screen says what happened, voice is not lost | Every failure row opens with the provider's own text, and a refused request says it is the request, not a key; the status row speaks every 5 s while the model is silent; the Speed line counts only backup requests; "API Rotation" on screen; transcription moves to the next Gemini model of the list when the voice model's keys rest; "Never switch" keeps Hermes' background title fallback on your model; clearer slow, overloaded and stopped words |
| **1.9.0.2** | Stop stops, Reset works again, the wait is said | Stop ends the key rotation; Reset pool clears Hermes' own marks again and names what failed; chat titles are made again (only on a model KAME may start on, each try bounded by the model's usual time to first word); a reply starts on the first model that is not failing while a model due a second look is asked beside it; voice and transcription share the chat's key memory; the waiting line gives the provider's own return time; one closing row per unanswered call |
| **1.9.0.1** | A reply is never left waiting when something else could answer | A reply that stops mid-thought moves on to the next provider of your list once its extra requests are spent; one key or no list still gets an extra request (the same key again, or another key of the model); the only key busy counts as the model busy; an answer silent for 45 s after its first words is cut and continued (`KAME_ANSWER_QUIET_S`) |
| **1.9.0.0** | Thoughts stay live, a stalled reply is raced again, a busy model is raced at once | A reply that stops mid-thought with nothing shown is asked again on another key and then on the next model of your list, while its thoughts keep showing live (at most two extra requests, asked only when a reply stays quiet past its learned limit, and counted with how many answered first); a model that answers 503 is raced by the next model of your list from the retry's first instant; a model left out after failing is looked at again (10 min, doubling, at most 2 h) and a best model that keeps failing is asked at most every 5 min; a background title on a failing or busy model moves to the next healthy model of your list |
| **1.8.4.2** | A model that keeps failing stops making you wait | A model that keeps failing no longer leads the reply (it is asked beside it and leads again when it answers); a model refused busy is not handed the same reply twice; a background job stopped once no longer benches the provider; listening on your Gemini keys (`stt.provider: kame-gemini`); a speech language setting |
| **1.8.4.1** | A blocked prompt stops at once | A safety refusal or Anthropic's long-context 429 goes straight back instead of walking every key; a subscription is never raced; one key count everywhere on the page; what KAME did over time and the requests of the last 24 hours; speech with your Gemini keys (`kame-gemini`) |
| **1.8.3.1** | Any model has a ladder | A reply that starts on model X falls back X, then your main model, then the rest of the list; the live line has seven states with the same words as Agent Zero; a popover on the status-bar chip; the first busy answer after a busy window reopens it. |
| **1.8.3.0** | Fallback belongs to the main model | The fallback list is used only for a reply that started on your main model; a same-provider next model answers inside KAME so the selector never moves, and the page sets the main model back after a switch to another provider; request-shape 400s are not blamed on keys; NVIDIA 402 reads as a spent account; the two instrument logs rotate instead of going silent. |
| **1.8.2.9** | Best model first again, quiet gateway, side jobs on a budget | The busy best model is asked again, beside the reply; no long wait behind two silent models; titles and other side jobs stop after a few requests and move down your list; the panel shows where your quota went; the idle gateway uses about a fifth of the CPU; speed words with multipliers and *Faster* instead of *Fastest*; a readable rotation page; the fallback list is read on a stock Hermes. |
| **1.8.2.8** | Busy providers, automatic waits, who answered | Two keys "overloaded" or timing out move the reply to your next model at once, and the busy model is left alone for a while; the switch counts your wait, not only the resting time; *Fallback* and *Wait for the first token* are Automatic (learned per model) / Set time / Never-Off; every reply starts on the best model again; a Desktop notice and a *Last replies* list name the model of each reply; backups keep racing through a 503 storm. |
| **1.8.2.7** | Providers, fallback list, dry pools | 82 providers learned from their own docs (774 error shapes, graded by independent answer keys); your Hermes fallback list used by itself after a minute of every key resting, back to your model when its keys return; a dry pool asked 4/8/16 keys at once; honest timeouts; four visible settings, the rest automatic; the panel no longer goes blank. Live-proven on a 5-model Gemini chain. |
| **1.8.2.6** | Events = your conversation | Background jobs (titles, compression, vision) on their own tab, each named; lists scroll in place; a "still waiting" line; plainer words. |
| **1.8.2.5** | Backups for the chat | A streamed reply still silent after twice its model's usual time to first sign of work races a second key (a third after twice that); first to show text, a tool call or reasoning wins, the rest are cut. Triggers learned from `calls.jsonl`, budgeted, off under 429 pressure; a thinking reply is never raced. |
| **1.8.2.4** | 1.8.2.3, working | Backups return at the first useful answer (1.8.2.3 waited for the slow leg); every leg judged on its own key; quota groups match the panel's labels; learned limits can recover; streams timed to first sign; 13 settings declared in the manifest; full suite green again. |
| **1.8.2.3** | The owner's speed pass | Ten integrations: learned pacing, backup requests, latency tiebreak, Secondary Events tab, signature-bound seam check, three-family retry hints, region in pool identity, human-readable settings with a meta-test, string-aware reset, live build line. |
| **1.8.2.2** | Fixes from real use | The Settings form is back on the panel's Settings tab. A setting saved in the panel is in force in every Hermes process. The panel no longer refreshes by itself: one read runs at a time, and a brief backend hiccup keeps the last reading. |
| **1.8.2.1** | Cron bound | Unset, `max_total_wait_seconds` bounds a cron run at 300 s, below Hermes' own cron timeout. Chats keep the unbounded wait, and any value you set wins everywhere, so 0 keeps cron unbounded too. The catalog README marks the optional bridge as unsupported. |
| **1.8.2.0** | Catalog review, full Events | The panel uses only `@hermes/plugin-sdk`, through its own `plugin_api.py` route, and reads the profile you are looking at. Settings moved to Desktop Settings ▸ Plugins. New `max_total_wait_seconds` (off by default) for unattended runs. Every call and every answer is on the Events tab. Refusal records are capped and owner-only, and the quota fields are kept. Multi-key sync works on Hermes' scoped secrets. Optional `hermes-kame-bridge` adds the two unmerged Hermes seams (spinner line #133474, Anthropic Messages rotation #133461). |
| **1.8.1.9** | No runtime overrides | Every rebind of Hermes core removed for catalog rule 9; the carousel now runs inside the client Hermes asks a provider profile for (companion package `hermes-kame-provider`). Same decisions as 1.8.1.8 on real Hermes turns, on every wire (Anthropic Messages and Responses through new provider-profile clients); status line through `notify_turn_status`; comma-joined key variables kept as one pool row per key automatically; two settings retired because Hermes now does their job. |
| **1.8.1.8** | Serial reliability | Independent profile leases and stoppable heartbeats; progress-based continuation, exact stream boundaries and original-request incomplete-tool replay; writer-owned snapshot cache and defensive Desktop formatting. Engine retained, no request racing; catalog update needs renewed review. |
| **1.8.1.7** | Reproducible verification *(local candidate)* | Deterministic Windows clock regressions, paired 1/2/14-key overhead measurement, live-key and isolated Hermes acceptance, byte-exact ZIP verification, and explicit current catalog admission dependency. Existing runtime features retained. |
| **1.8.1.6** | One hour means one hour | `max_hold_seconds` now bounds every hold, the provider's own included: a 24h `Retry-After`, a "try again in 6h" in the message or Codex's reset used to keep a key out that long; it comes back at the ceiling (one hour unless you change it) and is simply held again if the provider still refuses. Lowering the ceiling also applies to holds already running. |
| **1.8.1.5** | The ceiling holds, whatever the clock does *(inside the v1.8.1.6 release)* | No key sits out longer than `max_hold_seconds` any more when the computer's clock steps back (a 30s rest had become two hours), and a longer hold set by another Hermes profile is now actually released at this profile's ceiling instead of only being reported as if it were. A provider number too large to read, a damaged shared pool-health file or `/kame set … nan` no longer end a turn, turn sharing off for good or print a traceback. |
| **1.8.1.4** | Safer with your keys, wiser about errors *(inside the v1.8.1.6 release)* | Hermes' `.env` can no longer be left half-written (a failed write used to lose keys); key backups are owner-only from the first byte. A context-too-long error is no longer mistaken for a rate limit because a token count contains 429; a rate limit is never mistaken for the end of the turn; a flagged prompt is not resent on every key. Anthropic per-model 429s on Hermes 0.21.4+ rest 30s, not an hour, and show in `/kame events`. Same decisions as Agent Zero on 860 of 877 recorded refusal shapes (the rest are documented). |
| **1.8.1.3** | Checked against Hermes 0.21.4 and 0.21.5 *(inside the v1.8.1.6 release)* | No runtime change. Every host witness passes on 0.21.3–0.21.5; four of them were fixed where they mistook a reformatted or reorganised Hermes for a broken one; the gate tests read this run's evidence instead of stale files; CI workflows added. |
| **1.8.1.2** | The provider's number wins again | A wait the provider states in prose or a body field ("try again in 7s", Codex `resets_in_seconds`) is obeyed again instead of a flat 30s; a billing refusal no wait fixes ends the turn once every key said so; same decisions as Agent Zero on all 1,984 recorded refusals. |
| **1.8.1.1** | Reliability patch | Reset reports persistence failures; account holds, per-call timeout, classification and redaction are hardened. |
| **1.8.1.0** | Error evidence | Refusals are sized from provider evidence; Gemini's bare 429 uses a 1–64s ladder, daily labels re-probe, 5xx stays short. |
| **1.8.0.2** | Corrected measurement | An unsized throttle rests 30s, correcting the earlier double-counted 45s estimate. |
| **1.8.0.1** | First live 429 measurement | Added a configurable unsized rest after observing no successful retry below 30s; its 45s default was later corrected. |
| **1.8.0.0** | Bounded, shared health | One-hour maximum hold, shared health across profiles, account-wide limits and timeout rotation. |
| **1.7.0.6** | Scope and timing | Daily inference stays with its account; subscription reset fields and elapsed-time reporting are corrected. |
| **1.7.0.5** | Complete Events labels | Source chips appear for all supported cooldown evidence labels. |
| **1.7.0.4** | Server errors stay short | Repeated 5xx responses no longer climb a cooldown ladder. |
| **1.7.0.3** | Milliseconds are milliseconds | A retry hint ending in `ms` no longer becomes a wait measured in minutes. |
| **1.7.0.2** | Daily-label re-probe | A daily quota label triggers a short re-probe, not an automatic one-hour hold. |
| **1.7.0.1** | Distinct key identities | Multi-key credentials no longer share one health identity. |
| **1.7.0.0** | Rebuilt error reader | Refusal rules were rebuilt against recorded errors and an independent answer key. |
| **1.6.0.4** | Thinking is not an answer | Reasoning tokens no longer suppress rotation after an empty answer. |
| **1.6.0.3** | Honor stated waits | Provider retry hints no longer get multiplied by prior failures. |
| **1.6.0.2** | Evidence precedence | Stronger quota evidence is no longer overridden by weaker or absent signals. |
| **1.6.0.1** | Multi-process status | Desktop and gateway keep separate status sections; invalid-key and model-only refusals are handled distinctly. |
| **1.6.0.0** | Host integration | Pool holds, streamed continuations and the visible panel follow Hermes' real call path. |
| **1.5.0** | Exception evidence | The exception type is read; transport failures rest briefly and Settings avoids a disabled-controls freeze. |
| **1.4.0** | Machine-readable cooldowns | Structured provider fields size waits; Events names their source. |
| **1.3.3** | Rotate on stream drops | An unstitched mid-stream connection loss rotates rather than ending the turn. |
| **1.3.2** | Exhausted-pool handling | A pool of 429s waits instead of crashing; terminal failures reach Events and the UI. |
| **1.3.1** | Gemini stream hotfix | A response body that cannot be read no longer crashes error classification. |
| **1.3.0** | Terminal-error shield | Non-retryable errors stop cleanly; payload inspection opens in the Desktop UI. |
| **1.2.9** | Correct provider names | NVIDIA and other providers are no longer classified under a hard-coded Gemini name. |
| **1.2.8** | Quieter rotation | Status says `rotating…` rather than flickering through key names. |
| **1.2.7** | Empty 429 bodies | A throttle without exception text no longer becomes a zero-second rest. |
| **1.2.6** | Header-based waiting | Modern classification is wired into the dispatch path. |
| **1.2.5** | Outage handling | Adaptive storm timeout, circuit breaker and less blocking between concurrent agents. |
| **1.2.4** | Daily cap fix | Removed the US/Pacific midnight guess that over-held Google keys. |
| **1.2.3** | Stable Settings form | Saving no longer remounts the form under the cursor. |
| **1.2.2** | Pool mirrors config | A removed key stops being retried and a comma-joined row is not sent as one key. |
| **1.2.1** | Gemini stream recovery | SDK-wrapped stream read timeouts rotate instead of ending the turn. |
| **1.2.0** | Readable Settings | Three labelled shelves distinguish core rotation from optional extras. |
| **1.1.3** | Avoid needless benching | The only healthy key is not benched by a rest that buys nothing. |
| **1.1.2** | Provider refusal during continuation | Gemini continuation adapts instead of handing back a turn it cannot accept. |
| **1.1.1** | Whole answers | Stream stitching and a usable panel with real switches and fields. |
| **1.1.0** | Desktop panel | `/kame` gains a panel; merged Gemini tool calls are repaired. |
| **1.0.10** | Visible status | KAME formats its status in the shape Hermes actually displays. |
| **1.0.9** | Host ownership | Several stopped/frozen-turn symptoms are traced to their host causes. |
| **1.0.8** | Trust the connection | The stream watchdog that harmed rewind/edit/resend is removed. |
| **1.0.2** | Stable baseline | Storm-log collapse, quota-period ordering and regression coverage. |
| **1.0.1** | Wait for recovery | Removed a ten-minute cap on a fully resting pool. |
| **1.0.0** | First carousel | A failed call moves to another key rather than ending the turn. |
| **0.2.4–0.2.6** | End-to-end harness | Early rotation and integration tests. |
| **0.1.0** | Per-key backoff | Different keys and refusal types get independent rests. |
| **0.0.4** | Model isolation | Health is tracked separately for each model. |
| **0.0.3** | Provider-agnostic rules | Decisions come from the refusal, not a provider allowlist. |
| **0.0.1** | Initial port | First Hermes integration of KAME's key rotation. |

</details>

---

<a id="agent-zero"></a>
## 🐢 Also for Agent Zero

The same engine, ported to [Agent Zero](https://github.com/agent0ai/agent-zero): **[kame-api-rotation-for-agent-zero](https://github.com/Kame696/kame-api-rotation-for-agent-zero)**.

## 🐢 Author

KAME API Rotation is designed and built by **KAME** — [github.com/Kame696](https://github.com/Kame696). Free, MIT, built against real quotas: no company, no telemetry, nothing to upsell.

Want to talk? I am on **Discord: [`kame055856`](https://discord.com/users/92623334981775360)**. A question, a bug or an idea: all welcome.

If it saved you a run, a ⭐ on [the repository](https://github.com/Kame696/kame-api-rotation-for-hermes) costs nothing and helps other people find it. The panel has the same button under **Settings ▸ Made by KAME**.

## 📜 License

MIT — see [LICENSE](LICENSE). Bugs and ideas: [issues](https://github.com/Kame696/kame-api-rotation-for-hermes/issues).

<div align="center">

🐢⚡ **KAME** — *because round-robin was never enough*

</div>

<div align="center">

<img src="assets/kame-cover.png" alt="KAME: API key rotation for Hermes Agent" width="240" />

</div>
