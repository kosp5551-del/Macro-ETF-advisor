# 설정 안내: 내가 직접 발급하는 무료 키

키는 내가 직접 발급해서 `.env` 에 넣는다. Claude 는 키를 발급하지 않는다.
키가 없어도 앱은 뜨고, 그 기능만 꺼진다. 화면의 각 탭에 어떤 값이 비어 있는지 표시된다.

- 조사 기준일: 2026-11-26. 각 사이트의 공식 문서에서 확인한 내용만 적었다.
- **미확인** 이라고 적은 항목은 공식 출처로 확인하지 못한 것이다. 발급할 때 화면에서 직접 확인한다.
- 한도와 정책은 바뀐다. 모듈을 구현할 때 출처를 다시 열어 확인하고 코드 주석에 남긴다 (절대 규칙 4).

## 시작하기

1. `.env.example` 을 `.env` 로 복사한다. `.env` 는 커밋되지 않는다.
2. 블로그를 쓰려면 `config/bloggers.example.yaml` 을 `bloggers.yaml` 로 복사해서 고친다. 이것도 커밋되지 않는다.
3. 아래 순서대로 필요한 키만 발급해 `.env` 에 넣는다.

## 한눈에 보기

| 서비스 | 쓰는 모듈 | 과금 위험 | 상태 |
|---|---|---|---|
| Claude 구독 (`claude` 로그인) | 요약 | 없음 (구독 안에서만 호출) | 로그인 확인됨 |
| FRED | 금리 | 없음 | 발급하면 됨 |
| 한국은행 ECOS | 금리 | 유료 등급 흔적 없음 (한도 미확인) | 발급하면 됨 |
| DART | 뉴스 | 없음 (약관상 원칙적으로 무료) | 발급하면 됨 |
| **네이버 검색 API** | 뉴스 | **종량제 구조, 현재만 한시적 무료** | **보류: 아래 4번을 먼저 읽는다** |

---

## 0. Claude 로그인 확인 (키 발급 없음)

```
claude auth status
```

`"loggedIn": true` 이고 `"authMethod": "claude.ai"` 이면 된다 (2026-11-26 확인: Max 구독으로 로그인됨).

- 시스템 환경변수에 `ANTHROPIC_API_KEY` 를 **만들지 않는다**. 있으면 앱이 요약 호출을 거부한다.
- 요약이 되는지 확인: `uv run python -m app.core.llm "요약할 글"`

## 1. FRED (미국 금리)

- 발급: <https://fredaccount.stlouisfed.org/apikeys>
- 절차: fredaccount.stlouisfed.org 에서 계정을 만들고 로그인 → API Keys 페이지에서 키 요청. (신청 폼의 문구는 미확인)
- 받는 것: 32자 소문자 영숫자 키 → `.env` 의 `FRED_API_KEY`
- 한도: 분당 120회까지. 넘으면 429 오류가 나고, 반복하면 일시 차단될 수 있다. 일일 한도는 문서에 없다.
- 과금: 약관과 문서에 요금 언급이 없고 유료 등급도 없다.
- 약관에서 지킬 것:
  - 화면에 이 문구를 눈에 띄게 표시한다: "This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis."
  - 제3자 저작권이 있는 시리즈는 개인 이용 범위에서만 쓴다.
- 출처: <https://fred.stlouisfed.org/docs/api/api_key.html>, <https://fred.stlouisfed.org/docs/api/terms_of_use.html>, <https://fred.stlouisfed.org/docs/api/fred/errors.html>

## 2. 한국은행 ECOS (한국 금리)

사이트가 자바스크립트로만 그려져서 본문을 읽지 못했다. 아래에서 미확인 항목이 많다.

- 발급: <https://ecos.bok.or.kr/api/> → "인증키 신청" (<https://ecos.bok.or.kr/api/#/AuthKeyApply>)
- 절차: 로그인 → 약관동의 → 정보입력 → 신청완료 (3단계). 입력 항목과 즉시 발급 여부는 미확인.
- 받는 것: 인증키 1개 → `.env` 의 `ECOS_API_KEY`. "인증키 관리" 화면에서 다시 볼 수 있다.
- 한도: **미확인.** 비공식 자료의 수치는 서로 달라서 쓰지 않는다. 발급할 때 사이트의 "개발 가이드"에서 직접 확인해 이 문서에 적는다.
- 과금: 유료 등급이 있다는 흔적은 찾지 못했다 (공식 문구는 미확인).
- 약관: 미확인. 신청 폼에 이용 목적을 고르는 항목이 있으면 개인·비상업 목적으로 고른다.
- 출처: <https://ecos.bok.or.kr/api/>

## 3. DART (공시)

- 발급: <https://opendart.fss.or.kr/uss/umt/EgovMberInsertView.do> (메뉴: 인증키 신청/관리 > 인증키 신청)
- 절차:
  1. 이용약관과 개인정보 수집·이용에 동의한다.
  2. 사용자 구분에서 "개인"을 고른다.
  3. 이메일(중복확인)과 비밀번호(영문·숫자·특수문자 포함 8~14자)를 입력한다.
  4. API 사용환경과 사용용도를 입력하고 "등록"을 누른다. 결과는 메일로 온다.
- 개인은 계정 신청이 끝나면 바로 발급된다.
- 받는 것: 40자리 인증키 → `.env` 의 `DART_API_KEY`
- 한도: 오류코드 020 설명에 따르면 보통 하루 20,000건 이상 요청하면 제한된다. 분당 제한 수치는 미확인.
- 과금: 약관 제11조에 "원칙적으로 무료". 일부 유료화는 사전 공지 후 가능하다고 되어 있다.
- 약관에서 지킬 것: 인증키를 남에게 쓰게 하지 않는다 (제19조). 과도하게 접속하면 이용이 제한된다 (제10조).
- 출처: <https://opendart.fss.or.kr/intro/main.do>, <https://opendart.fss.or.kr/intro/terms.do>, <https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001>

## 4. 네이버 검색 API (보류)

**지금은 발급하지 않는다. 뉴스 모듈을 시작할 때 아래를 확인하고 정한다.**

확인된 사실:

- 신규 발급 창구가 네이버클라우드의 "NAVER API HUB" 로 옮겨졌다. 공식 문서에 "사용한 만큼만 비용을 지불하는 종량제 방식"이며 "한시적으로 무료로 제공되며, 유료 전환 시 사전에 별도 공지"라고 적혀 있다.
- API HUB 에는 월·일 한도를 직접 거는 설정이 있고, 월 한도(검색 통합 775,000건)에 닿으면 자동 차단된다.
- 기존 네이버 개발자센터(developers.naver.com)의 문서는 아직 있고, 거기에는 하루 25,000회 한도와 요금 언급 없음으로 나와 있다.

확인하지 못한 것:

- 개발자센터의 신규 신청이 정말 종료됐는지, 기존 키가 언제까지 되는지 (블로그·기사로만 봤다).
- 네이버클라우드 가입에 결제수단 등록이 필요한지.
- 검색 결과를 AI 로 요약하는 것이 약관상 허용되는지 (금지됐다는 보도가 있으나 약관 원문은 읽지 못했다).

이 서비스는 절대 규칙 3(추가 과금 금지)과 6(이용약관 준수)에 걸릴 수 있다. 선택지는 이렇다.

1. 개발자센터에서 아직 신규 등록이 되면 그쪽으로 발급한다 (종량제 구조가 아님).
2. API HUB 만 가능하면, 결제수단 등록이 필요 없고 한도를 0원 범위로 잠글 수 있을 때만 쓴다.
3. 둘 다 안 되면 네이버 검색 API 없이 간다. 뉴스는 언론사 공식 RSS 와 DART 로 구성한다.

어느 쪽이든 요약 대상에 넣을지는 약관 원문을 확인한 뒤 정한다.

- 출처: <https://developers.naver.com/docs/serviceapi/search/news/news.md>, <https://guide.ncloud-docs.com/docs/apihub-overview>, <https://guide.ncloud-docs.com/docs/apihub-migration>, <https://api.ncloud-docs.com/docs/naver-api-hub-search-news>

---

## 커밋하면 안 되는 것

`.gitignore` 가 막고 있지만, 커밋 전에 `git status` 로 한 번 더 본다.

- `.env`
- `config/` 의 실제 설정 (`bloggers.yaml`, `news.yaml`)
- `data/` (DB), `logs/`
