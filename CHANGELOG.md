# Changelog — KAME API Rotation for Hermes

Versions follow `major.minor.patch.build`; the newest is at the top. The
[version history](HISTORY.md#history) also summarizes earlier Hermes
versions and development candidates; this file gives the full notes for the
current 1.8.1.x public releases.

---

## [1.9.1.9] - 2026-12-30 - The model you pick leads, and the Reserve waits for its turn

Released together with Agent Zero 1.9.1.9.

- **Reserve, corrected.** A model marked **R** is asked only when every other model of your list has a problem now. In 1.9.1.8 (withdrawn the day it came out) an overload from hours before still counted, so the marked model could answer everything. And while all the others stay silent, the marked one starts each reply at once and one of the others is tested beside it, so nothing waits and they lead again as soon as they answer.
- **The others are asked first, in the same reply.** When the first model stays silent, the rest of the list is asked before the marked one. If all refuse, the marked model is asked at once. If most refuse, it waits the time those still open usually take, from 1.5 to 5 seconds. If all stay silent, 5 seconds, or the time the first one usually takes (10 seconds at most); no wait at all when most of them refused or stayed silent in a reply of moments before. A marked model that is silent or refuses too is asked once more, on another key.
- **What a mark buys, and what it costs.** On real keys, beside 1.9.1.7 in the same minutes, Google overloaded, 21 steps against 19: with the small model marked, a step waited 2.7 seconds on average instead of 3.9 (with it unmarked in 1.9.1.7), with 3.8 requests instead of 2.5; the better models answered 5 steps instead of 8. A small sample, taken in one evening. With nothing marked, every decision is the same as in 1.9.1.7.
- **The model you pick in a chat comes first, and your main model is right behind it.** Pick another one, an account you are logged in to included (Anthropic, Codex, Nous...), and the small menu names it as the main, with the main model of your settings as its first fallback; the reply follows the same order. A model that is on none of your lists has your main model and your list behind it; until now its keys were asked one after the other, alone. With another model in the chat no preset is marked as in use: each one offers "Use", and "Use" moves the open chat too.
- **An answer that stops after its first words no longer waits for the same model.** It had to be finished by the model that began it, even when that one was overloaded and the others were free: up to 4 minutes in real use. After 5 seconds another model of your list now goes on from where it stopped.
- **A "per minute" limit that lasts hours is read as the end of that key's day**: another model is asked at once.
- **Voice: slow models no longer hold the places of the quick one.** A sentence could be lost for half a minute behind three silent requests.
- **`/kame` says "active" again.** It said "not installed" since 1.9.0.7, while everything worked. `/kame get` shows the choice made in a setting.
- **The events say what they mean.** The time an answer took read "rested", as if a key were resting; some lines named a model with a `:global` behind it.
- **The first line of the small menu speaks of a busy model only when your reply has to pass over it.** It could say "slow, your next model answers meanwhile" about the last of your list while your main model was answering.
- **Right after Hermes opens, the small menu says what is ready.** It could read "No model can answer right now" with every key ready, and count the keys of a model still marked as overloaded as ready.
- **An account Hermes does not even ask is in the events too.** Hermes skips an account it already knows to be at its limit, or signed out, and starts on your list; the events said nothing of it. Each such message now names the account, why it was passed by, and when it is back.
- **An answer given in place of an account says for which account**, in the events as in the last replies; it named the fallback Hermes had asked.
- **An Anthropic account's wait is the one of the limit that refused.** With its week used up, the end of its 5-hour window could be read instead.
- **Small texts.** The count above a fresh list of events read "in the last just now"; `/kame` called the page in the sidebar by its old name. Asked how it works, the agent said that a key refused for its day waits for the day to turn; it is asked again after an hour.
- Everything 1.9.1.8 brought is here too.

## [1.9.1.8] - 2026-12-29, withdrawn the same day - KAME follows the model of each chat

Released together with Agent Zero 1.9.1.8. Use 1.9.1.9.

- **The menu, its buttons and the agent follow the chat on screen.** With another model picked in a chat, they went on naming the model of the settings. The advice about quota, the voice and the background jobs follow it too.
- **An account (ChatGPT/Codex, Copilot, Anthropic...) leaves its trace.** Its answers and its limits are in the events and in the last replies, and when your list answers in its place KAME says for which account and why.
- **Reserve.** A small **R** beside each model of your list. A marked model answers only when the models without the mark fail or take more than 5 seconds. Nothing is marked at first: the quickest model that is free
  still goes first. A saved preset keeps its marks.
- **Your agent can ask KAME anything, and changes nothing.** Its tool `kame_state` now answers by subject: what is free now, which model wrote each step and why, how much was used today before a long task, how KAME chooses, what
  is set, what changed lately, and what KAME does not know. It reads the record, so it still knows after a restart.
- **Limits of the whole account are read as such**: OpenRouter's budget and capacity policy, NagaAI's paid requests at the same moment, Anthropic's schema compilation.
- **Only one model and many keys?** When that model goes silent, KAME asks it on another free key within 21 seconds and keeps the first answer. Seen on real keys with 1.9.1.7's rules: up to 76 seconds on one silent request with 13 keys free.
- **One chat no longer changes the model of another.** After a fallback, the selector went back in the chat that finished last, even when the reply was of another chat.
- **The number on the model button follows your list.** After a preset with fewer models was picked, the button beside the message box kept the old count.
- **Speaking to Hermes no longer fails on one silent request** (`stt.provider` / `tts.provider: kame-gemini`). A recording went to one key and waited 28 seconds for it, with 13 keys free. Another key or model is now asked
  beside a silent one, and the first answer counts. Measured on real keys: a recording is understood in 2 to 6 seconds, a sentence is spoken in 2 to 3. The two models it starts with are now the quickest measured.
- **Portuguese, English, or both in one sentence**: each word is written in the language it was spoken in.
- **The events say what you did to a list**: "preset Work in use", no longer the name of the step in the code.
- **A list you just saved is used at once.** For up to a second the old one could come back.

## [1.9.1.7] - 2026-12-24 - It keeps asking when every model is busy and spent

Released together with Agent Zero 1.9.1.7.

- **A reply no longer goes silent when every model is busy and every key's day is over.** Google often serves a free key a few times more after calling its day over, so KAME asks such keys again, one at a time, 20 seconds after the refusal and then
  less and less often. But when every model of your list had also answered "overloaded" in the same reply, none was asked again until the first key ended its hour of rest. Seen in real use: 19 minutes without a request, while a new message got its answer
  from the third key. A reply that waits now goes on asking as a new one would.
- **With one key, that silence could last the whole hour.** One "overloaded" after the day was called over was enough. The key is now asked again when its short rest ends (30 seconds by default).
- **The same after Google refuses a request as "identical".** The reply waits the 40 seconds that refusal needs, and goes on.
- **"Back up after 3 min" is said only when a key is back.** The notice of a long wait ended with those words also when KAME was only trying a used-up key again.
- Nothing else changed. The pauses after an "overloaded" are the ones of 1.9.1.6, one used-up key is asked at a time, and it only concerns keys your provider called free.

## [1.9.1.6] - 2026-12-22 - The agent knows its keys; a frozen tool call no longer holds the reply

Released together with Agent Zero 1.9.1.6.

- **On free keys, a reply no longer waits alone on a model that is sometimes very late.** When about one reply in ten of your model comes far later than usual, and your keys still have at least twice the requests a busy
  day needs, one or two more requests leave together with the reply: to another model of your list first, then to another key. The first to answer is shown and the others are cut. It never happens on paid keys or a subscription
  login, or with "Save requests" on, and a small set of keys keeps its day.
- **One install for every provider, Gemini too (Hermes 1.1 or newer).** Hermes 1.0 made Gemini a plugin of its own, and its keys rotated only after a second command. Hermes 1.1.0 lets a plugin carry that part inside, and
  API Rotation does: install it, paste your keys, done. On Hermes 1.0 the small companion `hermes-kame-provider` is still needed; where you have both, nothing changes. Checked on Hermes 1.1.0 (2026-12-23).
- **Gemini keeps rotating when API Rotation is updated while Hermes is open.** Hermes updates plugins by itself once a day and loads the new code at once. Gemini then went back to Hermes' own client, one key and no
  rotation, until a restart. Fixed.
- **Hermes' guess of your next message no longer spends your keys.** Once a chat is under way Hermes may ask the model once more after a reply, to suggest what you may type next. KAME treated that as your chat: in a busy minute one guess took 8 to 12
  requests on the best model, just before you wrote. Now it is a background job, with 3 requests at most. To turn the suggestions off in Hermes: `display.prompt_suggestions: false`.
- **A tool call that begins and freezes no longer holds the reply 45 seconds.** After 6 seconds of silence another request leaves beside it, and the
  first whole call wins.
- **Any provider: KAME knows how far a limit reaches.** A refusal may close one model on a key, or the whole key. KAME now reads it in the
  provider's own words: of 193 documented limits, 164 are read as the provider means them (107 before), 26 say nothing at all, and the other 3 come by
  a route Hermes does not use. When a provider says nothing, a key refused on two models is asked last, never set aside. A key with no money left rests for every
  model, not for one, and what KAME knows of a provider's address now holds on the errors real clients raise.
- **One key or one model is enough again.** Three refusals ended a reply that could still be answered, and a list of models hid it. "This key may not use
  this model" now closes that model only: your other models of the same key are asked (before, the reply ended with "Retrying will not help"). A failure that
  OpenRouter or another gateway passes on from the host behind it ("Provider returned error") is that model being busy, so KAME goes on instead of ending the reply. And when a model writes an answer the provider cannot read (Google's "malformed response", Groq's `failed_generation`), the next model answers, or
  the same one is asked once more.
- **A key's free models and its paid ones are no longer rested together.** OpenRouter and NagaAI give the models whose name ends in `:free` a daily limit
  of their own. When that day was over, KAME also rested the paid models of the key, up to an hour; when the credit was over, also the free ones.
- **More providers read today:** Z.AI (all its plan codes, and its Chinese address), Kimi, Alibaba (every address, its plans' too), MiniMax, Azure, Perplexity,
  GigaChat, Command Code, Aion, NagaAI and the gateways that run new-api. Among them, errors that look like "no money" and are a wait of a minute, and the reverse.
- **A wait the provider states is obeyed again, from every provider.** Since 1.9.0.7 only Google's way of writing it was read: "try again in 20s" (OpenAI, Groq) or a `Retry-After` header (Anthropic, Mistral) became 30 seconds.
- **Two settings do what they say again.** "Ceiling on any hold" is really the longest a key rests, whatever the provider asked for. "Rest after an unsized throttle" may go under 30 seconds: at 0, Gemini's
  bare `RESOURCE_EXHAUSTED` is tried again after 1, 2, 4, 8 seconds. By default it rests 30 (measured: a key asked again sooner answered 0 times in 73). Both had stopped working in 1.9.0.7.
- **The agent knows how KAME is doing.** With each message it gets one short line (keys free, models overloaded, where the last reply's time went), and a
  read-only tool, `kame_state`, has the detail. Ask it "how are my keys?" and it answers from KAME itself instead of searching files. It never sees a key.
  It can also tell which model gave each answer, which model used each tool and which one did the background jobs, from KAME's record and not from the
  model's own idea of its name. That detail is read only when the agent asks for it, so it adds nothing to a message.
  The line adds about 100 tokens to a message; `KAME_NO_AGENT_LINE=1` in the environment turns it off and leaves the tool.
- **Each provider has its colour.** On the Overview and in the mini menu a model's ring is drawn in its provider's colour, with the names beside "Your
  models"; your order stays. A ring in slices has one slice a key; a ring in one piece, marked "shared limit", means the provider said the limit is the
  key's and its models share it. Point at one and the others that share it light up. KAME marks it only after the provider's own words said so, and learns it again after a
  restart. A local model (Ollama, llama.cpp and others) has a colour too, and says "local model" instead of "not used yet".
- **One Hermes that serves several profiles: each reply uses its own profile's list and keys.** KAME read the fallback list, and the key of a list model of
  another provider, from the profile Hermes was started with, so a second profile could be answered by the first one's models and on its key. The voice could do
  the same. With one profile, nothing changes. Found by the review of the Hermes catalog: thank you.
- **Fewer requests wasted in a burst.** Three requests of one model that said nothing yet are enough: the next copy waits three seconds, the time
  a refusal takes to arrive, so an overloaded model no longer takes a request from every key at once.
- **The page no longer says "Ready" while your first reply is awaited.** Hermes names a new chat at its first message, beside the reply. The end of that small job cleared KAME's live line, and for a moment the
  line named the model of the title instead of yours. Now a background job leaves the line of a reply alone, and with no reply on its way it is called a background job.
- **In a busy hour, your model that answers is asked again sooner.** When every model had refused and the reply was held by one silent request to a model that almost never answered, KAME left the
  one that usually does alone for 30 to 120 seconds. Now it is asked again 10 seconds after its last refusal. Nothing changes in a calm hour.
- **A key whose day is over no longer leaves the reply alone on the next one.** When the model you wait for had just refused one key for the day, KAME went on with its next key but
  sent no other request beside it, however many keys were free: a reply once waited 45 seconds so. Now that request has company as any other.
- **A reply no longer waits on silent requests while other models rest.** When every other model of your list was marked busy from an earlier storm, a reply could stay half a minute on one or two
  requests. Now, while everything it asked stays silent, one model more is asked: after 7 seconds with one model out, 14 with two, 21 with three, as long as your free keys have room for the day.
- **After a restart the keys are counted as they are.** KAME remembers on disk which keys are out for the day and kept obeying it, but until a key was refused again the page, `/kame-quota` and the line your
  agent reads said every key was ready. Now they count what KAME really uses, from the moment Hermes opens, before your first message too.
- **The fallback list saves in plain sight.** After a change, "Save" was a white box without its word in the dark theme, and the old order came back for a second or two after you pressed it. Both fixed.
- **The page's first sentences tell a busy moment as it is.** While a model was asked beside another the Overview said "Nothing is ready right now", and with every model overloaded it said it was waiting for a key,
  with the keys free. Now it says which model is asked beside which, or that every model is busy and KAME keeps asking.
- **The model's own name in every sentence of the page.** While a reply was on its way the Overview said "Answering with gemini-3.8-flash:global"; the last part is
  Hermes' own mark and is not shown any more.
- **A key only goes to its own address.** A fallback model whose provider had no address KAME knew was asked at OpenAI's, with that provider's key; a gateway address of your own (`<PROVIDER>_BASE_URL`) was not read;
  and keys of one provider that belong to different addresses were all used at the chat's. Now each key goes only where it belongs, and a model with no known address is not asked. If you only use the main providers with their
  own keys, nothing changes for you.
- **Your keys stay out of every text.** Some providers repeat the key in their error. KAME removed the shapes it knew; now it removes the exact keys it uses, whatever they look like, from its logs, its page and the voice errors. A key pasted
  in the wrong place of `/kame-keys` or of a setting is not repeated or written down, and `remove-all` tells you where the copies of `auth.json` are, so you can delete them.
- **The voice starts in under a second.** KAME waited for a whole sentence of speech before a sound was heard. Now it is played as Google makes it: the first sound came after 0.7 s instead of 3.0 s
  (three sentences, live, 2026-12-23). A sentence cut halfway goes on with the next key.
- **Computer use: a screenshot no longer counts as a book.** KAME measured a picture by its bytes, about fifty times what it takes of a model's memory. After one refusal "too long", every step
  with screenshots looked too long for that model; when it looked so for every model, the reply ended with nothing asked. Now a picture counts as a picture, and a size alone never ends a reply.
- **A model that cannot see pictures is not an overloaded one.** Local servers (llama.cpp, Ollama) say so with an error 500, and KAME asked again for ever. Now the next model answers, or their own
  error comes back at once.
- **A reply no longer waits with nothing left to ask.** When your last free key gave an empty answer while another model had refused the request, or when some keys were bad and the others were not allowed the
  model, KAME waited for ever. Now it asks what can still answer, and when no key can, it ends with the provider's own error.
- **Fallback presets you can see.** They have their own card on the Fallback models tab: each one shows its models in order and says whether it is in use. One click uses all of it, another only its fallbacks and leaves your main model; update,
  rename and delete are on the same row. In the mini menu they are one line that opens with a click, with "+ Create a preset" at its end.
- **The small menu is never cut off** in a low window, and **right after a restart every model shows its keys** (some were an empty ring with a dash).
- **Fallback is on or off.** "Automatic / Set time / Never" and "Fallback after (seconds)" are gone from every screen: a set time had worked as Automatic since 1.9.0.7, and how long to wait is "Wait for the first token". One switch, on the
  list, the same on the Overview and in the mini menu. A configuration that says "never", or a set time of 0, still loads and shows as off.
- **The screens in the order you need them.** Fallback models: your list first, with one switch that says the truth (it stayed green with "Fallback" set to Never, and now turning it on also undoes that), then the presets, then the fine
  settings. Settings: the settings first, one short line each and the rest behind the "i"; the buttons that clear or reset moved to the end, under Maintenance. In a narrow window a row wraps and the model's name stays whole. A model
  your provider does not know is named again above the list. "All settings" and "All events" open the other tab from its top. Keys of two models are no longer added up in one number.
- **What KAME learns while it saves is kept.** A key refused in the very moment KAME wrote its memory to disk was forgotten and asked again.
- **Lighter when nobody talks.** The file the panel reads was written every 5 seconds, all day; at rest it is now written every 45, and still at once when
  something it shows changes. The saved state no longer keeps locks that ended weeks ago (203 of 211 KB on one real installation).

## [1.9.1.5] - 2026-12-20 - A reply no longer waits on one slow key

Released together with Agent Zero 1.9.1.5. 1.9.1.4 was never published on its own: everything under it ships here.

- **A reply no longer waits on one request.** The wait for the first word on a free key is the provider's queue, and it is
  drawn anew for each model and key. When the provider itself said that your keys have a free daily limit, a silent reply
  now also asks other models of your list, or other keys of the same one: whichever request is expected to bring the
  answer sooner than the reply would wait, and worth what it takes from the day. The first to speak is the answer and
  the others are cut. A model that always answers quickly is left alone.
- **The day is made to last.** The less a model's day has left for your next replies, the less KAME sends beside
  this one; with few keys or few models KAME keeps them for the replies to come. Models that share one daily limit at the
  provider are counted as one. A model the provider calls overloaded gets one request, never copies on other keys: in a
  storm they are refused together. Never more than sixteen requests beside a reply, not counting one refused for its quota; paid keys are never used for this. "Save
  requests", or fewer than 3 in "Most parallel requests per call", turns it all off; the panel counts each one as an
  extra request, and each one counts in its key's daily limit, also when it is cut.
- **A key called used up for the day is tried again.** A provider's daily limit does not always close at once. When no key
  is left, or a faster model has none, its keys are asked again one at a time, less and less often, instead of resting an
  hour in silence.
- **Every model of your list gets its speed measured.** One nobody has timed, or one marked busy, is heard to its first
  word when another answers first, so it takes its place or comes back. The reply never waits for it.
- **The day is counted from when it begins.** When a provider says when a key comes back, KAME takes that as the end
  of the day, so a new morning no longer pays for the evening before.
- **The list is asked in a better order.** Your main model first, as always; then the quick models in your own order,
  then the others by how soon they usually answer, then the ones never measured, then the ones that keep failing.
- **An answer cut by an overload goes on at once.** Its model was asked again only after ten seconds, with half an
  answer on the screen.
- **The chat says it when a provider's keys are not rotated.** On Hermes 1.0 or newer Gemini needs the small companion
  `hermes-kame-provider`; without it only `/kame` told. The chat now says it once, with the command to install it.
- A request and its copies are told apart by line breaks before the first tool's description, so a provider that
  refuses identical requests sent too soon does not refuse a copy. The text the model reads does not change.

---

## [1.9.1.4] - 2026-12-17 - Gemini rotated through Hermes' public names only; Events lists only real errors

Not published on its own; it ships in 1.9.1.5.

- **Gemini is rotated without Hermes' private names.** Since Hermes 1.0, Gemini comes as a plugin installed in each
  Hermes home, and API Rotation took its profile through two names Hermes keeps for itself (`_home_layer`,
  `_REGISTRATION_TARGET`), which the plugin catalog does not accept. API Rotation now uses only Hermes' public
  provider functions. Taking a home plugin's profile that way works only from inside Hermes' own scan of that home,
  so that part is back in the small companion plugin `hermes-kame-provider` (version 1.9.1.4), which Hermes loads
  right after Gemini's own plugin and which registers Gemini's profile again with only its client changed, through
  `register_provider`. Both folders come in the same zip. Without the companion, Gemini runs on Hermes' own client
  (one key) and `/kame` names the command that installs it; a companion from 1.9.0.4 or older is told to update.
  Hermes before 1.0 needs nothing new.
- **Events lists only real errors as errors.** Since 1.9.0.3 a yellow row (a key rested, a model was busy) offered
  to open its details even when the provider had said nothing, and opened on "no error". A yellow row opens only
  when the provider gave a reason or a code; a red row always opens; a green one never does.
- **The mini menu's Aux switch shows the background jobs' replies.** With Aux selected, "Last replies" lists the
  last answers of title, compression and other background jobs, each with the job's name, instead of the chat's.
  The chat's replies, speed figures and reply line count only the chat, as before.

---

## [1.9.1.3] - 2026-12-15 - the main model leads again only when it is as fast

Released together with Agent Zero 1.9.1.3.

- **A main model that comes back slow does not take the lead back.** Since 1.9.1.0 the main model, once it answered
  again beside a reply after a busy spell, led the next reply at once, even when it now took several times longer
  than the model that had been answering. Now the answer it gives beside the reply is timed: within twice the other
  model's first word, it leads again at once, as before; slower, the next replies start on the faster model for a
  while (30 s, then 1, 2, 4 and at most 5 minutes) and the main is tried first again after that. Nothing waits for
  this: the times are the ones the request already gave.
  When that window is over and the main leads again, its own first word is timed the same way against the faster
  model's usual one: still twice as slow or more, the window starts again, one step longer, instead of ending (until
  now any answer of the main ended it, so a main back slow led reply after reply at its slow pace).
- **Model names are saved without `:global`.** The add-model suggestions offered `gemini/<model>:global` (KAME's own
  name for a pool), and a list saved that way got "not found" (404) from Google. The suggestions name the model, a
  list saved from the page drops the suffix, and a 404 of such a name says to remove `:global`.
- **The mini menu:** each row says its state in a word or two ("14 ready", "8 of 14", "overloaded") and the whole
  sentence in its hover, so a long state no longer cuts the model's name; "Events ›" beside "Last replies" opens the
  Events tab.
- **"Overloaded" stays "overloaded".** Once its wait was over, a model the provider had called overloaded read "busy
  earlier" in grey while it was still held back; both ports now say "overloaded earlier" in yellow, on the menu's row
  and on the Overview (the page's line still says "Nothing wrong.": a list model may stay so for days).
- **The ring that pulses is the model being asked.** It followed the request sent last, so a model asked beside the
  main lit up while the main kept answering. It now marks every model asked at that moment, and only the one
  answering once a reply started.

---

## [1.9.1.2] - 2026-12-14 - Agent Zero's mini menu says what the Overview says

Released together with Agent Zero 1.9.1.2. No change in this port: the same number in both (Hermes' menu already
showed a model held busy as "busy earlier").

---

## [1.9.1.1] - 2026-12-13 - an empty answer moves on, speed remembered, a clearer menu

Released together with Agent Zero 1.9.1.1.

- **An empty answer goes to the next model at once.** A model that answers with nothing is put after every other
  model of your list for that call, and waits behind in that conversation for 10 minutes (doubling while it repeats,
  up to an hour); an answer of it there ends the wait. Alone, it is still asked on its next key: never a stop.
- **Speed is remembered for a week.** A model that has not answered in the last hours keeps its place by the first
  words it gave this week, so a fast model is not put behind a slow one after a quiet night.
- **Each request's row says what the provider counted:** prompt, cached, thinking and output tokens, and why the
  answer ended, when the provider gives them. Never text, never a key.
- **The mini menu:** every model with the Overview's ring, live (it pulses while it is asked, green when it just
  answered), and "Last replies" again: the time, the model, the model it answered for, first word and total.
- **Speed is one switch:** "Save requests (one at a time)", off by default. Saver / Balanced / Faster are gone:
  Faster did what Balanced does, and Balanced is how API Rotation works. A saved "Faster" loads as the switch off.

---

## [1.9.1.0] - 2026-12-13 - the main model comes back, a menu that stays open, true counts

Released together with Agent Zero 1.9.1.0. Five defects of 1.9.0.9, found in the owner's own Hermes.

- **The main model comes back after a busy spell.** After a night of "model overloaded" answers KAME kept the main
  model off for hours: asking it again beside a reply needed a spare request in the day's budget, and a budget
  learned too low said there was none. The main model is asked again beside the reply on its normal clock (one
  request, the reply never waits for it).
- **The chip's menu stays open while the mouse moves.** Hermes moves the focus to the message box when the mouse
  moves over it, and the menu closed at the first move, before anything could be clicked. The menu now holds the
  focus while it is open.
- **"Next reply" names the model the reply really goes to.** The menu named the first model of the list whose wait
  was over, while KAME still treated it as busy; it now shows KAME's own choice, and a model KAME holds busy says so.
  "Nothing has been asked yet" is said only when nothing was.
- **Every model counts every key of its provider** ("14 of 14 ready", not "11 of 11" when three keys had not been
  used on that model yet).
- **No false "plugin off" notice** after the panel sat in the background: a hidden Hermes window still reads the
  state now and then.
- **The sidebar button says "API Rotation".** The page it opens keeps the full name, Key-Aware Management Engine -
  API Rotation.

## [1.9.0.9] - 2026-12-12 - one list per role, the chip beside the message box, help and the star

Released together with Agent Zero 1.9.0.9. The decision core is 1.9.0.7's, unchanged.

- **One lane per role.** A background task never moves to your chat's fallback list any more. A task with a model of
  its own (Hermes' `auxiliary.<task>` settings) gets its own list in the Fallback tab; a task on auto follows your
  chat model; compression stays on its model. When you put the same model in two lists, the two roles share what is
  known about its keys and take different free keys. A task set back to auto in Hermes drops its own list (Undo
  brings it back).
- **The main list edited here and in Hermes is one list.** The Fallback tab writes Hermes' own `fallback_providers`
  through Hermes' config API; `hermes fallback add / remove` still works and both show the same list. If the list
  changed in Hermes since the page opened, the save is refused and the new list shown.
- **Fallback off per model.** A model with fallback off stays on its own keys (it rotates them and waits for one)
  and never moves to a list.
- **Presets.** Name the current setup (main model, its list and the background lists), use it again, update,
  rename or delete it. Hermes has no model presets of its own, so they live here. Using one sets your main model in
  Hermes (as `/model ... --global` does) and your lists.
- **The lists have their own tab, "Fallback models"**, laid out as Agent Zero's: the fallback settings first, then
  the lists with a switch, Main model | Auxiliary models (Hermes' own name). Settings keeps the other settings.
- **Your model is number 0.** Row 0 of the main list is your main model, with its Fallback on/off switch, and you can
  change it there: it is saved in Hermes the way `/model <model> --provider <provider> --global` saves it. A
  background task's row 0 is its own model (Hermes' auxiliary models), shown there. The rings and lists count the
  same way (0, 1, 2 ...).
- **The chip beside the message box** (where Hermes Desktop offers the slot): the live dot and the preset's name;
  one click opens each role with its chain, the fallback switch and the presets. The model pill shows the chain's
  length (`gemini-4-hydrogen →3`), and a model in Hermes' model menu that has a list shows `fallback →N`.
- **The overview shows which model is being called and which answered**: a thick halo that pulses while a model is
  called, and a still halo with "answered just now" for 20 s after its reply. A Lanes card lists each role's chain.
- **How to install:** one key per Google project (keys of one project share one quota), the lists per role, and the
  common questions from the issues. A small "⭐ Like it? Star it on GitHub" in this page's header (never on Hermes'
  own screens).
- **Runs on Hermes 1.0.0.** The plugin said `requires_hermes <0.27.0`, so Hermes 1.0.0 skipped it; the bound is
  now the next major (`>=0.21.6,<2.0.0`). Gemini is registered through Hermes' plugin home layer, and the page
  brings the few style classes the Desktop no longer ships, so an update of Hermes does not change how it looks.
- **Your keys are counted after a restart.** The header and every row read "0 of 0 keys" or "not used yet" until
  a model was called; they now show the keys Hermes holds for its provider ("14 of 14 keys ready", "14 ready").
- **The chip's menu opens on a new chat's first screen too.** Hermes centres the message box there, and the menu
  opened above the window; it now opens through Hermes' own popover, as Hermes' radio plugin does.
- **A small gear in the menu** opens this page on its first tab, Overview, and the page's heading spells the name
  out: Key-Aware Management Engine - API Rotation.
- Tests: `tests/test_1_9_0_9_lanes.py`, `tests/test_1_9_0_9_ui_lanes.py` (+ `ui_lanes_1909.mjs`),
  `test_1_9_0_9_keys_after_restart.py`, `test_1_9_0_9_title_gear.py`, `ui_mini_menu_1909.mjs`.

## [1.9.0.8] - 2026-12-07 - one closing row per call

Released together with Agent Zero 1.9.0.8, so both versions of KAME carry the same number again. The decision core
is 1.9.0.7's, unchanged.

- **A call that two threads end at once writes one closing row.** `transport._close_row` read `_kame_closed` and
  then set it without a lock, so a walk thread and the caller's thread ending the same call together could both
  write a `record_type: close` row to `calls.jsonl` (a log row only; no reader counts it). The check and the set
  now happen under one lock, and the answered path sets the flag under the same lock.
- Test: `tests/test_1_9_0_8_close_row_once.py` (both threads read the flag before either sets it: 2 rows before
  the fix, 1 after).

## [1.9.0.7] - 2026-12-06 - your whole list, inside API Rotation

From the owner's logs of 2026-11-25 (503 storms on every Gemini model, Google's identical-request lock, a spent
day): two calls waited ten minutes and were stopped by hand. Design: `PLAN_1.9.0.7.md`.

- **One decision for every refusal.** A pure decision core (`core/decide.py`), byte for byte the same in the Agent
  Zero version, turns each refusal into one action and keeps the state those actions need: the daily count per
  Google bucket, a state per model, the identical-request lock per conversation and provider, and key rests.
- **The whole list is walked inside API Rotation's own call**, models of other providers included (their own
  client, built by Hermes' public provider profiles). Hermes never sees a failure, never spends a model switch
  and never posts its fallback notice for a reply API Rotation carries.
- **Nothing of Hermes is replaced** (Hermes catalog review). The switch room, the quiet fallback notice and the
  non-stream guard of 1.9.0.6 are deleted, with the private session reader; the conversation id and the cron
  bound come from Hermes' public `get_session_env` and `current_cron_execution`. A test scans the package for any
  write to a Hermes module or class.
- **A 503 hands the reply to the next model at once.** On a model's first 503, one other key of it is asked once,
  beside the next model: a lone 503 is often not a storm (on 2026-12-06 that key answered in seconds while the next
  models hung). A second 503 means the model is busy: no other key of it is asked until its re-test. The busy model is
  asked again 30, 60, 120, 240 and 480 s after its 503s: beside the reply when it comes before the model answering
  it, otherwise as the next request the reply needs, in its place in your list; when nothing else can answer (your
  only model too), every 10 s. While a reply is silent, a busy model it may ask is re-tested on that 10 s step
  too, not minutes later (on 2026-12-06 a reply sent nothing for 213 s waiting on a busy main's long step).
- **A model that answers is no longer seen as busy.** Its overloaded mark ends when it answers, when a re-test hears
  it, or when you press Clear pool, and stays ended after API Rotation saves its state and after a restart. Before,
  the save brought the old mark back, so after a 503 storm every reply waited on one model and the others in your
  list were never asked. A mark past its re-test no longer keeps a model of your list out of the reply either: after
  a storm, while the main model answered again, the rest of the list stayed marked, and a main model that then said
  nothing held the reply up to 10 minutes. When every model really is busy and the one asked stays silent, the next
  model due for its re-test is asked beside it.
- **A reply that says nothing is asked again, one key included.** When every request of a reply is still silent at
  twice its model's late point (24 s for a model not measured yet), one more request goes out as a new reply's would:
  your next model, on a free key, or the next model due for its re-test. While every request stays silent, up to
  three such requests, each once the newest is silent that long too (with one, a reply on 2026-12-06 sent nothing for
  79 s). On your only key the first goes out at the late point itself (12 s), since nothing else can help, and one
  refused at once there passes its turn to the model after it. Never into the identical-request lock; the silent
  requests are not cut, and the first to answer is shown. Before, a reply on one key waited up to 10 minutes there.
- **The identical-request lock** holds one conversation on one provider until 40 s after its last refused copy;
  other providers take the reply at once, and no key is rested for it.
- **A spent day** moves to the next key at once. That key rests on that model only, for the re-test interval
  (`daily_quota_cooldown_seconds`, 1 h by default), then it is asked again; each model keeps its own daily count.
- **Calls without streaming** are walked the same way, inside the call. Hermes' stale timer is left as Hermes
  set it; an answer that completes after it is returned, and a worker call cut by it hands its paid requests to
  Hermes' retry of the same payload.
- **Background jobs keep off the chat's quota buckets.** Compression stays on its model; a title runs on its own
  model and models off the chat's buckets and never waits for a busy, resting or spent list; vision and memory may
  use the chat's models only while they have half of their learned day left. Hermes' own fallback hop of a title
  onto a chat bucket is stopped before any request.
- **What blocks a waiting reply** is shown in the settings panel for the open chat (the lock, every model busy,
  the day spent, every key resting), with whether Clear pool helps. Clear pool also clears the decision core's
  rests, busy marks, probe backoffs and slow windows, never the lock or the day's count.
- **The live line names the model answering and why it moved:** overloaded, locked (with its time), out of
  today's quota, asked beside the reply, or the main model is slower right now.
- **Voice.** The public `pre_transcription` hook gives Hermes' transcription a language only when Hermes has none
  and the user's last three messages are clearly in one of Portuguese, Spanish, English, French, German or
  Italian. Every `kame-gemini` speech request writes one `calls.jsonl` row with `ms_to_first_audio`.
- **One `calls.jsonl` row per request**, legs, probes and background jobs included, with `role`, `entry`, `conv`,
  `bucket` and `leg_outcome` (additive fields).
- **Your settings still rule the walk:** "Never switch", "Set time" at 0 s or "ignore my fallback list" keeps the
  reply on its own model (a time of 0 used to let the list in); any other set time works as Automatic, since the
  walk learns when a reply is late from each model's own first words; Speed "Saver" opens nothing beside a reply and "Most parallel requests per call" caps the open ones; text on
  the screen and a 503 is asked again on the one-model clock (15 s); a key the provider says is not a key, or a plan
  or country that does not include the service on every key, comes back as the provider's error instead of a wait.
  The backup budget, burst, long-prompt limit and quota-run burst settings are no longer read (kept so an older
  configuration still loads).
- **Speed says what it does and what it spent.** Balanced races a late reply on your next model (another key of the
  same model when no other model can answer); Faster does the same since 1.9.0.7, one decision sets when for both. So
  the buttons read Saver · 1x, Balanced and Faster = Balanced, without the old "up to 1.1x / 1.3x", which promised a
  cap nothing enforces. The line under them counts every request sent beside a reply, this hour and since Hermes
  started, and says how many asked another model of your list. The backup percentile and the two cold times are
  marked "no longer used"; every description in the panel and in `plugin.yaml` says what the code reads; the
  fallback list's footnote says background jobs such as memory or vision may move down it too, while compression
  stays on its own model (it said they never do).
- **`/kame-quota` shows what rotation acts on.** Since 1.8.1.9 its "Benched right now" and "How the requests are
  spread" read stores nothing wrote, so they said "nothing is benched" and "nothing has been handed out yet" while
  the panel showed keys resting and in use. Both now read the rotation's own state, as the panel does: each key that
  is not offered (resting, out for today, refused, out of rotation) with when it comes back, and per key the calls it
  answered and the refusals it took. The help and the footer no longer describe a bench widening that stopped in
  1.8.1.9.
- Deleted with the mechanisms the core replaces: the hedging token bucket and triggers (latency and first-word
  statistics kept), the remembered-trouble retest schedule, the payload pacing, and about half of `transport.py`.

## [1.9.0.6] - 2026-11-23 - a reply is never ended on you

- **The provider is never flooded with one request.** Google now refuses a request sent again too soon ("the QPS
  limit for identical or near-identical request payloads"), on every key and every model at once. API Rotation
  read it as one key's throttle and asked the next key and the next model straight away: in the owner's test one
  reply sent the same request 184 times in two minutes, which kept the limit on, and never answered. Now that
  refusal pauses the reply (2 s, then 4, 8, 16, at most 30 s) and rests no key; and after eight 429s in a row
  the same request is asked at most once a second (every 2 s after sixteen, 4 s after thirty-two). The first lap
  over your keys still goes at once, so a throttled key costs no time. The live line says why it waits.
- **Removing API Rotation's keys never edits your `.env`.** `/kame-keys remove-all` and the panel button take back
  the plugin's own pool rows; when a key variable in `.env` holds a list, the reply says how to keep one key
  (edit the line, or `hermes config set <VAR> <one key>`). 1.9.0.5 cut the list to its first key after copying the
  whole file; the Hermes catalog review asked that a plugin never edit another provider's key line.
- The live chat line reads the session through Hermes' public `bound_session_key` (catalog review).
- **A reply whose model is out of keys for the day moves on.** With Hermes' switches for the answer spent, a model
  whose every key had used its day could hold the reply (waking every half second, asking nobody) while the next
  model of your list could answer. API Rotation now walks your list itself there.
- **A busy model is remembered again.** In a storm of 503s, each reply walked your list from the top again,
  because a model that said busy while racing beside the reply was not remembered. Now it is, and the next
  replies go straight to the model that answers, as in 1.9.0.5. A 429 is still not "busy".
- **No key in the panel's state file.** The pacing readout in `state.json` named each key's window by the key
  itself (since 1.8.2.3); it now shows the key's fingerprint, as everywhere else.
- **A reply no longer ends because Hermes ran out of switches.** Hermes ends a turn after `agent.api_max_retries`
  (default 3) fallback switches without an answer. While API Rotation carries a reply, Hermes now has room to
  switch to every model of your list (one per model, plus one), in memory only, with nothing written to your
  config; a larger value you set yourself stands. API Rotation still counts the switches of each conversation and
  never spends the last one; what it cannot reach it keeps waiting for, with a keep-alive. No setting of yours
  is needed.
- **The list is always walked, fast.** A model that refuses most of its keys in one reply (429 or 503) hands the
  reply to the next model at once: its keys came back one by one and the reply could rotate on it for minutes.
  When a raced model fails on two keys, the next model of the list joins the race while your main model thinks.
  A model asked beside the reply for another look no longer holds a reply whose own model failed. A model that only
  throttled (429) is moved off but never written busy, so the next reply starts on it again.
- **Slow first word and a stalled answer** take a model of the same provider, like a busy one already did.
- **Many chats and sub-agents at once** keep their own switch count and their own line; one chat's wait never
  shows in another.
- **Repeated timeouts** move the reply to the next model, as 1.9.0.5 did; when no model can take it, the keys rest
  a short, growing time and the reply keeps waiting instead of being handed back.
- **A model your provider does not know** (a typo in your list) is said once in `/kame doctor` and the panel, and
  never asked again for six hours or until `config.yaml` changes.
- **Chat titles** are made by a free model of the same provider while the best one is busy, resting or slow.
- **Calls without streaming never give up either.** Hermes' wall-clock timer on a non-streaming call is switched
  off for calls API Rotation carries, and API Rotation applies the same limit to each request itself (doubling
  per attempt for a model that is only slow): a hung connection is cut as fast as before, the key rests, and the
  reply keeps waiting. Nothing ever says "try again".
- **A refused request tries your other models first.** When a model refuses the request itself (gone, too large,
  a bad request), each free model of the same provider in your list is asked once; only when every one refuses
  does Hermes get the first model's own error, so its compression and its own fallback still work.
- **No "Model fallback" warning in the chat** for a switch API Rotation asked for: the status bar, the reply row
  and the panel already say it. A switch for a real provider failure is still announced by Hermes.
- **ⓘ How to install or configure.** A round "i" at the end of the panel's tabs opens a five-step guide: install,
  keys, more models, the panel and the status chip, and the quick controls.
- **The live line looks alive.** It ends with the reply's running time, the Desktop line has a pulsing dot, and a
  reply that ends without an answer shows `✕ no answer - <reason>` for ten seconds instead of staying on its last
  state. Telegram and Discord post one line only after a minute of waiting and end on `✓ KAME: answered after N s`.
- **A local main model is never a switch target.** A reply on a model of your list no longer moves to a main
  model that runs on your machine or network (Ollama, llama.cpp, LM Studio, a local address) unless that model is
  in your list too; such a model has no keys to rotate, and a request it did not expect can make it load another
  model for minutes (reported on the Agent Zero port, issue #1). A reply that starts on it still walks your list.
- Smaller fixes: background jobs never carry a provider's 503 to others, the host's walk permits are per chat,
  the panel's wording.

## [1.9.0.5] - 2026-11-22 - one package, Gemini rotated again, the chat shows what happens (published on GitHub 2026-11-23)

- **One package.** `hermes-kame-provider` is no longer needed; API Rotation does its work alone. A copy still
  installed keeps working and `/kame` says once that it can be removed.
- **Gemini's own client is rotated again**, key by key.
- **A live sentence where you look.** The status bar chip says what API Rotation is doing (a key replaced, every
  key resting with the countdown, another model answering); the TUI and messaging chats get one line in the
  conversation, updated in place. A clean reply posts nothing (`live_chat_line`).
- **Desktop-off notice.** When the app's status bar and panel are off, one line says where to turn them on.
- **Keys are checked** when you add or import them, and **"Remove API Rotation's keys"** (`/kame-keys remove-all`) takes
  them out of Hermes so the plugin can be uninstalled cleanly.
- **Live re-test while every key rests.** After 20 s (then 40, 80, 160, at most every 300 s) the waiting request
  goes to one resting key, so a provider that is healthy again answers at once.
- **An account-wide hold needs a second model** to confirm it, unless the provider stated a deadline or the
  account is out of credit.
- **Reset says what it cleared** (keys held, longest hold left, kinds of holds).

## [1.9.0.4] - 2026-11-19 - the race asks the model that answers, when it usually answers (in development, not released)

Which models race a slow reply, and when, now follow what each model has actually done. Nothing here changes how a
reply starts.

- **A faster model that answers first does not make your model "slow".** When the raced model answers inside your model's own usual time (three times its usual first word, at most half the slow bound), your model gets no slow window and no failure in its record, so the next reply still starts on it; the reply row says "faster".

- **Models that keep failing are not raced.** A model remembered as failing (its retest not yet due) is left out of
  the race, and the whole list is looked at, not only the next two entries: a fast model of your list that sat
  fourth is reached.
- **The fastest known model goes first.** Models with a learned first-word time faster than the main model's come
  first, fastest first; models with nothing learned keep your list order; models learned slower come last.
- **The next model joins when it usually answers**, not when the main model is usually slow: Balanced at its own
  median first word (2 s at least), Faster at half of it (1 s at least), never later than before. The cost is
  said plainly: with a thinking main model most replies send one more request, to a faster model of your list,
  and its answer is the reply when it comes first.
- **A raced model that fails is replaced at once** by another key of the same model (once per model per reply,
  not for a refused request). Its key's verdict is written when it fails, not when the reply ends.
- **First-word times are remembered on disk** (seven days, 20 per model and class), so a restart does not forget
  how fast a model is and a model that rarely answers still has a number. Clear pool forgets them too.
- `KAME_NO_REMEMBERED_TROUBLE=1` keeps 1.9.0.3's choice and timing of the raced models.

---

## [1.9.0.3] - 2026-11-18 - what the screen says, and voice that does not get lost (in development, not released)

Words on the screen, one lost-voice fix, and a few more things the panel could not tell you. Nothing here changes
which key or model answers.

- **Every failure row can be opened.** A request the provider itself refused (for example "404 page not found")
  is now a row that says so, and opening it shows what the provider sent, or says the provider sent no text and
  gives the error type and HTTP status. The rail says it too: a refused request is not a key problem, Hermes decides
  what happens next. Rows that were "an error nothing recognised" now say "click to read it".
- **The status row keeps talking while the model is silent.** From the fifth second with no first word, the row is
  redrawn every five seconds with the seconds so far, the keys ready, and which backup key or other model is asking too.
- **The Speed line compares like with like.** It now counts only backup requests against what Speed allows. Keys
  asked together while they were running dry and other models of your list asked beside a late reply are listed
  apart, as not limited by Speed; re-asks of a reply that stopped mid-thought have their own sentence.
- **"API Rotation" on the screen instead of "KAME"** (chip, panel sentences, the status row, waiting notices,
  settings, slash-command answers, the voice providers' names). Command names, setting keys and log lines keep
  their `kame` names.
- **"Slow" and "busy" say what they mean:** "slow to start (no first word in time)" and "overloaded (the provider
  said so)", each with a hover that explains it.
- **Voice is not lost when the voice model's keys rest.** Listening tries the Gemini models of your list in its order
  before giving up, within the same 30 seconds, never another provider, and only the chosen model under "Never". The
  error names the model; a failed recording leaves a line in the log.
- **The wake word is Hermes', not API Rotation's.** The README now says where to turn it off.
- **A background job stopped before it was sent no longer says "timed out after 0 tries".**
- **The help of "Wait for the first token" now says the real numbers** (30 s, 120 s for thinking models, a second
  more per 2,000 prompt tokens).
- **"Never" keeps background jobs on their model too.** When a background job whose model is left on `auto` in
  Hermes does not answer, Hermes' own fallback used to send it to the next model of its list; with "Never" that hop
  is no longer sent. The job's first request is never stopped.

Record: `PLAN_1.9.0.3.md`.

---

## [1.9.0.2] - 2026-11-16 - Stop stops; Reset works again; the wait is said

Fixes only, from one installed week of 1.9.0.1 read in its own logs. No new setting, no new behaviour.

- **Stop reaches the key rotation.** Hermes stops a request in flight by calling the client's `cancel()`
  from another thread. KAME's clients had none, so after Stop the rotation went on (seen: 282 more
  requests over almost five minutes, against your daily quota). Now Stop, and Hermes' own stops (a
  background review that was replaced, a cache eviction), end it before the next request; at most the
  request already on the wire finishes.
- **Reset pool says what failed.** When a part of the reset fails, the answer names it and the error
  type (for example "Hermes' marks for gemini (TimeoutError)") and the log has the reason, instead of
  "host marks; retry after checking storage access" every time. Everything else is still reset.
- **Reset pool clears Hermes' own marks again.** Since Hermes serves every profile from one gateway, it
  refuses to read a key outside that profile's scope, and the Reset button runs in the background where
  there is none: every press since 2026-10-19 left Hermes' own "exhausted" marks in place. KAME now
  retries that step inside the profile's scope, the same way Hermes' own background chores do. Where the
  plain call already worked, nothing changes.
- **Chat titles are made again.** When your best model kept failing, KAME moved the title to another model
  of your list - but it could pick one that had also been failing and then refuse it there, sending no
  request at all. Hermes read that as a timeout and kept Gemini out of every background job for ten
  minutes, so new chats stayed untitled. The title now goes only to a model it may really start on.
- **One silent key no longer loses the title.** A title may send three requests in 30 seconds, but the first
  one could wait the whole 30 seconds on a key that never answered. Now each try waits three times the
  model's usual time to first word (at least 10 seconds), so a fast model gets another key in time. A slow
  or thinking model, a model KAME has never timed, and the last try keep the whole time, as before.
- **A reply no longer starts on a model that is only due a second look.** When your best model kept
  failing and the next one had failed too, KAME started the reply on that next model as soon as its second
  look was due (10 minutes to 2 hours after its last failure), and a healthy model further down your list
  only joined at the race's slow bound - 14 seconds to a first word that the healthy model gives in two.
  Now the reply starts on the first model of your list that is not failing, and the model due its second
  look is asked beside it from the first instant, next to your best model's own check: if it answers first,
  the reply is its own and it is trusted again; if it stays silent or fails, that counts and its next look
  waits longer. Nobody waits for it.
- **Voice and transcription share the chat's memory of each key.** They used another name for the same
  model, so a key the chat knew was spent for the day was asked again by a voice note, and the other way
  round. Same keys, same quota, one memory now.
- **The wait is said in the provider's words.** When every key is resting on a spent day and the
  provider named when it comes back (Google names the next midnight, US Pacific), the waiting line says
  that time beside KAME's next try. When every key has refused for a minute without naming any time,
  the line says so ("the provider gave no time") instead of only "trying the next key". Nothing waits
  or stops differently.
- **Every call that ends without an answer leaves one closing row** in `calls.jsonl` (`cancelled`,
  `handed_over`, `gave_up` or `raised`), so a stopped call no longer reads like one still running.

## [1.9.0.1] - 2026-11-14 - a reply is never left waiting when something else could answer

**What drove it.** 1.9.0.0 was judged against one setup: one provider, fourteen keys. Run for users unlike that
(a list with a second provider, one key, no list at all, "Never switch") four things still left a reply waiting
for the provider's own timeout although something else could have answered, and one left a visible answer
silent for minutes.

- **A reply that stops mid-thought moves on to the next provider.** After the two extra requests of 1.9.0.0 have
  had their turn (each one could not be asked, ended, is itself late with nothing shown, or showed work and is
  quiet again), the reply is handed to the next free entry of your Hermes list, as a silent reply already was
  at its slow limit. Before, it waited for the provider's own timeout (up to minutes). With no later entry, or with
  "Never switch" on, nothing changes: the reply keeps waiting. A request that is still working is never cut.
- **A second request is always possible.** With one key, the extra request is the same key asked again; with
  several keys and no later model to ask (no list, "Never switch", or the list is only this model), the second
  extra request goes to another key of the same model. Before, a user with one key got no extra request at all
  and a user with no list got one. Never more than two per reply, never on a subscription credential, still
  counted in "Extra requests".
- **The only key busy is the model busy.** A 503 ("overloaded") counted as "the model is busy" only after two
  keys had said it. With one key it is the first: the reply goes to the next provider or model of your list at
  once instead of asking the same key again every second. A 429 is still a key's quota, not a busy model, and
  two keys still need two.
- **An answer that starts and then goes silent is cut and continued.** After the first words (or a tool call),
  an answer from which the provider sends nothing at all for 45 seconds is cut by KAME and continued on another
  key (on the same key when it is the only one), exactly like an answer the provider dropped; what you already
  read stays and nothing is repeated, and a tool call in flight is asked again whole. Two replies in the
  history stayed silent for 300 and 600 seconds after their first words before they were cut. A tool the
  provider runs on its side (a web search, code execution) is never cut while it runs. `KAME_ANSWER_QUIET_S`
  (setting `answer_quiet_s`) sets the limit, `0` turns it off, and a model on your own machine is never cut.
- **Cost.** At most the same two extra requests per reply as 1.9.0.0, now also available to a one-key user; the
  45-second cut costs one continuation request for a reply that was silent for 45 seconds.

---

## [1.9.0.0] - 2026-11-13 - thoughts stay live, a stalled reply is raced again, a busy model is raced at once

Developed as 1.8.4.3: the test file names and the code comments keep that working number, and no 1.8.4.3 was
published.

**What drove it.** Live, 2026-11-12: Google was overloaded, a backup key "answered first" with a reasoning chunk,
every other request was cut, and that stream then sat silent for about 109 seconds before a tool call. The
reply showed only the spinner for two minutes. The race ended at the first sign of work and nothing watched the
winner after it. And a 503 cost more than it had to: the model had said it was busy, and the next model of the
list was still asked only 8 to 12 s into the retry.

- **A thinking reply is watched until it shows something, and its thoughts keep showing live.** The first sign of
  work (reasoning included) still cuts the requests that are silent, but the leg that showed it is only the
  provisional winner: its thoughts go to Hermes as they arrive, exactly as in 1.8.4.2, and it wins at its first
  visible chunk (text or a tool call). If it goes quiet for longer than the limit with nothing shown, a reply
  that stopped mid-thought is asked again on another key of the same model and, if that one is silent too, on
  the next model of your list. The first visible chunk wins; at most two extra requests per reply. A reply that
  does not stall is byte for byte the 1.8.4.2 stream.
- **What a take-over leaves behind, per wire.** The rescue's chunks are kept until it wins, so nothing of the
  quiet leg follows them. On the Messages wire the stored message is the answering leg's alone (a new attempt
  after nothing visible is a restart, not a continuation of a message that never showed anything); on the
  Responses wire only reasoning deltas go out early and the other events come with the first visible one. On
  Chat Completions Hermes has the quiet leg's thoughts so far and then the rescue's: the same message a 120 s
  timeout and a retry gave in 1.8.4.2, about 100 s sooner. One known limit there: signed reasoning details
  (Anthropic through OpenRouter) are merged across the two legs, so the next request can be refused once
  before Hermes' own repair drops them, as after that timeout and retry.
- **The Messages wire works with newer Anthropic SDKs.** An SDK whose accumulator wants `json_bufs` (newer
  than the 0.87.0 Hermes pins) is given one; before, the final message came back empty on such an SDK.
- **The limit is learned for each model.** Three times the p95 of its own quiet gaps, 8 to 20 s; 20 s before it
  has learned; and never shorter than 1.25 times a quiet the model has shown in at least two replies and at
  least one reply in ten (a model that is quiet by nature is not asked twice on every long reply), never above
  90 s. A healthy thinking model shows gaps of about 2 s. `KAME_THOUGHT_QUIET_S` sets one number for every
  model; `0` turns the watch off (1.8.4.2 behaviour).
- **The cost is one extra request when a healthy model is quiet past its limit.** That happens when it writes a
  very large tool call in one piece (Gemini): at most about 3.5 % of tool replies with the limit at 20 s. It
  is counted in "Extra requests", with how many of them answered first. The second rescue no longer waits twice
  the limit for a first rescue that is silent: it opens at that rescue's own late point. A leg that worked and
  lost teaches the speed tracker its real first word, not a censored one.
- **A model that says it is busy is raced at once.** When the model in use answers 503 ("high demand",
  "overloaded") on a key, the retry on the next key no longer runs alone for 8 to 12 s: the next model of your
  list is asked beside it from the first instant, and the first to answer is shown. Where this was measured,
  16 % of replies in two weeks met a 503 before their answer; the two of the last day showed their first sign
  11 and 15 s after the request, where seven of the other eight took 2 to 6 s. Cost: one request on the next
  model for such a reply, counted in "Extra requests"; in those two replies the next model had been asked
  anyway, 8.6 and 10.4 s later, so the request moved rather than added. If the next model answers, the busy one
  is left alone for 30 s (doubling while it repeats), as after two busy keys, and is asked again beside the next
  replies.
- **A model left out is looked at again.** In 1.8.4.2 a model of your list remembered as failing was left out of
  every start, stand-in and title, and nothing ever asked it again: one outage (2026-11-13 12:01) gave your fastest
  model a latest failure, and every reply went to the slowest one (13 to 19 s to a first sign) for as long as that
  failure stayed in the seven-day record. Now a left-out model is a candidate again 10 minutes after its latest
  failure, twice as long after each further failure in a row, at most 2 hours; its answer clears it. The model you
  picked keeps 1.8.4.2's rule: while it keeps failing it is asked beside your reply, never made to lead it.
- **A best model that keeps failing is asked less often.** Outside a busy spell it was asked beside every reply; now
  every 20 s, then 40, 80, 160 s and at most every 5 minutes the longer it keeps failing. Its first answer brings it
  back at once. Inside a 503 storm it is still asked every 20 s.
- **A reply that was working and then fails moves on at once.** If the request that was showing its thoughts
  fails while the extra requests beside it are still silent, those are cut and the next key is asked
  immediately, as in 1.8.4.2; before this fix the reply waited for the silent ones to end on their own. If one
  of them has already shown work, it is kept and becomes the reply.
- **What no rotation can do.** When a provider refuses every model of your list at once (2026-11-13: three
  minutes of 503 on four models of one provider, speech-to-text included), nothing in a one-provider list can
  answer. KAME keeps asking and shows the first that answers; a model of another provider at the end of your
  list is what answers in that minute.
- **Not for background jobs, nor with hedging off.** They keep the 1.8.4.2 behaviour.
- **A background title on a failing or busy model moves in place.** A title (or another cosmetic background job)
  on a model remembered as failing, or busy, goes once to the first model of your list on the same provider that
  is healthy, instead of waiting for the host's walk down the list to time out.
- **Recorded and shown.** Replies watched while they thought carry `ms_longest_quiet` and `rescued` in
  `calls.jsonl`, and `rescues_asked` (1 or 2) when a rescue was asked; the cost readout counts the rescue
  requests and the page says how many re-asked a reply that stopped mid-thought and how many answered first.

## [1.8.4.2] - 2026-11-11 - a model that keeps failing stops making you wait

**What drove it.** The first reply after a pause waited about 20 s, every session: the best model of the list
hangs or answers 503 on almost every request, and KAME forgot that between pauses and restarts.

- **Remembered trouble.** KAME keeps, across restarts and profiles, the last judged outcomes of each model
  (`model-health.json`). A model whose latest outcome is a failure, with at least two failures in its last ten
  within seven days, no longer leads the reply: the reply starts on the next model of your list and the failing
  one is still asked beside it, so it leads again the moment it answers. Only the provider saying busy (or
  making you wait past the race trigger) counts; a 429, a quota, a bad request or a stop does not. Nothing new
  is sent while the best model is healthy. `KAME_NO_REMEMBERED_TROUBLE=1` turns it off.
- **A probe that lost is heard to its end.** The ask beside the reply is no longer cut when the reply speaks; it is
  heard for its first word (or 30 s), so a recovered model is noticed.
- **A model refused busy is not handed the same reply again.** Within one reply, every hand-over now skips the
  models whose race leg was refused busy.
- **A background job stopped on one lane no longer benches the provider.** The second stop of the same job in the
  host's own walk is a plain failure of that lane, so the host stops holding the whole provider out of
  background tasks for ten minutes.
- **A background title skips a model that keeps failing.** A title (or another cosmetic background job) is not
  sent to a model remembered as failing; the host moves it down your list at once instead of waiting on it.
  Compression and other important jobs are still sent.
- **Listening on your Gemini keys.** A speech-to-text provider `kame-gemini` (off unless `stt.provider:
  kame-gemini` is set in Hermes' config) sends the recording to Gemini on the keys you already keep.
- **Speech language.** `tts.kame-gemini.language` (else `tts.language`), empty by default, sets the language of
  the spoken reply.

**Measured on the installed copy (2026-11-11, base profile, real keys).** First reply after a Hermes restart: the
reply started on gemini-3.6-flash with no pool wait and its first text in 2.9 s, while gemini-3.8-flash was asked
beside it, heard, and recorded as failing again (1.8.4.1 waited about 18 s on 3.8 first). A warm voice turn
through the gateway: first token 7.6 s, of which the model took 3.0 s; listening transcribed 18 of 18 words. The
first turn after a restart spent about 17 s inside Hermes before it called the model; KAME's own attempt started
0.55 s after Hermes asked. While 3.8 and 3.7 are both remembered as failing, the chat title is not generated
(the host's walk reaches only 3.7); the reply is not affected.

---

## [1.8.4.1] — 2026-11-10 — a blocked prompt stops at once, one number on the screen

**What drove it.** A full audit of 1.8.3.1: 4,000 fault-injected calls found no crash, and 11,512 real attempts
showed that rate limits are not where replies lose time. The cracks were in what the screen says, and in refusals
no key can fix.

1.8.4.0 was the build that came out of that audit. It was reviewed once more before release and never
shipped on its own: everything it held is here, with what the second review corrected.

- **A prompt no key can answer stops at once.** A provider's safety refusal on a 403 used to be read as a
  refused key: every key was tried and rested, and two wordings never stopped at all. KAME now knows every
  wording Hermes lists, so the refusal goes straight back and no key is punished. The same goes for
  Anthropic's "extra usage is required for long context" 429, which only a shorter request can cure.
- **One number on the screen.** The header, the chip and the sentence now give the same count: the keys of
  the model your next reply goes to. It used to be possible to read "14 of 14" above "8 of 14", or "0 of 56"
  with 14 keys.
- **The empty line tells the truth.** "What KAME did" no longer says "every reply went straight out" before
  any reply, or under a red banner. It says `No replies yet.`, or `Waiting for your keys. Nothing went wrong
  on your side.`, or `Nothing to report: every reply went straight out.`
- **What KAME did for you, over time.** The panel keeps a quiet line: `Since 12 Oct: 1,240 replies, 96 saved
  from a provider error.` The counters stay on your machine and survive a restart and Clear pool.
- **Sent in the last 24 hours.** Each model's detail shows how many requests went out and, when the provider
  stated it, its own daily limit: `Sent in the last 24 hours: 143. The provider's own limit: 20 a day per
  project.` Display only: nothing reads these numbers to pick a key, and there is no "left today" figure,
  because the moment a provider's day ends has not been measured.
- **Quick controls fit on a screen.** One line each, with the rest behind a `Why?` toggle.
- **A very short cut answer is no longer repeated.** "Hello" cut and answered again as "Hello world" showed
  "Hello Hello world". Longer answers were already clean.
- **Subscriptions are never raced.** A backup request is sent only on a plain API key. A credential Hermes
  records as a subscription still answers its own reply, but a second request on it would spend your plan for
  nothing. The rule reads the credential's type, never the provider.
- **A reply soon after your model was busy does not wait for it to refuse again.** It starts on the next model of
  your list and asks yours beside it; whichever starts answering first is shown, yours included.
- **Speech with your Gemini keys.** KAME registers a speech provider, `kame-gemini`. Every sentence goes to
  the healthiest Gemini key; a refused key rests as long as Google said, and the same sentence goes to the next
  one. It never waits for a rested key: with every key resting it fails at once and says when the first is back.
  A short sentence Gemini mistakes for a chat message is asked again as a transcript to read aloud. Off until
  you set `tts.provider: kame-gemini` in the profile's `config.yaml` (see the plugin's README). Hermes' live
  voice mode is OpenAI only, so it cannot use these keys.
- **A stray comma, space or line break around your key no longer breaks it.** `KEY,` and a key pasted
  with a line break are read as the key. A credential that has a separator of its own (`id|secret`,
  `Bearer ...`) is sent whole, as it always was.
- **Checked against Hermes v0.23.0 and v0.23.1**: the host gates on both, Hermes' own provider and credential
  suites with KAME's client on v0.23.1, a live reply on v0.23.0. `host_assumptions` now fails if Hermes adds a
  safety wording KAME does not know.

---

## [1.8.3.1] — 2026-10-30 — the fallback ladder starts on any model, one live line, a popover on the chip

**What drove it.** 1.8.3.0 made the fallback list belong to the main model only: pick another model and
KAME stopped helping. The better rule is that every model has a way down, and that what the screen says
is the same everywhere.

- **Any model has a ladder.** For a reply that starts on model X, KAME's order is X, then your main
  model, then the rest of your fallback list (without X). A model you picked by hand, or one that is itself
  in the list, now falls back as the main model does: a busy or resting model hands over, a slow start
  gets a backup, a model that is silent is raced. Never switch and "no fallback" still forbid every
  switch; background jobs are never raced and never switch on their own account (a stopped important job
  goes down your list once, as before); and nothing moves once part of the reply is on screen.
- **The walk remembers where it started.** When Hermes walks down the list on its own, KAME keeps the model
  the reply started on, so the next step is the right one, and the desktop page puts the selector back on
  that model (not always the main one) when the reply ends.
- **One live line.** The line above the message box says what is happening in seven states, with the same
  words in the Agent Zero version: asking, trying another key, a backup key is asking too, another model
  is answering instead, every key is resting (with the time to the next one), the answer is being
  continued, and "back after 2m 10s".
- **A popover on the status-bar chip.** Click the chip: one sentence with the state colour, the key
  count and speed mode, your models with a ring and a word each (up to six), the last five replies in plain
  sentences ("answered for X (busy) in 3.0s", "waited 40s for a key", "no answer: the provider answered
  503"), and a button to the full page. Hover says one line.
- **A busy model is noticed at the first knock.** The first busy answer after a busy window ended reopens
  it, as in Agent Zero, instead of waiting for a second busy key. Every reply in the half minute after a
  window used to knock once more on a model that was still busy.

- **Review fixes.** A walk Hermes starts never writes a permit for your main model (it never goes there),
  and a reply that starts on the main model never inherits another reply's start for 90 seconds. A hand-over
  to Hermes no longer counts your main model as a place Hermes can go (KAME's own stand-in still uses it).
  "Never" also withholds Hermes' own fallback in the error hook. The selector goes back to the model as you
  wrote it, never a lower-cased guess. A reply that fails and is retried writes one "no answer" row. A
  model's own colon tag (`ollama:llama3:8b`) is no longer read as a region suffix of `ollama:llama3`.

**Known limits (both ports, written on purpose).** For another provider Hermes' host owns the move, so
the circle back and the start probe walk your whole list only inside one provider in the Hermes port; Hermes
keeps its own backoff before it returns to the main model by itself.

---

## [1.8.3.0] — 2026-10-29 — your fallback list belongs to your main model, the model selector stays on it, the logs rotate

**What drove it.** A live test on the author's keys: after a reply a fallback model wrote, the
chat's model selector kept showing the fallback model, and picking a different model by hand did not
stop KAME (and Hermes) from falling back to the rest of the list.

- **Fallback only for your main model.** The fallback list is used only for a reply that started on
  your main model (the model in your Hermes configuration). If you pick another model for a
  conversation, or a model that is itself in your list, that reply uses that model's keys and
  nothing else: no switching, no racing, no stand-in. Background jobs never switch (unchanged).
- **The main model stays on the selector.** When the next model of your list is on the same
  provider, KAME now answers with it itself instead of handing the reply to Hermes, so Hermes
  never switches and the selector never moves. The reply notice still says "X answered for Y". For
  a model of another provider Hermes does the switch, as before; the desktop page then puts your
  main model back on that conversation's selector once the reply ends. It never changes your
  default model.
- **Request errors are not blamed on your keys.** A "400 unsupported parameter" (NVIDIA, OpenAI)
  is the request's fault, not the key's: KAME gives it back to Hermes after the first key and rests
  nothing. An NVIDIA "402 payment required / credits exhausted" is read as a spent account and
  rests the key for the long window instead of twenty seconds.
- **The logs rotate.** `calls.jsonl` and `refusals.jsonl` used to stop writing, without a word, when
  they reached 4 MB and 8 MB. Now each keeps the current file and one previous one
  (`calls.1.jsonl`, `refusals.1.jsonl`), 2 MB and 4 MB each, so the disk use is what it was. A rotation
  and a failure to write are each said once in the log.

**Known limit.** For a model of another provider, Hermes has its own backoff before it goes back to your
main model (60 s, doubling). KAME tells it the main model is back in two seconds and the page puts the
selector back, but it cannot shorten Hermes' own wait.

---

## [1.8.2.9] — 2026-10-24 — back to your best model, nothing idle burns your CPU, background jobs stop eating your best model's quota, no reply behind two silent models, speed in plain words, a rotation page you can read

**What drove it.** The catalog review of 1.8.2.8 (a silent `import yaml` on a stock Hermes) and
a live test on the author's keys: with the primary and every fallback model busy, the reply ended
up waiting on the LAST, least capable, model while the best one may have recovered; the old top
speed mode doubled the requests on every reply and used up a 14-key pool in four messages; and
the rotation page could not be read at a glance.

- **Back to your best model.** When the model in use says it is busy (or every key of it rests)
  and nothing after Hermes' position is free, KAME goes back up your fallback list, best first,
  one request at a time, asking a busy model again at most every 20 s. Only models of your own
  list on the same provider and endpoint; never with text on screen; never under "Never".
- **A lighter plugin on every reply.** The snapshot the panel reads used to be built and written
  on the same thread that waits for the model (about 10 ms each, 27 ms with the panel open, several
  per reply). Now the reply thread leaves a note and a background thread writes it: 22 ms of plugin
  time per reply against 73 ms in the healthy-path bench, nothing added to a reply that goes well.
- **Speed in plain words.** Saver · 1x, Balanced · up to 1.1x, Faster · up to 1.3x, each with
  one sentence under the buttons; the numbers follow `hedge_budget_pct`. The stored values
  (`off`, `adaptive`, `max`) are unchanged.
- **Faster replaces Fastest.** A reply that goes well sends one request (Fastest sent two on every
  reply). The first backup goes out at 1.5x the model's usual first word, from a budget three times
  Balanced's, and any rate-limit or quota refusal on that model puts it back to Balanced for 10
  minutes. Replay of the 2026-10-18 failure: the old mode 65 requests, 14 of 14 keys refused; Faster
  55 requests, none refused. A config that said `max` now gets Faster, which spends less.
- **Extra requests this hour**, as a percentage of replies, next to what your setting allows.
- **The rotation page.** Three sentences first (what is happening, is anything wrong, what next),
  one ring per model in the order of your list with one segment per key (shape as well as colour),
  "What KAME did", the three controls you reach for, and two buttons for one model: *Wake this
  model* and *Try this model now*. The old cards are folded under "Details"; the thin bar is the
  only thing dropped (the ring says the same).
- **Reads the fallback list on a stock Hermes** (`hermes_yaml`, then PyYAML; one log line if
  neither exists) - the defect the catalog review found.
- **Nothing idle burns your CPU.** Measured on a running gateway: it loads the plugin once per
  profile (four copies) and each copy re-read and re-parsed the 42 KB `config.yaml` three times
  every five seconds, about 120 ms each with the pure-Python reader the real Hermes ships - roughly
  30% of a core with nothing happening. The file is now parsed once per change, by all readers, and
  a typo left in it is not parsed again until it changes.
- **Background jobs get a budget.** One title on your best model made 167
  attempts over 12 minutes, 60 quarantines among them a one-hour daily one, because side jobs
  inherited the chat's endless wait. Now a title (also profile describer, background review) never
  waits and sends at most 3 requests in 30 s; every other side job (compression, approval, vision,
  web extract...) gets 6 requests and up to 5 minutes, or the time Hermes put in its own request,
  whichever is shorter. A job that cannot start well (model busy, keys short of quota) sends no
  request at all, and no side job sends backup requests. It stops with a timeout-shaped error,
  which Hermes answers by moving the job down YOUR fallback list - KAME never picks the model.
  Your chat keeps its wait, `max_total_wait_seconds: 0` included. `KAME_AUX_UNBOUNDED=1` brings
  1.8.2.8 back.
- **Where your quota went.** The journal says which side job sent each request; the first page shows
  a line under a ring when side jobs are 10% or more of that model's requests ("side jobs: 23% of
  requests since 08:10"), Details has a card with the split and the jobs stopped early, and when side
  jobs take 15% or more of your best model the card says, in words, which job you could move to which
  model of YOUR list and the two lines of Hermes' config to do it. KAME never changes that config.
  `tools/speed.py` prints the same split.
- **No reply behind two silent models.** When the best model is silent and the next model raced in
  is silent too, the reply no longer waits a whole slow bound after the last one joined (37-111 s):
  each raced model keeps it waiting only to its own late point, never longer than before; at the slow
  bound one more model of your list joins instead of everything starting over; and when every model
  that could take the reply is already racing, nothing is cut - the first to speak is shown.
- **The busy best model is asked again, beside the reply.** When the model Hermes asked for is
  inside its busy window and is due a look (every 20 s), the reply still starts on the next model at
  once, exactly as before, and the best model is asked beside it: if it answers first it is shown and
  its window closes. Added wait: none. Cost: at most 3 extra requests a minute per busy model, only
  while replies are flowing.
- **The first page says when Hermes cannot reach your whole fallback list** (`agent.api_max_retries`),
  and that the same number is Hermes' general retry count.
- Checked against Google (12 requests, one key): a Gemini function-call turn is accepted by another
  Gemini 3.6 / 3.7 / 3.8 model when its signature travels with it, and refused by all of them without
  it - so the race, the circle back and the widen are safe on these models.

Not in this version: Agent Zero's port of all of the above; smart tiering of reasoning steps onto
a lighter model (decided against: it would be KAME choosing models); a side job that already
streamed text is still ended by Hermes' own stream limits, not by KAME's budget.

---

## [1.8.2.8] — 2026-10-17 — your next model when the provider is busy, everything automatic, the model of each reply on screen

**The case that drove it.** Four fallback models with 14 Gemini keys each, "Switch to the
next model after" set to 10 s, and the first model answering "the model is overloaded"
(503) for well over a minute: Hermes never moved to the next model. KAME's switch clock
only counted the time every key was resting, and a 503 rests a key one second — so the
clock stayed near zero while the user waited (`decisions/0028`).

- **A busy provider moves to your next model at once.** Two keys in a row that get
  "overloaded" or time out means the model is busy, not the keys: Hermes answers with the
  next model of your fallback list. The busy model is left alone for 30 s (doubling while
  it stays busy, at most 5 minutes; an answer on it ends that at once).
- **One big pool, best model first, every reply.** A fallback lasts one reply: Hermes is
  told the primary is back in a moment, so its own turn-start restore puts your best model
  first on the next reply, and KAME passes it down again — without spending a request —
  while it knows that model is still busy or resting. All of a model's keys are used before
  the next model is; nothing switches after part of an answer is on screen. (Owner's live
  test: the reply moved to the fallback model and the selector stayed there.)
- **Speed first: the next model races a late reply.** A reply still silent at about 3 × its
  model's usual first word (8 s at least; 12 s before anything is learned) — after a backup
  key of the same model has had its chance at 2 × — gets a second request on the next model
  of your list — and if that one is silent too, the model after it joins a few seconds later
  — and whichever starts answering first is shown; the others are cut. No waiting
  for a slow model to fail, no starting over. A model that loses this race sits out only
  30 s, so your best model is tried first again almost at once. Not in Saver mode; Hermes
  races a next model of the same provider (same keys, only the model name changes).
- **A slow model is passed on too.** Live on the owner's keys, gemini-3.8-flash took about
  two minutes to a one-word answer — on every key, with no error — while gemini-3.7-flash
  answered in three seconds. Nothing failed, so nothing switched. Now a reply with no sign
  of work (no word, no tool call, no reasoning) by the model's slow bound falls back to the
  next model of your list, and the slow model is left alone for 2 minutes (doubling while
  it stays slow, at most 10), so the next replies go straight to a model that is fast now
  and only one reply now and then pays to check the slow one again.
  *Automatic* learns the bound from that model's own first words on your computer
  (3 × median, 20–45 s; thinking models 25–60 s; 30 / 45 s before
  anything is learned); *Set time* uses your number. Only when a later model can take it
  (not resting, not itself known slow or busy); never for background work; the last model
  of the list is always waited for.
- **No scary line in the chat for a planned switch.** Hermes' "⚠️ Model fallback … Primary
  retry eligible in ~3488 s; recovery is not guaranteed." and its "✅ Primary model
  restored" stay out of the chat when the switch was KAME's own hand-over
  (`hermes-kame-bridge`); any other switch, and a failed turn's whole trace, is shown as
  Hermes writes it. The reply notice and the Events tab say what happened.
- **The switch counts your wait** — the time with nothing on screen, every failed attempt
  included — and is weighed after every failure, not only when every key rests.
- **Three choices instead of numbers to guess:**
  - *Fallback*: **Automatic** (the busy rule; at once when every key rests; otherwise
    about three times your model's usual first-word time, 6–20 s, learned) / Set time /
    Never.
  - *Wait for the first token*: **Automatic** (learned per model, far past its usual first
    word: 20–120 s, 60–300 s for thinking models; streams only; never for a model on this
    computer) / Set time / Off.
  - *Show which model answered*: **Every reply** / Only another model / Never.
  A number you set before 1.8.2.8 keeps working as "Set time" (0 = never / off). Each
  number is shown on the Settings tab only under "Set time".
- **Backups keep working through an overload.** The speed boost stood down whenever half
  the keys were resting — and keys resting one second for a 503 counted, so it switched
  itself off in exactly the storm where it helps. Only keys resting for quota (per-minute,
  daily, credit) count now.
- **Which model answered.** After each reply on the Desktop, a short notice: the model,
  its first word and its total time, and "answered for gemini-3.8-flash" when a model from
  your fallback list stood in (through `hermes-kame-bridge`'s new notice seam; never on a
  messaging gateway, where it would become a chat message). The Events tab opens with
  *Last replies*. Nothing of it enters the conversation the model reads.
- **Clearer words:** *Speed* is Saver / Balanced / Fastest (stored values `off` /
  `adaptive` / `max` unchanged); "Switch to the next model after" is *Fallback after*,
  under *Fallback*; "Stop waiting and show an error after" is *Give up after*, now an
  advanced setting (a chat never gives up by default); the Events tab says *Fallback*.

**Not done, on purpose:** asking several keys at once when the provider is busy — tried
and removed the same day: an overloaded model is overloaded for every key, and parallel
requests during recovery break the 1.7.0.7 rule pinned in
`tests/test_v1_7_0_7_dispatch_recovery_loop.py`. Racing two models at once — the fallback
chain is Hermes'; KAME hands the call over within two failures instead.

**Evidence:** plugin suite 3285 passing, 0 failing (the clock and continuity gates are load-sensitive and pass alone); host corpus and host prose gates unchanged; host assumptions 28 / 29 (the runtime-contract row needs Hermes' own dependencies in the test interpreter); an adversarial review of the whole change, eleven findings, all fixed with a test each (`decisions/0028`); `live_daily` on the installed copy of four profiles; live on the author's own keys — healthy first model: every reply on it, first word 2–4 s; first model out of quota: handed over in 0.2–0.3 s, reply in 6–7 s, and the next reply after it is back is its own again; first model slow (gemini-3.8-flash 1 m 46 s – 2 m 18 s for one word on every key, the next one 14–47 s): median reply **2.6 s** over 8 messages (7 of 8 at 2.2–2.8 s), was 46–120 s; a 503 "overloaded" storm: handed over in 6.3 s, answered at 8.3 s (1.8.2.7 never moved); no "⚠️ Model fallback" line in any reply.

**Upgrading from 1.8.2.7:** install both `hermes-kame-api-rotation` and
`hermes-kame-bridge` 1.8.2.8 and restart Hermes. If you had set "Switch to the next model
after" or "Wait for the first token" yourself, those numbers keep working; choose
*Automatic* to let KAME size them.

---

## [1.8.2.7] — 2026-10-17 — every provider learned, automatic fallback list, fast when quota runs dry, settings anyone can read

**All 82 providers in the registry are now understood, from their own documentation.**
For each one an independent reviewer who never read this plugin wrote the answer key —
every error the provider can return (774 documented shapes) — and the plugin is
graded against it on the real failure path (`tools/provider_doc_gate.py`, with a
regression floor in the test suite). Agreement on what kind of failure it is: 96 → 120
of 132 in the first 16 providers and 80–131 of 95–149 in each of the other batches
(`research/1.8.2.7/expected/`). What the plugin learned, reading only the response (rule
R01: no decision looks at the provider's name):

- **A 403 that does not say the key is bad is a refused model, plan or policy, not a
  dead key** (401 is the credential, 403 is the permission). Three in a row used to
  retire a healthy key. Plan/role/tier refusals on a 401 or 403 are the same.
- **Money said in words or in a code is billing** whatever the status: "not enough
  balance", "account overdue", "credit limit exceeded", "kudos upfront", "used all
  available credits", "free trial quota exhausted", "token quota reached", a card missing.
- **A "quota" error that names a per-minute or concurrency counter is a throttle**,
  not an empty balance (it used to bench the key for an hour).
- **Capacity and saturation 429s** ("queue full", "service tier capacity exceeded",
  "maximum capacity", "model is being loaded", "high demand") rest the key one second,
  not thirty: the key is fine, the provider is busy.
- **Closed doors go back to Hermes at once** instead of asking every key: a 503 with no
  instance or endpoint, "maintenance", a router with no provider or channel available,
  a worker pool with no worker, a local server with no model loaded or not enough memory
  to load it, a model still loading.
- **Request faults dressed as other things** are raised, not rotated: a prompt that does
  not fit the context ("context size has been exceeded"), a safety or content refusal on a
  400/403, a 5xx carrying an `invalid_request` code, a 416.
- AWS Bedrock error names (throttling, service quota, model not ready, model error,
  invalid token, access denied) are read even when Bedrock files them under 400.
- NVIDIA's 429 (no body, or `{"status":429,"title":"Too Many Requests"}`) was already
  read correctly and is now proven on every run; "Function … not found for account" is a
  refusal for that account, not for the request. NVIDIA publishes nothing that tells
  "exhausted" from a plain rate limit, so none can be told apart.
- What only a provider's name could tell apart is listed, not guessed:
  `04_plugins/kame/providers/UNTEACHABLE.md`.

**Timeouts.** A provider timeout (408, 499, 504, 524 or a client-side one) rests the key
0 s — it says nothing about the key. The first one rotates to the next key at once; the
**second in a row goes back to Hermes** instead of walking the whole pool (the 13/10 Google
overload: 57 minutes, 294 attempts). 408/499/524 used to bench a healthy key for 20 s.
(decisions/0024)

**Your fallback list works by itself.** KAME still never picks a model. If you have set
fallback models in Hermes (`hermes fallback add`), then when every key of your model is
resting for more than "Switch to the next model after" (default 60 s) KAME hands the call
to Hermes at once and Hermes answers with the next model on your list — one instant hop
per spent model, not a wait — and Hermes comes back to your model by itself as soon as its
keys return, so the smartest model answers whenever it can. With no list nothing ever
switches. Short rests (a minute of rate limit) are waited out on your model. Hermes
switches at most `agent.api_max_retries` times in one message (default 3): the page warns
when your list is longer and names the value to set. Proven live on the owner's gateway:
3.8 to 3.5 spent, four hops in 0.2 s and 3-flash-preview answered; keys back, 3.8 again. Never
mid-answer, never when no later model is usable, never for background jobs. "Ignore my
fallback list" (advanced) turns it off. (decisions/0025, 0027)

**Running dry is fast.** When two keys in a row are refused for a long rest (a spent
daily quota), the next attempts ask 4, then 8, then 16 keys at once and the first that
answers wins; keys the provider itself said are still spent are asked all together.
Measured on the owner's chain (Gemini 3.8 -> 3.7 -> 3.6 -> 3.5 -> 3, 14 keys each, only
the last with quota, latencies drawn from 308 real refusals): first turn 58 s -> 27 s,
every next turn one request (0.6 s), the hourly re-check 59 s -> 13 s. Off when backup
requests are off. (decisions/0027)

**The panel no longer goes blank.** On Windows `state.json` refuses to open for a few
milliseconds while Hermes replaces it; the panel's backend answered that moment with
"503 snapshot unreadable" (up to 427 times a day in the owner's log) and a panel opened
then showed an error. It now retries and otherwise serves the last good reading; writers
wait out a reader instead of skipping a snapshot. Together with the `StringSetting`
crash fix, this is the 1.8.2.6 "menu stops rendering" report.

**Settings a new user can read.** Four settings are visible (when to switch model, when to
stop waiting, the speed boost, wait for the first token); the already-tuned ones sit behind
"Show advanced settings"; the eleven off switches stay in a folded Troubleshooting card.
"Your API keys" shows how to add keys (`/kame-keys add gemini K1,K2,...`); "keys that
share one quota" is gone from the page (every key is its own account). One plain sentence
per setting (the long text is the tooltip), one power scale (●●● High / ●●○ Medium /
●○○ Low), the fallback list and each model's keys inside "If your keys run out". Events:
a hand-over is a planned "Switched model", not an error; the Overview counts switches and
keys asked together; "Error passed on" says what happened; background jobs are named in
words ("Naming this chat"); the tab is "Background jobs". The Settings tab no longer fails
at the first text setting; credit is to KAME only, with a link to the repository.

**Packages.** The optional `hermes-kame-bridge` (the two Hermes seams still under review
upstream, #133474 and #133461) ships in every release beside the two plugins, at the same
version.

**Measured, not changed.** The plugin's own cost is 3–8 ms of CPU per call, with 32 callers
at once still ~170 calls/s through it (`tools/perf_probe.py`). Re-using a key does not
raise time-to-first-word (`notes/2026-10-16-ttft-reuse-measurement.md`). Verified live on
the real Gemini and NVIDIA keys (`tools/live_1827_smoke.py`): plain and streamed answers,
the hand-over with zero requests sent, and the fallback model answering.

---

## [1.8.2.6] — 2026-10-13 — the Events tab shows your conversation

From the owner's first day on 1.8.2.5: Hermes' background jobs (titles,
compression, vision, session search) were mixed into the Events tab with the
chat's own rotations, and a long Google overload on a background model buried
everything else. Nothing about rotation changes in this release — only what
the panel shows.

- **Events = the chat; Background = Hermes' side jobs.** The Background tab
  existed since 1.8.2.3 but stayed empty on a real Hermes: nothing ever marked
  a call as auxiliary (the planned hook runs in a separate worker thread, and
  the model-name fallback needs a model Hermes never passes). KAME now reads
  the marker Hermes itself sets for every auxiliary call, which reaches the
  call even when Hermes runs it on its protected thread. A background job on
  the chat's own model still goes to Background — and still shares the chat's
  pool, as before.
- **Each Background row names its job**, and the tab filters by it (click
  "title generation", "compression", …).
- **The lists scroll inside themselves** instead of stretching the page; the
  counters stay on top.
- **"Still waiting" line**: a call running for more than a minute says so in
  one sentence — which job, which model, how long, how many refusals, the
  last reason. KAME keeps waiting exactly as configured; the panel just says
  it is.
- **Clearer words**: a 400 that nothing else explains now reads "the provider
  rejected the request itself — another key would get the same answer"; a
  bare 429 with no quota number reads "usually the provider is busy, not your
  quota".
- The host seam check watches the new marker, so a Hermes update that removes
  it is named on the panel (cosmetic: rows would fall back to the Events tab).

## [1.8.2.5] — 2026-10-12 — backups for the chat: the first word wins

Everything 1.8.2.4 does, and the one thing it could not: the chat itself.
Hermes' chat streams, and until now backups only raced calls that do not
stream (titles, compression, vision). On the owner's own traffic (3,275
answered attempts) almost every answer is a stream, keys are never what the
user waits for (median pool wait 0.00 s), and the time goes to slow first
words — Gemini 3.8 Flash: median 5.5 s, worst tenth 21 s and more.

### Stream backups, raced to the first word
- A chat reply still **silent** after **twice that model's usual time to
  its first sign of work** gets a backup on another healthy key (each key is
  its own project, so the backup is real capacity); still silent after twice
  that, a third. The first key to show work — text, a tool call, or streamed
  reasoning (OpenAI-compatible `reasoning_content`, Anthropic `thinking`,
  Responses reasoning events) — wins; the others are cut at once: their HTTP
  response is closed, so they stop costing time. A reply that is thinking is
  working, not stuck, and never gets a backup.
- **Nothing changes until a backup is needed:** a lone stream's chunks pass
  straight through exactly as before, and a refusal before any backup rotates
  as it always did, with no waiting.
- **Every leg is judged on its own key**: a refused backup rests that key and
  cools backups for a minute; a cut leg's request still counts with the pacer
  and teaches the latency trackers (as a lower bound, so slow keys cannot make
  the trigger fire ever earlier).
- **Learned from the first call.** The trigger is twice the median of the
  last 200 first-sign times per model — seeded at the first race from
  `calls.jsonl`, which has been recording them since 1.6, so a restart does
  not start cold — and keeps learning from every race it decides.
- **Held to a budget** (about 10% extra requests; a new budget starts with
  its burst of 3), off under 429 pressure, never for very large prompts,
  never into a resting key; Max mode starts a backup on every reply at once.
  The user only switches hedging on or off.
- Continuations and tool-call replays are not raced; a winner cut mid-answer
  is continued on another key exactly as before.

### Measured
- Replaying the final policy over the owner's real first-sign times (budget
  10%, against 1.8.2.2 / 1.8.1.8, which have no stream backups):
  gemini-flash-latest mean 15.6 → 8.3 s and worst tenth 45 → 17 s;
  gemini-3.8-flash (global) 14.3 → 9.4 s and 38 → 20 s; gemini-3.7-flash worst
  tenth 20 → 14 s; glm-5.3 (global) worst hundredth 69 → 41 s; +9–15% requests.
  Anthropic models (already ~2 s to first sign) and Kimi K3 (uniformly slow, no
  stragglers) are left almost untouched, at +3–6%.
- Live on the owner's pools, alternating raced and unraced calls: Gemini 3.8
  Flash with forced 2 s / 4 s triggers, worst first word **7.4 s vs 33.0 s**;
  with learned triggers over 30 pairs, mean 7.2 vs 7.1 s and worst **16.5 vs
  27.1 s** (7 backups, 4 spoke first). NVIDIA GLM-5.3 with the final rules:
  one backup in 12 replies (it won), total time unchanged — the earlier
  text-only rule had raced replies that were already thinking, which is how
  the "silent, not slow" rule was found.
- Concurrency stress (12 threads, slow / empty / 429 / 503 / mid-answer cuts):
  0 internal errors, no hung threads, no race thread left behind.
- What it is: a cut of the worst waits. It does not make an ordinary reply
  faster — the provider's usual time to first word is the provider's.

### Settings and panel
- Hedging help texts now describe the chat race; `hedge_max_legs` 3 lets a
  still-silent chat reply try a third key.

---

## [1.8.2.4] — 2026-10-12 — the speed pass, made to do what it said

Everything 1.8.2.3 does, with every one of its ten integrations kept. This
release fixes what an audit of 1.8.2.3 (2026-10-12) found in the seams
between those pieces — places where each piece passed its own test and the
whole did something else — and corrects five things 1.8.2.3's notes and
panel promised that the code did not do.

### The backup request now actually saves time
- **The answer comes back when the first leg answers.** 1.8.2.3 joined every
  leg before returning, so a call whose backup answered in 0.25 s still
  reached the agent after the slow leg's full time (measured on the 1.8.2.3
  transport: 3.14 s). The slow leg now finishes on its own thread.
- **Every leg is judged on its own key.** A backup refused per minute rests
  the backup key and cools backups for that model for a minute (that cooldown
  existed in 1.8.2.3 but nothing called it). A primary that fails after
  losing the race rests the primary. A request that answers after losing is
  counted by the pacer and teaches the latency trackers.
- **The first useful answer wins.** Live on the Gemini pool a thinking model
  answered one leg with nothing while the other was still working, and the
  race handed the empty answer on, costing another attempt. An empty leg now
  waits for the other; it is used only if no leg brings anything better, and
  then the usual empty-answer rule rests the right key.
- **The large-prompt guard sees the prompt.** It measured the number of
  keyword arguments instead of the prompt's length, so a huge compression
  prompt could be sent twice. It now counts the prompt's text.
- **No backup to a key of the same quota group** — two keys of one project
  share one quota, and a backup there spends it twice for nothing.
- **Max mode fires from the start**, as its description always said; in
  1.8.2.3 it still waited for the threshold.
- **Thinking models are recognised by what they are.** Gemini 2.5 and later
  (except `-lite`) and any request that turns thinking on get the slower
  thinking threshold; 1.8.2.3 gave the Gemini pool the 6 s one.

### Latency means what each user of it means
- A **stream** is timed to its first sign of an answer; 1.8.2.3 recorded the
  whole stream, so a key that served a long answer looked slow in the
  tiebreak. A non-stream call is timed whole, as before.

### Pacing
- **Quota groups match the key as the Events tab shows it** (`key:a1b2c3`,
  or the six characters alone). In 1.8.2.3 no typed entry could ever match.
  Deleting an entry now ungroups the keys.
- **A learned per-minute limit can recover.** A refusal caused by other keys
  of the same project used to teach a key a near-zero limit until restart.
  Requests the provider answered inside one window now raise it — never above
  a limit set by hand.

### Settings and panel
- The 13 settings 1.8.2.3 added are declared in `plugin.yaml`, so they can be
  set in Hermes' `config.yaml` too (before, only the panel and environment
  variables reached them).
- The panel's build line reads the version instead of a hand-written
  "1.8.2.3".
- Corrected help texts: hedging (the other request is not cancelled; it only
  applies to non-streaming calls), "most parallel requests" (one backup at
  most), the per-model RPM limit (a ceiling, not a replacement), region and
  quota-group examples (the label format the panel shows), "%" shown as "%%".
- `pacing_interval_seconds` was never read by anything in 1.8.2.3. It stays
  so an older config still loads, and says so on the panel.
- The bare-429 ladder's title names RESOURCE_EXHAUSTED again (a 1.8.1.0
  promise the 1.8.2.3 rewording dropped).

### Tests
- New: the speed features driven through the real transport path
  (`tests/test_1_8_2_4_speed_paths.py`), and a registry-wide check that every
  setting has a real reader (`tests/test_1_8_2_4_every_setting_is_read.py`).
  Both fail on 1.8.2.3 and pass here.
- The full suite runs green again: 1.8.2.3 was checked with its own 166 tests
  only, and 16 older tests had gone red — settings lists that predated the
  text kind and the Speed shelf, two event-privacy checks that had stopped
  seeing any call site, a title, and a pacer state that leaked between tests.

### Known, unchanged from 1.8.2.3
- Backup requests for **streaming** calls stay off until a loopback harness
  proves the race can be cancelled cleanly. The chat streams, so the chat
  itself is not made faster by backups; auxiliary calls (title, compression,
  vision) are.
- Spinner and Messages-wire rotation still depend on upstream #133474 /
  #133461 or the optional `hermes-kame-bridge`.

---

## [1.8.2.3] — 2026-10-11 — the speed pass: pacing that learns, backups that fire, dead settings resurrected

Everything 1.8.2.2 does, plus ten integrations designed and built in this tree,
finished, wired to real runtime consumers and test-gated (165 own tests green, plus a live 5/5 smoke against a real 14-key
pool run by the developer before the merge).

### Speed
- **Adaptive hedging (automatic).** When one call is slower than the learned
  p90 time-to-first-answer of *this* pool:model, a backup leg is sent to a
  second healthy key and the first answer wins. Budgeted (~10% of calls),
  capped (2-3 legs), never fires on prompts above a size ceiling, never fires
  while the pool is under 429 pressure, and reasoning models get their own
  slower threshold so long thinking never burns quota on backups. The Events
  tab shows every leg and the winner.
- **Pacing that learns.** A sliding-window admission check per key, seeded
  from the provider's known per-minute limits and *learned* from real 429s.
  Zero added delay while a key is inside its window; the minimum wait when
  every key is inside one. Replaces the burst-unsafe GCRA of the prototype
  with the shape providers actually enforce. Per-model RPM overrides stay.
- **Latency tiebreak, working this time.** The prototype wrote samples under
  one key id and read them under another (the bug that made the whole feature
  dead code). The tracker is now fingerprint-idempotent — the bug class cannot
  exist — and it only breaks ties between *equally free* keys, so fairness of
  load stays first.

### The tab, the walls, the hints
- **Secondary Events tab.** Title, vision, compression and every other
  auxiliary call now lands on its own tab with a task column, instead of
  burying the chat's rotations under background noise. The Main tab is
  chat-only.
- **Host seam check with signature binding.** The boot check now *binds* the
  plugin's real call shape against each host symbol's signature and names the
  drift on the panel when a Hermes update changes something (it caught its
  first real drift on its first run). Registration never fails because of it.
- **Retry hints in three families.** Temporary → "retry, next key free in
  Xs". Daily-quota wall → "do not try now" (the old hint said "retry" on a
  spent daily quota and the agent looped forever — that is gone). Permanent →
  "do not retry". The exception type is preserved, no more rebuilt errors.

### The rest
- **Region in the pool identity.** Vertex path/subdomain, Bedrock and Azure
  patterns parsed from the endpoint URL; per-key overrides from the panel
  apply without a restart. A 429 in one region does not bench another.
- **Settings rewritten for humans.** Every new setting carries title, plain
  description, provenance (env/config/default) and a recommendation line; a
  25-assertion meta-test fails the suite if any setting is ever shipped
  invisible, ungrouped or unconsumed — the "dead setting" class of bug is
  now a build failure, not a discovery.
- **`reset_all` clears string settings too**, and the panel shows the live
  build line in its header so what you run is never a guess.

### Known, documented
- Streaming hedge race cancellation needs a dedicated loopback harness before
  it goes on; the decision layer is complete and tested, and the transport
  degrades to the single-key path there.
- The two upstream seams (`notify_turn_status` #133474,
  `create_messages_client` #133461) stay optional as in 1.8.2.2 — the
  `hermes-kame-bridge` companion provides both meanwhile.

---

- **Fixed within the day: a mid-stream failure path crashed the agent.** A
  mechanical edit had left ``bool(seen, call=call)`` on the streaming error
  path — Python's ``bool()`` takes no keyword arguments, so the first provider
  error *during* a stream on a real pool raised ``TypeError`` instead of
  rotating. Now ``bool(seen)`` with the call handed to ``_on_failure`` where
  it belongs, and a new AST gate (``test_1_8_2_3_no_bad_bool.py``) fails the
  suite if any ``bool()`` call ever grows kwargs again. Found by the owner on
  his live 14-key pool within an hour of the merge.

## [1.8.2.2] — 2026-10-07 — what the owner's own test found against 1.8.1.8

- **The Settings form is back on the panel's Settings tab.** 1.8.2.0 had moved
  it to Settings ▸ Plugins and left a link, which took away the 1.1.1
  editable panel. The form is now in both places: the same component, sending
  the same requests.
- **A setting saved from the panel is now in force in every Hermes process on
  the profile.** The first process to poll applies the request: the Desktop
  backend, the messaging gateway, or a second window. That process also writes
  `.env`, but before 1.8.2.2 only its own environment changed. In the owner's
  test the gateway took a `stream_silence_timeout_seconds` of 20 s, and the
  Desktop process serving the chat never had it. Every process now rereads
  `.env` within a second of it changing.
- **The panel no longer refreshes by itself.** Over `ctx.rest` a read can take
  longer than the one-second tick. Overlapping reads then resolved out of
  order, and the page flipped between an older and a newer snapshot. A single
  failed read also blanked the page and rebuilt it, which remounted the
  settings form. Now one read runs at a time, and the last good reading stays
  on screen for up to 15 s of failed reads. `tests/ui_reconcile.mjs` has two
  new checks for this; both fail on 1.8.2.1.

## [1.8.2.1] — 2026-10-07 — the cron bound the catalog review asked for

- **`max_total_wait_seconds`, unset, now depends on where the call runs.**
  - **A cron run** (detected with `gateway.session_context.get_session_env("HERMES_CRON_SESSION")`) gets 300 s. That is below Hermes' own `HERMES_CRON_TIMEOUT` of 600 s. Past it, the provider's original refusal goes to Hermes, and the Events tab records `gave_up`.
  - **A chat** keeps the unbounded wait (ADR 0002).
  - **Any value you set wins everywhere**, from the environment or from config. `0` means never stop waiting, in chats and cron alike.
- **The README the catalog renders states plainly** that `hermes-kame-bridge` patches Hermes core at runtime and is not supported by Hermes.

## [1.8.2.0] — 2026-10-06 — the catalog review, every call on the Events tab, keys read on the new Hermes

Everything 1.8.1.9 does, plus what the catalog review of
NousResearch/hermes-agent#133362 asked for and what the owner's own test on the
newest Hermes found.

### The catalog review
- **The panel uses only `@hermes/plugin-sdk`.** It reads the snapshot and sends
  its requests through `ctx.rest`, the SDK's door to a plugin's own backend.
  The backend is a new `dashboard/plugin_api.py` with two routes, `/state` and
  `/control`. Nothing calls `window.hermesDesktop.*` any more. `ctx.rest` is
  profile-scoped, so the panel now shows the profile you are looking at, where
  1.8.1.9 read the base home while each profile wrote its own.
- **Settings moved to Settings ▸ Plugins ▸ KAME API Rotation.** The form, its
  switches, numbers, validation and buttons are unchanged. The panel's
  Settings tab now holds a link to that page.
- **`max_total_wait_seconds`** (`KAME_MAX_TOTAL_WAIT`) is new and **off by
  default**, so ADR 0002 is unchanged. A call waits for as long as every key is
  resting, each key's rest is capped by `max_hold_seconds`, and the call retries
  the moment one key returns. Set a number for cron or an unattended gateway:
  once one call has waited that long, the provider's original refusal goes to
  Hermes and Hermes' own failure path runs. The Events tab records this as
  `gave_up`.
- **Refusal records are smaller and private.** `message`, `body` and `response`
  are capped at 600 characters, the same as `core.redact`. The fields the
  corpus measures (`quotaId`, `quotaMetric`, `retryDelay`, `reason`, …) are
  pulled out of the full text first, into `fields`, so the cap loses no
  evidence. `refusals.jsonl`, `calls.jsonl` and `settings-changes.jsonl` are
  created owner-only (0600).

### Events show everything
- Every call now leaves a `sent` row: the key, and how many keys were ready.
  Every first-try answer leaves an `answered` row: how long the first word took
  and how long the whole call took. A slow answer on a healthy pool used to
  leave no trace on the panel. The buffer holds 400 rows (it held 150).

### The newest Hermes
- **Multi-key variables sync again.** Hermes now reads keys through a
  profile-scoped secret store and refuses an unscoped read
  (`UnscopedSecretError`). The `.env` sync binds the profile's own scope
  (`agent.secret_scope.build_profile_secret_scope`), and the background sync
  thread inherits the caller's context.
- The status line looks for `notify_turn_status` again on every use instead of
  once at start, so the seam is found even when it appears after KAME loads.

### Optional: `hermes-kame-bridge` (not in the catalog)
This separate plugin adds the two Hermes seams KAME uses that are not merged
yet, and only where Hermes lacks them:
- **`notify_turn_status` (#133474):** KAME's live line appears on the spinner
  in the CLI, the TUI and the Desktop.
- **`ProviderProfile.create_messages_client` (#133461):** per-call key
  rotation on the Anthropic Messages wire (Anthropic, MiniMax, Kimi coding).
  Without it, that wire used Hermes' own client, and measured exactly like
  Hermes without KAME. 1.8.1.8 had rotated there by patching Hermes.

A seam Hermes already ships is left alone, so the bridge is harmless after
updating Hermes. It patches Hermes code, which is why it is not in the catalog.

### Tests
- The UI harness now walks the Settings and Events tabs it opens. It used to
  render them only after switching back to Overview. The keyless rows it then
  found in the settings form are keyed.

## [1.8.1.9] — 2026-10-05 — the carousel through a provider profile, no runtime overrides

The plugin catalog's rule 9 (a listed plugin must not replace, wrap or rebind
Hermes core) closed the 1.8.1.8 catalog update, NousResearch/hermes-agent#131918.
1.8.1.9 removes every rebind and keeps the carousel: it now runs inside the
model client Hermes asks a **provider profile** for — the documented extension
point for bringing your own transport (`ProviderProfile.create_client`).
`hermes plugins validate` passes both packages with no warnings, "no core
override" included.

### Two packages
- `hermes-kame-api-rotation` (general plugin): the carousel, the refusal
  classifier, `/kame`, `/kame-keys`, `/kame-quota` and the Desktop panel.
- `hermes-kame-provider` (`kind: model-provider`): for every bundled API-key
  provider it registers a profile that inherits everything from Hermes' own
  and adds `create_client` and `create_messages_client`, which ask the general
  plugin for a rotating client. Without the general plugin, or with KAME
  switched off, it answers `None` and Hermes builds its own client.

### How the carousel reaches Hermes now
- The client is a subclass of the one Hermes would have built
  (`GeminiNativeClient` for Google's native endpoint, `openai.OpenAI`
  otherwise), so every `isinstance` and attribute Hermes reads still works.
  Only `chat.completions.create` is KAME's.
- Every decision is 1.8.1.8's, moved unchanged from the wrapped dispatch
  function into `transport.py`: key selection, refusal classification and
  sizing, unbounded waits on a fully resting pool, empty-answer budget,
  continuation of a cut answer (stitching), tool-call replay, unanimity rules.
- Waits stream keep-alive chunks every 15 s, so Hermes' stale-stream watchdog
  never mistakes a quota wait for a hung provider.
- Comma-joined keys (`GOOGLE_API_KEY=k1,k2,…`) are split by the client itself;
  custom endpoints read their `custom:<name>` pool, as 1.8.1.8 did.
- Gemini's quota window (`QuotaFailure.quotaId`, per-minute vs per-day)
  survives the streaming error path through an httpx response hook on KAME's
  own connection — no wrapper around Hermes' error factory any more.
- TLS settings of custom providers (`ssl_ca_cert`, `ssl_verify`) are honoured.

### Measured against 1.8.1.8 (real Hermes turns, local fake providers)
Six scenarios (all healthy; per-minute 429 on 5 of 15 keys; per-day 429 on
one model only; 503 overload; every key limited; stream cut mid-answer) on the
native Gemini wire and the OpenAI wire: same turns answered, same requests per
key. Steady turns on the OpenAI wire take 0.2 s instead of 0.6 s. On the
OpenAI wire a cut answer is no longer repeated ("Hello there," three times in
1.8.1.8, once now). Tables: `research/1.8.1.9/harness/`.

### Fixed while porting
- A continuation that dropped after sending a few words lost them between keys.
- A drop that arrives as an error now obeys the 1.6.0.0 stop rule (stop once
  every key has continued the answer and added nothing).
- A tool call cut on every key goes back to Hermes exactly as the last key
  sent it, never a mix of several keys' fragments.
- An empty answer is not journalled as proof that a key is back.

### Every wire, not only chat completions
- **Anthropic Messages** (`anthropic`, `minimax`, `/anthropic` URLs,
  `api.kimi.com/coding`): KAME's Messages client, asked through
  `ProviderProfile.create_messages_client` (the Messages-wire twin of
  `create_client`, NousResearch/hermes-agent#133461). The carousel's decisions
  are the same; `wires.py` translates the stream. A cut answer is continued on
  another key (1.8.1.8 retried it from scratch: 3.5 s instead of 18.4 s in the
  cut-stream scenario). One HTTP pool for all keys: ~19 ms per turn over
  Hermes' own client.
- **Responses** (`xai`, `api.openai.com`, `openai-codex`, any provider
  configured with `api_mode: codex_responses`): KAME's client answers
  `responses.create`, and Hermes' own Responses adapter serves the auxiliary
  lane over it. As in 1.8.1.8, a cut Responses answer is not stitched.

### The status line
- `⏳ waiting on gemini-2.5-pro — KAME 13/15 keys healthy`, the countdown
  while every key rests and the "KAME: … resting" notices are back on every
  surface (CLI spinner, TUI, Desktop, messaging gateway) through
  `agent.status_output.notify_turn_status` (NousResearch/hermes-agent#133474),
  with 1.8.1.8's wording and throttle. On a Hermes without that function the
  line is drawn by the Desktop panel above the message box (`composer.top`), as
  in the first 1.8.1.9 build.

### Settings
- Back from the first 1.8.1.9 build: `spread_disabled` (each call takes the
  first healthy key in pool order, Hermes' own fill_first), `quota_id_disabled`,
  `live_status_disabled`, `resolver_disabled`.
- Not back, because Hermes itself now does what they guarded, since the
  oldest Hermes this release supports (v2026.9.21):
  `gemini_tool_call_fix_disabled` (Hermes keeps parallel Gemini tool calls
  apart; 1.8.1.8's own self-check stands down on it) and
  `field_probe_disabled` (the Desktop saves a pasted key without probing it,
  so a paste of several keys is accepted as typed).
- Hooks: `transform_api_error_classification`, `post_api_request`,
  `on_session_reset` (clears the status-line throttle, never a cooldown).

### Keys in one variable
- `GOOGLE_API_KEY=k1,k2,…` becomes one pool row per key on every start
  (`envsync.py`), and follows the variable: a key added or removed there is
  added or removed in the pool, a variable back to one key is given back to
  Hermes. Only rows KAME made (`source: manual:kame-env:<VAR>`) are ever
  removed. Through Hermes' public pool API; `auth.json` is backed up before
  the first write. `resolver_disabled` turns it off.
- `/kame-keys split [provider]` remains for doing it once by hand.

## [1.8.1.8] — 2026-10-02 — serial reliability

### Fixed
- Profile-local callable ownership and stoppable context-captured heartbeat:
  one profile's unload/reload no longer steals another profile's bindings.
- Exact stream boundaries, productive continuation beyond the previous default
  ten-cut ceiling, and honest no-progress termination. Explicit zero/off and
  operator-selected 1–10 limits remain supported.
- An incomplete, unexecuted tool request replays the original request without
  duplicating its displayed preamble or inventing tool arguments. Terminal
  diagnostics, cancellation and warning preferences are preserved.
- Desktop formatting accepts absent live fields and automatic continuation.

### Improved
- Writer-owned synchronous snapshot cache avoids redundant disk reads while
  preserving atomic writes and detecting foreign-file/home changes. Controlled
  local cost fell about 28 ms (63–65%) per tested call; not total answer speed.
- Independent current-host contract, lifecycle, TCP and mutation checks. The
  full development suite passed 3,157 tests (six skips, four expected failures).
  Public-checkout reproduction and exclusions are reported in VALIDATION.md.

### Preserved and disclosed
- Rotation/classification engine, provider/model choice, reasoning, history,
  signatures, shared quota health and auxiliary/key-intake behavior remain.
- Optional provider-request racing is not shipped. No automatic quality downgrade,
  telemetry, self-updater or credential egress is introduced.
- Guarded internal host bindings remain. The earlier review in #117966/#118402
  is pin-specific; the catalog SHA update requests renewed review under rule 9.
- Representative provider-quality/p95 gains and universal uptime are not claimed.

The 1.8.1.7 development candidate was not released separately; its reproducible
clock-test and verification improvements are included here. Earlier public
releases and their artifacts remain unchanged.

## [1.8.1.7] — 2026-10-01 — reproducible clocks, measured speed, honest admission

**Local owner-test candidate; not published.** The full 1.8.1.6 rotation,
stream continuation, model-scoped cooldown, auxiliary, key-intake and Desktop
behavior is retained. No new delay, client rebuild, parallel request feature
or cross-provider strategy is introduced.

- Promote the existing Windows clock-test repair: backdate activity instead of
  requiring a 10 ms sleep to advance a coarse monotonic clock. New regressions
  exercise repeated instants, delivery versus reasoning, and several clock resolutions.
- Add paired 1/2/14-key healthy-dispatch overhead measurement against the
  immutable official 1.8.1.6 ZIP, exact archive/source verification, sequential
  real-key probes and isolated full-Hermes acceptance tooling.
- Run the pinned upstream no-core-override admission lint without suppressing
  findings. Current rule 9 requires renewed human review of the retained guarded
  bindings; the earlier #117966 ruling allowed them at its reviewed pin, not
  automatically at a new SHA. Standard single-use middleware does not replace
  these retry-capable integrations.
- Preserve all historical version entries and the published 1.8.1.6 artifact.
  Isolated test tools retain their explicit dependency path, suppress lazy
  host installations and use logical fixture epochs only for restart/release
  visibility. Real storm, recovery and lock measurements remain unchanged;
  CI collects `tests/` explicitly rather than archived/research trees.
  Scope, actual test counts, live outcomes, hashes and publication dependencies
  are recorded in `research/1.8.1.7/REPORT.md`.

## [1.8.1.6] — 2026-09-24 — one hour means one hour

**One release, four steps.** v1.8.1.6 is the only GitHub release for
1.8.1.3–1.8.1.6; the entries below it are the steps inside it.

**In a quick list:**

- **No key waits longer than your ceiling** (`max_hold_seconds`, one hour by
  default) — not even when the provider asks for a day.
- **Your `.env` can't be left half-written** if saving it fails; before, a
  failed write could lose keys.
- **A prompt blocked by a content filter is handed back once**, not resent on
  every key.
- **A too-long request no longer loops over every key** because its error
  text happened to contain "429" (as in "142935 tokens").
- **A computer clock that jumps back** (sleep, time sync) can't keep a key out
  past the ceiling.
- **The health file the three profiles share heals itself** when damaged,
  instead of silently switching sharing off.
- **A strange number** — a giant `retryDelay`, a `nan` setting — no longer
  crashes the turn or `/kame set`.
- **Key backups are private** (owner-only) from the first byte.
- **Checked against Hermes 0.21.4 and 0.21.5.**

**In one line:** no key sits out longer than `max_hold_seconds`, whoever set
the hold — the provider included.

- **The provider's own long wait is held to the ceiling.** A `Retry-After` of a
  day, "please try again in 6h12m", Codex's `resets_in_seconds`: Hermes stored
  that deadline and KAME obeyed it, so a key could sit out 24 hours under a
  one-hour ceiling — measured on the real Hermes 0.21.5 pool in four of six
  ways a hold can be set. All six now bring the key back at the ceiling. If the
  provider still refuses then, the key is simply held again: a genuinely long
  outage costs one refused request per hour, which is what the ceiling always
  promised.
- **Lowering the ceiling applies at once**, to holds already running, and to
  Hermes' own fixed one-hour cooldown when you set the ceiling below it.
- **Holds from before the upgrade** are released once they have lasted a
  ceiling.
- Unchanged: a key the provider rejected for good, and a Codex model your plan
  does not include, stay out until you act — those are not waits.

**Verified:** 3,047 offline tests on Windows (3,050 on Linux); host witnesses
green on Hermes 0.21.3, 0.21.4 and 0.21.5, with a new check of the ceiling
against the real pool (`tools/sandbox_binding.py` [18c]). Installed in the
author's running Hermes 0.21.3: 16 of 16 real agent turns answered (Gemini
3.8, NVIDIA Kimi K3), and a replay of 2,634 recorded refusals changed no
decision against 1.8.1.2.

## [1.8.1.5] — 2026-09-24 — the ceiling holds, whatever the clock does

*Shipped inside the v1.8.1.6 release; not released on its own.*

**In one line:** `max_hold_seconds` now bounds every rest for real, and four
inputs that could break KAME's bookkeeping are read safely instead.

**The ceiling**

- **A clock that steps back no longer stretches a rest.** Rests are wall-clock
  deadlines; after the computer's clock stepped back two hours (NTP, a resume,
  a hand-set clock) a 30-second rest had become two hours, on every key resting
  at that moment. A rest is now trimmed to the ceiling from the moment it is
  next looked at.
- **Another profile's longer hold is released at this profile's ceiling.** With
  pool-health sharing on, a sibling profile allowed 9h holds a key for 9h here
  too, even with a 1h ceiling: the ceiling was re-applied from *now* on every
  read, so it moved with the clock and released nothing, while the ETA always
  said "one hour". It is now fixed at the first read of that hold.

**Read safely**

- **A number too large to read** (`retryDelay`, `X-RateLimit-Reset` or
  `retry_after` of hundreds of digits, from a provider or a proxy) is ignored
  instead of ending the turn with an `OverflowError`; the same for a damaged row
  in KAME's own stored benches.
- **A damaged shared pool-health file heals** on the next write. Five kinds of
  damage (bytes that are not UTF-8, a row with a non-numeric time) used to
  switch sharing off for good, silently, and make *Clear pool* fail.
- **`/kame set <setting> nan`** is refused with a sentence instead of a
  traceback, and `KAME_…=nan` in the environment means "not set" instead of the
  lowest allowed value. A panel request that fails for any reason is answered
  as failed instead of looking like a stopped backend.

**Verified:** 3,032 offline tests (Linux); host witnesses green on Hermes
0.21.3, 0.21.4 and 0.21.5; the cross-port replay still agrees with the Agent
Zero port on 860 of 877 refusal shapes; the failure-path fuzz with huge
numbers added raises nothing (26,164 + 23,416 runs). Not yet run live on a
gateway with real keys.

## [1.8.1.4] — 2026-09-24 — safer with your keys, wiser about errors

*Shipped inside the v1.8.1.6 release; not released on its own.*

**In one line:** the agent still never stops on a quota; KAME now never loses
a key on a failed write, never mistakes a token count for a rate limit, and
never mistakes a rate limit for the end of the turn.

**Your keys**

- **The `.env` cannot be left half-written.** `/kame set` and every panel save
  rewrite Hermes' `.env` — the file with all your provider keys. A write that
  failed midway (a full disk, a killed process) used to truncate it: measured,
  46 of 61 key lines gone. It is now written beside, flushed and swapped in one
  step, keeping the file's permissions, its symlink and its line endings.
- **Key backups are owner-only from the first byte** (they used to exist for a
  moment with default permissions).
- **A key in a URL** (`?key=`, `api_key=`, `token=`) is redacted from the
  refusal file whatever it looks like.

**Reading errors**

- **A context-too-long error is handed back**, not rotated. A token count like
  `142935` contains the digits 429 and was read as a rate limit — every key was
  rested while the oversized request was sent again. `429` now counts only as a
  number on its own, and a certain request-fault field
  (`context_length_exceeded`, `model_not_found`) ends the turn first.
- **A rate limit never ends the turn**, whatever words it uses ("Request blocked
  by rate limiting rule" used to), and a malformed request that merely mentions
  "quota" or "429" is handed back instead of going round every key.
- **A flagged prompt is not resent on every key**: a `content_policy_violation`
  code, or a prompt "blocked by the safety filter", is handed back even on a 403.
  A key denial that happens to say "blocked by" still rotates.
- **A scalar `error.details`** (`1`, `true`) no longer crashes the failure
  handler into a failed turn.
- **Gemini's host footer comes off whole** even when only its opening is known,
  so a 21-second per-minute throttle is no longer read as billing for an hour.
- **Gemini's bare `RESOURCE_EXHAUSTED`** takes the 1-2-4…64s ladder in the
  SDK's `429 RESOURCE_EXHAUSTED:` rendering too.

**Hermes 0.21.4+**

- **Per-model cooldowns are watched.** Hermes now benches an Anthropic 429 per
  model on its own path; KAME carries its reading there (an unsized 429 rests
  30s, not the host's hour) and the cooldown appears in `/kame events`.
- **The journal records the deadline that governed** — a host-set 24h hold is
  no longer written down as one hour.

**Verified:** 2,970 offline tests (Linux); host witnesses green on Hermes
0.21.3, 0.21.4 and 0.21.5; a cross-port replay of the 877 refusal shapes this
suite exercises gives the Agent Zero port's decision on 860 (the rest are
documented port differences); a fuzz of 26,164 odd payloads through both ports'
failure paths raises nothing. Not yet run live on a gateway with real keys.

## [1.8.1.3] — 2026-09-24 — checked against Hermes 0.21.4 and 0.21.5

*Shipped inside the v1.8.1.6 release; not released on its own.*

**In one line:** nothing the agent does changes; KAME was re-checked against the
two Hermes releases that shipped after 1.8.1.2, and the checks themselves were
fixed where they cried wolf.

- **Hermes 0.21.4 and 0.21.5 verified offline.** Installed from their release
  tags and run through every host witness in `tools/`: host facts 40/40,
  runtime contracts 12/12 (each mutation caught), Hermes' own error corpus and
  credential-pool suites unchanged by KAME apart from the two load-spreading
  assertions it changes on purpose, Gemini contracts and prose stripping green.
  0.21.4+ adds `model=` to pool selection (forwarded untouched) and a per-model
  cooldown path of its own for Anthropic 429s and Codex entitlement refusals
  (see the report for what that path does not tell KAME).
- **Four witnesses no longer mistake a reformatted Hermes for a broken one.**
  Desktop's wait-row regex now spans three lines; the installer's manifest cap
  has two real shapes (private on 0.21.3, shared on 0.21.4+); one pool suite
  file was folded into another in 0.21.5 (eight new pool suites now run too);
  the API server checks agents into a memory-session pool in 0.21.5.
- **Gate tests read this run's evidence.** Since 1.8.1.2 the clock and
  continuity gates write to a sandbox, but their tests still read
  `research/1.8.0.0/` — passing on stale files where that folder exists and
  failing on every fresh clone. The double-burn scenario now counts only the
  burns sharing can prevent (turns the carousel called healthy): sharing off 34
  in every repeat, sharing on median 0.
- **CI.** `tests.yml` (3 OSes × Python 3.11–3.13) and a weekly `host-compat.yml`
  that installs the newest Hermes tag and runs the witnesses.
- The drive-letter deploy test runs on Windows only.

## [1.8.1.2] — 2026-09-24 — smarter reading, same non-stop agent

**In one line:** the agent still never stops on a quota; KAME now reads the
wait time in more places and wastes fewer calls.

- **Better detection.** When a provider says how long to wait — in a header,
  in the error body, or in plain words like "try again in 7s" — KAME obeys it.
  1.8.1.1 missed the plain-words and body cases and waited a fixed 30s instead.
- **Fewer wasted calls.** A ChatGPT/Codex plan that says "back in 3.5 hours"
  is no longer re-tried every 30 seconds; the key rests up to the one-hour cap.
- **Better judgment.** If *every* key says "your plan does not include this"
  or "your country needs billing", the turn shows that message instead of
  waiting forever — waiting can never fix those. Quota and rate limits still
  wait and come back on their own, exactly as before.
- **Same brain as Agent Zero.** Both ports now give the same answer on all
  1,984 real errors recorded by the author (checked by a new tool).
- **Tested for real:** hours of live agent turns on 14 Gemini and 2 NVIDIA
  keys through the running Hermes gateway, plus every existing test suite.

## [1.8.1.1] — 2026-09-22 — reliability patch

- **Clear pool reports the truth.** Shared health, the ledger, the receipt
  journal and Hermes' own exhausted marks must all clear; a persistence or host
  failure is surfaced instead of returning a successful reset.
- **Recorder redaction is stricter.** Structured and textual credentials,
  Authorization values, passwords and refresh tokens are removed before
  evidence is stored, while quota identifiers remain available to classification.
- **The optional stream-silence timeout is per call.** It now uses a ContextVar
  read through Hermes' in-call timeout reader instead of temporarily mutating a
  process-global environment variable, so concurrent calls cannot race or
  restore one another's values. An explicit Hermes timeout still wins.
- **Current Hermes compatibility was re-checked.** The installer now shares the
  loader's manifest-version cap; KAME stays on manifest v1 because it needs no
  v2-only syntax and this preserves older installer compatibility.
- **Dispatch preserves evidence.** HTTP 498 is server capacity; plan entitlement,
  Gemini billing preconditions and Anthropic spend limits remain account failures
  even on HTTP 400. Gateway model/channel denials do not retire credentials.
- **The unsized delay dial is honored.** A generic classifier default is no longer
  passed off as a provider deadline. Named windows, explicit retry hints and the
  bare-Gemini 1..64s ladder retain their own rules.
- Relayed moderation remains terminal; other upstream relay failures retain
  Hermes host ownership instead of penalizing the aggregator credential.
- Desktop's host-marked unified-package mirror is no longer reported as an
  obsolete duplicate. Deployment preserves that host-managed panel.
- Final validation: 2,883 Hermes tests passed, installed-host gates passed,
  and short CLI turns answered with Gemini 3.6/3.7/3.8 and NVIDIA Kimi K3.
  Agent Zero installation and long owner conversations remain separate.

---

## [1.8.1.0] — 2026-09-21 — error-reader release baseline

**Picks the key**

- The healthiest key for every call, not only after a failure: fewest requests
  in the last 60 seconds wins, least recently used breaks the tie.
- Several keys in one provider field, comma-separated. Health is kept per
  `provider:model`, so a key spent on one model still serves the others.
- KAME never switches you to another model.

**Reads every refusal from its own evidence** — the payload, never the provider's name

- Built from **13,561 real refusals** (311 distinct messages) recorded from
  Gemini, NVIDIA, OpenRouter, Anthropic and OpenAI-compatible endpoints, and
  graded during development against an independent answer key of **68 error
  shapes from 12 providers and gateways** — Google Gemini, OpenAI, OpenAI
  Codex, Anthropic, NVIDIA, OpenRouter, Groq, DeepSeek, AIHubMix, TokenRouter,
  ZenMux and GLM — sorted into **11 kinds of error**.

- A stated wait (`retryDelay`, `Retry-After`, a reset header) is obeyed to the
  second and never multiplied.
- Gemini's bare `429 RESOURCE_EXHAUSTED` — no number at all — rests the key
  **1s, then 2, 4, 8, 16, 32, 64s** on each repeat, back to 1s the moment it
  answers. Switch: `KAME_UNSIZED_BACKOFF`.
- Any other throttle with no number rests **20–30s**. Measured: a refused key
  retried within 30s answered 0 of 73 times.
- A daily quota re-probes in **5 minutes** while other keys still answer, and
  rests **1 hour** once the whole pool has gone 20 minutes without an answer.
- An account-wide limit benches that credential on every model of the
  provider; tokens-per-minute is its own window.
- A **5xx** rests 1s and never escalates. A **timeout** rotates without resting
  the key.
- An invalid or revoked key leaves the rotation and comes back by itself when
  replaced; a 403 for one model skips only that model.
- **No key is held longer than one hour** (`max_hold_seconds`), whatever set
  the hold.

**Keeps the turn alive**

- When every key is resting, it waits for the first one back and says so,
  instead of failing the turn.
- An answer cut mid-stream is continued on another key and joined into one
  reply.
- Several Hermes profiles share one health file; only key hashes are written.

**What you see**

- A status-bar chip, a Desktop panel (overview, events, settings) and the
  `/kame` and `/kame-keys` commands. A key is never printed in full.
- The Desktop panel ships inside the package at `desktop/plugin.js` and is
  turned on in Desktop **Settings → Plugins**; KAME writes nothing outside its
  own install folder to put it there.
- **Clear pool** starts every key from zero: it also releases the holds in the
  shared health file, KAME's ledger on disk and Hermes' own "exhausted" mark on
  each pooled key.
- `/kame-keys add|import` write to `~/.hermes/auth.json`, after saving a
  plaintext backup `auth.json.kame-<timestamp>.bak` beside it (last 5 kept).

**Verified**

- Works on Hermes **0.21.1 and 0.21.3**. 2,834 offline tests;
  `hermes plugins validate` passes with the security scan **safe**; Hermes'
  own pool and error-classification suites are unchanged by KAME; 12/12
  runtime contracts against the real turn loop.
- Build fingerprint `0101a50d447a` (the same on every copy, whatever its line endings), shown in `/kame` and the panel header.
