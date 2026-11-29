"""네트워크·AI 키 없이 도는 검증:  python -m pytest -q"""
import shutil

import pytest

from bisa import __main__ as cli_mod
from bisa import agents, ai, core, deck, imagegen, sessions, store, web

ROWS = [{"title": f"광합성 자료 {i}", "url": f"https://example.org/{i}", "via": "위키백과",
         "snippet": f"광합성은 빛에너지를 화학 에너지로 바꾸는 과정이다. 광합성 {i}번째 설명 문장이 여기에 있다. "
                    f"식물은 광합성으로 산소를 만든다. 엽록체에서 광합성이 일어난다."} for i in range(4)]


_real_chat = ai.chat


def _no_ai(*a, **k):
    raise ai.NoAI("AI 키가 없어요")


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    for name in ("DATA", "OUTPUT", "REPORTS", "PLUGINS"):
        d = tmp_path / name.lower()
        d.mkdir()
        monkeypatch.setattr(store, name, d)
    shutil.copytree(store.ROOT / "agents", tmp_path / "agents", ignore=shutil.ignore_patterns("_history"))
    monkeypatch.setattr(store, "AGENTS", tmp_path / "agents")
    monkeypatch.setattr(web, "search", lambda q, n=6: [dict(r) for r in ROWS])
    monkeypatch.setattr(web, "papers", lambda q, n=3: [])
    monkeypatch.setattr(web, "en_title", lambda q: "Photosynthesis")
    monkeypatch.setattr(web, "read", lambda url, max_chars=2500: "")
    for eng in ("gemini", "openai", "pexels", "pollinations"):
        monkeypatch.setattr(imagegen, eng, lambda *a, **k: None)
    monkeypatch.setattr(ai, "chat", _no_ai)
    monkeypatch.setattr(ai, "ask_json", _no_ai)


def test_route_and_topic():
    assert core.route("인공지능 윤리 강의 PPT 10장 만들어줘") == ("ability", "lecture")
    assert core.route("기후변화 강의 조사자료 정리해줘") == ("ability", "research")
    assert core.route("봄 벚꽃길 사진 2장 만들어줘") == ("ability", "image")
    assert core.route("회의록 정리해줘") == ("agent", "writer")
    assert core.route("@researcher 경쟁사 찾아") == ("agent", "researcher")
    assert core.route("오늘 기분 어때") == ("plan", None)
    assert core.topic_of("광합성 중학생 강의 PPT 6장 만들어줘") == "광합성"
    assert core.Ctx("신입사원 대상 엑셀 기초 교안", store.OUTPUT / "x").audience == "신입사원"


def test_lecture_offline_makes_pptx():
    out = core.execute("광합성 강의 PPT 5장 만들어줘")
    assert "PPT 강의 완료" in out
    row = store.read_jsonl("jobs.jsonl")[-1]
    assert row["key"] == "lecture" and row["score"] >= core.cfg()["pass_score"]
    pptx = next(store.OUTPUT.rglob("*.pptx"))
    slides = deck.inspect(pptx)
    assert len(slides) == 5 + 4  # 표지·목차·본문 5·정리·출처
    assert all(len(s["notes"]) > 20 for s in slides[2:7])
    assert (pptx.parent / "script.md").exists() and (pptx.parent / "research.md").exists()
    assert (store.REPORTS / "index.json").exists()  # 폰 앱 목록
    from bisa.abilities import lecture, research
    o = lecture.offline_outline(core.Ctx("광합성 강의", store.OUTPUT / "z"), ROWS, 5)
    assert len({s["image_prompt"] for s in o["slides"]}) == len(o["slides"])  # 슬라이드마다 다른 이미지


def test_self_fix_loop_uses_feedback(monkeypatch):
    calls = []

    def fake_json(system, prompt, schema, agent="x"):
        calls.append(prompt)
        many = len(calls) == 1  # 1회차 글머리 8줄 → 자가 검수 탈락 → 피드백 넣고 2회차
        sl = [{"title": f"광합성 {i}", "bullets": [f"광합성 핵심 {j}" for j in range(8 if many else 3)],
               "notes": "광합성을 설명하는 발표자 대본입니다. 예시를 들어 설명합니다.", "image_prompt": "leaf"} for i in range(4)]
        return {"title": "광합성", "subtitle": "s", "opening": "o", "closing": "c", "summary": ["a"], "slides": sl}, "fake:m"

    monkeypatch.setattr(ai, "chat", lambda *a, **k: ("광합성 요약 노트", "fake:m"))
    monkeypatch.setattr(ai, "ask_json", fake_json)
    core.execute("광합성 강의 PPT 4장")
    row = store.read_jsonl("jobs.jsonl")[-1]
    assert len(row["rounds"]) == 2 and row["rounds"][-1] > row["rounds"][0]
    assert "글머리 과다" in calls[1]


def test_image_falls_back_to_placeholder():
    core.execute("고양이 사진 2장 만들어줘")
    row = store.read_jsonl("jobs.jsonl")[-1]
    assert row["key"] == "image" and len(row["files"]) == 2
    assert any("이미지 실패" in i for i in row["issues"])
    assert all(imagegen._ok(f) for f in store.OUTPUT.rglob("*.png"))


def test_feedback_redo_and_learn():
    core.execute("광합성 조사자료 정리해줘")
    assert "다시 만듦" in core.feedback("표를 더 많이")
    assert "표를 더 많이" in (store.DATA / "prefs.md").read_text(encoding="utf-8")
    for _ in range(3):
        store.append_jsonl("jobs.jsonl", {"ts": "t", "order": "o", "kind": "ability", "key": "lecture", "score": 70,
                                          "issues": ["글머리 과다: 슬라이드 1"], "files": []})
    assert "새 교훈 1개" in core.learn()
    assert "3~5줄" in core.Ctx("x", store.OUTPUT / "y").guide()


def test_plan_runs_agents_and_scores(monkeypatch):
    seq = iter([({"steps": [{"who": "writer", "task": "안내문 초안"}, {"who": "research", "task": "광합성 조사"}]}, "f:m"),
                ({"scores": [{"who": "writer", "score": 8, "feedback": "좋음"}], "summary": "두 팀이 처리했어요"}, "f:m")])
    monkeypatch.setattr(ai, "ask_json", lambda *a, **k: next(seq))
    monkeypatch.setattr(ai, "chat", lambda *a, **k: ("초안 내용", "f:m"))
    out = core.execute("행사 준비해줘")
    assert "마더" in out and "두 팀이 처리" in out
    assert store.read_jsonl("scores.jsonl")[-1]["agent"] == "writer"
    assert list(store.OUTPUT.rglob("research.md"))


def test_ai_failover_and_cache(monkeypatch):
    monkeypatch.setattr(ai, "chat", _real_chat)
    monkeypatch.setattr(ai, "available", lambda p: p in ("gemini", "groq"))
    calls = []

    def fake(p, *a):
        calls.append(p)
        if p == "gemini":
            raise RuntimeError("429 quota")
        return "답", "m1", {"prompt_tokens": 10, "completion_tokens": 5}
    monkeypatch.setattr(ai, "_openai", fake)
    assert ai.chat("s", "q") == ("답", "groq:m1")
    assert ai.chat("s", "q")[1].endswith("(캐시)") and calls == ["gemini", "groq"]



def test_add_agent_without_ai_and_route():
    assert "추가" in core.add_agent("estimator", "전기공사 견적서 작성 전문가", ["견적"])
    assert agents.load("estimator")["keywords"] == ["견적"]
    assert core.route("전기공사 견적 내줘") == ("agent", "estimator")


def test_plugin_template_loads():
    assert "plugins/quiz.py" in core.add_plugin("quiz")
    assert "quiz" in core.registry() and "quiz" in core.listing()


def test_sessions_blocks_secrets():
    for bad in (".env", "data/token.json", ".github/workflows/x.yml", "skills/my_secret.md"):
        assert sessions.BLOCK.search(bad)
    assert not sessions.BLOCK.search("skills/lecture.md")
    assert "출처 이름" in sessions.absorb("nope", "main", ["skills/a.md"])


def test_cli_and_doctor():
    assert "기능" in cli_mod.cli(["list"]) and "사용법" in cli_mod.cli([])
    store.error("x", RuntimeError("Error code: 429 rate limit"))
    assert "무료 한도" in core.doctor()


def test_export_state_and_redo():
    core.execute("광합성 조사자료 정리해줘")
    st = __import__("json").loads((store.REPORTS / "state.json").read_text(encoding="utf-8"))
    assert {a["key"] for a in st["abilities"]} >= {"lecture", "research", "image"} and st["agents"]
    out = cli_mod.cli(['redo "광합성 조사자료 정리해줘" "표를 더 많이"'])
    assert "다시 만듦" in out and store.read_jsonl("jobs.jsonl")[-1]["order"] == "광합성 조사자료 정리해줘"
