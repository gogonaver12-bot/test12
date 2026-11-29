"""모든 AI 한 곳에서: 무료 AI 먼저 → 한도·장애면 다음 AI → 유료(Claude·ChatGPT). 키(환경변수)만 넣으면 자동 연결.
새 AI는 OpenAI 호환이면 config.yaml → providers 에 한 줄 추가로 끝."""
import hashlib
import json
import os
import re
import time

import requests

from . import store


class NoAI(RuntimeError):
    pass


SKIP = ("embed", "tts", "audio", "image", "vision", "whisper", "guard", "moderation", "rerank", "transcribe", "imagen", "veo")


def providers():
    return store.cfg()["providers"]


def available(p):
    c = providers().get(p) or {}
    if p == "ollama":
        return os.getenv("OLLAMA") == "1"  # 내 PC에서 Ollama 켰을 때만
    return bool(c.get("key") and os.getenv(c["key"]))


def status():
    rows = []
    for p, c in providers().items():
        rows.append(f"{'✅' if available(p) else '⬜'} {p:10s} {'무료' if c.get('free') else '유료'} · {c.get('note', '')}")
    return "\n".join(rows)


def _headers(p):
    c = providers()[p]
    return {"Authorization": f"Bearer {os.getenv(c['key'], '')}"} if c.get("key") else {}


def model_of(p):
    """config 에 model 이 있으면 그것, 없으면 목록에서 prefer 키워드로 자동 선택 (모델 단종 대비, 24시간 캐시)."""
    c = providers()[p]
    if c.get("model"):
        return c["model"]

    def fetch():
        r = requests.get(c["base"].rstrip("/") + "/models", headers=_headers(p), timeout=20)
        r.raise_for_status()
        ids = [m["id"].removeprefix("models/") for m in r.json().get("data", [])]
        ids = [i for i in ids if not any(s in i.lower() for s in SKIP) and c.get("model_filter", "") in i]
        for kw in c.get("prefer", []):
            hit = sorted(i for i in ids if kw in i.lower())
            if hit:
                return hit[-1]
        return ids[0] if ids else ""
    return store.cached(f"model:{p}:{c.get('base')}", 24, fetch)


def _openai(p, system, user, json_mode, max_tokens):
    c, m = providers()[p], model_of(p)
    if not m:
        raise NoAI(f"{p}: 쓸 수 있는 모델 없음")
    body = {"model": m, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    r = requests.post(c["base"].rstrip("/") + "/chat/completions", headers=_headers(p), json=body, timeout=180)
    if r.status_code == 400 and json_mode:  # JSON 모드 미지원 AI → 일반 모드로 한 번 더
        body.pop("response_format")
        r = requests.post(c["base"].rstrip("/") + "/chat/completions", headers=_headers(p), json=body, timeout=180)
    r.raise_for_status()
    d = r.json()
    return d["choices"][0]["message"]["content"] or "", m, d.get("usage") or {}


def _claude(p, system, user, json_mode, max_tokens):
    c = providers()[p]
    m = c.get("model") or "claude-haiku-5-5"
    r = requests.post("https://api.anthropic.com/v1/messages", timeout=180, json={
        "model": m, "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": user}]},
        headers={"x-api-key": os.getenv(c["key"], ""), "anthropic-version": "2023-06-01"})
    r.raise_for_status()
    d = r.json()
    u = d.get("usage") or {}
    return "".join(b.get("text", "") for b in d.get("content", [])), m, {
        "prompt_tokens": u.get("input_tokens", 0), "completion_tokens": u.get("output_tokens", 0)}


def _spent_today():
    return sum(r.get("usd", 0) for r in store.read_jsonl("usage.jsonl") if r.get("ts", "").startswith(store.today()))


def chat(system, user, json_mode=False, max_tokens=4000, agent="bisa", prefer=None):
    """반환 (text, 'provider:model'). 같은 질문은 24시간 캐시. 하루 예산 넘으면 유료 AI는 건너뜀."""
    key = json.dumps([system, user, json_mode, prefer], ensure_ascii=False)
    p_cache = store.DATA / "cache"
    f = p_cache / ("ask-" + hashlib.sha1(key.encode()).hexdigest() + ".json")
    if f.exists() and time.time() - f.stat().st_mtime < 24 * 3600:
        hit = json.loads(f.read_text(encoding="utf-8"))
        return hit[0], hit[1] + " (캐시)"
    order = list(dict.fromkeys(([prefer] if prefer else []) + store.cfg()["ai"]["order"]))
    over = _spent_today() >= store.cfg()["ai"]["daily_usd"]
    errs = []
    for p in order:
        c = providers().get(p)
        if not c or not available(p) or (over and not c.get("free")):
            continue
        try:
            fn = _claude if p == "anthropic" else _openai
            text, m, u = fn(p, system, user, json_mode, max_tokens)
            if not text.strip():
                raise NoAI("빈 답")
            price = c.get("price", [0, 0])
            usd = (u.get("prompt_tokens", 0) * price[0] + u.get("completion_tokens", 0) * price[1]) / 1e6
            store.append_jsonl("usage.jsonl", {"ts": store.ts(), "agent": agent, "model": f"{p}:{m}", "usd": round(usd, 5),
                                               "in": u.get("prompt_tokens", 0), "out": u.get("completion_tokens", 0)})
            p_cache.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps([text, f"{p}:{m}"], ensure_ascii=False), encoding="utf-8")
            return text, f"{p}:{m}"
        except Exception as e:  # 한도 초과·장애·모델 단종 → 다음 AI 로 자동 전환
            errs.append(f"{p}: {store.redact(str(e))[:100]}")
    if not errs:
        raise NoAI("AI 키가 없어요 → .env 또는 GitHub Secrets 에 GEMINI_API_KEY(무료) 하나만 넣어도 돼요"
                   + (" (오늘 예산 초과로 유료 AI 정지)" if over else ""))
    raise NoAI(" / ".join(errs))


def ask_json(system, user, schema, agent="bisa"):
    text, used = chat(f"{system}\n\n반드시 아래 JSON 스키마를 따르는 JSON 객체 하나만 출력:\n{json.dumps(schema, ensure_ascii=False)}",
                      user, json_mode=True, agent=agent, max_tokens=6000)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise NoAI(f"JSON 아님 ({used})")
    return json.loads(m.group(0)), used
