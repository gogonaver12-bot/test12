"""이미지·사진 생성: Gemini(키) → OpenAI(키) → Pollinations(무료, 키 없음) → Pexels 실사 사진(키) → 대체 카드(항상 성공)."""
import base64
import hashlib
import json
import os
import time
import urllib.parse
from pathlib import Path

import requests

from . import store

SIZES = {"16:9": (1344, 768), "9:16": (768, 1344), "1:1": (1024, 1024), "4:3": (1152, 864)}
OA_SIZES = {"16:9": "1536x1024", "4:3": "1536x1024", "9:16": "1024x1536", "1:1": "1024x1024"}
STYLE = {"photo": "photorealistic photograph, natural light, sharp focus, high detail, no text, no watermark",
         "illust": "clean modern flat illustration, soft colors, simple shapes, no text, no watermark",
         "slide": "clear educational visual that shows the subject itself, vivid colors, centered subject, clean background, no text, no letters, no watermark"}
FONT = store.ROOT / "bisa" / "BlackHanSans.ttf"
GEMINI = "https://generativelanguage.googleapis.com/v1beta"


def _ok(p):
    p = Path(p)
    if not p.exists() or p.stat().st_size < 1500:
        return False
    try:
        from PIL import Image
        with Image.open(p) as im:
            im.verify()
        return True
    except Exception:
        return False


def gemini(prompt, out, aspect):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        return None
    def pick():  # 이미지 생성 가능한 모델을 목록에서 자동 선택 (안정판 우선)
        r = requests.get(f"{GEMINI}/models", params={"pageSize": 200}, headers={"x-goog-api-key": key}, timeout=20)
        r.raise_for_status()
        ns = [x["name"] for x in r.json().get("models", []) if "image" in x["name"] and "tts" not in x["name"]
              and "generateContent" in x.get("supportedGenerationMethods", [])]
        return sorted(ns, key=lambda n: ("preview" in n, n))[0] if ns else ""
    m = store.cached("gemini-image-model", 24, pick)
    if not m:
        return None
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect}}}
    r = requests.post(f"{GEMINI}/{m}:generateContent", json=body, timeout=120,
                      headers={"x-goog-api-key": key})
    r.raise_for_status()
    for part in (r.json().get("candidates") or [{}])[0].get("content", {}).get("parts", []):
        data = (part.get("inlineData") or part.get("inline_data") or {}).get("data")
        if data:
            out = out.with_suffix(".png")
            out.write_bytes(base64.b64decode(data))
            return out
    return None


def openai(prompt, out, aspect):
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        return None
    from .core import cfg
    r = requests.post("https://api.openai.com/v1/images/generations", timeout=180,
                      headers={"Authorization": f"Bearer {key}"},
                      json={"model": cfg()["image_model"], "prompt": prompt, "size": OA_SIZES.get(aspect, "1024x1024"), "n": 1})
    r.raise_for_status()
    d = r.json()["data"][0]
    out = out.with_suffix(".png")
    if d.get("b64_json"):
        out.write_bytes(base64.b64decode(d["b64_json"]))
    else:
        out.write_bytes(requests.get(d["url"], timeout=60).content)
    return out


def pollinations(prompt, out, aspect, seed=0, tries=4):
    if os.getenv("FREE_IMAGES", "1") != "1":
        return None
    w, h = SIZES.get(aspect, SIZES["1:1"])
    q = urllib.parse.urlencode({"width": w, "height": h, "seed": seed, "model": "flux", "nologo": "true", "private": "true"})
    url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt[:900])}?{q}"
    tok = os.getenv("POLLINATIONS_TOKEN")
    head = {"User-Agent": "LINK-bisa/1.0", **({"Authorization": f"Bearer {tok}"} if tok else {})}
    out = out.with_suffix(".jpg")
    for k in range(tries):
        try:
            r = requests.get(url, headers=head, timeout=150)
            if r.status_code == 200 and (r.content[:3] == b"\xff\xd8\xff" or r.content[:4] == b"\x89PNG"):
                out.write_bytes(r.content)
                return out
            if r.status_code not in (402, 429, 500, 502, 503):
                return None
            wait = int(r.headers.get("Retry-After") or 15 * (k + 1)) + 2
        except requests.RequestException:
            wait = 10 * (k + 1)
        time.sleep(min(wait, 60))
    return None


def pexels(query, out, aspect):
    key = os.getenv("PEXELS_API_KEY")
    if not key:
        return None
    ori = {"16:9": "landscape", "4:3": "landscape", "9:16": "portrait"}.get(aspect, "square")
    r = requests.get("https://api.pexels.com/v1/search", timeout=20, headers={"Authorization": key},
                     params={"query": query, "per_page": 1, "orientation": ori})
    r.raise_for_status()
    ph = (r.json().get("photos") or [None])[0]
    if not ph:
        return None
    out = out.with_suffix(".jpg")
    out.write_bytes(requests.get(ph["src"]["large2x"], timeout=60).content)
    out.with_suffix(".txt").write_text(f"Photo by {ph.get('photographer')} on Pexels: {ph.get('url')}\n", encoding="utf-8")
    return out


def placeholder(text, out, aspect):
    """AI가 모두 막혀도 결과가 비지 않게: 그라데이션 + 글자 카드."""
    from PIL import Image, ImageDraw, ImageFont
    w, h = SIZES.get(aspect, SIZES["1:1"])
    seed = int(hashlib.md5(text.encode()).hexdigest()[:6], 16)
    c1 = ((seed >> 16) % 120 + 20, (seed >> 8) % 120 + 40, seed % 120 + 90)
    c2 = (min(c1[0] + 110, 255), min(c1[1] + 90, 255), min(c1[2] + 60, 255))
    im = Image.new("RGB", (w, h))
    dr = ImageDraw.Draw(im)
    for y in range(h):
        t = y / h
        dr.line([(0, y), (w, y)], fill=tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3)))
    try:
        font = ImageFont.truetype(str(FONT), max(28, w // 18))
    except Exception:
        font = ImageFont.load_default()
    words, lines, cur = text.split(), [], ""
    for wd in words:
        if len(cur + " " + wd) > 16 and cur:
            lines.append(cur)
            cur = wd
        else:
            cur = (cur + " " + wd).strip()
    lines = (lines + [cur])[:4]
    lh = max(36, w // 14)
    y0 = h // 2 - lh * len(lines) // 2
    for i, ln in enumerate(lines):
        tw = dr.textlength(ln, font=font)
        dr.text(((w - tw) / 2, y0 + i * lh), ln, fill=(255, 255, 255), font=font)
    out = out.with_suffix(".png")
    im.save(out)
    return out


def make(prompt, out_dir, name="image", aspect="1:1", style="photo", query=None, allow_placeholder=True, label=None):
    """반환: (파일경로 또는 None, 사용한 엔진)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = out_dir / name
    full = f"{prompt}. {STYLE.get(style, STYLE['photo'])}"
    seed = int(hashlib.md5(full.encode()).hexdigest()[:6], 16)
    order = [("gemini", lambda: gemini(full, base, aspect)), ("openai", lambda: openai(full, base, aspect)),
             ("pollinations", lambda: pollinations(full, base, aspect, seed))]
    if style == "photo":
        order.insert(2, ("pexels", lambda: pexels(query or prompt, base, aspect)))
    errs = []
    for eng, fn in order:
        try:
            p = fn()
            if p and _ok(p):
                return p, eng
        except Exception as e:
            errs.append(f"{eng}: {str(e)[:80]}")
    if errs:
        store.append_jsonl("image_errors.jsonl", {"ts": store.ts(),
                                                       "prompt": prompt[:200], "errors": errs})
    if allow_placeholder:
        return placeholder(label or prompt[:60], base, aspect), "placeholder"
    return None, "none"


def to_english(ctx, text, purpose="image"):
    """한국어 오더 → 이미지 AI가 잘 알아듣는 영어 프롬프트 (AI 없으면 원문)."""
    t = ctx.ask(f"Write ONE vivid English {purpose} generation prompt (max 45 words, no quotes, no text in image) for: {text}",
                system="You write concise prompts for image generation models. Output only the prompt.", agent="bisa_image")
    if not (t or "").strip():  # AI 없음 → 위키백과로 주제만 영어로 바꿔 이미지 AI가 알아듣게
        from . import web
        en = web.en_title(ctx.topic)
        return f"{en}, {text}" if en else text
    return t.strip().strip('"').splitlines()[0][:400]


def meta(path, eng, prompt):
    Path(str(path) + ".json").write_text(json.dumps({"engine": eng, "prompt": prompt}, ensure_ascii=False), encoding="utf-8")
