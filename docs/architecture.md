# Architecture notes

## Episode folder (data contract)

Each episode lives in `bolumler/<NN-slug>/`. The pipeline reads and writes only inside it, plus shared channel assets.

| File | Written by | Read by | Purpose |
|---|---|---|---|
| `senaryo.md` | author | on_kontrol, tts, montaj | Script. `### S01` heading per scene, `- **Görsel:**` image note, `- **Hareket:**` camera note, `>` narration lines, `Name: line` dialogue. See `examples/episode-11/senaryo.md`. |
| `gorsel-plani.json` | author | plan_js | Per-scene image prompt and character references (`{"S01": {"ref": [...], "prompt": "..."}}`). |
| `gorseller/<Scene>.jpg` | Gemini web queue | montaj, QA tools | One image per scene. |
| `ses/manifest.json` + `ses/*.wav` | tts | ses_dogrula, montaj | Audio parts in order, each with its text, speaker and model. |
| `montaj.json` | author | montaj, shorts, uret | Render config: camera moves, depth strength, effects, SFX, titles, labels ("PLACE · DATE"), number cards, music, Shorts definitions, thumbnail. |
| `cikti/` | montaj and later stages | packaging | `<episode>.mp4`, `.srt`, chapter list, `zamanlama.json`, Shorts, thumbnail, `en/` translations, `donem-denetimi.json`. |

## Stages

1. **Lint** (`on_kontrol.py`): rule checks on text. Blocks TTS on an error.
2. **Voice** (`tts.py`): splits the script into narration and dialogue blocks. Narration uses one voice; dialogue uses Gemini's multi-speaker mode with per-character voices and a short style description from the character profiles. Long parts are split in two. Retries with back-off; a `PerDay` error raises `GunlukKotaDoldu`.
3. **Verify** (`ses_dogrula.py`): Whisper transcript vs script, `difflib.SequenceMatcher` opcodes, report differences of 4+ words.
4. **Render** (`montaj.py`):
   - timing: Whisper word timestamps for every audio part are matched to the script words to find each scene's start and end, cached in `zamanlama.json`;
   - clips: each scene is a 2.5D camera move over the still image (depth map + parallax, `animasyon.py`) or a code-drawn animated map (`grafik.py`), with optional atmosphere effects; clips are cached by SHA-1 key and rendered in a process pool;
   - subtitles and overlays: ASS (libass) for subtitles, speaker names, place/date labels, number cards and stamps;
   - audio: narration + music + SFX, loudness-normalised to −14 LUFS;
   - output: H.264 mp4 (AMD `h264_amf` hardware encoder or `libx264`), SRT, YouTube chapter list.
5. **Derivatives**: `shorts.py` (9:16 from cached clips), `ozel_shorts.py` (standalone Shorts from a JSON script with their own narration), `thumbnail.py`, `ceviri.py` (English title, description, CC via Gemini text).
6. **Package and schedule**: upload folders and a calendar spreadsheet (modules not included in this excerpt).

## Operations

- `ops/gece6.sh`: long-running daily loop. PID lock, computes the quota reset time, runs the day's TTS queue in publication order, then stops until tomorrow. Started by a Windows Scheduled Task at log-on.
- `pipeline/saglik.py`: read-only health check. Refreshes the calendar, checks the production line, the next days' files and the cloud agents, and writes `saglik.json` for the local dashboard.
- `ops/oncelik.py`, `ops/gpu_isi_bekci.py`: keep the PC usable during renders.

## Cloud agents

Both agents use Python 3.12 + `requests` on `ubuntu-latest`. State is committed back to their own repo (`durum/*.json`, `defter/*.csv`), so every change in state or learned rules is in git history. Secrets come only from GitHub Secrets (`PAGE_TOKEN`, `YT_*`, `TELEGRAM_*`, `GEMINI_API_KEY`). The workflow files are kept under `cloud/.github/workflows/` so they do not run in this repository.
