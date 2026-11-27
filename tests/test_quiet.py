from datetime import UTC, datetime

import pytest

from mail_bridge.quiet import in_quiet_hours

# Israel is UTC+2 in winter, so 20:00 UTC is 22:00 local.


@pytest.mark.parametrize(
    ("hh", "mm", "quiet"),
    [(19, 59, False), (20, 0, True), (2, 0, True), (6, 59, True), (7, 0, False), (12, 0, False)],
)
def test_quiet_hours_in_local_time(hh, mm, quiet):
    now = datetime(2026, 11, 27, hh, mm, tzinfo=UTC)
    assert in_quiet_hours(now, tz="Asia/Jerusalem") is quiet


def test_naive_time_refused():
    with pytest.raises(ValueError):
        in_quiet_hours(datetime(2026, 11, 27, 12, 0), tz="Asia/Jerusalem")
