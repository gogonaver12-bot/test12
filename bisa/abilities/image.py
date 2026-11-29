"""🎨 이미지·사진 생성: 한국어 오더 → 영어 프롬프트 → Gemini/OpenAI/무료 Pollinations/Pexels 실사 → 실패 시 대체 카드."""
import re

from bisa import imagegen

KEY = "image"
NAME = "🎨 이미지·사진 생성"
DESC = "오더대로 AI 이미지·사진 생성 (키 없으면 무료 AI 자동)"
KEYWORDS = {"이미지": 3, "사진": 3, "그림": 3, "일러스트": 3, "썸네일": 3, "image": 3, "photo": 3, "로고": 2,
            "포스터": 2, "배경화면": 2, "그려": 3}
PRIORITY = 7


def run(ctx):
    o = ctx.order
    n = ctx.count(1, "장|개", 1, 8)
    aspect = "9:16" if re.search(r"세로|9:16|숏츠|쇼츠|릴스|스토리|폰\s*배경", o) else \
        "16:9" if re.search(r"가로|16:9|유튜브|썸네일|배너|슬라이드", o) else "1:1"
    style = "illust" if re.search(r"일러스트|그림|만화|캐릭터|아이콘|로고|그려", o) else "photo"
    prompt = imagegen.to_english(ctx, f"{ctx.topic}. {ctx.feedback}".strip(". "))
    slug = re.sub(r"[^\w가-힣]+", "-", ctx.topic)[:20].strip("-") or "image"
    files, engines = [], []
    for i in range(n):
        p, eng = imagegen.make(prompt + (f", variation {i + 1}" if n > 1 else ""), ctx.out / "images",
                               name=f"{slug}-{i + 1}", aspect=aspect, style=style,
                               query=" ".join(prompt.split()[:5]), label=ctx.topic)
        imagegen.meta(p, eng, prompt)
        files.append(p)
        engines.append(eng)
    if "placeholder" in engines:
        ctx.notes.append("이미지 AI가 모두 막혀 대체 카드로 만듦 → GEMINI_API_KEY(무료) 또는 POLLINATIONS_TOKEN 넣으면 실제 이미지")
        ctx.offline = True  # 다시 해도 같은 결과 → 자가 수정 반복 안 함
    return {"summary": f"{n}장 생성 ({aspect}, {'사진' if style == 'photo' else '일러스트'}) · 엔진: {', '.join(sorted(set(engines)))}\n"
                       f"프롬프트: {prompt[:120]}", "files": files, "engines": engines}


def check(res, ctx):
    bad = res["engines"].count("placeholder")
    return (100, []) if not bad else (max(0, 100 - 60 * bad // len(res["engines"])),
                                      [f"이미지 실패: {bad}/{len(res['engines'])}장 대체 이미지"])
