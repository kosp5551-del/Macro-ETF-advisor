"""블로거 목록(config/bloggers.yaml) 읽기·쓰기.

파일은 손으로 고쳐도 되고 화면에서 고쳐도 된다. 화면에서 저장하면 파일을 다시 쓴다
(파일 안의 주석은 머리말만 남는다). 파일이 없으면 빈 목록으로 본다.
"""

import os
import re
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, Field, field_validator

from app.core import config


class Blogger(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    url: str
    note: str = ""
    tags: list[str] = []
    rss: str = ""  # 선택: RSS 주소를 직접 적을 때 (네이버·티스토리는 자동으로 찾는다)

    @field_validator("url", "rss")
    @classmethod
    def _http_only(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            return v
        if not re.match(r"^https?://", v, re.I):
            if re.match(
                r"^[A-Za-z][A-Za-z0-9+.-]*:", v
            ):  # javascript: 같은 다른 형식은 받지 않는다
                raise ValueError("주소는 http(s):// 로 시작해야 합니다")
            v = "https://" + v  # "blog.naver.com/아이디" 처럼 적어도 받는다
        parts = urlsplit(v)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("주소는 http(s):// 로 시작해야 합니다")
        return v

    @field_validator("url")
    @classmethod
    def _required(cls, v: str) -> str:
        if not v:
            raise ValueError("블로그 주소가 비어 있습니다")
        return v

    @field_validator("tags", mode="before")
    @classmethod
    def _tags(cls, v) -> list[str]:
        if isinstance(v, str):
            v = v.split(",")
        return [str(t).strip() for t in (v or []) if str(t).strip()]

    @field_validator("note", mode="before")
    @classmethod
    def _note(cls, v) -> str:
        return "" if v is None else str(v)


class Bloggers(BaseModel):
    bloggers: list[Blogger] = []

    @field_validator("bloggers")
    @classmethod
    def _unique(cls, v: list[Blogger]) -> list[Blogger]:
        urls = [b.url for b in v]
        if len(urls) != len(set(urls)):
            raise ValueError("같은 블로그 주소가 두 번 있습니다")
        return v


_BLOGGERS_HEADER = (
    "# 이웃 추가한 주식 블로거 바로가기\n"
    "# 화면(뉴스 탭 > 블로거)에서 저장하면 이 파일이 다시 쓰인다. 커밋되지 않는다.\n"
    "# 순서가 화면의 카드 순서다.\n\n"
)


class _YamlFile:
    """config/<name>.yaml 한 개를 읽고 쓴다. 쓰다가 끊겨도 기존 파일이 깨지지 않게 바꿔치기한다."""

    def __init__(self, name: str, header: str) -> None:
        self.name = name
        self.header = header

    def read(self) -> dict:
        return config.load_yaml(self.name)

    def write(self, data: dict) -> None:
        config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        path = config.CONFIG_DIR / f"{self.name}.yaml"
        tmp = path.with_suffix(".yaml.tmp")
        body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False)
        tmp.write_text(self.header + body, encoding="utf-8")
        os.replace(tmp, path)


class BloggerStore:
    """블로거 목록(config/bloggers.yaml)을 읽고 쓴다. 목록의 순서가 화면의 카드 순서다."""

    def __init__(self) -> None:
        self._file = _YamlFile("bloggers", _BLOGGERS_HEADER)

    def load(self) -> list[Blogger]:
        return Bloggers.model_validate(self._file.read()).bloggers

    def save(self, bloggers: list[Blogger]) -> None:
        rows = [
            {k: v for k, v in b.model_dump().items() if v not in ("", [], None)} for b in bloggers
        ]
        self._file.write({"bloggers": rows})
