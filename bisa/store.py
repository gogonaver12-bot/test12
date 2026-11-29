"""파일 저장소: DB 없이 data/ 에 기록 → 깃허브에 그대로 커밋되어 PC·폰·Actions 어디서나 이어서 사용."""
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import time

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA, OUTPUT, REPORTS = ROOT / "data", ROOT / "output", ROOT / "reports"
AGENTS, SKILLS, PLUGINS = ROOT / "agents", ROOT / "skills", ROOT / "plugins"
KST = dt.timezone(dt.timedelta(hours=9))
_cfg = None


def load_env():
    """.env 파일이 있으면 환경변수로 (내 PC용. 깃허브에서는 Secrets 사용)."""
    f = ROOT / ".env"
    if f.exists():
        for ln in f.read_text(encoding="utf-8").splitlines():
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def cfg():
    global _cfg
    if _cfg is None:
        _cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    return _cfg


def now():
    return dt.datetime.now(KST)


def today():
    return now().strftime("%Y-%m-%d")


def ts():
    return now().isoformat(timespec="seconds")


def _d(p):
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_json(name, default):
    f = DATA / name
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else default


def save_json(name, obj):
    (_d(DATA) / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def append_jsonl(name, row):
    with open(_d(DATA) / name, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(name):
    f = DATA / name
    if not f.exists():
        return []
    out = []
    for ln in f.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def cached(key, ttl_h, fn):
    """같은 요청은 ttl_h 시간 동안 저장된 답 재사용 (토큰·요청 0)."""
    p = _d(DATA / "cache") / (hashlib.sha1(key.encode()).hexdigest() + ".json")
    if p.exists() and time.time() - p.stat().st_mtime < ttl_h * 3600:
        return json.loads(p.read_text(encoding="utf-8"))
    out = fn()
    p.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


SECRET_PATTERNS = [r"sk-[A-Za-z0-9_\-]{16,}", r"AIza[0-9A-Za-z_\-]{30,}", r"gh[pousr]_[A-Za-z0-9]{20,}",
                   r"gsk_[A-Za-z0-9]{20,}", r"xai-[A-Za-z0-9]{20,}", r"hf_[A-Za-z0-9]{20,}", r"csk-[A-Za-z0-9]{16,}"]


def redact(text):
    """기록·화면에 키가 남지 않게: 환경변수 키 값 + 흔한 키 모양을 가린다."""
    t = str(text)
    for k, v in os.environ.items():
        if v and len(v) >= 8 and re.search(r"KEY|TOKEN|SECRET|PASSWORD", k):
            t = t.replace(v.strip(), "***")
    for pat in SECRET_PATTERNS:
        t = re.sub(pat, "***", t)
    return t


def error(where, e, trace=""):
    append_jsonl("errors.jsonl", {"ts": ts(), "where": where, "error": redact(f"{type(e).__name__}: {e}")[:500],
                                  "trace": redact(trace)[-1500:]})
