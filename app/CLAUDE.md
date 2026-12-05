# Macro-ETF 앱

- 매크로 지표와 뉴스를 읽고 지수 ETF 10개의 비중 조정을 근거와 함께 **제안**하는 판단 보조 앱이다.
- 내 PC(Windows)에서만 쓰는 로컬 웹앱이다. 배포하지 않는다. 교육·연구 목적이며 투자 조언이 아니다.
- 시장을 예측해 수익을 약속하지 않는다. 정보를 정리하고 위험을 관리하는 것이 목적이다.
- **마감: 2026-12-08 21:00 (한국 시간).**
- NEWS·RATES 는 investment-advising-agent 에서, 계산 코드는 Macro-ETF 에서 가져온다. 두 원본 저장소는 여기서 고치지 않는다.

## 명령

| 할 일 | 명령 |
|---|---|
| 앱 창으로 실행 (평소 사용, 바로가기가 이것을 쓴다) | `uv run app-desktop` (콘솔 없이: `uvw run app-desktop`) |
| 브라우저로 실행 (개발용) | `uv run app` |
| 브라우저 모드 실행 파일 (이미 켜져 있으면 브라우저만 연다) | `scripts\start-app.bat` |
| 백엔드 테스트 | `uv run pytest` |
| 백엔드 린트 / 포맷 | `uv run ruff check backend` / `uv run ruff format backend` |
| 프런트 빌드 (화면을 고친 뒤) | `cd frontend && npm install && npm run build` |
| 프런트 린트 / 타입체크 | `cd frontend && npm run lint && npm run typecheck` |
| 프런트 개발 서버 | `cd frontend && npm run dev` (백엔드는 `uv run app` 으로 따로 띄운다) |
| 요약 수동 확인 | `uv run python -m app.core.llm "요약할 글"` |

`uv run app-desktop` 은 `backend/app/desktop.py` 가 서버를 켜고 앱 창(pywebview, Edge WebView2)을 연다. 창을 닫으면 서버도 꺼지고, 두 번 실행하면 기존 창을 앞으로 가져온다.
`uv run app` 은 `frontend/dist` 를 FastAPI 가 직접 서빙한다. dist 는 커밋하지 않으므로 새로 받은 PC에서는 프런트 빌드를 한 번 해야 한다.

## 폴더 규칙

```
backend/app/core/        설정(.env), DB, 스케줄러, 로깅, llm.py, notify
backend/app/<모듈>/      rates · news · portfolio. 각각 router.py, service.py, models.py, tests/
frontend/src/            셸(App.tsx). 모듈 화면은 src/modules/<모듈>/ 에 만든다
dataset/                 백테스트용 고정 데이터 (가격, 발표 당시 지표). 공개 저장소에 올리기 전 이용 조건 확인
config/*.example.yaml    설정 예시. 실제 파일(bloggers/news.yaml)은 커밋하지 않는다
docs/SETUP.md            내가 직접 발급하는 무료 키 목록과 절차
```

- 모듈은 `app.core` 만 import 한다. 모듈끼리 직접 import 하지 않는다 (워크트리 병렬 작업 충돌 방지). `test_architecture.py` 가 검사한다.
- 모듈 사이에 주고받을 것이 생기면 core 에 인터페이스를 둔다 (예: `notify(text, file=None)`).
- 모듈 작업은 워크트리별로 따로 하고, 자기 모듈 폴더와 `frontend/src/modules/<모듈>/` 만 고친다. core 나 셸을 바꿔야 하면 먼저 묻는다.
- DB 테이블 이름은 `<모듈>_` 로 시작한다. 엔드포인트는 `/api/<모듈>/...` 아래에 둔다.
- LLM 은 `core/llm.py` 로만 쓴다. 요약은 `summarize` / `summarize_batch`, 형식이 정해진 답은 `complete` 를 쓴다.
- 라이브 데모(`portfolio/demo.py`)는 결과를 저장하지 않는다. 일일 기록을 만들거나 고치지 않는다.
- 차트는 lightweight-charts 하나로 통일한다.
- 디자인: 검은 바탕 어두운 테마 하나, 글꼴은 Pretendard 하나, 각진 모서리. 모듈 CSS 는 색·글꼴·모서리를 직접 쓰지 않고 `frontend/src/app.css` 의 변수(`--bg`, `--panel`, `--text`, `--muted`, `--line`, `--accent`, `--good`, `--warn`, `--bad`, `--radius`, `--font-body` 등)만 쓴다. 차트 색은 `modules/rates/theme.ts` 의 검증된 순서를 따른다.

## 코딩 규칙: 역할별 클래스 (모든 브랜치·워크트리에 적용)

코드가 꼬이지 않게 객체 지향으로 쓴다. 본보기는 `core/llm.py` 다.

- 클래스 하나는 역할 하나만 맡는다. 클래스 이름과 한 줄 docstring 으로 그 역할을 말할 수 있어야 한다. "그리고"가 들어가면 나눈다.
- 모듈 안에서 역할을 이렇게 나눈다. 필요한 것만 만든다.
  - `XxxClient`: 외부 API 하나와의 통신 (엔드포인트, 인증, 타임아웃, 재시도, 속도 제한). 서비스마다 클래스 하나.
  - `XxxRepository` / `XxxStore`: DB 읽기·쓰기. SQLAlchemy 세션은 여기서만 다룬다.
  - 계산·규칙 클래스 (예: `Strategy`, `RiskLimits`, `Backtester`): 외부 호출도 DB 도 모르는 순수 로직. 입력이 같으면 결과가 같다.
  - `XxxService(ModuleService)`: 위 클래스들을 조립해 흐름을 진행한다. `router.py` 는 이 클래스만 부른다.
- `router.py` 에는 로직을 두지 않는다. 요청을 받아 서비스에 넘기고 결과를 돌려주기만 한다.
- 의존하는 객체는 생성자에서 받는다 (`def __init__(self, client: FredClient | None = None)`). 테스트는 가짜 객체를 넣어 검증하고, 실제 네트워크를 타지 않는다.
- 데이터를 주고받을 때는 dict 대신 `dataclass` 나 pydantic 모델을 쓴다.
- 모듈 전역 변수에 상태를 두지 않는다. 상태는 객체가 가진다. 모듈 수준에는 공유 인스턴스 하나와 그것을 부르는 얇은 함수만 둘 수 있다 (예: `llm.summarize`, `notify.notify`).
- 상속은 `ModuleService` 같은 공통 틀에만 쓰고, 그 밖에는 조립(다른 객체를 멤버로 갖기)을 쓴다.
- 상태가 없는 작은 순수 함수는 함수로 둬도 된다 (예: `config.load_yaml`). 클래스 수를 늘리려고 억지로 감싸지 않는다.
- `service.py` 가 길어지면 역할별 파일로 나눈다 (`client.py`, `repository.py`, `strategy.py` 등). 파일 하나에 큰 클래스 하나를 기준으로 한다.
- 프런트도 같다: 화면 컴포넌트는 그리기만 하고, 서버 호출은 `src/modules/<모듈>/api.ts` 에, 계산은 별도 함수 파일에 둔다.

## 절대 규칙

1. 주문 기능을 두지 않는다. 증권사 주문 API 와 자동매매 코드를 넣지 않는다. 앱은 비중을 제안만 한다.
2. 비중은 미리 정한 결정적 규칙으로만 계산한다. LLM 은 비중을 직접 정하지 않는다.
   - LLM 이 매긴 뉴스 점수는 정해진 계산식과 한도 안에서만 제안에 반영한다. 국면 목표에 섞는 비율과 자산당 하루 변화 한도는 설정값으로 고정한다.
   - 뉴스를 반영한 제안과 지표만 쓴 제안을 항상 함께 기록해 비교한다.
   - 쌓인 기록은 고치지 않는다. 규칙이나 설정을 바꾸면 날짜와 이유를 남기고 보고서에 밝힌다.
   - 과거 시점의 계산에는 그날까지 공표된 값만 쓴다. 검증 기간 결과를 보고 규칙을 고치지 않는다.
3. 추가 과금 금지: 종량제로 돈이 나가는 서비스는 일절 쓰지 않는다. 무료 등급 API와 내 Claude 구독만 쓴다.
   - LLM 호출은 구독 로그인된 `claude -p` 로만 한다. anthropic SDK나 API 키 방식 코드를 넣지 않는다.
   - 환경변수 ANTHROPIC_API_KEY 가 설정돼 있으면 CLI가 API 과금으로 넘어갈 수 있으므로, core/llm.py 는 이 변수가 보이면 호출을 거부하고 경고한다. 자식 프로세스 환경에서도 제거한다.
   - 구독 한도에 걸리거나 CLI가 실패하면 유료 경로로 우회하지 않는다. 작업을 대기열에 두고 나중에 재시도하며, 화면에 "요약 대기 중"으로 표시한다.
   - 한도를 아끼기 위해: 새 항목만 처리, 여러 건을 한 번의 호출로 묶기, 결과 캐시, 하루 호출 횟수 상한(설정값).
   - LLM이 멈춰도 금리·뉴스 수집과 지표만 쓴 비중 계산은 정상 동작해야 한다.
   - 유료일 수 있는 외부 서비스를 새로 쓰려면 먼저 나에게 묻는다.
4. 외부 API의 엔드포인트, 통계코드, TR ID, 호출 한도는 기억으로 쓰지 않는다. 공식 문서나 실제 응답으로 확인한 뒤 쓰고, 확인 출처를 주석으로 남긴다.
5. 모든 외부 호출은 타임아웃, 재시도, 속도 제한, 캐시를 둔다. 키가 없으면 그 기능만 꺼지고 앱은 뜬다.
6. 사이트 이용약관과 robots.txt를 지킨다. 공식 API나 RSS가 있으면 크롤링보다 그것을 쓴다.
7. 기능마다 테스트를 쓰고, 끝났다고 말하기 전에 테스트와 실제 실행 결과를 보여준다.
8. 커밋 전에 git status 로 비밀 파일이 포함되지 않았는지 확인한다. push 는 내가 하라고 할 때만 한다.
