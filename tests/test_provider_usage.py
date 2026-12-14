from datetime import date

import pytest

from renamerr.database import Database
from renamerr.transport import QuotaExceeded
from renamerr.providers.usage import DailyUsageCounter


def test_daily_usage_counter_enforces_limit_and_resets_by_utc_date(tmp_path):
    database = Database(tmp_path / "usage.sqlite3")
    first_day = DailyUsageCounter(
        "Hardcover", daily_limit=2, database=database, today=date(2026, 12, 13)
    )
    assert first_day.remaining_today() == 2
    assert first_day.consume() == 1
    assert first_day.consume() == 2
    assert first_day.remaining_today() == 0
    with pytest.raises(QuotaExceeded):
        first_day.consume()

    next_day = DailyUsageCounter(
        "Hardcover", daily_limit=2, database=database, today=date(2026, 12, 14)
    )
    assert next_day.remaining_today() == 2
    assert next_day.consume() == 1


def test_usage_counter_rejects_invalid_limit(tmp_path):
    with pytest.raises(ValueError):
        DailyUsageCounter("Hardcover", daily_limit=0, database=Database(tmp_path / "db.sqlite3"))
