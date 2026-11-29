"""새 기능 템플릿 → `python -m bisa plugin 이름` 하면 plugins/이름.py 로 복사됨.
KEY · NAME · KEYWORDS · run(ctx) 만 고치면, 오더에 키워드가 있을 때 비서가 자동으로 이 기능을 실행한다.
ctx 도구: ctx.order(오더) ctx.topic(주제) ctx.out(저장 폴더) ctx.count(기본값)(오더 속 'N장') ctx.guide()(선호·교훈·피드백)
          ctx.ask(질문)(무료 AI 우선, 없으면 None) ctx.ask_json(system, prompt, schema)
"""
KEY = "my_tool"                  # 영문 고유 이름 (같은 KEY면 기존 기능을 덮어써 업그레이드)
NAME = "🧩 새 기능"
DESC = "무엇을 하는 기능인지 한 줄"
KEYWORDS = {"새기능": 3}          # 오더에 이 단어가 있으면 점수(숫자)만큼 이 기능 쪽으로
PRIORITY = 1                     # 점수가 같을 때 높은 쪽 우선


def run(ctx):
    text = ctx.ask(f"{ctx.order}\n\n{ctx.guide()}") or f"(AI 연결 없음) {ctx.topic} 메모"
    f = ctx.out / "result.md"
    f.write_text(text + "\n", encoding="utf-8")
    return {"summary": text[:200], "files": [f]}


def check(res, ctx):
    """선택: 자가 검수 → (점수 0~100, ["문제 종류: 설명"]). 점수가 낮으면 문제를 피드백으로 넣어 다시 run."""
    return (100, []) if len(res["summary"]) > 20 else (50, ["분량 부족: 결과가 너무 짧음"])
