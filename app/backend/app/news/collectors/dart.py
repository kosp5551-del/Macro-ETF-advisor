"""DART Open API - 전체 시장 공시검색, 상장사 이름표.

확인 출처 (2026-11-26 확인):
- 공시검색: https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001
  GET https://opendart.fss.or.kr/api/list.json
  요청: crtfc_key(40자리), corp_code(선택, 8자리 고유번호), bgn_de / end_de (YYYYMMDD),
        pblntf_ty (A 정기공시, B 주요사항보고, C 발행공시, D 지분공시, E 기타공시, F 외부감사관련,
                   G 펀드공시, H 자산유동화, I 거래소공시, J 공정위공시), page_no, page_count(1~100)
  corp_code 를 빼면 전체 회사를 조회한다 (문서: 이때 검색기간은 3개월로 제한).
  응답: status, message, page_no, page_count, total_count, total_page,
        list[]: corp_cls(Y 유가, K 코스닥, N 코넥스, E 기타), corp_name, corp_code, stock_code,
                report_nm, rcept_no(14자리), flr_nm, rcept_dt(YYYYMMDD), rm
  공시 뷰어 주소: https://dart.fss.or.kr/dsaf001/main.do?rcpNo=<접수번호>
- 고유번호: https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019018
  GET https://opendart.fss.or.kr/api/corpCode.xml -> ZIP 파일. 안의 XML 에 list[]: corp_code,
  corp_name, corp_eng_name, stock_code, modify_date
- 상태 코드: 000 정상, 010 등록되지 않은 키, 013 조회된 데이터 없음,
  020 요청 제한 초과 ("일반적으로는 20,000건 이상의 요청")
- 실제 호출 (2026-11-26, corp_code 없이 하루치): B 54건(1쪽), I 166건(2쪽).
  응답 샘플: tests/fixtures/dart_market_B_p1.json, dart_market_I_p1.json, dart_market_I_p2.json
  거래소공시(I)는 주총·IR·채무보증 같은 것이 대부분이라, 실적과 수주만 남긴다.
"""

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.config import get_settings
from app.news.collectors import RawItem
from app.news.http import FetchError, HttpFetcher

LIST_URL = "https://opendart.fss.or.kr/api/list.json"
CORP_CODE_URL = "https://opendart.fss.or.kr/api/corpCode.xml"
VIEWER_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"
KST = ZoneInfo("Asia/Seoul")
MAX_PAGES = 5  # 하루치 거래소공시는 2쪽 남짓이다. 그 이상은 부르지 않는다.

# 거래소공시(I) 중 남길 것: report_nm 에 이 말이 들어 있으면 그 태그를 단다
_EARNINGS = re.compile(r"잠정\)?실적|손익구조")
_ORDERS = re.compile(r"단일판매.공급계약")


class DartError(FetchError):
    """DART 가 정상(000)·자료 없음(013) 이외의 상태를 돌려줬다."""


def _kst(now: datetime) -> datetime:
    return now.replace(tzinfo=UTC).astimezone(KST)


def parse_listed_names(zip_bytes: bytes) -> dict[str, str]:
    """corpCode.xml (ZIP) -> {회사 이름: 종목코드}. 상장사(종목코드가 있는 회사)만 남긴다."""
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            xml_bytes = zf.read(zf.namelist()[0])
    except (zipfile.BadZipFile, IndexError) as e:
        # 키 오류일 때는 ZIP 대신 상태 메시지가 온다
        raise DartError(f"고유번호 파일을 열 수 없습니다: {zip_bytes[:200]!r}") from e
    names = {}
    for node in ET.fromstring(xml_bytes).iter("list"):
        stock = (node.findtext("stock_code") or "").strip()
        name = (node.findtext("corp_name") or "").strip()
        if stock and name:
            names[name] = stock
    return names


def filing_tag(report_nm: str, pblntf_ty: str) -> str:
    """공시 하나의 성격. 남기지 않을 공시면 빈 문자열."""
    if pblntf_ty == "B":
        return "주요사항"
    if _EARNINGS.search(report_nm):
        return "실적"
    if _ORDERS.search(report_nm):
        return "수주"
    return ""


def parse_market_list(
    payload: dict, *, now: datetime, pblntf_ty: str, markets: tuple[str, ...]
) -> list[RawItem]:
    """전체 시장 공시검색 응답 -> RawItem. now 는 UTC. markets 에 든 시장의 회사만 남긴다."""
    status = str(payload.get("status", ""))
    if status == "013":  # 조회된 데이터 없음
        return []
    if status != "000":
        raise DartError(f"DART 오류 {status}: {payload.get('message')}")
    today = _kst(now).strftime("%Y%m%d")
    items = []
    for row in payload.get("list", []):
        rcept_no = str(row.get("rcept_no", "")).strip()
        rcept_dt = str(row.get("rcept_dt", "")).strip()
        report = " ".join(str(row.get("report_nm", "")).split())  # 끝 공백·겹친 공백 정리
        company = str(row.get("corp_name", "")).strip()
        tag = filing_tag(report, pblntf_ty)
        if not (rcept_no and len(rcept_dt) == 8 and report and company and tag):
            continue
        if str(row.get("corp_cls", "")) not in markets:
            continue
        if rcept_dt == today:
            published = now  # 접수 시각은 응답에 없다. 오늘 것은 발견한 시각을 쓴다.
        else:
            local = datetime.strptime(rcept_dt, "%Y%m%d").replace(hour=18, tzinfo=KST)
            published = local.astimezone(UTC).replace(tzinfo=None)
        items.append(
            RawItem(
                source="dart",
                kind="filing",
                title=f"{company} · {report}",
                url=VIEWER_URL.format(rcept_no=rcept_no),
                published_at=published,
                publisher=str(row.get("flr_nm", "")).strip(),
                companies=[company],
                tag=tag,
                form="주요사항보고" if pblntf_ty == "B" else "거래소공시",
                important=tag in ("주요사항", "실적"),
            )
        )
    return items


class DartClient:
    """DART Open API 와의 통신. 키(DART_API_KEY)가 없으면 enabled 가 False 다."""

    def __init__(self, fetcher: HttpFetcher | None = None) -> None:
        self.fetcher = fetcher or HttpFetcher()

    @property
    def enabled(self) -> bool:
        return not get_settings().missing("dart_api_key")

    def listed_names(self) -> dict[str, str]:
        """{회사 이름: 종목코드}. 파일이 크므로 부르는 쪽에서 오래 저장해 두고 쓴다."""
        res = self.fetcher.get(CORP_CODE_URL, params={"crtfc_key": get_settings().dart_api_key})
        return parse_listed_names(res.content)

    def market_filings(
        self,
        *,
        now: datetime,
        pblntf_ty: str,
        markets: tuple[str, ...],
        first_day: date | None = None,
        last_day: date | None = None,
    ) -> list[RawItem]:
        """전체 회사의 공시 (서울 날짜 first_day~last_day, 기본은 어제~오늘).

        쪽이 여럿이면 MAX_PAGES 까지 넘긴다. 하루치는 2쪽 남짓이라 지난 날짜는 하루씩 부른다.
        """
        today = _kst(now).date()
        last_day = last_day or today
        first_day = first_day or today - timedelta(days=1)
        items: list[RawItem] = []
        page = 1
        while page <= MAX_PAGES:
            params = {
                "crtfc_key": get_settings().dart_api_key,
                "bgn_de": first_day.strftime("%Y%m%d"),
                "end_de": last_day.strftime("%Y%m%d"),
                "pblntf_ty": pblntf_ty,
                "page_no": page,
                "page_count": 100,
            }
            payload = self.fetcher.get(LIST_URL, params=params, cache_seconds=240).json()
            items += parse_market_list(payload, now=now, pblntf_ty=pblntf_ty, markets=markets)
            if page >= int(payload.get("total_page") or 1):
                break
            page += 1
        return items
