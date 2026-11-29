"""📊 PPT 강의: 조사 → 슬라이드 설계(AI) → 슬라이드용 AI 이미지 → 16:9 PPT(발표자 노트) + 강의 대본 + 조사자료."""
import re

from bisa import deck, imagegen
from bisa.core import cfg
from bisa.abilities import research as R

KEY = "lecture"
NAME = "📊 PPT 강의"
DESC = "조사 → 슬라이드 설계 → AI 이미지 → PPT(발표자 노트·대본 포함)"
KEYWORDS = {"ppt": 3, "피피티": 3, "슬라이드": 3, "프레젠테이션": 3, "발표자료": 3, "발표 자료": 3, "발표": 2,
            "강의": 2, "강좌": 2, "교안": 2, "수업": 1}
PRIORITY = 10
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["title", "subtitle", "opening", "closing", "summary", "slides"],
    "properties": {
        "title": {"type": "string"}, "subtitle": {"type": "string"},
        "opening": {"type": "string", "description": "표지에서 할 인사·도입 멘트"},
        "closing": {"type": "string", "description": "마무리 멘트"},
        "summary": {"type": "array", "items": {"type": "string"}, "description": "핵심 정리 3~5줄"},
        "slides": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["title", "bullets", "notes", "image_prompt"],
            "properties": {"title": {"type": "string"},
                           "bullets": {"type": "array", "items": {"type": "string"}, "description": "3~5줄, 줄당 40자 이내"},
                           "notes": {"type": "string", "description": "발표자 대본 (말하듯이 3~6문장)"},
                           "image_prompt": {"type": "string", "description": "이 슬라이드에 어울리는 사진/그림 영어 프롬프트, 글자 없음"}}}},
    },
}
SYSTEM = ("너는 15년 차 강의 설계 전문가다. 조사자료만 근거로, 청중 수준에 맞춰 이해 → 예시 → 적용 순서로 슬라이드를 짠다. "
          "슬라이드 글은 짧은 키워드 문장, 설명은 발표자 노트에. 확인 안 된 수치는 쓰지 않는다.")


def offline_outline(ctx, rows, n):
    t = ctx.topic
    from bisa import web
    en = web.en_title(t)
    sl = [{"title": "학습 목표", "bullets": [f"{t}의 기본 개념 이해", "핵심 내용과 실제 사례 파악", "내 일·생활에 적용할 점 찾기"]}]
    words = [w for w in t.split() if len(w) >= 2] or [t]
    for r in rows:
        if len(sl) >= n - 1:
            break
        if not R.relevance(r, words) or not R.korean(r.get("snippet")):
            continue  # 주제와 무관하거나 외국어 출처는 슬라이드로 쓰지 않음
        b = [R.short(s) for s in R.sentences(r.get("snippet"), 4)][:4]
        if len(b) >= 2:
            sl.append({"title": R.short(r["title"], 28), "bullets": b})
    generic = [("핵심 개념", [f"{t}란 무엇인가", "꼭 알아야 할 용어", "자주 하는 오해"]),
               ("주요 특징", ["특징 1 — 원리", "특징 2 — 장점", "특징 3 — 한계"]),
               ("실제 사례", ["사례 1 — 일상", "사례 2 — 산업·현장", "사례에서 배울 점"]),
               ("적용 방법", ["오늘 바로 해볼 것", "주의할 점", "더 공부할 자료"])]
    for title, b in generic:
        if len(sl) >= n - 1:
            break
        sl.append({"title": title, "bullets": b})
    sl.append({"title": "생각해 볼 질문", "bullets": [f"{t}이(가) 왜 중요할까?", "우리 주변의 사례는?", "앞으로 어떻게 바뀔까?"]})
    views = ["overview concept", "how it works step by step", "real-world example scene", "close-up detail",
             "people learning together", "future and applications"]
    for i, s in enumerate(sl):
        s["notes"] = f"이 슬라이드에서는 '{s['title']}'을(를) 설명합니다. " + " ".join(s["bullets"]) + \
                     " 청중에게 경험을 한 번 물어보고 다음으로 넘어갑니다."
        s["image_prompt"] = f"{en or t}, {views[i % len(views)]}, educational illustration"  # 슬라이드마다 다른 그림
    return {"title": t, "subtitle": "강의 자료", "opening": f"안녕하세요. 오늘은 {t}에 대해 함께 알아보겠습니다.",
            "closing": "오늘 배운 내용을 한 가지씩 실천해 보세요. 감사합니다.",
            "summary": [s["title"] for s in sl[1:5]], "slides": sl[:n]}


def run(ctx):
    c = cfg()
    n = ctx.count(int(c["slides"]), "장|슬라이드|페이지|쪽", 3, 30)
    no_research = bool(re.search(r"조사\s*(없이|빼고)", ctx.order))
    rows = [] if no_research else R.gather(ctx)
    notes = R.compose(ctx, rows) if rows and not getattr(ctx, "_notes", None) else getattr(ctx, "_notes", "")
    ctx._notes = notes
    o = ctx.ask_json(SYSTEM, f"오더: {ctx.order}\n주제: {ctx.topic}\n청중: {ctx.audience or '일반 성인'}\n본문 슬라이드 정확히 {n}장 (표지·목차·정리 제외).\n"
                             f"{ctx.guide()}\n\n[조사자료]\n{notes[:7000] or '없음 — 일반 지식으로, 수치는 쓰지 말 것'}",
                     SCHEMA, agent="bisa_lecture") or offline_outline(ctx, rows, n)
    o["slides"] = [s for s in o["slides"] if s.get("title")][:n]
    k = 0 if re.search(r"이미지\s*(없이|빼고)", ctx.order) else min(int(c["lecture_images"]), len(o["slides"]))
    pick = sorted({round(i * (len(o["slides"]) - 1) / max(k - 1, 1)) for i in range(k)}) if k else []
    made = []
    for i in pick:
        s = o["slides"][i]
        old = sorted((ctx.out / "images").glob(f"slide{i + 1:02d}.*")) if (ctx.out / "images").exists() else []
        img = next((p for p in old if p.suffix in (".png", ".jpg")), None)
        if not img:
            img, eng = imagegen.make(s.get("image_prompt") or f"{ctx.topic} {s['title']}", ctx.out / "images",
                                     name=f"slide{i + 1:02d}", aspect="16:9", style="slide", allow_placeholder=False)
        if img:
            s["image"] = str(img)
            made.append(img)
    slug = re.sub(r"[^\w가-힣]+", "-", ctx.topic)[:30].strip("-") or "lecture"
    path = deck.build(o, ctx.out / f"{slug}.pptx", theme=c["theme"], footer=o["title"], sources=rows)
    script = ctx.out / "script.md"
    script.write_text(f"# {o['title']} — 강의 대본\n\n## 0. 표지\n{o.get('opening', '')}\n\n"
                      + "\n\n".join(f"## {i}. {s['title']}\n" + "\n".join(f"- {b}" for b in s["bullets"])
                                    + f"\n\n🎤 {s.get('notes', '')}" for i, s in enumerate(o["slides"], 1))
                      + f"\n\n## 마무리\n" + "\n".join(f"- {x}" for x in o.get("summary", [])) + f"\n\n🎤 {o.get('closing', '')}\n",
                      encoding="utf-8")
    files = [path, script] + ([ctx.out / "research.md"] if notes else []) + made  # 이미지도 결과 화면에 미리보기
    if notes:
        (ctx.out / "research.md").write_text(notes, encoding="utf-8")
    return {"summary": f"'{o['title']}' 강의 PPT {len(o['slides']) + 3}장(본문 {len(o['slides'])}) · AI 이미지 {len(made)}장 · "
                       f"출처 {len(rows)}개 · 발표자 노트·대본 포함",
            "files": files, "deck": path, "n": n, "body": len(o["slides"]), "want_img": len(pick), "img": len(made)}


def check(res, ctx):
    rows = deck.inspect(res["deck"])[2:2 + res["body"]]
    issues = []
    if res["body"] < res["n"]:
        issues.append(f"장수 부족: 요청 {res['n']}장, 실제 {res['body']}장")
    for i, r in enumerate(rows, 1):
        if len(r["bullets"]) > 6:
            issues.append(f"글머리 과다: 슬라이드 {i} ({len(r['bullets'])}줄)")
        elif len(r["bullets"]) < 2:
            issues.append(f"글머리 부족: 슬라이드 {i}")
        if any(len(b) > 60 for b in r["bullets"]):
            issues.append(f"문장 김: 슬라이드 {i} (60자 넘는 줄)")
        if len(r["notes"]) < 20:
            issues.append(f"대본 없음: 슬라이드 {i}")
    words = [w for w in ctx.topic.split() if len(w) >= 2] or [ctx.topic]
    on = sum(1 for r in rows if any(w in r["title"] + " ".join(r["bullets"]) + r["notes"] for w in words))
    if rows and on < len(rows) / 2:
        issues.append(f"주제 벗어남: {on}/{len(rows)}장만 '{ctx.topic}' 관련")
    if res["want_img"] and not res["img"]:
        issues.append(f"이미지 실패: 0/{res['want_img']}장 (글만 있는 슬라이드로 대체)")
    return max(0, 100 - 6 * len(issues)), issues[:10]
