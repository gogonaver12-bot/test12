"""마더(총괄 비서): 오더 → 기능·AI 팀원 자동 배정(여러 명이면 순서대로 나눠 맡김) → 실행 → 자가 검수(점수 미달이면
문제를 피드백으로 넣어 스스로 다시) → 채점·보고 → 반복 문제는 교훈으로 저장."""
import importlib.util
import json
import re
import traceback
from pathlib import Path

from . import agents, ai, store

HERE = Path(__file__).resolve().parent


def cfg():
    c = {"slides": 10, "lecture_images": 3, "theme": "파랑", "pass_score": 75, "retry_rounds": 2, "image_model": "gpt-image-1"}
    c.update(store.cfg().get("bisa") or {})
    return c


# ───────────────────────── 기능(플러그인) ─────────────────────────
def registry():
    mods = {}
    for f in sorted((HERE / "abilities").glob("*.py")) + sorted(store.PLUGINS.glob("*.py")):
        if f.name.startswith("_"):
            continue
        try:
            sp = importlib.util.spec_from_file_location(f"bisa_ability_{f.stem}", f)
            m = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(m)
            mods[m.KEY] = m  # 같은 KEY면 plugins/ 쪽이 덮어씀 → 기존 기능 업그레이드
        except Exception as e:  # 고장 난 플러그인 하나 때문에 전체가 멈추지 않게
            store.error(f"plugin {f.name}", e)
    return mods


AUDIENCE = r"(초등학생|중학생|고등학생|대학생|직장인|신입\s*사원|어르신|시니어|어린이|청소년|학부모|초보자?|입문자)"


def topic_of(order):
    t = re.sub(r"^@\w+\s*", "", order)
    t = re.sub(r"((정리|조사|생성|작성|요약|분석)\s*(해\s*주세요|해\s*줘|해)?|만들어\s*주세요|만들어\s*줘|만들어|해\s*주세요|해\s*줘|"
               r"부탁해|부탁|좀|그려\s*줘|자료|강의\s*용|강의|수업|교안|ppt|피피티|슬라이드|프레젠테이션|발표\s*자료|발표|이미지|사진|"
               r"그림|일러스트|\d+\s*(장|개|분|쪽)|에\s*대해서?|에\s*대한|에\s*관한|관련|까지|이랑|랑|하고|그리고|및|"
               + AUDIENCE + r"\s*(대상|용|을\s*위한)?|대상|을\s*위한|를\s*위한|위한)", " ", t, flags=re.I)
    t = re.sub(r"[\s,.!?~]+", " ", t).strip(" ,.")
    return t or order.strip()


def route(order):
    """오더 → ('ability', key) / ('agent', name) / ('plan', None). 키워드 점수라 토큰 0."""
    mods, t = registry(), order.lower()
    m = re.match(r"^@(\w+)", order.strip())
    if m:
        k = m.group(1).lower()
        if k in mods:
            return "ability", k
        if agents.path(k).exists():
            return "agent", k
    cand = [(sum(w for kw, w in getattr(mod, "KEYWORDS", {}).items() if kw.lower() in t), getattr(mod, "PRIORITY", 0),
             "ability", k) for k, mod in mods.items()]
    cand += [(3 * sum(1 for kw in spec.get("keywords") or [] if kw.lower() in t), 6, "agent", n)  # 팀원 키워드 1개 = 3점
             for n, spec in agents.all_agents().items()]
    best = max(cand, default=(0, 0, "plan", None))
    return (best[2], best[3]) if best[0] > 0 else ("plan", None)


class Ctx:
    """기능에 넘기는 도구 상자: 출력 폴더·주제·청중·선호/교훈/피드백·AI 호출(없으면 None → 기능은 오프라인 방식)."""

    def __init__(self, order, out, feedback=""):
        self.order, self.out, self.feedback = order, Path(out), feedback
        self.topic = topic_of(order)
        m = re.search(AUDIENCE, order)
        self.audience = m.group(1) if m else ""
        self.used, self.notes, self.offline, self.round = [], [], False, 0
        self.out.mkdir(parents=True, exist_ok=True)

    def count(self, default, units="장|개", lo=1, hi=30):
        m = re.search(rf"(\d+)\s*({units})", self.order)
        return max(lo, min(hi, int(m.group(1)))) if m else default

    def guide(self):
        parts = []
        for name, label in (("prefs.md", "사장님 선호(반드시 반영)"), ("lessons.md", "지난 작업에서 배운 점")):
            f = store.DATA / name
            if f.exists() and f.read_text(encoding="utf-8").strip():
                parts.append(f"[{label}]\n{f.read_text(encoding='utf-8')[-1200:]}")
        if self.feedback:
            parts.append(f"[이번에 고칠 점 — 자가 검수/사장님 피드백]\n{self.feedback}")
        return "\n\n".join(parts)

    def ask(self, prompt, system="간결하고 정확하게 답하라.", agent="bisa"):
        if self.offline:
            return None
        try:
            text, used = ai.chat(system, prompt, agent=agent)
            self.used.append(used)
            return text
        except Exception as e:
            self.notes.append(f"AI 연결 실패 → 오프라인 방식 ({str(e)[:90]})")
            self.offline = True
            return None

    def ask_json(self, system, prompt, schema, agent="bisa"):
        if self.offline:
            return None
        try:
            d, used = ai.ask_json(system, prompt, schema, agent=agent)
            self.used.append(used)
            return d
        except Exception as e:
            self.notes.append(f"AI 구조화 응답 실패 → 오프라인 방식 ({str(e)[:90]})")
            self.offline = True
            return None

    def rel(self, p):
        try:
            return Path(p).resolve().relative_to(store.ROOT).as_posix()
        except ValueError:
            return str(p)


def _slug(s):
    return re.sub(r"[^\w가-힣]+", "-", s)[:30].strip("-") or "order"


# ───────────────────────── 실행 ─────────────────────────
def _ability(mod, ctx, feedback=""):
    """기능 실행 + 자가 검수 루프. 반환 (결과, 회차별 점수)."""
    c, history, res = cfg(), [], None
    for r in range(int(c["retry_rounds"]) + 1):
        ctx.round = r
        try:
            res = mod.run(ctx)
        except Exception as e:  # 자동 복구: 에러 기록 → AI 없이 되는 방식으로 한 번 더
            store.error(f"{mod.KEY}: {ctx.order[:80]}", e, traceback.format_exc())
            if ctx.offline:
                raise
            ctx.notes.append(f"자동 복구: {type(e).__name__} → 오프라인 방식으로 다시 만듦")
            ctx.offline = True
            res = mod.run(ctx)
        score, issues = mod.check(res, ctx) if hasattr(mod, "check") else (100, [])
        res.update(score=score, issues=issues)
        history.append(score)
        if score >= c["pass_score"] or ctx.offline:
            break
        ctx.feedback = "\n".join(filter(None, [feedback] + [f"- {i}" for i in issues]))  # 자가 피드백 → 다시
    return res, history


PLAN = {"type": "object", "required": ["steps"], "properties": {"steps": {"type": "array", "description": "1~4단계", "items": {
    "type": "object", "required": ["who", "task"], "properties": {"who": {"type": "string"}, "task": {"type": "string"}}}}}}
REVIEW = {"type": "object", "required": ["scores", "summary"], "properties": {
    "scores": {"type": "array", "items": {"type": "object", "required": ["who", "score", "feedback"], "properties": {
        "who": {"type": "string"}, "score": {"type": "integer", "description": "1~10"},
        "feedback": {"type": "string", "description": "프롬프트 개선 포인트 한 줄"}}}},
    "summary": {"type": "string", "description": "사장님용 결과 요약 3~5문장"}}}


def _plan(order, ctx):
    """마더가 팀원·기능에 일을 나눠 순서대로 실행 → 결과를 다음 팀원에게 넘김 → 채점."""
    mods, team = registry(), agents.all_agents()
    menu = "\n".join([f"- {k}: {getattr(m, 'DESC', '')}" for k, m in mods.items()]
                     + [f"- {n}: {s.get('title', '')}" for n, s in team.items()])
    plan = ctx.ask_json("너는 총괄 비서(마더)다. 오더를 최소 단계로 나눠 가장 알맞은 기능/팀원에게 맡긴다. who 는 목록의 이름만.",
                        f"오더: {order}\n{ctx.guide()}\n\n[쓸 수 있는 기능·팀원]\n{menu}", PLAN, agent="mother")
    steps = (plan or {}).get("steps") or [{"who": "secretary" if "secretary" in team else next(iter(team), ""), "task": order}]
    outs, carry, history, files = [], "", [], []
    for st in steps[:4]:
        who = re.sub(r"[^a-z0-9_]", "", st["who"].lower())
        if who in mods:
            sub = Ctx(st["task"], ctx.out / who, ctx.feedback)
            res, h = _ability(mods[who], sub)
            ctx.used += sub.used
            ctx.notes += sub.notes
            history += h
            files += res.get("files", [])
            outs.append((who, st["task"], res.get("summary", "")))
        elif who in team:
            try:
                text, used = agents.run(who, st["task"], carry)
                ctx.used.append(used)
            except Exception as e:
                ctx.notes.append(f"{who}: AI 없음/실패 → {str(e)[:90]}")
                text = f"[실패] {str(e)[:200]}"
            f = ctx.out / f"{len(outs) + 1:02d}-{who}.md"
            f.write_text(text + "\n", encoding="utf-8")
            files.append(f)
            outs.append((who, st["task"], text))
            carry = (carry + f"\n## {who}\n{text}")[-3000:]  # 토큰 절약: 최근 결과만 넘김
    body = "\n\n".join(f"### {w} — {t}\n{o}" for w, t, o in outs)
    review = ctx.ask_json("너는 총괄 비서다. 각 팀원 결과를 냉정하게 채점하고 사장님께 요약 보고한다.",
                          f"오더: {order}\n\n결과:\n{body[:10000]}", REVIEW, agent="mother") \
        if any(not o.startswith("[실패]") for _, _, o in outs) else None
    for s in (review or {}).get("scores", []):
        store.append_jsonl("scores.jsonl", {"ts": store.ts(), "agent": s["who"], "score": s["score"], "feedback": s["feedback"]})
    f = ctx.out / "result.md"
    f.write_text(f"# {order}\n\n## 요약\n{(review or {}).get('summary', '')}\n\n{body}\n", encoding="utf-8")
    summary = (review or {}).get("summary") or (outs[-1][2][:300] if outs else "")
    return {"summary": summary, "files": [f] + files, "score": None, "issues": []}, history


def execute(order, feedback=""):
    kind, key = route(order)
    out = store.OUTPUT / f"{store.now():%Y%m%d-%H%M%S}-{_slug(topic_of(order))}"
    ctx = Ctx(order, out, feedback)
    history = []
    if kind == "ability":
        mod = registry()[key]
        res, history = _ability(mod, ctx, feedback)
        name = getattr(mod, "NAME", key)
    elif kind == "agent":
        try:
            text, used = agents.run(key, f"{order}\n\n{ctx.guide()}".strip())
            ctx.used.append(used)
        except Exception as e:
            store.error(f"agent {key}", e)
            text = f"[AI 연결 실패] {str(e)[:200]}"
            ctx.notes.append("AI 키를 넣으면 팀원이 일해요 (README → 키 넣기)")
        f = out / "result.md"
        f.write_text(text + "\n", encoding="utf-8")
        res, name = {"summary": text[:400], "files": [f], "score": None, "issues": []}, f"AI 팀원 @{key}"
    else:
        res, history = _plan(order, ctx)
        name = "총괄 비서(마더) 팀 배정"
    return _finish(order, kind, key, name, ctx, res, history)


def _finish(order, kind, key, name, ctx, res, history):
    files = [ctx.rel(f) for f in res.get("files", [])]
    sc = res.get("score")
    row = {"ts": store.ts(), "order": order[:300], "kind": kind, "key": key, "name": name, "score": sc, "rounds": history,
           "issues": res.get("issues", []), "files": files, "out": ctx.rel(ctx.out), "summary": res.get("summary", "")[:400],
           "ai": sorted(set(ctx.used)), "notes": ctx.notes}
    store.append_jsonl("jobs.jsonl", row)
    store.save_json("last.json", {"order": order, "out": ctx.rel(ctx.out)})
    export_state()
    store.REPORTS.mkdir(exist_ok=True)
    rows = store.read_jsonl("jobs.jsonl")[-30:]  # 폰 앱이 읽는 최근 결과 목록
    (store.REPORTS / "index.json").write_text(json.dumps(list(reversed(rows)), ensure_ascii=False, indent=1), encoding="utf-8")
    rp = store.REPORTS / f"{store.now():%Y%m%d-%H%M}-{_slug(ctx.topic)}.md"
    rp.write_text(f"# 🤵 {name} — {order}\n\n{res.get('summary', '')}\n\n## 파일\n" + "\n".join(f"- {f}" for f in files)
                  + (f"\n\n## 자가 검수\n- {sc}점 (회차별 {history})\n" + "\n".join(f"- {i}" for i in res.get("issues", []))
                     if sc is not None else "")
                  + ("\n\n## 메모\n" + "\n".join(f"- {n}" for n in ctx.notes) if ctx.notes else "")
                  + f"\n\n> 사용 AI: {', '.join(sorted(set(ctx.used))) or '없음(오프라인)'}\n", encoding="utf-8")
    head = f"✅ {name} 완료" + (f" · 자가검수 {sc}점" + (f"(고쳐서 {len(history)}회차)" if len(history) > 1 else "")
                               if sc is not None else "")
    lines = [head, res.get("summary", "")[:300], "📁 " + (files[0] if files else ctx.rel(ctx.out))]
    if ctx.notes:
        lines.append("ℹ️ " + ctx.notes[-1][:150])
    lines.append('👉 다음: 고칠 점은 `feedback "내용"` 한 줄이면 반영해 다시 만들어요')
    return "\n".join(x for x in lines if x)


# ───────────────────────── 추가 · 피드백 · 업그레이드 ─────────────────────────
def add_agent(name, role, keywords=()):
    try:
        spec = agents.create(name, role, keywords)
    except ValueError as e:
        return str(e)
    export_state()
    return f"✅ AI 팀원 @{spec['name']} 추가 ({spec['title']}) · 맡는 오더 단어: {', '.join(spec['keywords']) or '없음 → @이름 으로 호출'}"


def add_plugin(key):
    k = re.sub(r"[^a-z0-9_]", "_", key.lower()).strip("_")
    if not k:
        return "기능 이름은 영문으로 (예: plugin quiz)"
    store.PLUGINS.mkdir(exist_ok=True)
    f = store.PLUGINS / f"{k}.py"
    if f.exists():
        return f"이미 있어요: plugins/{k}.py"
    f.write_text((HERE / "abilities" / "_template.py").read_text(encoding="utf-8").replace('"my_tool"', f'"{k}"'),
                 encoding="utf-8")
    return f"✅ 새 기능 틀: plugins/{k}.py → KEYWORDS·run() 만 고치면 오더로 바로 실행"


def feedback(text, redo=True, order=None):
    """피드백 → 선호로 영구 저장(모든 다음 작업에 반영) + 고른 오더(없으면 마지막 오더)를 그 피드백대로 다시 만든다."""
    f = store.DATA / "prefs.md"
    store.DATA.mkdir(exist_ok=True)
    old = f.read_text(encoding="utf-8") if f.exists() else "# 사장님 선호 (비서가 매번 반영)\n"
    f.write_text(old.rstrip() + f"\n- ({store.today()}) {text.strip()}\n", encoding="utf-8")
    order = order or store.load_json("last.json", {}).get("order")
    if not (redo and order):
        export_state()
        return "✅ 기억했어요 — 다음 작업부터 반영"
    return "✅ 기억했어요 → 다시 만듦\n" + execute(order, feedback=f"- {text.strip()}")


def export_state(write=True):
    """앱 화면용 상태: 기능·팀원(평균 점수)·교훈·선호·AI 연결 → reports/state.json (폰 페이지가 읽음)."""
    def avg(n):
        a, rows = agents.score(n)
        return round(a, 1) if a is not None else None
    st = {"updated": store.ts(),
          "abilities": [{"key": k, "name": getattr(m, "NAME", k), "desc": getattr(m, "DESC", ""),
                         "keywords": list(getattr(m, "KEYWORDS", {}))[:6]} for k, m in registry().items()],
          "agents": [{"name": n, "title": s.get("title", ""), "keywords": s.get("keywords") or [], "version": s.get("version", 1),
                      "web": bool({"web", "web_search"} & set(s.get("tools") or [])), "avg": avg(n),
                      "system": (s.get("system") or "")[:300]} for n, s in agents.all_agents().items()],
          "lessons": (store.DATA / "lessons.md").read_text(encoding="utf-8")[-2000:] if (store.DATA / "lessons.md").exists() else "",
          "prefs": (store.DATA / "prefs.md").read_text(encoding="utf-8")[-2000:] if (store.DATA / "prefs.md").exists() else "",
          "ai": [{"name": p, "free": bool(c.get("free")), "on": ai.available(p), "note": c.get("note", "")}
                 for p, c in ai.providers().items()]}
    if write:
        store.REPORTS.mkdir(exist_ok=True)
        (store.REPORTS / "state.json").write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    return st


LESSON = {"글머리 과다": "슬라이드당 글머리는 3~5줄로 제한", "문장 김": "글머리 한 줄은 40자 안쪽으로 짧게",
          "글머리 부족": "슬라이드마다 핵심 3줄 이상", "장수 부족": "요청한 장수를 정확히 채움",
          "출처 부족": "조사할 때 검색어를 바꿔 출처 3개 이상 확보", "대본 없음": "슬라이드마다 발표자 멘트(대본) 작성",
          "이미지 실패": "이미지 프롬프트는 영어로 구체적인 피사체·조명·구도 위주", "분량 부족": "조사 자료는 개념·사례·통계를 모두 채움",
          "주제 벗어남": "모든 슬라이드에 주제 단어와 직접 관련된 내용만"}


def learn(n=30, min_count=3):
    """최근 자가 검수에서 반복된 문제 → 교훈 규칙으로 저장 (토큰 0). 교훈은 다음 작업 프롬프트에 자동 포함."""
    rows = store.read_jsonl("jobs.jsonl")[-n:]
    if not rows:
        return "- 아직 작업 기록 없음"
    cnt = {}
    for r in rows:
        for i in r.get("issues") or []:
            t = i.split(":")[0].strip()
            cnt[t] = cnt.get(t, 0) + 1
    f = store.DATA / "lessons.md"
    text = f.read_text(encoding="utf-8") if f.exists() else "# 비서가 스스로 배운 점\n"
    added = [a for a in (LESSON.get(t, t + " 문제 줄이기") for t, c in cnt.items() if c >= min_count) if a not in text]
    if added:
        f.write_text(text.rstrip() + "".join(f"\n- ({store.today()}) {a}" for a in added) + "\n", encoding="utf-8")
    sc = [r["score"] for r in rows if r.get("score") is not None]
    return f"- 최근 {len(rows)}건 {'평균 %.0f점' % (sum(sc) / len(sc)) if sc else '점수 없음'} · 새 교훈 {len(added)}개" + \
        "".join(f"\n  - {a}" for a in added)


def doctor():
    """최근 에러를 종류별로 묶어 원인·해결법 안내 (토큰 0)."""
    errs = store.read_jsonl("errors.jsonl")[-50:]
    if not errs:
        return "- 최근 에러 없음"
    fix = [(r"No module named|ModuleNotFound", "pip install -r requirements.txt (자동 실행 시 스스로 설치)"),
           (r"401|403|invalid.*key|api key", "키가 틀렸거나 만료 → .env / GitHub Secrets 키 다시 넣기"),
           (r"429|rate|quota|credit|balance", "무료 한도·잔액 부족 → 다른 무료 AI 키 추가하면 자동으로 넘어감"),
           (r"Timeout|Connection", "인터넷·서버 일시 장애 → 다음 실행 때 자동 재시도"),
           (r"AI 키가 없", "GEMINI_API_KEY(무료) 하나만 넣으면 해결")]
    cnt = {}
    for e in errs:
        k = next((tip for pat, tip in fix if re.search(pat, e["error"], re.I)), "새 유형 → 코드 확인 필요: " + e["error"][:80])
        cnt[k] = cnt.get(k, 0) + 1
    return "\n".join(f"- {n}건 · {k}" for k, n in sorted(cnt.items(), key=lambda x: -x[1]))


def upgrade():
    lines = ["## 🤵 자가 업그레이드", learn(), "## 🩺 에러 점검", doctor(), "## 👥 팀원"]
    for n in agents.all_agents():
        try:
            u = agents.upgrade(n)
            lines.append(f"- @{n} → v{u['version']} (점수 낮아 프롬프트 개선)" if u else f"- @{n} 유지")
        except Exception as e:
            lines.append(f"- @{n} 업그레이드 건너뜀: {str(e)[:80]}")
    rp = store.REPORTS / f"upgrade-{store.today()}.md"
    store.REPORTS.mkdir(exist_ok=True)
    rp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    export_state()
    return "\n".join(lines)


def listing():
    out = ["## 기능 (오더에 이 단어가 있으면 자동 선택)"]
    for k, m in sorted(registry().items(), key=lambda x: -getattr(x[1], "PRIORITY", 0)):
        out.append(f"- {getattr(m, 'NAME', k)} [@{k}]: {getattr(m, 'DESC', '')} · 예: {', '.join(list(m.KEYWORDS)[:4])}")
    out.append("## AI 팀원 (@이름 으로 직접 지시)")
    for n, s in agents.all_agents().items():
        out.append(f"- @{n}: {s.get('title', '')}" + (f" · 단어 {', '.join(s['keywords'][:5])}" if s.get("keywords") else ""))
    out.append("그 밖의 오더 → 총괄 비서(마더)가 팀원·기능에 나눠 맡김")
    return "\n".join(out)


def recent(n=8):
    rows = store.read_jsonl("jobs.jsonl")[-n:]
    return "\n".join(f"- {r['ts'][5:16]} [{r.get('key') or r['kind']}] {r['order'][:40]} → "
                     f"{r.get('score') if r.get('score') is not None else '-'}점 · {r.get('out', '')}"
                     for r in reversed(rows)) or "기록 없음"
