# 🤵 AI 비서 (AI Secretary)

**오더 한 줄**이면 비서(마더)가 알맞은 **기능**이나 **AI 팀원**에게 일을 맡기고, 결과를 **스스로 검사해서 고친 뒤** 보고해요.
PPT 강의 · 강의 조사자료 정리 · 사진/이미지 생성을 기본으로 하고, 팀원과 기능은 언제든 더할 수 있어요.

| 오더 예시 | 결과 |
|---|---|
| `중학생 대상 광합성 강의 PPT 8장 만들어줘` | 조사 → 슬라이드 설계 → AI 이미지 → **.pptx**(발표자 노트) + 강의 대본 + 조사자료 |
| `기후변화 강의 조사자료 정리해줘` | 위키백과·논문·웹 검색 + 본문 읽기 → 출처 번호 달린 **research.md** |
| `봄 벚꽃길 사진 2장` · `귀여운 고양이 일러스트 세로로` | **이미지 파일** (무료 AI 자동, 키 있으면 Gemini·ChatGPT) |
| `회의록 정리해줘` · `경쟁사 가격 비교해줘` | 단어가 맞는 **AI 팀원**(@writer, @researcher…)이 처리 |
| `행사 준비 계획 세워줘` (그 밖의 오더) | 마더가 팀원·기능에 **나눠 맡기고** 결과를 채점 |

결과 → `output/<날짜-주제>/`, 요약 → `reports/`

## 쓰는 방법 3가지
### 1) 휴대폰 (설치 없음)
- 이 저장소 **Issues → New issue**, 제목을 `비서: 광합성 강의 PPT 8장` 처럼 쓰고 Create → 1~5분 뒤 결과 링크가 댓글로 와요
- 더 쉽게: **Settings → Pages → Branch `main` / `/docs`** 저장 → `https://gogonaver12-bot.github.io/test12/` 를 홈 화면에 추가 (오더 입력 + 최근 결과)

### 2) 내 PC 앱
- 윈도우: 폴더에서 `run_windows.bat` 더블클릭 → 브라우저에 앱이 열려요
- 맥/리눅스: `pip install -r requirements.txt && python -m bisa app`
- 같은 와이파이의 폰에서: `python -m bisa app --lan` → 화면에 나온 주소(비밀번호 포함)로 접속

### 3) 명령어
```
python -m bisa "오더"                         # 실행
python -m bisa list                           # 기능·팀원 목록
python -m bisa add estimator "견적서 전문가" 견적 단가   # AI 팀원 추가 (그 단어가 든 오더를 맡음)
python -m bisa plugin quiz                    # 새 기능 틀 → plugins/quiz.py
python -m bisa feedback "글씨 더 크게, 8장으로"   # 선호로 기억 + 마지막 결과 다시 만듦
python -m bisa upgrade                        # 교훈 정리 · 에러 점검 · 점수 낮은 팀원 프롬프트 개선 (매일 자동)
python -m bisa doctor | log | ai               # 에러 원인·해결법 / 최근 작업 / AI 연결 상태
python -m bisa sessions                       # 다른 세션·저장소 작업 중 이 앱에 없는 것 찾기
python -m bisa absorb link main skills/xxx.md  # 골라서 가져오기 (키·.env·data·워크플로는 자동 차단)
```

## 스스로 고치고 좋아지는 방식
- **자가 검수**: PPT는 장수·줄 수·문장 길이·대본·주제 이탈·이미지, 조사는 출처 수·분량·형식을 점수로 매겨요. 75점 미만이면 문제 목록을 피드백 삼아 최대 2번 다시 만들어요
- **자동 복구**: 에러가 나면 `data/errors.jsonl`에 기록하고, AI 없이 되는 방식으로 다시 만들어서 결과는 항상 나와요. 빠진 패키지는 스스로 설치하고, 막힌 AI는 다음 AI로 넘어가요
- **학습**: `feedback`은 `data/prefs.md`, 반복된 문제는 `data/lessons.md`에 쌓여 다음 작업마다 반영돼요. 팀원은 마더가 채점하고, 평균이 낮으면 프롬프트를 고쳐요(이전 버전은 `agents/_history/`)

## 키 (없어도 동작 · 있으면 품질 ↑)
GitHub: **Settings → Secrets and variables → Actions** / PC: `.env.example` → `.env`
| 키 | 용도 |
|---|---|
| `GEMINI_API_KEY` (무료, 강력 추천) | 글쓰기·슬라이드 설계·이미지 |
| `GROQ_API_KEY` · `OPENROUTER_API_KEY` (무료) | 예비 AI (한도 차면 자동 전환) |
| `OPENAI_API_KEY` · `ANTHROPIC_API_KEY` (유료) | 마지막 보루 · 하루 상한 `config.yaml → ai.daily_usd` |
| `PEXELS_API_KEY` · `POLLINATIONS_TOKEN` (무료) | 실사 사진 · 이미지 로고 제거 |
| `GOOGLE_API_KEY`+`GOOGLE_CSE_ID` · `NAVER_CLIENT_ID`+`SECRET` (무료) | 웹 검색 (없으면 위키백과·논문만) |

## 확장
- **AI 팀원** = `agents/<이름>.yaml` (`system` 역할, `keywords` 맡을 단어, `tools: [web]` 검색, `skills` 장착할 `skills/*.md`)
- **기능** = `plugins/<이름>.py` (`bisa/abilities/_template.py` 형식). 같은 `KEY`면 기존 기능을 덮어써서 업그레이드
- **AI 추가** = `config.yaml → providers`에 OpenAI 호환 주소 한 줄

## 공유
다른 사람은 이 저장소를 **Fork**한 뒤, 자기 Secrets에 무료 `GEMINI_API_KEY` 하나를 넣고 Actions를 켜면 바로 써요. 키는 각자의 Secrets에만 있고 코드·로그에는 남지 않아요(자동으로 가려짐).

## 구조
`bisa/core.py` 마더(배정·검수·학습) · `agents.py` 팀원 · `ai.py` AI 라우터 · `web.py` 검색·크롤링(robots.txt 준수) · `deck.py` PPT · `imagegen.py` 이미지 · `sessions.py` 다른 세션 가져오기 · `server.py`+`app.html` PC 앱 · `docs/` 폰 페이지 · `.github/workflows/bisa.yml` 깃허브 실행
