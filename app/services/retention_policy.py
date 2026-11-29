"""Retention window arithmetic."""
from datetime import datetime, timezone


def _month_index(year: int, month: int) -> int:
    return year * 12 + (month - 1)


def cutoff_month(now: datetime, retention_months: int):
    """Return the first month that is still inside the retention window."""
    if retention_months < 1:
        raise ValueError("retention months must be positive")
    index = _month_index(now.year, now.month) - retention_months
    return index // 12, index % 12 + 1


def is_archivable(month: str, now: datetime, retention_months: int) -> bool:
    year, mon = (int(part) for part in month.split("-"))
    cy, cm = cutoff_month(now, retention_months)
    return _month_index(year, mon) < _month_index(cy, cm)


def months_between(start_month: str, end_month: str) -> list[str]:
    sy, sm = (int(part) for part in start_month.split("-"))
    ey, em = (int(part) for part in end_month.split("-"))
    out = []
    index = _month_index(sy, sm)
    stop = _month_index(ey, em)
    while index < stop:
        out.append("%04d-%02d" % (index // 12, index % 12 + 1))
        index += 1
    return out


def utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)
