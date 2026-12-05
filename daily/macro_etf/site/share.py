"""공유용(Claude 아티팩트) 내보내기만 맡는다: uv run python -m macro_etf.site.share <출력 폴더>

site/ 폴더의 완성된 페이지를 아티팩트 규칙에 맞게 바꿔 복사한다.
  - 서체: 아티팩트는 Google Fonts만 허용하므로 Pretendard 대신 Inter + Noto Sans KR을 쓴다
    (Pretendard의 영문·숫자가 Inter 기반이라 인상이 가장 가깝다).
  - 첫 페이지(index.html): 게시할 때 문서 뼈대가 자동으로 씌워지므로 뼈대 태그를 뺀 내용만 남긴다.
"""
import re
import sys
from pathlib import Path

from . import layout
from .builder import SITE_DIR

GOOGLE_FONTS = ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400..800&'
                'family=Noto+Sans+KR:wght@400..800&display=swap">')
PRETENDARD_STACK = '"Pretendard Variable",Pretendard,'
SHARE_STACK = '"Inter","Noto Sans KR",'
TITLE = "Macro ETF Advisor"


class ShareExporter:
    def __init__(self, src: Path = SITE_DIR):
        self.src = src

    def export(self, out: Path) -> list[Path]:
        written = []
        for f in sorted(self.src.rglob("*.html")):
            text = self._swap_fonts(f.read_text(encoding="utf-8"))
            if f.relative_to(self.src).as_posix() == "index.html":
                text = self._to_fragment(text)
            dest = out / f.relative_to(self.src)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
            written.append(dest)
        return written

    @staticmethod
    def _swap_fonts(text: str) -> str:
        if layout.FONTS not in text or PRETENDARD_STACK not in text:
            raise ValueError("서체 선언을 찾지 못했습니다. layout.py와 맞는지 확인하세요.")
        return text.replace(layout.FONTS, GOOGLE_FONTS).replace(PRETENDARD_STACK, SHARE_STACK)

    @staticmethod
    def _to_fragment(text: str) -> str:
        style = re.search(r"<style>.*?</style>", text, re.S)
        body = re.search(r"<body>(.*)</body>", text, re.S)
        if not style or not body:
            raise ValueError("첫 페이지의 스타일이나 본문을 찾지 못했습니다")
        return f"<title>{TITLE}</title>\n{GOOGLE_FONTS}\n{style.group(0)}\n{body.group(1)}\n"


def main() -> int:
    if len(sys.argv) != 2:
        print("사용법: python -m macro_etf.site.share <출력 폴더>")
        return 2
    for p in ShareExporter().export(Path(sys.argv[1])):
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
