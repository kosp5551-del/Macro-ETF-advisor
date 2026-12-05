# 논문을 참고한 기사 평가 기준

2026-12-01에 **교차평가를 시작하기 전에** 정했다. 결과를 본 뒤에는 고치지 않는다. 고쳐야 하면 날짜와 이유를 남기고 처음 결과도 함께 보고한다.

## 이 평가는 무엇인가

- **AI 교차평가이며, 사람의 검증도 경제학자의 평가도 아니다.**
- AI를 새로 학습시키지 않았다. 논문 초록에서 확인한 내용을 참고해 판정 규칙을 만들었다.
- 논문은 **초록만** 확인했고 전문은 읽지 않았다. 5번 관세 논문과 6번, 8번 논문은 NBER 워킹페이퍼의 초록을 확인했다.
- 논문은 기사에 몇 점을 줘야 하는지 알려주지 않는다. 아래의 **점수 규칙은 이 프로젝트에서 정한 것**이며, 논문의 결론이 아니다.
- 논문은 주로 미국 자료를 다루므로 한국이나 다른 나라에 그대로 적용된다고 볼 수 없다.

## 평가 방법

1. `AI_검증표_2026-12-01_요약있는기사.xlsx`의 기사 24건을 평가한다.
2. 평가자는 이 기준과 기사 번호, 날짜, 출처, 제목, 요약만 본다. 기존 AI의 답, 표본 종류, 다른 평가자의 답, 기사 원문은 보지 않는다.
3. 새 대화에서 시작한 AI 두 개가 서로의 답을 보지 않고 평가한다.
   - **주 평가자는 Fable이다.** 기존 AI(Opus)와 다른 모델이며, 검증표에는 이 평가만 넣는다.
   - **보조 평가자는 Sonnet이다.** 두 평가자의 답이 얼마나 일치하는지 확인하는 데만 쓴다.
4. 두 평가자의 답이 다르더라도 합의해서 고치거나 유리한 답을 고르지 않는다. 형식이 틀렸을 때만 같은 평가자에게 형식을 고쳐 달라고 하고, 점수는 바꾸지 않게 한다.
5. 검증표의 기준(80%)과 계산 방법은 바꾸지 않는다. 기준에 못 미쳐도 그대로 보고한다.

## 점수의 뜻 (기존 AI의 기준과 같음)

| 항목 | 양수 | 음수 |
| --- | --- | --- |
| growth | 미국, 한국, 세계 경기의 개선 | 경기의 악화 |
| inflation | 물가 상승 압력 | 물가 하락 압력 |
| risk | 위험 선호 (주식에 긍정적) | 위험 회피 (주식에 부정적) |

점수는 -2, -1, 0, 1, 2 중 하나다.

## 공통 규칙

1. 제목과 요약에 적힌 내용만 쓴다. 기사 밖의 사실이나 이후에 일어난 일은 쓰지 않는다.
2. **관련 있음:** 금리, 물가, 성장·고용, 환율, 무역, 지정학, 원자재, 금융시장 흐름처럼 10개 ETF의 자산 배분에 영향을 줄 수 있는 기사다. 개별 기업, 생활 정보, 인사, 행사 기사는 관련 없음이다. 개별 기업 기사라도 경제나 시장 전체에 미치는 영향이 기사에 적혀 있으면 관련 있음이다.
3. 관련이 있어도 방향이 없거나, 애매하거나, 서로 반대인 내용이 비슷하게 섞여 있으면 0점이다. 관련 없는 기사에는 점수를 매기지 않는다.
4. **1점**은 방향은 분명하지만 범위가 좁거나, 예상·계획·위협 단계이거나, 크기를 알 수 없을 때 준다. **2점**은 미국, 한국, 세계 경제나 시장 전체에 영향을 주는 크거나 예상 밖의 일이 실제로 일어났다고 기사에 적혀 있을 때만 준다.
5. 한 항목의 점수로 다른 항목의 점수를 짐작하지 않는다. 아래 주제별 규칙에 있거나 기사에 직접 적혀 있을 때만 점수를 준다.

## 주제별 규칙

| 주제 | 논문에서 확인한 내용 | 이 프로젝트의 점수 규칙 |
| --- | --- | --- |
| 유가·에너지 | 유가가 오른 원인이 공급인지, 세계 수요인지, 석유 시장만의 수요인지에 따라 경제에 미치는 영향이 다르다 [1] | 유가 상승은 inflation에 양수를 준다. 공급 차질이 원인이라고 적혀 있을 때만 growth에 음수를 준다. 세계 수요 증가가 원인이라고 적혀 있을 때만 growth에 양수를 준다. 원인을 모르면 growth는 0이다. 유가 하락도 같은 방식으로 방향만 반대로 판단한다. |
| 통화정책·금리 | 예상하지 못한 0.25%p 금리 인하는 평균적으로 주가가 약 1% 오르는 것과 관련이 있었다 [2]. 중앙은행의 발표에는 정책뿐 아니라 경기 전망에 대한 정보도 들어 있다 [8][9] | 예상보다 완화적이면 risk에 양수, 긴축적이면 음수를 준다. 예상된 결정이나 이미 나온 발언의 반복은 0이다. growth와 inflation은 경기나 물가에 대한 판단이 기사에 적혀 있을 때만 점수를 준다. 금리나 채권 수익률이 움직였다는 사실만으로 점수를 주지 않는다. |
| 고용 | 실업률 상승 소식에 주식이 어떻게 반응하는지는 경기 국면에 따라 다르다 [3] | 고용이 나빠지면 growth에 음수, 좋아지면 양수를 준다. risk는 시장의 반응이 기사에 적혀 있을 때만 점수를 준다. |
| 지정학 | 지정학 위험이 커진 뒤에는 투자와 고용이 줄었고, 경제 재난이 일어날 확률도 높아졌다 [4] | 여러 나라의 경제나 시장에 영향을 줄 만한 갈등이 커지면 growth와 risk에 각각 -1을 준다. 큰 영향이 실제로 나타났다고 적혀 있을 때만 -2를 준다. 갈등이 줄면 각각 최대 +1을 준다. inflation은 에너지, 운송, 공급에 대한 영향이 적혀 있을 때만 점수를 준다. 경제와의 관련이 적혀 있지 않은 국내 정치나 개별 사건은 관련 없음이다. |
| 관세·무역 | 2018년 미국의 관세는 수입품의 국내 가격에 그대로 반영됐고, 미국의 실질소득은 줄었다 [5] | 관세나 무역 장벽이 실제로 늘면 growth에 음수를 준다. 관세가 늘면 inflation에 양수를 준다. 수입이나 공급의 제한은 가격 상승이나 공급 부족이 적혀 있을 때만 inflation에 양수를 준다. 조사나 위협 단계에서는 각각 크기가 1을 넘지 않는다. 장벽이 줄면 방향만 반대로 판단한다. risk는 시장의 반응이 적혀 있을 때만 점수를 준다. |
| 정책 불확실성 | 정책 불확실성이 커지면 주가 변동성이 커지고, 정책의 영향을 많이 받는 업종의 투자와 고용이 줄었다 [6] | 경제 정책의 불확실성이 커졌다고 적혀 있으면 risk에 -1을 준다. growth는 투자나 고용에 대한 영향이 적혀 있을 때만 음수를 준다. 정치 갈등이 있다는 사실만으로 점수를 주지 않는다. |
| 기사의 분위기 | 경제 뉴스에 맞게 만든 감성 사전은 기존의 일반 사전보다 사람의 평가를 더 잘 예측했다 [7] | 자극적인 단어가 아니라 경제적 의미와 부정 표현까지 읽고 판단한다. 기사의 분위기만으로 점수를 주지 않는다. |
| 금융시장 | (논문 없이 정한 프로젝트 규칙) | 주요 주가지수나 시장 전체가 오르면 risk에 양수, 내리면 음수를 준다. 이것만으로 growth나 inflation의 점수를 주지 않는다. 환율도 시장 전체의 위험 선호나 물가에 대한 영향이 적혀 있을 때만 점수를 준다. |
| 부채·신용 | (논문 없이 정한 프로젝트 규칙) | 가계, 기업, 금융권 전반의 상환 능력이나 신용이 나빠졌다고 적혀 있으면 growth와 risk에 각각 -1을 준다. 한 기업이나 일부 상품의 일이면 관련 없음이다. |

## 참고한 논문 (2026-12-01에 페이지 확인)

1. Kilian (2009), [Not All Oil Price Shocks Are Alike](https://econpapers.repec.org/RePEc:aea:aecrev:v:99:y:2009:i:3:p:1053-69), *American Economic Review* 99(3), 1053-69.
2. Bernanke and Kuttner (2005), [What Explains the Stock Market's Reaction to Federal Reserve Policy?](https://econpapers.repec.org/RePEc:bla:jfinan:v:60:y:2005:i:3:p:1221-1257), *Journal of Finance* 60(3), 1221-1257.
3. Boyd, Hu and Jagannathan (2005), [The Stock Market's Reaction to Unemployment News](https://econpapers.repec.org/RePEc:bla:jfinan:v:60:y:2005:i:2:p:649-672), *Journal of Finance* 60(2), 649-672.
4. Caldara and Iacoviello (2022), [Measuring Geopolitical Risk](https://econpapers.repec.org/RePEc:aea:aecrev:v:112:y:2022:i:4:p:1194-1225), *American Economic Review* 112(4), 1194-1225.
5. Amiti, Redding and Weinstein (2019), [The Impact of the 2018 Tariffs on Prices and Welfare](https://collaborate.princeton.edu/en/publications/the-impact-of-the-2018-tariffs-on-prices-and-welfare/), *Journal of Economic Perspectives* 33(4), 187-210. 위 내용은 [NBER 워킹페이퍼 25672](https://www.nber.org/papers/w25672)의 초록에서 확인했다.
6. Baker, Bloom and Davis (2016), [Measuring Economic Policy Uncertainty](https://www.nber.org/papers/w21633), *Quarterly Journal of Economics* 131(4), 1593-1636.
7. Shapiro, Sudhof and Wilson (2022), [Measuring news sentiment](https://econpapers.repec.org/RePEc:eee:econom:v:228:y:2022:i:2:p:221-243), *Journal of Econometrics* 228(2), 221-243.
8. Nakamura and Steinsson (2018), [High Frequency Identification of Monetary Non-Neutrality](https://www.nber.org/papers/w19260), *Quarterly Journal of Economics* 133(3), 1283-1330.
9. Jarociński and Karadi (2020), [Deconstructing Monetary Policy Surprises](https://econpapers.repec.org/RePEc:aea:aejmac:v:12:y:2020:i:2:p:1-43), *American Economic Journal: Macroeconomics* 12(2), 1-43.
