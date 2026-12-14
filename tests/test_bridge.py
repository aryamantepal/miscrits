import pytest

from screenbridge.errors import BridgeError


@pytest.mark.parametrize("call", [
    lambda b: b.key(["space"], interval_ms=-1),
    lambda b: b.drag(0, 0, 10, 10, duration_ms=-5),
    lambda b: b.key(["space"], interval_ms=60_000),
])  # fmt: skip
def test_bad_timings_fail_before_any_input(call, monkeypatch):
    from screenbridge import bridge as bridge_mod

    def no_input(*args, **kwargs):
        raise AssertionError("input would have been sent")

    monkeypatch.setattr(bridge_mod.Bridge, "_prepare", no_input)
    with pytest.raises(BridgeError, match="between 0 and"):
        call(bridge_mod.Bridge("Miscrits"))
