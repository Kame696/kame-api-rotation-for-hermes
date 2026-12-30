https://github.com/user-attachments/assets/fd736a49-9322-49b0-97fa-85cb95af3cbd

<div align="center">

# 🐢⚡ KAME: free API key rotation for Hermes Agent

### A key hits its limit? Another answers. A model is slow? Another is asked too.

[![Version](https://img.shields.io/badge/version-1.9.1.9-blue.svg)](CHANGELOG.md)
[![Hermes](https://img.shields.io/badge/Hermes-0.21.6+-purple.svg)](HISTORY.md#verified)
[![Hermes catalog](https://img.shields.io/badge/Hermes_catalog-listed-brightgreen.svg)](https://github.com/NousResearch/hermes-agent/blob/main/plugin-catalog/hermes-kame-api-rotation.yaml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**[⚡ Install](#install-fast) · [🔬 How it works](#how) · [🖥️ Screens](#screens) · [❓ Questions](#faq) · [📚 Details](DETAILS.md)**

</div>

An API key has a limit. When you reach it, or when the model is overloaded, your agent waits or stops with an error.

**KAME keeps it going.** Give it several keys and models, and it changes between them by itself. It is free, runs inside Hermes and works with any provider: Gemini, OpenRouter, OpenAI, Anthropic, NVIDIA, DeepSeek and the rest.

<a id="install-fast"></a>
## ⚡ Install in 3 steps

1. **Install.** In the Hermes app: **Hermes Market → Plugins → API Rotation → Install**. In older versions the menu is called **Capabilities**.
2. **Add your keys.** In Hermes settings, open your provider's key field and paste all your keys, separated by commas: `key1,key2,key3`.
3. **Restart Hermes** once and type `/kame`. It shows which keys are ready.

<details>
<summary><b>Prefer the terminal?</b></summary>

```bash
hermes plugins install Kame696/kame-api-rotation-for-hermes/hermes-kame-api-rotation
hermes plugins enable hermes-kame-api-rotation
```

The keys go in `~/.hermes/.env`: `GOOGLE_API_KEY=key1,key2,key3`.

Still on Hermes 1.0 and using Gemini? Update Hermes, or add [the small companion](DETAILS.md#install).
</details>

**Then add a second model.** On the **API Rotation** page (left menu), tab **Fallback models**. When your model is slow, busy or out of quota, the next one on your list answers.

<a id="how"></a>
## 🔬 How it works

<p align="center"><img src="https://raw.githubusercontent.com/Kame696/kame-api-rotation/main/assets/kame-flow.png" alt="How a request goes and comes back. Your agent asks and KAME picks the healthiest key. If it answers in time, you get the reply. If the model is slow, another one is asked too and the first to answer wins. If the key is at its limit, it rests as long as the provider asks and the next key is picked. If the model is busy, the next one on your list is asked." width="640" /></p>

Your own model is the first choice. When it is busy or slow another one takes its place, and it comes back when it answers well again. KAME only uses models you put on your list.

**Want a small model only as the last resort?** Mark it with **R** (Reserve) in your list: it answers only when the others all have a problem at that moment: they refused, or stay silent past 5 seconds. While that lasts it starts each reply at once, and one of the others is tested beside it, to go back as soon as it answers.

**Signed in with an account (ChatGPT/Codex, Copilot, Anthropic)?** It answers alone and is never left for being slow. If it reaches its limit, your list goes on with the task.

<a id="why"></a>
## 🆚 How is it different from plain rotation?

<p align="center"><img src="https://raw.githubusercontent.com/Kame696/kame-api-rotation/main/assets/kame-compare-2.png" alt="Plain rotation just swaps keys. KAME learns from the errors. No rotation, plain round-robin and KAME, side by side. A key hits its limit: a healthy key answers and the other rests. One model ran out: same key, next model. The model is slow: KAME asks another too and the first wins. Every key is at its limit: it waits for the first one back. It learns each model's pace, its requests a day, and which model fails." width="640" /></p>

**Hermes alone** already changes keys and then goes down your fallback list. But when a model is slow you wait, when one model runs out it rests the whole key (except on Anthropic), and when your list is over you get an error.

**Tested on a bad evening.** Every free key had used up its quota for the day, and Google refused 88 of 103 requests. All 11 replies still came, in 16 seconds on average. [See every test](HISTORY.md#verified).

<sub>Hermes 1.1.0 read at its source, 2026-12-24. The ten projects in the picture: their pages and a code search, 2026-12-24. "None" is what that found, not a proof that none exists.</sub>

<a id="screens"></a>
## 🖥️ What you see

**One click on the status bar:** your models in order, the keys that are free, and how fast the last replies were.

<p align="center"><img src="assets/panel-menu.png" alt="KAME's small menu in the status bar: models, free keys, fallback switch, presets and the last replies" width="320" /></p>

**And a full page:** one ring per model, one slice per key. A thin slice is a key at rest.

<p align="center"><img src="https://raw.githubusercontent.com/Kame696/kame-api-rotation/main/assets/hermes-page.png" alt="KAME in Hermes, Overview: one ring per model, one slice per key, in the order the models are asked" width="100%" /></p>

<sub>Sample data. A key never appears on a screen. [Every screen](DETAILS.md#screens).</sub>

<a id="agents"></a>
## 🤖 Your agent knows too

Ask it **"how are my keys?"**. It knows how many are free, which models are busy and which one gave each answer. Ask it **"do I have room for a long task?"** or **"why did that model answer?"** too. It never sees a key and changes nothing.

<a id="faq"></a>
## ❓ Questions

<details>
<summary><b>Is it really free?</b></summary>

Yes. MIT license, no account, no telemetry, nothing to buy. You pay only your provider, if it charges, and free keys such as Gemini's work.
</details>

<details>
<summary><b>Do I need it?</b></summary>

- ✅ You use free keys that hit limits.
- ✅ You have one key that sometimes stalls: it gets a second try.
- ✅ You use several models or providers.
- ➖ You do not need it with one paid key that never hits a limit and no second model.
</details>

<details>
<summary><b>Do more keys always mean more quota?</b></summary>

Only when each key has its own. Gemini counts per Google Cloud project, so two keys of one project share one allowance. It also counts per model, so every model you add brings its own.
</details>

<details>
<summary><b>Which providers work?</b></summary>

Any provider Hermes uses with an API key. KAME reads the error itself, not the provider's name. 76 providers were studied in their own documentation; Google is the one this version was tested on with real keys.
</details>

<details>
<summary><b>Are my keys safe?</b></summary>

Yes. Each key goes only to its own provider. Screens and logs show a short code in its place, never the key. There is no server of KAME's and no telemetry. [Everything it keeps on your disk](DETAILS.md#privacy).
</details>

<details>
<summary><b>Does it send extra requests?</b></summary>

Sometimes: when a reply is late, stops in the middle, or, on free keys with requests to spare today, together with a model that is often very late. The switch **Save requests** turns this off, and the page shows how many were sent.
</details>

<details>
<summary><b>Can you show me a complete setup?</b></summary>

The author's own, on Gemini's free tier, has six models for the chat and two light ones for small tasks. [See the list and the order](DETAILS.md#setup).
</details>

<details>
<summary><b>Why not LiteLLM or another gateway?</b></summary>

A gateway is a server you start and keep running. KAME is a plugin: nothing else to start, and it sees the model you picked, your list and the reply on your screen. Gateways are ahead on cost tracking and on serving any program. [The full comparison](DETAILS.md#gateways).
</details>

<details>
<summary><b>How do I turn it off or remove it?</b></summary>

The first switch in **Settings**, on its page, turns it off. To remove it: `hermes plugins remove hermes-kame-api-rotation`.
</details>

## 📚 Want more?

<a id="install"></a><a id="keys"></a><a id="panel"></a><a id="settings"></a><a id="commands"></a><a id="errors"></a><a id="vs"></a><a id="fast"></a><a id="gateways"></a><a id="privacy"></a><a id="verified"></a><a id="new"></a><a id="history"></a>

- **[Details](DETAILS.md):** [install by hand](DETAILS.md#install) · [settings](DETAILS.md#settings) · [commands](DETAILS.md#commands) · [how each error is read](DETAILS.md#errors) · [privacy](DETAILS.md#privacy)
- **[Tests and versions](HISTORY.md):** [what was tested](HISTORY.md#verified) · [what is new](HISTORY.md#new) · [every version](HISTORY.md#history) · [changelog](CHANGELOG.md)
- **[KAME for Agent Zero](https://github.com/Kame696/kame-api-rotation-for-agent-zero):** the same engine, for the other agent

<div align="center">

⭐ **If KAME saved you a wait, a star helps others find it.**

Made by **[KAME](https://github.com/Kame696)** · Discord [`kame055856`](https://discord.com/users/92623334981775360) · [Report a problem](https://github.com/Kame696/kame-api-rotation-for-hermes/issues) · [MIT license](LICENSE)

</div>
