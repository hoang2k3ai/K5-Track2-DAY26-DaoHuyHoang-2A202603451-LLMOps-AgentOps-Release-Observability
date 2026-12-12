"""(Bonus B1) Test riêng cho sticky canary router.

Mục tiêu: chứng minh cohort được gán MỘT LẦN cho mỗi session, không bốc thăm lại
khi tỉ lệ canary thay đổi hay khi canary bị abort.
"""

import pytest

from lab.canary import StickyRouter


def _session_with_bucket(router: StickyRouter, low: int, high: int) -> str:
    """Tìm session_id có bucket nằm trong [low, high) để kiểm soát kết quả gán."""
    for i in range(10_000):
        sid = f"session-{i}"
        if low <= router.bucket(sid) < high:
            return sid
    raise AssertionError("Không tìm được session_id phù hợp")


def test_cohort_is_sticky_when_canary_percent_increases():
    router = StickyRouter()
    router.set_percent(5)

    # Bucket >= 5 -> lượt đầu là stable; nếu mỗi lượt bốc thăm lại thì ở 100% sẽ thành canary.
    sid = _session_with_bucket(router, 5, 100)
    assert router.assign(sid) == "stable"

    router.set_percent(100)
    assert router.assign(sid) == "stable"
    assert router.assign(sid) == "stable"


def test_abort_drains_open_canary_sessions_and_new_sessions_go_stable():
    router = StickyRouter()
    router.set_percent(100)
    assert router.assign("ticket-a") == "canary"
    assert router.assign("ticket-b") == "canary"

    assert router.abort() == ["ticket-a", "ticket-b"]
    assert router.canary_percent == 0 and router.aborted is True

    # Session đang mở giữ nguyên cohort để drain có kiểm soát...
    assert router.assign("ticket-a") == "canary"
    # ...còn session mới luôn đi stable, kể cả khi tỉ lệ được đặt lại > 0.
    router.set_percent(100)
    assert router.assign("ticket-new") == "stable"


def test_end_session_releases_assignment_for_a_new_ticket():
    router = StickyRouter()
    router.set_percent(100)
    assert router.assign("ticket-x") == "canary"
    router.end_session("ticket-x")
    # Sau khi ticket đóng, assignment cũ bị giải phóng (session mới có thể được gán lại).
    assert "ticket-x" not in router.assignments


def test_invalid_percent_is_rejected():
    router = StickyRouter()
    with pytest.raises(ValueError):
        router.set_percent(101)
    with pytest.raises(ValueError):
        router.set_percent(-1)
