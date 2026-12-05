# 테스트용 응답 샘플

테스트는 이 파일들만 읽는다. 실제 네트워크는 부르지 않는다.

| 파일 | 출처 | 받은 날 |
|---|---|---|
| `rss_*.xml` | 각 언론사·Yahoo Finance·Fed 의 실제 RSS 응답. 항목 8개만 남겼다. 공개 저장소에서는 기사 발췌(description)를 자리 표시 문장으로 바꿨다 | 2026-11-26 |
| `blog_naver.xml`, `blog_tistory.xml` | 네이버·티스토리 공식 블로그의 실제 RSS 응답. 항목 8개만 남기고 본문(description)은 비웠다 | 2026-11-26 |
| `sitemap_*.xml` | 연합뉴스(news-sitemap3)·한국경제·매일경제·이데일리·머니투데이·서울경제의 실제 뉴스 사이트맵 응답. 항목 8개만 남겼다 | 2026-11-26 |
| `sec_current_8k.atom` | `www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&output=atom&count=100` 실제 응답 (8-K 100건, 그중 Item 2.02 실적 발표 1건) | 2026-11-26 |
| `dart_error_010.json` | DART 공시검색에 잘못된 키를 넣었을 때의 실제 응답 | 2026-11-26 |
| `dart_corpcode.xml` | DART `corpCode.xml` 실제 응답(ZIP 안의 CORPCODE.xml)에서 SK하이닉스·삼성전자·비상장 1곳만 남겼다. 원본은 120,076개 회사, 그중 종목코드가 있는 곳 3,945개 | 2026-11-26 |
| `dart_market_B_p1.json` | DART 공시검색 `corp_code` 없이 하루치 `pblntf_ty=B` (주요사항보고) 실제 응답. 54건 1쪽 | 2026-11-26 |
| `dart_market_I_p1.json`, `dart_market_I_p2.json` | 같은 날 `pblntf_ty=I` (거래소공시) 실제 응답. 166건 2쪽. 실적 시즌이 아니라 잠정실적 공시는 없다 | 2026-11-26 |
| `dart_market_I_synthetic_earnings.json` | **합성 샘플.** 실적 공시(잠정실적) 처리를 시험하려고 실제 응답과 같은 형식(끝 공백 포함)으로 만들었다. 보고서 이름은 DART 의 실제 보고서명 형식을 따랐다. 실제 공시가 아니다 | - |