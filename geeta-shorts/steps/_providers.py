"""
Image-generation providers — local GPU/CPU *or* free cloud APIs.

Set `images.provider` in config.yaml:

  local         diffusers on your own machine (FLUX / SDXL / SD1.5). Free
                forever, supports IP-Adapter character lock. Needs a GPU to be
                fast.
  nvidia        NVIDIA NIM (build.nvidia.com) — free credits, hosts FLUX.1.
  together      Together AI — hosts "FLUX.1-schnell-Free", a genuinely free
                endpoint (rate-limited).
  hf            Hugging Face Inference Providers — free monthly allowance.
                The token MUST have the "Make calls to Inference Providers"
                permission or you get 403.
  cloudflare    Cloudflare Workers AI — FREE daily allowance, hosts
                FLUX-1-schnell, ~2s per 1024x1024 image. Best free option.
                Needs CF_API_TOKEN and CF_ACCOUNT_ID in .env.
  pollinations  Keyless, free, no signup. Lowest quality bar but zero setup.

Keys are read from the gitignored .env (never hard-code them).
"""
from __future__ import annotations
import base64
import io
import json
import os
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env():
    """Read KEY=VALUE pairs from .env into os.environ (without overwriting)."""
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def _need(var: str) -> str:
    load_env()
    v = os.environ.get(var, "").strip()
    if not v:
        raise SystemExit(
            f"{var} is not set. Copy .env.example to .env and put your key in it.")
    return v


def _post(url, payload, headers, timeout=300):
    import requests
    r = requests.post(url, json=payload, headers=headers, timeout=timeout)
    if r.status_code >= 400:
        raise RuntimeError(f"{url} -> HTTP {r.status_code}: {r.text[:400]}")
    return r


def _png(data: bytes, out: Path):
    from PIL import Image
    Image.open(io.BytesIO(data)).convert("RGB").save(out)
    return out


# ── providers ────────────────────────────────────────────────────────────────
def gen_nvidia(cfg, prompt, negative, W, H, seed, out: Path, ref=None):
    key = _need("NVIDIA_API_KEY")
    model = cfg["images"].get("nvidia_model", "black-forest-labs/flux.1-schnell")
    # NOTE: this endpoint rejects a `seed` field — consistency comes from the
    # character bible text and (optionally) a reference image, not the seed.
    payload = {"prompt": prompt, "mode": "base",
               "width": int(W), "height": int(H),
               "steps": int(cfg["images"].get("steps", 4))}
    r = _post(f"https://ai.api.nvidia.com/v1/genai/{model}", payload,
              {"Authorization": f"Bearer {key}", "Accept": "application/json"},
              timeout=int(cfg["images"].get("timeout", 300)))
    d = r.json()
    art = (d.get("artifacts") or d.get("data") or [])
    if not art:
        raise RuntimeError(f"no image in response: {str(d)[:300]}")
    b64 = art[0].get("base64") or art[0].get("b64_json")
    return _png(base64.b64decode(b64), out)


def gen_together(cfg, prompt, negative, W, H, seed, out: Path, ref=None):
    key = _need("TOGETHER_API_KEY")
    model = cfg["images"].get("together_model",
                              "black-forest-labs/FLUX.1-schnell-Free")
    payload = {"model": model, "prompt": prompt, "width": int(W),
               "height": int(H), "steps": int(cfg["images"].get("steps", 4)),
               "n": 1, "response_format": "b64_json"}
    if seed is not None:
        payload["seed"] = int(seed)
    if negative:
        payload["negative_prompt"] = negative
    r = _post("https://api.together.xyz/v1/images/generations", payload,
              {"Authorization": f"Bearer {key}"},
              timeout=int(cfg["images"].get("timeout", 300)))
    d = r.json()
    item = d["data"][0]
    if item.get("b64_json"):
        return _png(base64.b64decode(item["b64_json"]), out)
    import requests
    return _png(requests.get(item["url"], timeout=120).content, out)


def gen_hf(cfg, prompt, negative, W, H, seed, out: Path, ref=None):
    key = _need("HF_TOKEN")
    model = cfg["images"].get("hf_model", "black-forest-labs/FLUX.1-schnell")
    import requests
    payload = {"inputs": prompt,
               "parameters": {"width": int(W), "height": int(H)}}
    if negative:
        payload["parameters"]["negative_prompt"] = negative
    if seed is not None:
        payload["parameters"]["seed"] = int(seed)
    r = requests.post(f"https://router.huggingface.co/hf-inference/models/{model}",
                      json=payload, headers={"Authorization": f"Bearer {key}"},
                      timeout=int(cfg["images"].get("timeout", 300)))
    if r.status_code == 403:
        raise SystemExit(
            "HF returned 403. Your token lacks the 'Make calls to Inference "
            "Providers' permission. Create a new token at "
            "huggingface.co/settings/tokens with that box ticked.")
    if r.status_code >= 400:
        raise RuntimeError(f"HF HTTP {r.status_code}: {r.text[:300]}")
    return _png(r.content, out)


def gen_cloudflare(cfg, prompt, negative, W, H, seed, out: Path, ref=None):
    """Cloudflare Workers AI. Free daily allowance, FLUX-1-schnell, very fast.
    Note: this endpoint takes no reference image, so character consistency
    rests on the bible text + seed (FLUX follows text far better than SD)."""
    token = _need("CF_API_TOKEN")
    acct = _need("CF_ACCOUNT_ID")
    model = cfg["images"].get("cf_model", "@cf/black-forest-labs/flux-1-schnell")
    # This endpoint accepts ONLY prompt + steps. width/height/seed are
    # rejected with HTTP 400, and output is a fixed 1024x1024 (step 5 crops
    # it to 9:16 or 16:9 anyway). No seed means consistency here comes purely
    # from the character bible text -- FLUX follows text well, but for a hard
    # face lock use provider "local" with ip_adapter.
    payload = {"prompt": prompt,
               "steps": min(int(cfg["images"].get("steps", 4)), 8)}
    r = _post(
        f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}",
        payload, {"Authorization": f"Bearer {token}"},
        timeout=int(cfg["images"].get("timeout", 300)))
    d = r.json()
    if not d.get("success"):
        raise RuntimeError(f"cloudflare: {str(d.get('errors'))[:300]}")
    b64 = (d.get("result") or {}).get("image")
    if not b64:
        raise RuntimeError(f"cloudflare: no image in result {list(d.get('result') or {})}")
    return _png(base64.b64decode(b64), out)


def gen_pollinations(cfg, prompt, negative, W, H, seed, out: Path, ref=None):
    """Keyless and free — good for a quick look, no signup at all."""
    import requests
    q = urllib.parse.quote(prompt[:1500])
    url = (f"https://image.pollinations.ai/prompt/{q}"
           f"?width={int(W)}&height={int(H)}&nologo=true&model=flux")
    if seed is not None:
        url += f"&seed={int(seed)}"
    r = requests.get(url, timeout=int(cfg["images"].get("timeout", 300)))
    if r.status_code >= 400:
        raise RuntimeError(f"pollinations HTTP {r.status_code}")
    return _png(r.content, out)


REMOTE = {
    "cloudflare": gen_cloudflare,
    "nvidia": gen_nvidia,
    "together": gen_together,
    "hf": gen_hf,
    "pollinations": gen_pollinations,
}


def generate_remote(provider, cfg, prompt, negative, W, H, seed, out: Path,
                    ref=None, retries=2):
    fn = REMOTE.get(provider)
    if not fn:
        raise SystemExit(f"Unknown provider '{provider}'. "
                         f"Choose from: local, {', '.join(REMOTE)}")
    last = None
    for attempt in range(retries + 1):
        try:
            return fn(cfg, prompt, negative, W, H, seed, out, ref)
        except SystemExit:
            raise
        except Exception as e:
            last = e
            if attempt < retries:
                wait = 5 * (attempt + 1)
                print(f"    retry {attempt+1}/{retries} after {wait}s ({e})")
                time.sleep(wait)
    raise RuntimeError(f"{provider} failed after {retries+1} tries: {last}")
