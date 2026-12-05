"""검증 표본을 엑셀 파일로 쓴다. 일치율은 엑셀 수식이 계산한다.

AI 답은 숨긴 시트에 두고, 기사 판정을 모두 끝내야 비교 시트에 나타나게 한다.
이미 있는 파일은 덮어쓰지 않는다 (사람이 적은 판정을 지킨다).
"""

import math
from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from app.portfolio.review import ReviewSample, SourceArticle

GUIDE, JUDGE, COMPARE, EVIDENCE, RESULT, ANSWERS = (
    "안내",
    "1_기사판정",
    "2_AI비교",
    "3_근거대조",
    "결과",
    "AI원본",
)
HEADER_ROW, EXAMPLE_ROW, FIRST_ROW = 4, 5, 6
LOCKED, OPEN = "판정 후 공개", "공개"
SAME, SAME_DIRECTION, DIFFERENT = "일치", "방향만 일치", "다름"
DEFAULT_TARGET = 0.8  # 사람이 판정을 시작하기 전에 바꿀 수 있는 기준

FONT = "맑은 고딕"
INPUT = PatternFill("solid", fgColor="FFF9C4")
EXAMPLE = PatternFill("solid", fgColor="E5E7EB")
HEAD = PatternFill("solid", fgColor="1F2937")
LINE = Border(*(Side(style="thin", color="D1D5DB"),) * 4)


@dataclass(frozen=True)
class Axis:
    """비교할 점수 축과 시트별 열 위치."""

    name: str
    judge: str  # 1_기사판정
    answer: str  # AI원본
    mine: str  # 2_AI비교: 내 점수
    ai: str  # 2_AI비교: AI 점수
    match: str  # 2_AI비교: 비교 결과


AXES = (
    Axis("성장", "H", "C", "F", "G", "H"),
    Axis("물가", "I", "D", "I", "J", "K"),
    Axis("위험", "J", "E", "L", "M", "N"),
)


class SheetStyler:
    """셀 값과 모양을 쓴다. 기사 글이 수식으로 실행되지 않게 한다."""

    def text(self, cell: Cell, value: str) -> Cell:
        """외부에서 온 글은 = 로 시작해도 항상 글자로 넣는다."""
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
        cell.data_type = "s"
        return self.body(cell)

    def put(self, cell: Cell, value: object, center: bool = False) -> Cell:
        cell.value = value
        return self.body(cell, center)

    def body(self, cell: Cell, center: bool = False) -> Cell:
        cell.font = Font(name=FONT, size=10)
        cell.border = LINE
        cell.alignment = Alignment(
            wrap_text=True, vertical="top", horizontal="center" if center else None
        )
        return cell

    def entry(self, cell: Cell) -> Cell:
        """사람이 채울 칸."""
        self.body(cell, center=True)
        cell.fill = INPUT
        return cell

    def link(self, cell: Cell, url: str) -> None:
        self.put(cell, "원문 열기" if url.startswith(("https://", "http://")) else "링크 없음")
        if url.startswith(("https://", "http://")):
            cell.hyperlink = url
            cell.font = Font(name=FONT, size=10, color="1D4ED8", underline="single")

    def title(self, ws: Worksheet, title: str, note: str) -> None:
        ws["A1"] = title
        ws["A1"].font = Font(name=FONT, size=16, bold=True)
        ws["A2"] = note
        ws["A2"].font = Font(name=FONT, size=10, color="4B5563")

    def header(
        self, ws: Worksheet, names: list[str], widths: list[int], row: int = HEADER_ROW
    ) -> None:
        for i, (name, width) in enumerate(zip(names, widths, strict=True), 1):
            cell = ws.cell(row, i, name)
            cell.font = Font(name=FONT, size=10, bold=True, color="FFFFFF")
            cell.fill = HEAD
            cell.border = LINE
            cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
            ws.column_dimensions[cell.column_letter].width = width
        ws.row_dimensions[row].height = 32

    def page(self, ws: Worksheet, freeze: str | None = None) -> None:
        ws.sheet_view.showGridLines = False
        ws.freeze_panes = freeze
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = f"{HEADER_ROW}:{HEADER_ROW}" if freeze else None

    @staticmethod
    def choices(ws: Worksheet, cells: str, options: list[str]) -> None:
        rule = DataValidation(type="list", formula1=f'"{",".join(options)}"', allow_blank=True)
        rule.showErrorMessage = True
        rule.errorTitle, rule.error = "입력 확인", f"{', '.join(options)} 중에서 고르세요."
        ws.add_data_validation(rule)
        rule.add(cells)

    @staticmethod
    def flag(ws: Worksheet, cells: str, bad: str, good: str) -> None:
        for word, color, fill in ((bad, "991B1B", "FEE2E2"), (good, "166534", "DCFCE7")):
            ws.conditional_formatting.add(
                cells,
                CellIsRule(
                    operator="equal",
                    formula=[f'"{word}"'],
                    font=Font(color=color),
                    fill=PatternFill("solid", bgColor=fill),
                ),
            )

    @staticmethod
    def lines(text: str, width: int) -> int:
        """줄 수 추정. 한글은 영문보다 두 배쯤 넓다."""
        units = sum(2 if ord(ch) > 0x2E7F else 1 for ch in text)
        return max(1, math.ceil(units / max(1, width - 2)))


class ReviewWorkbookWriter:
    """표본을 안내 · 판정 · 비교 · 근거 대조 · 결과 시트로 쓴다."""

    def __init__(self, styler: SheetStyler | None = None) -> None:
        self.style = styler or SheetStyler()

    def write(self, sample: ReviewSample, path: Path) -> None:
        if path.exists():
            raise FileExistsError(f"이미 있는 검증표는 덮어쓰지 않습니다: {path}")
        book = self.build(sample)
        path.parent.mkdir(parents=True, exist_ok=True)
        book.save(path)

    def build(self, sample: ReviewSample) -> Workbook:
        book = Workbook()
        book.active.title = GUIDE
        for name in (JUDGE, COMPARE, EVIDENCE, RESULT, ANSWERS):
            book.create_sheet(name)
        last = FIRST_ROW + len(sample.articles) - 1
        self._guide(book[GUIDE], sample)
        self._judge(book[JUDGE], sample, last)
        self._answers(book[ANSWERS], sample)
        self._compare(book[COMPARE], sample, last)
        evidence_last = self._evidence(book[EVIDENCE], sample)
        self._result(book[RESULT], sample, last, evidence_last)
        return book

    def _guide(self, ws: Worksheet, sample: ReviewSample) -> None:
        articles, issues = len(sample.articles), len(sample.issues)
        self.style.title(
            ws, "AI 답 검증표", "노란 칸만 채우세요. 회색 줄은 예시이며 계산에 넣지 않습니다."
        )
        blocks = [
            (
                "순서",
                [
                    "0. '결과' 시트의 기준(노란 칸)을 확인합니다. 바꾸려면 판정을 "
                    "시작하기 전에 바꾸고, "
                    "시작한 뒤에는 바꾸지 않습니다.",
                    f"1. '{JUDGE}' 시트에서 기사 {articles}건을 AI 답을 보지 않고 판정합니다. "
                    "모두 끝나야 AI 답이 나타납니다.",
                    f"2. '{COMPARE}' 시트에서 AI 요약이 맞는지 판정합니다. "
                    "AI 답을 본 뒤에는 1번 점수를 고치지 않습니다.",
                    f"3. '{EVIDENCE}' 시트에서 AI 설명 {issues}개를 인용한 기사 원문과 대조합니다.",
                    "4. '결과' 시트에서 일치율과 틀린 사례를 확인합니다.",
                ],
            ),
            (
                "기사 판정 기준 (AI에게 준 기준과 같음)",
                [
                    "제목과 'AI가 본 요약'에 적힌 내용만으로 판정합니다. AI는 원문 전체를 읽지 "
                    "않았으므로, 1번에서는 원문 링크를 열지 않습니다.",
                    "거시 관련: 금리, 물가, 성장·고용, 환율, 무역, 지정학, 원자재, "
                    "금융시장 흐름처럼 "
                    "자산 배분에 영향을 줄 수 있으면 '예'입니다. 개별 기업 소식, 생활 정보, 인사, "
                    "행사 안내는 '아니오'이고 점수를 비워 둡니다.",
                    "성장: +2 경기의 뚜렷한 개선, -2 뚜렷한 악화.",
                    "물가: +2 뚜렷한 상승 압력, -2 뚜렷한 하락 압력.",
                    "위험: +2 뚜렷한 위험 선호(주식에 긍정적), -2 뚜렷한 위험 회피. "
                    "비중 계산에는 쓰지 않는 참고 점수입니다.",
                    "+1과 -1은 약한 신호, 0은 내용이 약하거나 애매할 때 씁니다.",
                ],
            ),
            (
                "표본을 뽑은 방법",
                [
                    f"대상 기록: {', '.join(sample.days)}. 고정된 시드로 "
                    "무작위로 뽑았고 순서를 섞었습니다.",
                    "하루에 성장·물가 점수가 있는 기사 2건, 위험 점수만 있는 "
                    "기사 1건, 모두 0점인 기사 "
                    "1건, AI가 제외한 기사 2건을 뽑았습니다. 점수가 대부분 0이라 무작위로만 뽑으면 "
                    "일치율이 실제보다 높아 보이기 때문입니다.",
                    "기사는 쓸 만한 요약이 있는 것 중에서만 뽑았습니다. 처음 4일에는 "
                    "요약 없이 제목만 보고 "
                    "채점한 기사도 있었지만, 2026-12-02 실행부터는 "
                    "요약이 있는 기사만 AI에 보냅니다.",
                    "주요 이슈는 하루에 2개씩 무작위로 뽑았습니다. 이슈가 인용한 기사에는 "
                    "요약이 없는 "
                    "것도 있습니다. 이 시트에서는 원문을 열어 확인하므로 그대로 두었습니다.",
                ],
            ),
            (
                "보고서에 밝힐 한계",
                [
                    "처음 4일에 제목만 보고 채점한 기사는 이 표본에 없습니다. "
                    "보고서에 이 점도 밝히세요.",
                    "종류별로 정해진 수를 뽑았으므로 전체 기사의 정확도로 말할 수 없습니다. "
                    f"'기사 {articles}건 표본에서의 일치율'이라고 쓰세요.",
                    "사람의 판정도 정답은 아닙니다. 팀원이 있으면 파일을 복사해 "
                    "따로 판정한 뒤 비교하세요.",
                    "매일 실행(Opus)의 답을 확인하는 표입니다. 라이브 데모(Sonnet)의 정확도를 "
                    "보여주지는 않습니다.",
                    "기사 제목과 요약이 들어 있으므로 이 파일을 GitHub에 올리지 마세요.",
                    f"숨긴 '{ANSWERS}' 시트는 판정이 끝날 때까지 열지 마세요.",
                ],
            ),
        ]
        ws.column_dimensions["A"].width = 118
        row = 4
        for heading, items in blocks:
            ws.cell(row, 1, heading).font = Font(name=FONT, size=12, bold=True)
            row += 1
            for item in items:
                cell = ws.cell(row, 1, item)
                cell.font = Font(name=FONT, size=10)
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                ws.row_dimensions[row].height = 17 * self.style.lines(item, 112)
                row += 1
            row += 1
        self.style.page(ws)

    def _judge(self, ws: Worksheet, sample: ReviewSample, last: int) -> None:
        style = self.style
        style.title(
            ws,
            "1. 기사 판정",
            "제목과 요약만 보고 노란 칸을 채우세요. '아니오'면 점수를 비워 둡니다.",
        )
        names = [
            "번호", "날짜", "출처", "제목", "AI가 본 요약", "원문",
            "거시 관련", "성장", "물가", "위험", "메모", "상태",
        ]  # fmt: skip
        widths = [6, 12, 18, 46, 62, 11, 11, 8, 8, 8, 26, 10]
        style.header(ws, names, widths)
        example = [
            "예시", "", "가상 언론", "국제유가 급등에 수입물가 상승 압력",
            "(지어낸 예시입니다)", "",
            "예", 0, 2, -1, "유가 급등은 뚜렷한 물가 상승 압력", "예시",
        ]  # fmt: skip
        self._example(ws, example)
        for row, item in enumerate(sample.articles, FIRST_ROW):
            article = item.article
            summary = article.summary or "(요약 없음)"
            style.put(ws.cell(row, 1), row - FIRST_ROW + 1, center=True)
            style.put(ws.cell(row, 2), article.day, center=True)
            style.text(ws.cell(row, 3), article.source)
            style.text(ws.cell(row, 4), article.title)
            style.text(ws.cell(row, 5), summary)
            style.link(ws.cell(row, 6), article.link)
            for column in range(7, 12):
                style.entry(ws.cell(row, column))
            status = (
                f'=IF(G{row}="아니오",IF(COUNTA(H{row}:J{row})=0,"완료","점수 지우기"),'
                f'IF(AND(G{row}="예",COUNT(H{row}:J{row})=3),"완료","미완료"))'
            )
            style.put(ws.cell(row, 12), status, center=True)
            count = max(style.lines(article.title, 46), style.lines(summary, 62))
            ws.row_dimensions[row].height = 8 + 16 * max(2, count)
        style.put(ws["K2"], "완료한 기사", center=True)
        style.put(ws["L2"], f'=COUNTIF(L{FIRST_ROW}:L{last},"완료")', center=True)
        style.choices(ws, f"G{FIRST_ROW}:G{last}", ["예", "아니오"])
        style.choices(ws, f"H{FIRST_ROW}:J{last}", ["-2", "-1", "0", "1", "2"])
        style.flag(ws, f"L{FIRST_ROW}:L{last}", bad="점수 지우기", good="완료")
        style.page(ws, freeze=f"E{FIRST_ROW}")

    def _answers(self, ws: Worksheet, sample: ReviewSample) -> None:
        """행 번호를 판정 시트와 맞춰 둔다."""
        style = self.style
        style.title(ws, "AI 원본 답", "Macro-ETF 일일 기록에서 그대로 가져왔습니다. 고치지 마세요.")
        names = ["번호", "거시 관련", "성장", "물가", "위험", "AI 요약", "표본 종류"]
        style.header(ws, names, [6, 11, 8, 8, 8, 62, 22])
        for row, item in enumerate(sample.articles, FIRST_ROW):
            answer = item.answer
            style.put(ws.cell(row, 1), row - FIRST_ROW + 1, center=True)
            style.put(ws.cell(row, 2), "예" if answer.relevant else "아니오", center=True)
            for column, value in enumerate((answer.growth, answer.inflation, answer.risk), 3):
                style.put(ws.cell(row, column), value, center=True)
            style.text(ws.cell(row, 6), answer.summary)
            style.put(ws.cell(row, 7), item.stratum)
        ws.sheet_state = "hidden"

    def _compare(self, ws: Worksheet, sample: ReviewSample, last: int) -> None:
        style = self.style
        style.title(ws, "2. AI 답과 비교", "")
        style.put(ws["A2"], "AI 답", center=True)
        gate = f"'{JUDGE}'!$L$2={len(sample.articles)}"
        style.put(ws["B2"], f'=IF({gate},"{OPEN}","{LOCKED}")', center=True)
        names = ["번호", "제목", "내 판정", "AI 판정", "관련 비교"]
        widths = [8, 46, 10, 13, 10]
        for axis in AXES:
            names += [f"내 {axis.name}", f"AI {axis.name}", f"{axis.name} 비교"]
            widths += [9, 9, 12]
        style.header(ws, [*names, "AI 요약", "요약 판정", "틀린 점 메모"], [*widths, 50, 12, 30])
        self._example(
            ws,
            ["예시", "국제유가 급등에 수입물가 상승 압력", "예", "예", SAME, 0, 0, SAME,
             2, 1, SAME_DIRECTION, -1, 0, DIFFERENT, "유가 급등으로 수입물가가 올랐다.",
             "일부 틀림", "기사는 '상승 압력'이라고만 함"],
        )  # fmt: skip
        is_open = f'$B$2="{OPEN}"'
        for row, item in enumerate(sample.articles, FIRST_ROW):
            both = f'AND({is_open},$C{row}="예",$D{row}="예")'
            ai_yes = f"AND({is_open},'{ANSWERS}'!B{row}=\"예\")"
            style.put(ws.cell(row, 1), row - FIRST_ROW + 1, center=True)
            style.text(ws.cell(row, 2), item.article.title)
            formulas = {
                "C": f"=IF('{JUDGE}'!G{row}=\"\",\"\",'{JUDGE}'!G{row})",
                "D": f"=IF({is_open},'{ANSWERS}'!B{row},\"{LOCKED}\")",
                "E": f'=IF({is_open},IF(C{row}=D{row},"{SAME}","{DIFFERENT}"),"")',
                "O": f"=IF({ai_yes},'{ANSWERS}'!F{row},\"\")",
            }
            for axis in AXES:
                mine = f"'{JUDGE}'!{axis.judge}{row}"
                a, b = f"{axis.mine}{row}", f"{axis.ai}{row}"
                formulas[axis.mine] = f'=IF({mine}="","",{mine})'
                formulas[axis.ai] = f"=IF({ai_yes},'{ANSWERS}'!{axis.answer}{row},\"\")"
                formulas[axis.match] = (
                    f'=IF({both},IF({a}={b},"{SAME}",'
                    f'IF(SIGN({a})=SIGN({b}),"{SAME_DIRECTION}","{DIFFERENT}")),"")'
                )
            for column, formula in formulas.items():
                style.put(ws[f"{column}{row}"], formula, center=column != "O")
            style.entry(ws[f"P{row}"])
            style.entry(ws[f"Q{row}"])
            count = max(style.lines(item.article.title, 46), style.lines(item.answer.summary, 50))
            ws.row_dimensions[row].height = 8 + 16 * max(2, count)
        style.choices(ws, f"P{FIRST_ROW}:P{last}", ["맞음", "일부 틀림", "틀림", "확인 불가"])
        for column in ("E", *(axis.match for axis in AXES)):
            style.flag(ws, f"{column}{FIRST_ROW}:{column}{last}", bad=DIFFERENT, good=SAME)
        style.page(ws, freeze=f"C{FIRST_ROW}")

    def _evidence(self, ws: Worksheet, sample: ReviewSample) -> int:
        style = self.style
        style.title(
            ws,
            "3. AI 설명과 출처 대조",
            "원문을 열어 확인하세요. 기사마다 '인용이 맞나'를, 이슈마다 '설명의 근거'를 채웁니다.",
        )
        names = [
            "이슈", "날짜", "이슈 제목", "AI 설명", "인용한 기사", "AI가 본 요약", "원문",
            "인용이 맞나", "설명의 근거", "근거에 없거나 틀린 내용",
        ]  # fmt: skip
        widths = [6, 12, 26, 58, 42, 48, 11, 13, 13, 34]
        style.header(ws, names, widths)
        example = [
            "예시", "", "유가 급등", "유가가 9% 올라 물가가 오를 수 있습니다.",
            "국제유가 9% 급등", "(지어낸 예시입니다)", "", "예", "모두 있음", "",
        ]  # fmt: skip
        self._example(ws, example)
        row = FIRST_ROW
        for number, issue in enumerate(sample.issues, 1):
            size = max(1, len(issue.citations))
            needed = 8 + 16 * max(style.lines(issue.explanation, 58), style.lines(issue.title, 26))
            for offset in range(size):
                current = row + offset
                for column in range(1, 11):
                    style.body(ws.cell(current, column), center=column in (1, 2, 8, 9))
                height = needed / size
                if issue.citations:
                    article = issue.citations[offset]
                    height = max(height, self._citation(ws, current, article))
                ws.row_dimensions[current].height = height
            style.put(ws.cell(row, 1), number, center=True)
            style.put(ws.cell(row, 2), issue.day, center=True)
            style.text(ws.cell(row, 3), issue.title)
            style.text(ws.cell(row, 4), issue.explanation)
            if not issue.citations:
                style.put(ws.cell(row, 5), "인용한 기사가 없습니다")
            style.entry(ws.cell(row, 9))
            style.entry(ws.cell(row, 10))
            style.choices(ws, f"I{row}", ["모두 있음", "일부만 있음", "없음", "확인 불가"])
            if size > 1:
                for column in "ABCDIJ":
                    ws.merge_cells(f"{column}{row}:{column}{row + size - 1}")
            row += size
        last = row - 1
        style.choices(ws, f"H{FIRST_ROW}:H{last}", ["예", "아니오", "확인 불가"])
        style.page(ws, freeze=f"A{FIRST_ROW}")
        return last

    def _citation(self, ws: Worksheet, row: int, article: SourceArticle) -> float:
        """인용 기사 한 줄을 쓰고 필요한 줄 높이를 돌려준다."""
        style = self.style
        title = f"{article.title} ({article.source})"
        summary = article.summary or "(요약 없음: 원문으로 확인하세요)"
        style.text(ws.cell(row, 5), title)
        style.text(ws.cell(row, 6), summary)
        style.link(ws.cell(row, 7), article.link)
        style.entry(ws.cell(row, 8))
        return 8 + 16 * max(style.lines(title, 42), style.lines(summary, 48))

    def _result(self, ws: Worksheet, sample: ReviewSample, last: int, evidence_last: int) -> None:
        style = self.style
        style.title(
            ws,
            "검증 결과",
            "숫자는 자동으로 계산됩니다. 노란 칸의 기준은 판정을 시작하기 전에만 바꾸세요.",
        )
        names = ["확인한 것", "일치", "비교한 수", "일치율", "기준", "판정", "설명"]
        style.header(ws, names, [34, 10, 12, 12, 10, 14, 96])

        def span(sheet: str, column: str, end: int = last) -> str:
            return f"'{sheet}'!${column}${FIRST_ROW}:${column}${end}"

        def count(cells: str, *words: str) -> str:
            return "+".join(f'COUNTIF({cells},"{word}")' for word in words)

        articles, issues = len(sample.articles), len(sample.issues)
        scored = sum(item.answer.relevant for item in sample.articles)
        citations = sum(len(issue.citations) for issue in sample.issues)
        judged = f"'{JUDGE}'!$L$2={articles}"
        summary = span(COMPARE, "P")
        cited = span(EVIDENCE, "H", evidence_last)
        grounds = span(EVIDENCE, "I", evidence_last)
        summary_all = count(summary, "맞음", "일부 틀림", "틀림", "확인 불가")
        cited_all = count(cited, "예", "아니오", "확인 불가")
        grounds_all = count(grounds, "모두 있음", "일부만 있음", "없음", "확인 불가")

        # (이름, 맞은 수, 비교한 수, 모두 채웠는지, 설명)
        rows = [
            (
                "거시 관련 여부",
                count(span(COMPARE, "E"), SAME),
                count(span(COMPARE, "E"), SAME, DIFFERENT),
                judged,
                "나와 AI의 '예/아니오'가 같은 비율입니다.",
            )
        ]
        for axis in AXES:
            cells = span(COMPARE, axis.match)
            tail = " 비중 계산에는 쓰지 않는 참고 점수입니다." if axis.name == "위험" else ""
            rows.append(
                (
                    f"{axis.name} 방향",
                    count(cells, SAME, SAME_DIRECTION),
                    count(cells, SAME, SAME_DIRECTION, DIFFERENT),
                    judged,
                    f"둘 다 관련 있다고 본 기사에서 +, 0, - 방향이 같은 비율입니다.{tail}",
                )
            )
        rows += [
            (
                "AI 요약이 맞음",
                count(summary, "맞음"),
                count(summary, "맞음", "일부 틀림", "틀림"),
                f"{summary_all}={scored}",
                f"AI가 요약한 {scored}건 중 '확인 불가'는 뺍니다.",
            ),
            (
                "인용이 맞음",
                count(cited, "예"),
                count(cited, "예", "아니오"),
                f"{cited_all}={citations}",
                f"인용 {citations}건 중 설명과 관련 있는 기사의 비율입니다. '확인 불가'는 뺍니다.",
            ),
            (
                "설명의 근거가 모두 있음",
                count(grounds, "모두 있음"),
                count(grounds, "모두 있음", "일부만 있음", "없음"),
                f"{grounds_all}={issues}",
                f"이슈 {issues}개 중 설명이 모두 원문에 있는 비율입니다. '확인 불가'는 뺍니다.",
            ),
        ]
        row = EXAMPLE_ROW  # 결과 시트에는 예시 줄이 없다
        for name, good, total, done, note in rows:
            style.put(ws.cell(row, 1), name)
            style.put(ws.cell(row, 2), f"={good}", center=True)
            style.put(ws.cell(row, 3), f"={total}", center=True)
            ratio = style.put(ws.cell(row, 4), f'=IF(C{row}=0,"-",B{row}/C{row})', center=True)
            target = style.entry(ws.cell(row, 5))
            target.value = DEFAULT_TARGET
            ratio.number_format = target.number_format = "0%"
            verdict = (
                f'=IF({done},IF(C{row}=0,"비교 불가",'
                f'IF(D{row}>=E{row},"기준 충족","기준 미달")),"진행 중")'
            )
            style.put(ws.cell(row, 6), verdict, center=True)
            style.put(ws.cell(row, 7), note)
            ws.row_dimensions[row].height = 22
            row += 1
        style.flag(ws, f"F{EXAMPLE_ROW}:F{row - 1}", bad="기준 미달", good="기준 충족")
        note = ws.cell(
            row,
            1,
            "기준 80%는 공식 기준이 아니라 이 표를 만들면서 정한 제안값입니다. "
            "기준 미달도 그대로 보고하세요.",
        )
        note.font = Font(name=FONT, size=10, color="4B5563")

        row += 2
        ws.cell(row, 1, "점수를 더 자세히 비교").font = Font(name=FONT, size=12, bold=True)
        row += 1
        style.header(
            ws,
            [
                "점수",
                "점수까지 일치",
                "비교한 수",
                "점수 일치율",
                "내가 0점 준 수",
                "모두 0점일 때",
                "설명",
            ],
            [34, 10, 12, 12, 10, 14, 96],
            row=row,
        )
        mine_yes = f'({span(COMPARE, "C")}="예")*({span(COMPARE, "D")}="예")'
        for axis in AXES:
            row += 1
            cells = span(COMPARE, axis.match)
            style.put(ws.cell(row, 1), axis.name)
            style.put(ws.cell(row, 2), f"={count(cells, SAME)}", center=True)
            total = count(cells, SAME, SAME_DIRECTION, DIFFERENT)
            style.put(ws.cell(row, 3), f"={total}", center=True)
            exact = style.put(ws.cell(row, 4), f'=IF(C{row}=0,"-",B{row}/C{row})', center=True)
            zeros = f"=SUMPRODUCT({mine_yes}*({span(COMPARE, axis.mine)}=0))"
            style.put(ws.cell(row, 5), zeros, center=True)
            base = style.put(ws.cell(row, 6), f'=IF(C{row}=0,"-",E{row}/C{row})', center=True)
            exact.number_format = base.number_format = "0%"
            style.put(
                ws.cell(row, 7),
                "'점수 일치율'이 AI가 모두 0점이라고 답했을 때의 일치율보다 높은지 비교하세요.",
            )
            ws.row_dimensions[row].height = 22

        row += 2
        ws.cell(row, 1, "거시 관련 여부가 다른 기사").font = Font(name=FONT, size=12, bold=True)
        relevant = [span(COMPARE, "C"), span(COMPARE, "D")]
        for label, mine, ai in (
            ("AI가 놓침 (나: 예, AI: 아니오)", "예", "아니오"),
            ("AI가 잘못 넣음 (나: 아니오, AI: 예)", "아니오", "예"),
        ):
            row += 1
            style.put(ws.cell(row, 1), label)
            formula = f'=COUNTIFS({relevant[0]},"{mine}",{relevant[1]},"{ai}")'
            style.put(ws.cell(row, 2), formula, center=True)
            ws.row_dimensions[row].height = 22
        style.page(ws)

    def _example(self, ws: Worksheet, values: list) -> None:
        for column, value in enumerate(values, 1):
            cell = self.style.put(ws.cell(EXAMPLE_ROW, column), value, center=column > 6)
            cell.fill = EXAMPLE
        ws.row_dimensions[EXAMPLE_ROW].height = 40
