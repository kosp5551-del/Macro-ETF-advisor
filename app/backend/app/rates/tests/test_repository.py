from datetime import date

from app.rates.catalog import SERIES_BY_ID, Point
from app.rates.repository import RatesRepository

JP = SERIES_BY_ID["JP_GOV_10Y"]


def test_save_accepts_points_earlier_than_since_without_duplicates():
    """FRED 월별 지표는 시작일이 속한 달의 1일 값을 함께 준다 (실제 응답, 2026-11-26).

    증분 갱신 시작일(9/21)보다 이른 9/1 값이 이미 저장돼 있어도 중복 저장 오류가 나면 안 된다.
    """
    repo = RatesRepository()
    repo.save(
        JP, [Point(date(2026, 9, 1), 3.05), Point(date(2026, 10, 1), 2.755)], date(2021, 1, 1)
    )

    added = repo.save(
        JP,
        [
            Point(date(2026, 9, 1), 3.06),
            Point(date(2026, 10, 1), 2.755),
            Point(date(2026, 11, 1), 2.8),
        ],
        since=date(2026, 9, 21),
    )
    assert added == 1
    stored = repo.load({"JP_GOV_10Y"}, None)["JP_GOV_10Y"]
    assert stored == [
        Point(date(2026, 9, 1), 3.06),  # 정정 반영
        Point(date(2026, 10, 1), 2.755),
        Point(date(2026, 11, 1), 2.8),
    ]
    assert repo.states()["JP_GOV_10Y"].last_error is None
