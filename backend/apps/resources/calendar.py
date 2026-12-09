from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

LOCAL_TIMEZONE = ZoneInfo("Africa/Douala")
BOOKING_HORIZON_DAYS = 30
MINIMUM_BOOKING_LEAD = timedelta(minutes=5)


def local_date(instant):
    return instant.astimezone(LOCAL_TIMEZONE).date()


def local_hour(day, hour=0):
    return datetime.combine(day, time.min, tzinfo=LOCAL_TIMEZONE) + timedelta(hours=hour)
