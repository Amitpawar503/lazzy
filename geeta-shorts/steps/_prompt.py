"""
Prompt composition with CHARACTER CONSISTENCY + token-budget awareness.

A scene names which characters appear; this module pastes that character's
canonical look (content/characters.json) into the prompt verbatim, every time,
so the same figure looks the same in every shloka. Only setting / action / shot
change between scenes.

TOKEN BUDGET — this matters a lot:
  • SD1.5 / SDXL encode prompts with CLIP, which hard-truncates at 77 tokens.
    Anything past that is silently thrown away (we measured 252-token prompts
    losing the action, setting AND art style). For these we build a COMPACT
    prompt from `appearance_short` + `style.short`, trimmed to fit 77 tokens.
  • FLUX uses a T5 encoder with a ~512-token window, so it gets the FULL rich
    description.

Prompt order (earlier words carry more weight):
    <style> . <shot> of <names> . <appearances> . <action> . <setting>
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIP_BUDGET = 77


def load_characters(path: str = "content/characters.json") -> dict:
    p = ROOT / path
    if not p.exists():
        return {"style": {}, "characters": {}}
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def _clean(s) -> str:
    return " ".join(str(s or "").split()).strip().strip(".,")


def resolve_character(bible: dict, key: str):
    """Look a character up by id or by any alias (Hindi or English)."""
    chars = bible.get("characters", {})
    k = str(key).strip().lower()
    if k in chars:
        return chars[k]
    for cid, c in chars.items():
        aliases = [str(a).strip().lower() for a in c.get("aliases", [])]
        if k == cid.lower() or k in aliases:
            return c
    return None


# ── token counting ───────────────────────────────────────────────────────────
_TOK = None


def _count_tokens(text: str) -> int:
    """Real CLIP token count when transformers is available, else an estimate."""
    global _TOK
    if _TOK is None:
        try:
            from transformers import CLIPTokenizer
            _TOK = CLIPTokenizer.from_pretrained(
                "openai/clip-vit-large-patch14")
        except Exception:
            _TOK = False
    if _TOK:
        try:
            return len(_TOK(text)["input_ids"])
        except Exception:
            pass
    # fallback: CLIP averages ~1.4 tokens per whitespace word for prose
    return int(len(text.split()) * 1.4) + 2


def _trim_words(text: str, max_words: int) -> str:
    w = text.split()
    return " ".join(w[:max_words]) if len(w) > max_words else text


def _fit(parts, budget: int):
    """Greedily keep parts in priority order so the result fits the budget.
    The last part that would overflow is word-trimmed rather than dropped."""
    kept = []
    for part in parts:
        if not part:
            continue
        trial = ". ".join(kept + [part])
        if _count_tokens(trial) <= budget:
            kept.append(part)
            continue
        # try to squeeze a trimmed version of this part in
        words = part.split()
        lo, hi, best = 1, len(words), None
        while lo <= hi:
            mid = (lo + hi) // 2
            cand = " ".join(words[:mid])
            if _count_tokens(". ".join(kept + [cand])) <= budget:
                best, lo = cand, mid + 1
            else:
                hi = mid - 1
        if best and len(best.split()) >= 3:
            kept.append(best)
        break
    return ". ".join(kept)


def compose(scene: dict, bible: dict, style_override: str = "",
            budget: int | None = None) -> dict:
    """budget=None → full prompt (FLUX / T5). budget=77 → compact (CLIP)."""
    style = bible.get("style", {})
    compact = budget is not None
    ids = scene.get("characters", []) or []

    names, appearances, seed_off, missing = [], [], 0, []
    for key in ids:
        c = resolve_character(bible, key)
        if not c:
            missing.append(key)
            continue
        names.append(_clean(c.get("name_en") or key))
        appearances.append(_clean(
            c.get("appearance_short") if compact else c.get("appearance")))
        seed_off += int(c.get("seed_offset", 0))

    if _clean(style_override):
        style_text = _clean(style_override)
    elif compact:
        style_text = _clean(style.get("short"))
    else:
        style_text = ", ".join(
            _clean(style.get(k)) for k in
            ("art_style", "palette", "lighting", "era", "quality")
            if _clean(style.get(k)))

    shot = _clean(scene.get("shot")) or "cinematic wide shot"
    subject = f"{shot} of {', '.join(names)}" if names else shot
    action = _clean(scene.get("action"))
    setting = _clean(scene.get("setting"))
    extra = _clean(scene.get("image_prompt"))
    if compact:
        action, setting = _trim_words(action, 16), _trim_words(setting, 14)

    # priority order: look first (style+identity), then what's happening
    ordered = [style_text, subject] + appearances + [action, setting, extra]
    ordered = [p for p in ordered if p]

    prompt = _fit(ordered, budget) if compact else ". ".join(ordered)
    negative = _clean(style.get("negative_short") if compact
                      else style.get("negative"))

    return {
        "prompt": prompt,
        "negative": negative,
        "seed_offset": seed_off,
        "characters": names,
        "missing": missing,
        "tokens": _count_tokens(prompt),
        "compact": compact,
    }
