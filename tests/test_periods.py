"""Monthly partition helpers and retention window arithmetic."""
from datetime import datetime, timezone

import pytest

from app.services import periods, retention_policy


def test_month_bounds():
    start, end = periods.month_bounds(2025, 12)
    assert start == datetime(2025, 12, 1, tzinfo=timezone.utc)
    assert end == datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_partition_name():
    assert periods.partition_name(2025, 3) == "audit_log_202503"


def test_partition_name_rejects_non_canonical_shape():
    """The name is interpolated into DDL identifiers, so shape is enforced."""
    import pytest

    for bad_year in (-1, 1000000000, -1000000):
        with pytest.raises(ValueError):
            periods.partition_name(bad_year, 3)
    # A non-int corrupts the %04d formatting and breaks the shape check too.
    with pytest.raises((ValueError, TypeError)):
        periods.partition_name("2025", 3)


def test_partition_name_is_canonical_for_valid_input():
    for year, month in ((2024, 11), (2026, 12), (1999, 1)):
        name = periods.partition_name(year, month)
        assert name == "audit_log_%04d%02d" % (year, month)
        assert len(name) == len("audit_log_") + 6


def test_month_key_roundtrip():
    value = datetime(2024, 7, 15, tzinfo=timezone.utc)
    assert periods.month_key(value) == "2024-07"
    assert periods.parse_month_key("2024-07") == (2024, 7)


def test_cutoff_month_simple():
    now = datetime(2026, 6, 15, tzinfo=timezone.utc)
    assert retention_policy.cutoff_month(now, 18) == (2024, 12)


def test_cutoff_month_year_rollover():
    now = datetime(2026, 3, 1, tzinfo=timezone.utc)
    assert retention_policy.cutoff_month(now, 18) == (2024, 9)


def test_is_archivable_before_cutoff():
    now = datetime(2026, 6, 15, tzinfo=timezone.utc)
    assert retention_policy.is_archivable("2024-11", now, 18) is True
    assert retention_policy.is_archivable("2024-12", now, 18) is False


def test_months_between():
    assert retention_policy.months_between("2024-11", "2025-02") == [
        "2024-11", "2024-12", "2025-01"
    ]


def test_retention_months_must_be_positive():
    with pytest.raises(ValueError):
        retention_policy.cutoff_month(datetime(2026, 1, 1, tzinfo=timezone.utc), 0)
