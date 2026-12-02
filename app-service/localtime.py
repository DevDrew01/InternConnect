"""Philippine calendar dates. The database keeps UTC; people read the calendar of Manila (UTC+8, no daylight saving)."""
from datetime import datetime, timedelta, timezone

MANILA = timedelta(hours=8)


def local_date(value):
    """The Philippine calendar date of a stored UTC datetime."""
    return (value + MANILA).date()


def today():
    """Today's date in the Philippines, whatever the server's own clock zone is."""
    return local_date(datetime.now(timezone.utc).replace(tzinfo=None))
