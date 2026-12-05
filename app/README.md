# macro-etf-app

매크로 지표와 뉴스를 읽고 지수 ETF 10개의 비중 조정을 근거와 함께 제안하는 판단 보조 앱이다.
내 PC에서만 돌아간다. 교육·연구 목적이며 투자 조언이 아니고, 주문 기능은 없다.

금리·뉴스·국면·포트폴리오·라이브 데모 다섯 화면을 둔다.
데모는 기사 제목을 Claude 로 새로 채점하고 비중을 계산하며, 결과를 저장하지 않는다. 일일 제안은 Macro-ETF 저장소의 매일 실행이 만들고,
이 앱은 그 기록을 읽기만 한다 (`.env` 의 `MACRO_ETF_DIR`).

## 처음 한 번

1. [uv](https://docs.astral.sh/uv/), [Node.js LTS](https://nodejs.org/), Claude Code(`claude` 로그인 상태)를 준비한다.
2. `.env.example` 을 `.env` 로 복사한다. 키는 비워 둬도 앱은 뜬다. 발급 방법은 [docs/SETUP.md](docs/SETUP.md).
3. 화면을 빌드한다: `cd frontend && npm install && npm run build`

## 다른 Windows PC 로 옮기기

`uv run python -m app.bundle` 로 파일 묶음을 만든다. 쓰는 방법은 [scripts/presentation/README.txt](scripts/presentation/README.txt) 에 있다.
실행 환경만 점검하려면 `uv run python -m app.preflight` 를 쓴다. `--demo` 를 붙이면 Claude 를 한 번 불러 데모까지 확인한다.

## 실행

```
uv run app-desktop
```

앱 창으로 뜬다. 창을 닫으면 앱도 꺼진다. 바로가기는 `uvw.exe run --project <저장소 폴더> app-desktop` 을 가리키게 만들고 아이콘은 `assets\app.ico` 를 쓴다.

브라우저로 보려면 `uv run app` (`http://127.0.0.1:8010`). 규칙과 명령은 [CLAUDE.md](CLAUDE.md) 참고.
