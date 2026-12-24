"""Read a named time zone on a machine that may have no zone database.

Python takes zones from the operating system, and Windows ships none: there
`ZoneInfo("America/Los_Angeles")` raises unless the `tzdata` package is
installed, and a hook runs with whatever Python the machine has.
"""
import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def zone_or_latest(name):
    """The zone `name`, or UTC-12 when this machine cannot look it up.

    UTC-12 is the latest instant a wall-clock time can mean anywhere, so a
    guard asking "has this time passed?" errs towards "not yet". A guard that
    stops a session for want of a pending wake then stays quiet on a wake it
    cannot place, rather than stopping one that has a wake.
    """
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return datetime.timezone(datetime.timedelta(hours=-12))
