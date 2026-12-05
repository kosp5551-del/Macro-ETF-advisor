"""GitHub Pages 용 정적 사이트를 만든다: 빌드한 화면 + 서버 응답을 저장한 JSON.

화면(npm run build:static)은 /api/... GET 요청을 data/api/<static_key>.json 에서 읽는다.
이 파일은 앱의 GET 엔드포인트를 그대로 불러 저장한다. 서버를 켜거나 외부에 요청하지 않는다
(TestClient 를 lifespan 없이 써서 스케줄러와 수집이 돌지 않는다).

공개하지 않는 것: 기사 본문 발췌(excerpt), 요약의 원문 인용 문장, 읽음 기록, 블로거 목록,
수집 상태. 국면·포트폴리오·데모 자료는 app.portfolio.static_site 가 만든다.

실행:
  cd frontend && VITE_SNAPSHOT_DATE=2026-12-06 npm run build:static
  uv run python -m app.static_export --dist frontend/dist-static --out <폴더> --today 2026-12-06
"""

import argparse
import json
import shutil
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

from fastapi.testclient import TestClient

from app.main import app
from app.portfolio.service import seoul_today
from app.portfolio.static_site import StaticSiteExporter

FIRST_DAY = date(2026, 11, 25)  # 첫 일일 기록
RATE_RANGES = ("1M", "6M", "1Y", "5Y")  # frontend/src/modules/rates/RatesPage.tsx 의 RANGES
FILING_TAGS = ("", "실적", "수주", "주요사항")  # frontend/src/modules/news/format.ts 의 FILING_TAGS


def static_key(path: str) -> str:
    """frontend/src/api.ts 의 staticKey 와 같은 규칙 (경로 + 정렬한 쿼리의 FNV-1a 32비트)."""
    parts = urlsplit(path)
    params = sorted(parse_qsl(parts.query, keep_blank_values=True), key=lambda kv: kv[0])
    canon = f"{parts.path}?" + "&".join(f"{k}={v}" for k, v in params)
    value = 0x811C9DC5
    for byte in canon.encode("utf-8"):
        value = ((value ^ byte) * 0x01000193) & 0xFFFFFFFF
    return f"data/api/{value:08x}.json"


class PublicNewsFilter:
    """뉴스 응답에서 공개하지 않을 것을 지운다: 기사 발췌, 원문 인용, 읽음 표시."""

    def clean(self, clusters: list[dict[str, Any]]) -> list[dict[str, Any]]:
        for c in clusters:
            c["read"] = False
            for a in c.get("articles", []):
                a["excerpt"] = ""
            summary = c.get("summary") or {}
            for n in summary.get("numbers", []):
                n["sentence"] = ""
        return clusters


class ApiMirror:
    """GET 응답을 static_key 파일 이름으로 모은다. 실패한 요청이 하나라도 있으면 멈춘다."""

    def __init__(self, client: TestClient | None = None) -> None:
        self.client = client or TestClient(app)  # with 없이: lifespan(스케줄러)을 켜지 않는다
        self.files: dict[str, Any] = {}

    def get(self, path: str, query: dict[str, str] | None = None) -> Any:
        url = f"{path}?{urlencode(query)}" if query else path
        res = self.client.get(url)
        if res.status_code != 200:
            raise RuntimeError(f"{url}: 응답 {res.status_code}")
        return res.json()

    def keep(self, path: str, query: dict[str, str] | None, data: Any) -> Any:
        url = f"{path}?{urlencode(query)}" if query else path
        self.files[static_key(url)] = data
        return data

    def save(self, path: str, query: dict[str, str] | None = None) -> Any:
        return self.keep(path, query, self.get(path, query))


class StaticSiteBuilder:
    """빌드한 화면을 복사하고, 금리·뉴스 응답과 포트폴리오 자료를 data/ 아래에 쓴다."""

    def __init__(
        self,
        mirror: ApiMirror | None = None,
        news_filter: PublicNewsFilter | None = None,
        portfolio: StaticSiteExporter | None = None,
    ) -> None:
        self.mirror = mirror or ApiMirror()
        self.news_filter = news_filter or PublicNewsFilter()
        self.portfolio = portfolio or StaticSiteExporter()

    def rates(self) -> None:
        m = self.mirror
        m.save("/api/rates/status")
        overview = m.save("/api/rates/overview")
        for indicator in overview["indicators"]:
            for range_key in RATE_RANGES:
                m.save("/api/rates/series", {"ids": indicator["id"], "range": range_key})

    def news(self, first: date, today: date) -> None:
        m = self.mirror
        industries = m.save("/api/news/industries")
        briefing = m.get("/api/news/briefing")
        m.keep("/api/news/briefing", None, briefing)
        day = first
        while day <= today:
            d = day.isoformat()
            m.save("/api/news/trends", {"day": d})
            combos = [("macro", "", "", p) for p in (True, False)]
            combos += [("company", i, "", p) for i in ("", *industries) for p in (True, False)]
            combos += [("filings", "", t, p) for t in FILING_TAGS for p in (True, False)]
            for view, industry, tag, picked in combos:
                # 프런트엔드 newsApi.clusters 와 같은 쿼리 (정적 페이지는 unread_only=false)
                query = {
                    "view": view,
                    "industry": industry,
                    "tag": tag,
                    "picked_only": str(picked).lower(),
                    "date_from": d,
                    "date_to": d,
                    "unread_only": "false",
                }
                m.keep(
                    "/api/news/clusters",
                    query,
                    self.news_filter.clean(m.get("/api/news/clusters", query)),
                )
            day += timedelta(days=1)

    def build(self, dist: Path, out: Path, today: date) -> int:
        self.rates()
        self.news(FIRST_DAY, today)
        if out.exists():
            shutil.rmtree(out)
        shutil.copytree(dist, out)
        self.portfolio.export(out / "data", today)
        for name, data in self.mirror.files.items():
            path = out / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        (out / ".nojekyll").write_text(
            "", encoding="utf-8"
        )  # GitHub Pages 가 파일을 그대로 쓰게 한다
        return len(self.mirror.files)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dist", type=Path, required=True, help="npm run build:static 결과 폴더")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    args = parser.parse_args()
    if not (args.dist / "index.html").exists():
        raise SystemExit(
            f"{args.dist} 에 index.html 이 없습니다. 먼저 npm run build:static 을 실행하세요."
        )
    count = StaticSiteBuilder().build(args.dist, args.out, args.today or seoul_today())
    print(f"화면과 응답 {count}개를 {args.out} 에 썼습니다.")


if __name__ == "__main__":
    main()
