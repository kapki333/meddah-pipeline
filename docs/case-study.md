# Case study: building an AI video channel on free tiers

## Context

In October 2026 I started *Meddahın Defteri*, a Turkish YouTube channel that tells Ottoman history as illustrated stories narrated by a traditional storyteller (*meddah*). The constraints:

- **Budget: zero.** No paid APIs, no cloud bills. Free tiers only.
- **One person.** I needed to produce at a channel's pace (several videos a week), not a hobby's pace.
- **Accuracy matters.** History viewers notice mistakes, and the comments say so.

The goal was a pipeline where a script goes in and a publishable package comes out, with the expensive human work moved to review and decisions.

## Problem 1: the free tier gives a few TTS requests per day

A 10-minute episode is ~1,100 words split into ~25 parts, often with dialogue between several characters. The Gemini TTS free tier allowed roughly 10 requests per model per day, and failed requests count too.

**Decisions**

- Make every stage **resumable**. `tts.py` writes each part as soon as it is ready and records it in `manifest.json`. On a daily-quota error it raises `GunlukKotaDoldu` and the orchestrator exits with a message, not a stack trace. Running the same command tomorrow continues.
- **Schedule around the reset.** I observed that the quota resets at Pacific midnight, not local midnight. `ops/gece6.sh` computes that moment every day, including US daylight-saving changes, and starts work 5 minutes later. Before this fix, winter starts hit 429 errors and the whole day's quota was lost.
- **Never spend quota on a known-bad script.** `on_kontrol.py` lints text before TTS (numbers, years, punctuation, missing assets).
- **Repair, don't regenerate.** `ses_yama.py` re-reads one sentence and splices it in: 1 request instead of a whole part.

**Result:** about one full episode of narration per day on free quota, with no manual restarts.

## Problem 2: generated audio silently skips or invents text

TTS models sometimes drop a sentence, repeat one, or read the style instruction aloud. In one case a character's voice description was voiced as dialogue.

**Decision:** treat generated audio as untrusted output and test it. `ses_dogrula.py` transcribes every part with Whisper (`small`, CPU, int8) and diffs it word by word against the script. Differences of 4+ words are reported with both texts. Style prompts were rewritten as plain sentences under a separate heading so the model stops reading them aloud.

## Problem 3: the image model only existed in a web app

Image generation of the needed quality was available in the Gemini web app, not in the free API.

**Decision:** automate the page carefully instead of switching tools.

- `plan_js.py` turns an episode's image plan into a JS array; `gemini_kuyruk.js` runs it as a queue inside the page.
- Full-size images are captured from the page's own network responses.
- Chrome throttles timers in background tabs to about once a minute, which stalled the queue. A tab playing audio is not throttled, so the queue starts a near-silent `AudioContext` oscillator on the first real click.
- After 2–3 images in one chat the model returned an edited copy of the previous image. Each image now gets a fresh chat, and `kopya_bul.py` flags near-duplicates by 64-bit dHash distance (0–6 = copy, measured on real data).

## Problem 4: anachronisms in generated images

Viewers spotted a crescent-and-star banner in a Byzantine palace and minarets in pre-conquest Istanbul.

**Decisions**

- Prompt-level fixes found by testing: give the year explicitly, avoid city names that trigger minarets, describe banners as "plain red without symbols". Some negative phrases ("no modern Turkish flag") made the model refuse every request, so they were removed.
- `donem_denetimi.py` sends each image to a vision model with its scene description, the episode year and the narration, and stores a JSON verdict per image. When the daily vision quota ran out after ~60 images, I switched to numbered contact sheets (`izgara_bolum.py`) and checked them by eye. Around 50 frames were fixed before publishing.

## Problem 5: rendering on a home PC

Renders run on the same PC I work on, and a local video model (Wan 2.2 via ComfyUI) froze the machine once.

- `montaj.py` caches each scene clip by a SHA-1 of the image and its render parameters, renders clips in parallel processes and only re-renders what changed.
- `ops/oncelik.py` drops render processes to low priority. The first version used untyped `ctypes` calls; on 64-bit Windows the pseudo-handle was truncated and the call failed silently. Declaring the return type fixed it.
- `ops/gpu_isi_bekci.py` reads hotspot and memory temperatures through AMD's ADL library (the vendor CLI did not work on this machine) and stops the ComfyUI process if a limit is crossed.

## Problem 6: publishing and learning without being at the computer

Two agents run on GitHub Actions:

- **Tellal** (publisher, hourly cron): builds a 14-day queue from the media stock (stored as a GitHub Release) and publishes Reels and carousels through the Instagram Graph API.
- **Defter** (metrics, daily and weekly): collects YouTube and Instagram numbers into CSV, sends a morning report to Telegram, and once a week writes at most three lessons to `PLAYBOOK.md`.

Guardrails for the learning step: code computes the facts and the LLM only interprets them; the LLM must return JSON that passes a validator; a lesson needs at least two examples; every lesson is a git commit that I can read and revert.

## What did not work

- **Long-form retention.** Average view duration was 25–35 % and only about half of viewers stayed past 30 seconds. An attempt to fix the opening by re-editing was rejected as disjointed. In December I stopped long videos.
- **Clips cut from episodes.** Shorts cut from long episodes lacked context and viewers did not understand them. They were replaced by self-contained 120–150-word stories with a clear who/where/when in the first sentence.
- **Instagram.** On 19 Nov 2026 Meta closed the account under Community Standards, with no appeal. Likely factors: a new account posting frequently through the API, AI-generated content, battle scenes. The publisher was disabled the same day; the pipeline kept working for YouTube.
- **Animated motion.** I tested a local video model (Wan 2.2) and 2.5D Blender cut-out puppets. Both were slower and less consistent than still illustrations with slow camera moves, so I reverted to stills.

## Numbers

15 Oct – 9 Dec 2026: 96 videos (12 long, 84 Shorts), 74,133 views, 96 subscribers, 36 episode scripts, zero API cost.

## What I would do differently

- Validate the format with 5 cheap Shorts before building a 10-minute long-form pipeline.
- Keep the first Instagram weeks manual and slow before automating posting.
- Put the pipeline behind a small config schema (JSON Schema or Pydantic) instead of free-form JSON, so mistakes fail early.
- Write tests for the pure functions (text normalisation, timing, quota-reset calculation) from day one.
