"""
STEP 4 — Generate one image per scene, with CHARACTER CONSISTENCY.

Each scene names the characters in it; their canonical look is pulled from
content/characters.json and injected into the prompt verbatim (see _prompt.py),
so Krishna/Arjuna/Dhritarashtra look the SAME in every shloka and every video.
Only setting / action / shot change between scenes.

Engines (images.engine in config.yaml):
  • placeholder  — no download, draws a captioned gradient card (pipeline test)
  • flux-schnell — FLUX.1-schnell (Apache-2.0, commercial OK). Best quality. GPU.
  • sdxl         — Stable Diffusion XL base (OpenRAIL++). Mid-weight.
  • sd15         — Stable Diffusion 1.5 (OpenRAIL-M). Smallest, CPU-friendly.

Flags:
  --prompts-only   print the composed prompts and exit (no model, no download)

Output: output/scene_XX/image.png
"""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _util import load_config, load_script, scene_dir, banner

ROOT_DIR = Path(__file__).resolve().parent.parent
from _prompt import load_characters, compose, CLIP_BUDGET
from _providers import generate_remote, REMOTE


def gen_size(cfg):
    im = cfg.get("images", {})
    return int(im.get("width", 1024)), int(im.get("height", 1024))


def scene_seed(cfg, sc, composed):
    """character mode -> same characters share a seed (faces stay consistent);
    scene mode -> every scene gets its own seed (more variety, less consistency)."""
    base = int(cfg["images"].get("seed", 42))
    mode = cfg["images"].get("seed_mode", "character")
    if mode == "character" and composed["seed_offset"]:
        return base + composed["seed_offset"]
    return base + int(sc.get("id", 0))


# Remote providers that serve FLUX (T5 encoder, ~512-token window).
FLUX_PROVIDERS = {"cloudflare", "together", "hf", "nvidia", "pollinations"}


def build_all(cfg, scenes, engine=None):
    """FLUX uses a T5 encoder (~512 tokens) so it gets the full description.
    SD1.5/SDXL use CLIP, which hard-truncates at 77 tokens, so they get a
    compact prompt that actually fits instead of being silently chopped.
    The budget follows the PROVIDER too: a remote FLUX endpoint takes the full
    text even when images.engine still names a local SD model."""
    bible = load_characters()
    engine = engine or cfg["images"].get("engine", "placeholder")
    provider = cfg["images"].get("provider", "local")
    is_flux = engine == "flux-schnell" or (
        provider != "local" and provider in FLUX_PROVIDERS)
    budget = None if is_flux else CLIP_BUDGET
    out = []
    for sc in scenes:
        c = compose(sc, bible, cfg["images"].get("style_suffix", ""), budget=budget)
        if c["missing"]:
            sys.exit(f"Scene {sc.get('id')}: unknown character(s) {c['missing']}. "
                     f"Add them to content/characters.json.")
        c["seed"] = scene_seed(cfg, sc, c)
        c["scene"] = sc
        c["ref"] = reference_for(bible, sc)
        out.append(c)
    return out


def reference_for(bible, sc):
    """Path to the canonical portrait of this scene's FIRST character, if one
    exists on disk. That portrait is what locks the character's face."""
    from _prompt import resolve_character
    for key in (sc.get("characters") or []):
        ch = resolve_character(bible, key)
        if not ch:
            continue
        rel = ch.get("reference_image")
        if not rel:
            continue
        p = ROOT_DIR / rel
        if p.exists():
            return p
    return None


# ─────────────────────────── placeholder (no models) ─────────────────────────
def gen_placeholder(cfg, composed):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    W, H = gen_size(cfg)
    palettes = [((18, 24, 64), (120, 72, 20)), ((40, 10, 50), (200, 140, 30)),
                ((10, 40, 40), (180, 120, 40)), ((30, 20, 60), (210, 90, 40))]
    try:
        f_big = ImageFont.truetype("DejaVuSans-Bold.ttf", 40)
        f_sm = ImageFont.truetype("DejaVuSans.ttf", 24)
    except Exception:
        f_big = f_sm = ImageFont.load_default()
    for i, c in enumerate(composed):
        sc = c["scene"]
        top, bot = palettes[i % len(palettes)]
        t = np.linspace(0.0, 1.0, H)[:, None]
        row = np.array(top, float)[None, :] + (np.array(bot, float) - np.array(top, float))[None, :] * t
        arr = np.repeat(row[:, None, :], W, axis=1).astype("uint8")
        img = Image.fromarray(arr, "RGB")
        d = ImageDraw.Draw(img)
        d.text((50, 60), f"Scene {sc['id']} — {sc.get('verse_ref','')}", font=f_big,
               fill=(255, 230, 160))
        d.text((50, 120), "characters: " + (", ".join(c["characters"]) or "(scenery)"),
               font=f_sm, fill=(255, 210, 140))
        words, line, y = c["prompt"].split(), "", H - 420
        for w in words[:70]:
            if len(line) + len(w) > 58:
                d.text((50, y), line, font=f_sm, fill=(230, 230, 230)); y += 30; line = ""
            line += w + " "
        if line:
            d.text((50, y), line, font=f_sm, fill=(230, 230, 230))
        out = scene_dir(cfg, sc["id"]) / "image.png"
        img.save(out)
        print(f"  scene {sc['id']}: placeholder → {out}")


# ─────────────────────────── diffusers (FLUX / SDXL / SD1.5) ─────────────────
def pick_device(cfg):
    dev = cfg["images"].get("device", "auto")
    if dev != "auto":
        return dev
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


def gen_diffusers(cfg, composed, engine):
    from PIL import Image
    import torch
    device = pick_device(cfg)
    dtype = torch.float16 if device in ("cuda", "mps") else torch.float32
    steps = int(cfg["images"]["steps"])
    guidance = float(cfg["images"]["guidance"])
    W, H = gen_size(cfg)
    print(f"  engine={engine} device={device} dtype={dtype} size={W}x{H}")

    if engine == "flux-schnell":
        from diffusers import FluxPipeline
        pipe = FluxPipeline.from_pretrained(cfg["images"]["flux_model"], torch_dtype=dtype)
    elif engine == "sdxl":
        from diffusers import StableDiffusionXLPipeline
        pipe = StableDiffusionXLPipeline.from_pretrained(
            cfg["images"]["sdxl_model"], torch_dtype=dtype, use_safetensors=True)
        if steps < 20:
            steps, guidance = 28, 6.0
    else:  # sd15
        from diffusers import StableDiffusionPipeline
        pipe = StableDiffusionPipeline.from_pretrained(
            cfg["images"].get("sd15_model", "stable-diffusion-v1-5/stable-diffusion-v1-5"),
            torch_dtype=dtype, safety_checker=None, requires_safety_checker=False)
        if steps < 15:
            steps, guidance = 25, 7.5

    # ── CHARACTER LOCK: IP-Adapter conditions generation on a reference
    # portrait, so the same face/costume carries across every scene. ──
    use_ipa = bool(cfg["images"].get("ip_adapter", False)) and \
        any(c.get("ref") for c in composed)
    if use_ipa:
        sub, weight = ("sdxl_models", "ip-adapter_sdxl.bin") if engine == "sdxl" \
            else ("models", "ip-adapter_sd15.bin")
        try:
            pipe.load_ip_adapter("h94/IP-Adapter", subfolder=sub, weight_name=weight)
            pipe.set_ip_adapter_scale(float(cfg["images"].get("ip_adapter_scale", 0.7)))
            print(f"  IP-Adapter loaded ({weight}) scale="
                  f"{cfg['images'].get('ip_adapter_scale', 0.7)}")
        except Exception as e:
            print(f"  ⚠ IP-Adapter unavailable ({e}); continuing text-only")
            use_ipa = False

    if cfg["images"].get("low_vram", True) and device == "cuda":
        pipe.enable_model_cpu_offload()
    else:
        pipe = pipe.to(device)
    try:
        pipe.set_progress_bar_config(disable=True)
    except Exception:
        pass

    for c in composed:
        sc = c["scene"]
        gen = torch.Generator(device="cpu").manual_seed(int(c["seed"]))
        print(f"  scene {sc['id']}: chars={c['characters'] or '(scenery)'} "
              f"seed={c['seed']} tokens={c['tokens']}")
        kw = dict(prompt=c["prompt"], width=W, height=H,
                  num_inference_steps=steps, guidance_scale=guidance, generator=gen)
        if engine != "flux-schnell":
            kw["negative_prompt"] = c["negative"]
        if use_ipa:
            from diffusers.utils import load_image
            if c.get("ref"):
                kw["ip_adapter_image"] = load_image(str(c["ref"]))
                print(f"    locked to reference {c['ref'].name}")
            else:
                kw["ip_adapter_image"] = Image.new("RGB", (224, 224), (0, 0, 0))
        image = pipe(**kw).images[0]
        out = scene_dir(cfg, sc["id"]) / "image.png"
        image.save(out)
        print(f"    → {out}")


def main():
    cfg = load_config()
    scenes = load_script(cfg)["scenes"]
    engine = cfg["images"]["engine"]
    composed = build_all(cfg, scenes, engine)

    if "--prompts-only" in sys.argv:
        for c in composed:
            sc = c["scene"]
            print(f"\n=== scene {sc['id']} [{sc.get('verse_ref','')}] "
                  f"seed={c['seed']} tokens={c['tokens']}"
                  f"{'/77' if c['compact'] else ' (full)'} "
                  f"chars={c['characters'] or '(scenery)'}")
            print(c["prompt"])
        print(f"\n({len(composed)} prompts composed; no images generated)")
        return

    provider = cfg["images"].get("provider", "local")
    if provider != "local":
        for c in composed:
            sc = c["scene"]
            out = scene_dir(cfg, sc["id"]) / "image.png"
            print(f"  scene {sc['id']}: {provider} → {out.name} "
                  f"(chars={c['characters'] or '(scenery)'})")
            generate_remote(provider, cfg, c["prompt"], c["negative"],
                            *gen_size(cfg), c["seed"], out, c.get("ref"))
        print(f"✓ images ready for {len(composed)} scene(s) via {provider}")
        return

    if engine == "placeholder":
        gen_placeholder(cfg, composed)
    elif engine in ("flux-schnell", "sdxl", "sd15"):
        try:
            import torch  # noqa
        except ImportError:
            sys.exit("PyTorch not installed — see https://pytorch.org, or use "
                     "images.engine: placeholder to test without models.")
        gen_diffusers(cfg, composed, engine)
    else:
        sys.exit(f"Unknown images.engine: {engine}")
    print(f"✓ images ready for {len(composed)} scene(s)")


if __name__ == "__main__":
    banner("STEP 4 — Generate images")
    main()
