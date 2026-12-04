# Geeta Shorts — complete step-by-step guide

Everything here is **free**. Three routes; pick by what hardware you have.

| Route | You need | Quality | Speed | Character lock |
|---|---|---|---|---|
| **A — Local** | a PC, GPU optional | ★★★★★ with FLUX on GPU | fast on GPU, slow on CPU | ✅ IP-Adapter |
| **B — Free cloud API** | just an API key | ★★★★☆ | seconds | ⚠️ text + seed only |
| **C — Free cloud GPU** | a browser | ★★★★★ | fast | ✅ IP-Adapter |

**Recommendation:** Route **C** (Google Colab / Kaggle free GPU) gives you
FLUX quality *and* the character lock, with no hardware and no credits.

---

## Step 0 — Install

```bash
cd geeta-shorts
bash setup.sh                 # venv + deps
cp .env.example .env          # only if using Route B
```
`ffmpeg` is required: `brew install ffmpeg` / `sudo apt install ffmpeg fonts-noto`.

> **Never commit `.env`.** It is gitignored. If a key ever appears in chat, a
> screenshot, or a commit, **rotate it immediately** — assume it is public.

---

## Step 1 — Write the shloka script

Create `content/script_<chapter>_<verse>.json`. Each scene = one image.
See `content/script_gita_1_1.json` for a working 6-scene example.

```json
{
  "id": 2,
  "verse_ref": "1.1a",
  "sanskrit": "धृतराष्ट्र उवाच |",
  "narration": "धृतराष्ट्र उवाच।",
  "characters": ["dhritarashtra"],          ← WHO (locked by the bible)
  "shot": "dramatic close-up portrait",     ← framing
  "action": "the blind king raises his face and speaks",
  "setting": "shadowed palace hall, shaft of golden light",
  "audio": ""                                ← your recording, or blank for TTS
}
```

Point `config.yaml → project.script` at your file. 5–6 scenes ≈ a 30–45s Short.

---

## Step 2 — Lock your characters (the important part)

Consistency is built in **three layers**. Use all three.

### Layer 1 — the character bible (already done)
`content/characters.json` holds a fixed description for 13 figures plus a global
style. Injected verbatim into every prompt, every shloka. **Edit once, applies
everywhere.** Add a new character by copying an existing block.

### Layer 2 — seed lock
`seed_mode: character` makes scenes with the same cast share a seed.

### Layer 3 — reference portrait + IP-Adapter ← the one that actually works
Text alone cannot guarantee an identical face. Give each character **one
canonical portrait**, and the model copies that identity into every scene.

```bash
# any image: your own render, concept art, a frame you liked
python tools/add_portrait.py dhritarashtra my_king.png
# crop a face out of a wider image (fractions of width: centre-x centre-y half)
python tools/add_portrait.py krishna wide.png --box 0.47 0.42 0.12
```
Then in `config.yaml`:
```yaml
images:
  ip_adapter: true
  ip_adapter_scale: 0.7     # 0.5 looser / 0.9 very strict
```
**Verified working:** a reference portrait reproduced the same face, hair,
beard, tilak and maroon-and-gold costume across a throne-room scene and a
battlefield scene. Tune `ip_adapter_scale` — too high and every scene looks
like the portrait's pose; too low and the face drifts.

---

## Step 3 — Choose where to generate

### Route A — local (free forever)
```yaml
images:
  provider: "local"
  engine: "flux-schnell"    # best; or "sdxl", "sd15", "placeholder"
```
| engine | VRAM | notes |
|---|---|---|
| `flux-schnell` | ~12–16 GB (less quantized) | **best**, Apache-2.0, commercial OK, full 512-token prompts |
| `sdxl` | ~8 GB | good, IP-Adapter support |
| `sd15` | ~4 GB / CPU | fastest, weakest — smoke-test only |
| `placeholder` | none | tests the video pipeline with no downloads |

CPU works but is slow (~2.4 min/image for SD1.5 at 512px, measured).

### Route B — free cloud API (no GPU)
Put a key in `.env`, then:
```yaml
images:
  provider: "together"    # or nvidia | hf | pollinations
```
| provider | cost | get a key |
|---|---|---|
| `cloudflare` ⭐ | **free daily allowance**, FLUX-1-schnell, **~2s per image** — the best free option, verified working | dash.cloudflare.com → AI → Workers AI (needs `CF_API_TOKEN` + `CF_ACCOUNT_ID`) |
| `together` | **FLUX.1-schnell-Free** endpoint, genuinely free, rate-limited | api.together.ai |
| `nvidia` | free credits, hosts FLUX.1 | build.nvidia.com |
| `hf` | free monthly allowance | huggingface.co/settings/tokens — **tick "Make calls to Inference Providers"** or you get 403 |
| `pollinations` | free, **no key at all** | nothing to do |

**Measured:** all 6 scenes of Gita 1.1 generated through Cloudflare in **15 s**
total, at 1024x1024 FLUX quality. The same 6 took **864 s** on a local CPU with
SD1.5 and looked far worse. Cloudflare is the recommended starting point.

⚠️ Two limits on remote providers:
- They can't use IP-Adapter, so the hard face lock is local-only.
- Cloudflare's FLUX endpoint accepts **only `prompt` and `steps`** — `width`,
  `height` and `seed` are rejected (HTTP 400) and output is a fixed 1024x1024,
  which step 5 crops to 9:16 anyway. With no seed, consistency there rests on
  the bible text alone.

**Best of both:** generate with Cloudflare while writing and reviewing scripts
(seconds per iteration), then re-run the hero shots locally with
`provider: local`, `engine: flux-schnell`, `ip_adapter: true` for a locked face.

### Route C — free cloud GPU (best of both) ⭐
Google Colab or Kaggle give free GPU hours. You get FLUX **and** IP-Adapter.
```python
!git clone <your repo> && cd geeta-shorts
!pip install -q torch diffusers transformers accelerate safetensors pyyaml
# set provider: local, engine: flux-schnell, ip_adapter: true
!python pipeline.py --steps 4
```
Kaggle gives ~30 GPU-hours/week; Colab's free T4 suits SDXL + IP-Adapter well.

### What about AWS / DeepSeek?
- **AWS** — Bedrock (SDXL, Nova Canvas) and SageMaker are **paid**; only a
  limited free tier. SageMaker **Studio Lab** is free but hard to get into.
  Not the cheap path. Use Route C instead.
- **DeepSeek** — a *text* model. Excellent and nearly free for writing the
  story, narration and scene breakdowns; its Janus image model is far behind
  FLUX. **Use DeepSeek for words, FLUX for pictures.**
- **Local LLM** — Ollama (`qwen2.5`, `llama3.1`) does the same job offline;
  set `llm.enabled: true`.

---

## Step 4 — Add detail to your images

Detail comes from the **scene**, not the character (the character is fixed).

1. **Write richer `action` + `setting`.** "dusty battlefield" → "dusty
   battlefield at golden hour, ornate chariot and four white horses behind,
   banners snapping, haze of dust in low sun".
2. **Use `shot`** to direct the camera: `extreme close-up`, `low angle hero
   shot`, `epic ultra-wide aerial`, `over-the-shoulder`.
3. **`image_prompt`** is a free-text field appended on top for one-off extras.
4. **Raise steps / resolution:** `steps: 4` (schnell) or `28` (SDXL);
   `width/height: 1024`. For Shorts, generate `832×1216` portrait.
5. **Edit the global look** via `style_presets` in `content/characters.json` —
   `cinematic` (photoreal, matches reference stills) or `devotional` (painting).
   Switch with `active_style`.
6. **Mind the token budget.** SD1.5/SDXL truncate at **77 tokens**; FLUX allows
   ~512. Always check:
   ```bash
   python steps/s4_images.py --prompts-only
   ```

**Keep one main character per scene.** Weaker models merge two people into one;
split a two-person moment into two shots.

---

## Step 5 — Run it

```bash
python pipeline.py --steps 4            # images only
python pipeline.py --only 5             # rebuild video
python pipeline.py                      # everything
```
| step | does |
|---|---|
| 1 script | validate / LLM-enrich the scene script |
| 2 tts | Kokoro narration for scenes with no audio |
| 3 transcribe | faster-whisper → caption timings |
| 4 images | generate one image per scene |
| 5 assemble | Ken Burns + burned captions + music → MP4 |

Output: `output/<name>_shorts.mp4` (1080×1920) and `_long.mp4` (1920×1080).

---

## Step 6 — Iterate

- Don't like one scene? Delete `output/scene_03/image.png`, tweak its
  `action`/`setting`, rerun step 4, then `--only 5`.
- Reuse the same `characters.json` for **every** shloka — that is what makes the
  series look like one show.
- Keep a `content/script_X_Y.json` per verse; the bible never changes.

## Licensing (for monetized uploads)
✅ FLUX.1-**schnell** (Apache-2.0), SDXL (OpenRAIL++), SD1.5 (OpenRAIL-M),
Kokoro (Apache-2.0), faster-whisper (MIT), FFmpeg.
❌ Avoid FLUX.1-**dev** and SD3.x — non-commercial licenses.
