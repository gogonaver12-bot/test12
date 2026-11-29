"""AI 비서 앱 — python -m bisa "오더"  (도움말: python -m bisa help)"""
import shlex
import subprocess
import sys
import traceback

from . import store

HELP = """🤵 AI 비서 사용법
  python -m bisa "오더"            알아서 맞는 기능·팀원 실행
     예) "인공지능 윤리 강의 PPT 10장" · "광합성 강의 조사자료 정리" · "벚꽃길 사진 2장" · "회의록 정리해줘"
  python -m bisa app               내 PC 웹 앱 열기 (폰은 같은 와이파이에서: app --lan)
  python -m bisa list              기능·팀원 목록
  python -m bisa add 이름 "역할" 단어…   AI 팀원 추가 (그 단어가 든 오더를 맡음)
  python -m bisa plugin 이름        새 기능(코드) 틀 → plugins/
  python -m bisa feedback "고칠 점"  선호로 기억 + 마지막 결과 다시 만듦
  python -m bisa redo "오더" "고칠 점"  고른 오더를 피드백대로 다시
  python -m bisa upgrade           반복 문제 → 교훈, 에러 점검, 점수 낮은 팀원 프롬프트 개선
  python -m bisa log | doctor | ai  최근 작업 / 에러 원인·해결 / AI 연결 상태
  python -m bisa sessions [출처]    다른 세션·저장소 작업 중 이 앱에 없는 것 찾기
  python -m bisa absorb 출처 브랜치 경로…  골라서 가져오기"""

ACTIONS = {"help": "help", "도움말": "help", "list": "list", "목록": "list", "add": "add", "추가": "add",
           "plugin": "plugin", "기능추가": "plugin", "feedback": "feedback", "피드백": "feedback",
           "upgrade": "upgrade", "업그레이드": "upgrade", "log": "log", "기록": "log", "doctor": "doctor", "점검": "doctor",
           "ai": "ai", "sessions": "sessions", "세션": "sessions", "absorb": "absorb", "가져오기": "absorb",
           "app": "app", "앱": "app", "redo": "redo", "다시": "redo", "export": "export"}


def cli(words):
    from . import ai, core, sessions
    if len(words) == 1 and " " in words[0]:  # 깃허브·앱에서 한 덩어리로 받은 오더
        try:
            words = shlex.split(words[0])
        except ValueError:
            words = words[0].split()
    if not words:
        return HELP
    act, rest = ACTIONS.get(words[0].lower()), words[1:]
    if act is None:
        return core.execute(" ".join(words))
    if act == "list":
        return core.listing()
    if act == "add":
        return core.add_agent(rest[0], rest[1] if len(rest) > 1 else rest[0], rest[2:]) if rest else HELP
    if act == "plugin":
        return core.add_plugin(rest[0]) if rest else HELP
    if act == "feedback":
        return core.feedback(" ".join(rest)) if rest else '고칠 점을 적어 주세요: feedback "글씨 더 크게"'
    if act == "redo":
        return core.feedback(rest[1], order=rest[0]) if len(rest) >= 2 else '형식: redo "오더" "고칠 점"'
    if act == "export":
        core.export_state()
        return "상태 저장: reports/state.json"
    if act == "upgrade":
        return core.upgrade()
    if act == "log":
        return core.recent()
    if act == "doctor":
        return core.doctor()
    if act == "ai":
        return ai.status()
    if act == "sessions":
        return sessions.scan(rest[0] if rest else None)
    if act == "absorb":
        return sessions.absorb(rest[0], rest[1], rest[2:]) if len(rest) >= 3 else "형식: absorb <출처> <브랜치> <경로>"
    if act == "app":
        from . import server
        return server.serve(lan="--lan" in rest)
    return HELP


def main(argv=None):
    """자동 복구: 패키지가 없으면 스스로 설치 후 1회 재시도, 일시 장애도 1회 재시도. 실패는 data/errors.jsonl 에 기록."""
    store.load_env()
    argv = sys.argv[1:] if argv is None else argv
    for attempt in (1, 2):
        try:
            print(store.redact(cli(argv)), flush=True)
            return 0
        except KeyboardInterrupt:
            return 130
        except Exception as e:
            store.error("cli " + " ".join(argv)[:120], e, traceback.format_exc())
            if attempt == 1 and isinstance(e, ModuleNotFoundError):
                print(f"🔧 빠진 부품({e.name}) 자동 설치 중…", flush=True)
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(store.ROOT / "requirements.txt")])
                continue
            if attempt == 1 and any(k in type(e).__name__ for k in ("Timeout", "Connection")):
                continue
            print(store.redact(f"⚠️ 실패: {type(e).__name__}: {str(e)[:200]}\n👉 python -m bisa doctor 로 원인·해결법 확인"))
            return 1


if __name__ == "__main__":
    sys.exit(main())
