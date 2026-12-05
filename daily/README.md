# Macro-ETF

매크로 지표로 경기 국면을 판단해 지수 ETF 10개의 비중 조정을 제안하는 프로젝트.
교육·연구 목적이며 투자 조언이 아닙니다.

## 실행

```
uv sync
uv run python -m macro_etf.report   # 백테스트 + reports/backtest_report.html 생성
uv run python -m macro_etf.run      # 표만 터미널에 출력
uv run python -m macro_etf.tuning   # 국면 판단 규칙 후보 8개 비교 (설계 기간 기준 선택)
uv run python -m macro_etf.holdout  # 2012~2015년 추가 검증
uv run pytest                       # 계산 검증 테스트
```

### 오늘의 비중 조정 제안 (뉴스 분석)

```
uv run python -m macro_etf.news.daily            # 수집 → Claude 분석 → reports/live/index.html
uv run python -m macro_etf.news.daily --offline  # Claude 없이 경제지표만으로 계산
```

- API 키는 필요 없습니다. 이 PC에 로그인된 Claude Code를 `claude -p`로 불러 쓰므로 구독 사용량에서 차감됩니다.
  Claude Code가 없거나 호출이 실패하면(로그인 만료, 사용량 한도) 자동으로 `--offline`과 같이 동작합니다.
- 출발 비중은 `data/portfolio.json` → 전날 제안 이어받기 → 동일비중 순으로 정합니다 (`PortfolioSource`).
  실제 보유 비중을 쓰려면 `data/portfolio.json`에 적습니다 (합계 100):
  `{"weights": {"VOO": 10, "VT": 10, "069500.KS": 10, "VWO": 10, "TLT": 10, "IEF": 10, "148070.KS": 10, "GLD": 10, "DBC": 10, "BIL": 10}}`
- 매일 제안이 `reports/live/proposals.csv`에 쌓입니다. 뉴스 반영 규칙은 과거 데이터로 검증할 수 없으므로 이 기록으로 사후 평가합니다.
- 수집 기사(`data/news/`)는 언론사 콘텐츠라 git에 올리지 않습니다.
- 매일 07:30에 Windows 작업 스케줄러의 `MacroETF-Daily` 작업이 `scripts/run_daily.ps1`을 실행합니다.
  실행 기록은 `logs/daily_날짜.log`에 남습니다. PC가 꺼져 있었으면 다음에 켜져 로그인했을 때 실행합니다.
  끄려면 `Disable-ScheduledTask -TaskName MacroETF-Daily`, 지우려면 `Unregister-ScheduledTask -TaskName MacroETF-Daily`.

### 웹 사이트

```
uv run python -m macro_etf.site.builder   # site/ 폴더에 사이트 조립 (일일 실행 뒤 자동으로도 실행됨)
```

`site/index.html`을 브라우저로 열면 됩니다. 메뉴: 오늘의 제안 · 제안 이력 · 성과 추적 · 백테스트.
성과 추적은 매일의 제안을 실제 가격으로 따라가며 뉴스+지표 제안, 지표만 쓴 제안, 동일비중을 비교합니다.

처음 실행하면 가격(yfinance)과 경제지표(ALFRED)를 내려받아 `data/`에 저장하고, 이후에는 저장된 파일을 씁니다.
가격을 새로 받으려면 `data/prices_krw.csv`를 지우고 다시 실행합니다.

## 구성

| 파일 | 역할 |
|---|---|
| `macro_etf/config.py` | ETF 목록, 기간, 비용, 국면별 목표 비중 등 모든 설정 |
| `macro_etf/data.py` | 가격·환율·시점별 경제지표 수집 |
| `macro_etf/regime.py` | 경기 국면 분류 (회복·확장·둔화·침체) |
| `macro_etf/tuning.py` | 국면 판단 규칙 후보 비교와 선택 |
| `macro_etf/holdout.py` | 2012~2015년 추가 검증 |
| `macro_etf/strategies.py` | 동일비중, 리스크 패리티, 평균-분산, 국면 기반 |
| `macro_etf/backtest.py` | 일별 시뮬레이션과 성과 지표 |
| `macro_etf/report.py` | HTML 보고서 생성 |
| `macro_etf/news/feeds.py` | RSS 수집 (제목·요약·링크만) |
| `macro_etf/news/claude_cli.py` | `CliClient`: Claude Code 호출만 |
| `macro_etf/news/schemas.py` | Claude 답변 형식 정의 |
| `macro_etf/news/scorer.py` | `ArticleScorer`: 기사 채점 |
| `macro_etf/news/briefing.py` | `BriefingWriter`: 근거 작성 / `CitationChecker`: 인용 검증 |
| `macro_etf/news/portfolio.py` | `PortfolioSource`: 오늘 계산의 출발 비중 결정 |
| `macro_etf/news/store.py` | `ProposalStore`: 기록·페이지 저장 |
| `macro_etf/news/signals.py` | 뉴스 점수 집계, 지표+뉴스 국면 결합, 비중 계산 (규칙) |
| `macro_etf/news/page.py` | 오늘의 제안 페이지 |
| `macro_etf/news/daily.py` | `DailyPipeline`: 순서 조율만 |
| `macro_etf/site/layout.py` | 사이트 공통 스타일과 메뉴 |
| `macro_etf/site/charts.py` | 여러 페이지가 함께 쓰는 차트 코드 |
| `macro_etf/site/performance.py` | `LivePrices`: 최근 가격 수집 / `PerformanceTracker`: 제안 성과 계산 |
| `macro_etf/site/pages.py` | 성과 추적·제안 이력 화면 |
| `macro_etf/site/builder.py` | `SiteBuilder`: 페이지를 모아 사이트 조립 |
| `scripts/check_candidates.py` | ETF 후보의 상장일·데이터 길이 확인 |
| `reports/tables/` | 결과 표 CSV |
