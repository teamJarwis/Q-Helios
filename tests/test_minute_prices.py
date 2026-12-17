from datetime import datetime, timezone

from app.data_sources.minute_prices import minute_before, plan

UTC = timezone.utc


def epoch(*args):
    return int(datetime(*args, tzinfo=UTC).timestamp())


def test_minute_before_is_the_candle_finished_by_then():
    assert minute_before(datetime(2026, 11, 27, 17, 45, 0, 862091, tzinfo=UTC)) == epoch(2026, 11, 27, 17, 44)
    assert minute_before(datetime(2026, 11, 27, 17, 45, tzinfo=UTC)) == epoch(2026, 11, 27, 17, 44)


def test_plan_groups_missing_minutes_by_coin_and_day():
    a, b, c = epoch(2026, 11, 1, 9, 0), epoch(2026, 11, 1, 23, 59), epoch(2026, 11, 2, 0, 5)
    groups = plan({"BTC": {a, b, c}, "ETH": {a}}, stored={"BTC": {b}})
    assert groups == {("BTC", epoch(2026, 11, 1)): [a], ("BTC", epoch(2026, 11, 2)): [c],
                      ("ETH", epoch(2026, 11, 1)): [a]}
    assert plan({"BTC": {a}}, stored={"BTC": {a}}) == {}
