# Meddah Pipeline — an AI video production line on free tiers

> **TR özet:** Bu repo, Osmanlı tarihi anlatan YouTube kanalı *Meddahın Defteri* için kurduğum yapay zekâ üretim hattının seçilmiş çekirdeğidir. Bir senaryo dosyasından seslendirme (Gemini TTS), ses doğrulama (Whisper), görsel üretim (Gemini web otomasyonu), 2.5D montaj (ffmpeg), dikey Shorts, kapak ve yükleme paketi üretir. Bulutta GitHub Actions ile çalışan iki ajan paylaşım yapar, metrik toplar ve haftalık ders çıkarır. Ekim–Aralık 2026 arasında **96 video, 74 bin+ izlenme** üretildi; hepsi ücretsiz API katmanlarıyla.

One command turns a Turkish script into a narrated, subtitled, animated history video, its vertical Shorts, thumbnail and upload package. Two cloud agents publish on schedule, collect metrics and write a weekly "lessons learned" playbook.

Built and operated for **Meddahın Defteri**, a Turkish YouTube channel telling Ottoman history stories in a 2D miniature-painting style.

| Thumbnail | Scene (generated) | Narrator character |
|---|---|---|
| ![thumbnail](docs/img/thumbnail.jpg) | ![scene](docs/img/scene-S13.jpg) | ![narrator](docs/img/scene-S25A.jpg) |

## Results (15 Oct – 9 Dec 2026)

- **96 videos** published on YouTube (12 long-form episodes of ~10 min, 84 Shorts), **74,133 views**, 96 subscribers. Source: the pipeline's own metrics log (`cloud/defter.py`).
- **36 episode scripts** with scene lists, image plans and character profiles.
- **Zero paid API spend.** Everything runs on free tiers: Gemini TTS, Gemini text and vision, YouTube Data API, GitHub Actions.
- A daily morning report went to Telegram; a weekly job wrote at most 3 data-backed lessons to a playbook.

Honest outcome: long-form retention was low (average view duration 25–35 %), so long videos were stopped in December and the channel moved to self-contained Shorts. The Instagram account was closed by Meta on 19 Nov 2026, which ended the automated Instagram agent. Both are covered in [docs/case-study.md](docs/case-study.md).

## Architecture

```mermaid
flowchart LR
  subgraph Authoring
    S[senaryo.md<br/>script + scene list] --> PC[on_kontrol.py<br/>pre-TTS text lint]
    S --> GP[gorsel-plani.json<br/>image prompts]
  end
  subgraph Images["Images (Gemini web, browser automation)"]
    GP --> PJ[plan_js.py] --> GQ[gemini_kuyruk.js<br/>queue in the page]
    GQ --> IMG[(gorseller/*.jpg)]
    IMG --> QA1[kopya_bul.py<br/>dHash duplicates]
    IMG --> QA2[donem_denetimi.py<br/>vision audit: anachronisms]
  end
  subgraph Audio
    PC --> TTS[tts.py<br/>Gemini TTS, multi-speaker]
    TTS --> V[ses_dogrula.py<br/>Whisper + diff vs script]
    V -->|mismatch| P[ses_yama.py<br/>re-read one sentence]
  end
  subgraph Render
    TTS --> M[montaj.py<br/>timing, 2.5D clips, ASS subs, ffmpeg]
    IMG --> M
    SFX[sfx.py<br/>synthesized SFX] --> M
    G[grafik.py<br/>animated maps] --> M
    M --> SH[shorts.py / ozel_shorts.py<br/>9:16 Shorts]
    M --> TH[thumbnail.py]
    M --> TR[ceviri.py<br/>EN title + CC]
  end
  subgraph Cloud["Cloud agents (GitHub Actions)"]
    T[tellal.py<br/>hourly publisher] 
    D[defter.py<br/>metrics + Telegram report + weekly lessons]
  end
  SH --> T
  M --> Y[(YouTube upload package)]
  Y --> D
  OPS[ops/: nightly runner, quota-aware scheduler,<br/>GPU temperature guard, low-priority renders] -.-> TTS
  OPS -.-> M
  H[saglik.py<br/>daily health check] -.-> Cloud
```

`pipeline/uret.py` runs the episode stages in order: `ses` (TTS) → `dogrula` (verify) → `montaj` (render) → `shorts` → `thumbnail`. Every stage resumes from cache, so a quota stop is not a failure: the same command continues the next day.

More detail: [docs/architecture.md](docs/architecture.md).

## Engineering highlights

- **Quota-aware, resumable pipeline.** Gemini TTS free tier allows only a few requests per day. `tts.py` stops cleanly on a daily-quota error (`GunlukKotaDoldu`), keeps every finished part, and `ops/gece6.sh` restarts at the moment the quota resets (Pacific midnight, with US daylight-saving handled by hand because Git Bash has no zoneinfo). A PID lock stops two runners from spending the same quota.
- **Verify generated audio against the script.** `ses_dogrula.py` transcribes each part with `faster-whisper` and diffs it word by word with `difflib`, so skipped or invented sentences are found without listening to 10 minutes of audio. `ses_yama.py` re-reads only the broken sentence (1 request instead of a whole part).
- **Lint before you spend quota.** `on_kontrol.py` checks a script before TTS: numbers spelled out, years present in the source episode, question marks only in the last line, emphasis markers closed, referenced images and SFX present.
- **Vision model as a period-accuracy reviewer.** Viewers spotted anachronisms in generated images (e.g. crescent flags in a Byzantine palace). `donem_denetimi.py` sends each image with its scene description and year to a Gemini vision model and returns structured JSON; only "high severity" issues are fixed.
- **Browser automation for a web-only feature.** Image generation was available only in the Gemini web app. `gemini_kuyruk.js` runs a queue inside the page, captures full-size images from network responses, and works around Chrome's background-tab timer throttling with a near-silent `AudioContext`. `kopya_bul.py` uses a 64-bit dHash to catch the model returning an edited copy of the previous image.
- **Deterministic render cache.** `montaj.py` keys each scene clip by a SHA-1 of the image bytes plus every render parameter and renders clips in a `ProcessPoolExecutor`; changing one scene re-renders one clip. Audio is normalised to YouTube's −14 LUFS.
- **No copyrighted audio.** `sfx.py` synthesises the sound effects library (cannons, swords, crowds, rain, mehter drums) with NumPy/SciPy.
- **Agents with guardrails.** `cloud/defter.py` follows simple rules: code computes the numbers and the LLM only interprets them; LLM output must be JSON and pass a validator; a lesson needs at least two examples; every learned rule is a visible git diff.
- **Ops on a home PC.** `ops/oncelik.py` lowers render priority (it also fixes a real ctypes bug, see the docstring); `ops/gpu_isi_bekci.py` reads AMD GPU temperatures through the driver's ADL library and stops the local video model before the card overheats.

## Repository layout

```
pipeline/   episode production: TTS, verification, render, Shorts, thumbnail, QA, browser queue
cloud/      GitHub Actions agents: publisher (tellal.py) and metrics/report/learner (defter.py)
            cloud/.github/workflows/ holds their cron workflows (inactive in this repo)
ops/        nightly runner, process priority, GPU temperature guard
examples/   one real episode (script, render config, image plan) and the visual style guide
docs/       case study, architecture notes, images
```

This is a **curated excerpt** of a private working repo (63 tools, ~12k lines). It is meant to be read, not run end to end: the media, character reference sheets, voice files and some helper modules are not included. References to these modules are left in the code: `takvim.py` (multi-platform calendar), `paket.py` (upload packages), `kesit.py`, `shorts_kapak.py`, `thumbnail_stil.py`, `temizle.py`, `ajanda.py`, `yama_kuyrugu.py`, `tellal.py` (local helper).

## Tech stack

Python 3.12 · Google Gen AI SDK (Gemini TTS, text, vision) · faster-whisper · ffmpeg / libass · Pillow · NumPy / SciPy · OpenCV · Blender (experiments) · JavaScript (in-page automation) · Bash · GitHub Actions · Instagram Graph API · YouTube Data & Analytics API · Telegram Bot API

## How it was built

I designed and operated the system and made the product decisions. Most of the code was written with AI coding agents (Claude Code, Codex) under my direction, reviewed and run on my machine every day. The case study explains the decisions and the failures, not only the code.

## Glossary (code is in Turkish)

| Turkish | Meaning |
|---|---|
| bölüm | episode |
| senaryo | script |
| sahne | scene |
| ses / seslendirme | audio / voice-over |
| doğrula | verify |
| montaj | edit / render |
| görsel, görseller | image(s) |
| kesit | clip cut from an episode |
| kapak | cover / thumbnail |
| takvim | schedule |
| kota | quota |
| denetim | audit |
| sağlık | health check |
| Tellal | town crier: the publishing agent |
| Defter | notebook: the metrics agent |
| Meddah | traditional Turkish storyteller, the channel's narrator |

## Running a stage

```bash
pip install -r requirements.txt   # plus ffmpeg on PATH
cp .env.example .env              # add GEMINI_API_KEY
python pipeline/on_kontrol.py <short-script>.json     # lint a script before TTS
python pipeline/kopya_bul.py <episode-dir>            # find duplicate images
python pipeline/sfx.py                                # build the SFX library
python pipeline/uret.py bolumler/<episode>            # full episode (needs media)
```

## License

[MIT](LICENSE)
