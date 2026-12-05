"""config/news.yaml 읽기: 비운 값, 잘못된 값, 정상 값."""

from app.news.settings import DEFAULT_FEEDS, DEFAULT_SITEMAPS, NewsSettingsLoader
from app.news.tests.support import write_yaml


def test_missing_file_uses_defaults(config_dir):
    s = NewsSettingsLoader().load()
    assert s.sec_user_agent == "" and s.feeds == DEFAULT_FEEDS
    assert (s.daily_pick_macro, s.daily_pick_company) == (30, 30)  # 하루 거시·기업 30개씩
    assert s.start_date == "2026-11-23"
    assert s.dart_markets == ("Y", "K")
    assert s.sitemaps == DEFAULT_SITEMAPS and len(s.sitemaps) == 9


def test_empty_values_mean_not_set(config_dir):
    (config_dir / "news.yaml").write_text(
        'sec_user_agent:\nbriefing_time: ""\nsummary_daily_call_limit:\n', encoding="utf-8"
    )
    s = NewsSettingsLoader().load()
    assert s.sec_user_agent == ""  # "None" 이 되면 SEC 에 User-Agent: None 을 보낸다
    assert s.summary_daily_call_limit == 20
    assert s.briefing_time == "08:00"  # 빈 문자열이면 스케줄 등록이 깨지므로 기본값


def test_values_and_bad_values(config_dir):
    write_yaml(
        config_dir,
        "news",
        {"sec_user_agent": "홍길동 hong@example.com", "summary_daily_call_limit": "x"},
    )
    s = NewsSettingsLoader().load()
    assert s.sec_user_agent == "홍길동 hong@example.com"
    assert s.summary_daily_call_limit == 20  # 잘못된 값은 기본값
