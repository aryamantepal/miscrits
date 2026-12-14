import subprocess

import pytest
from PIL import Image

from screenbridge import capture as capture_mod
from screenbridge.errors import BridgeError

NOT_READY = "could not create image from window"


@pytest.fixture
def fake_screencapture(monkeypatch):
    """Replace screencapture with a script of results; record each call."""
    calls: list[list[str]] = []
    results: list[tuple[int, str]] = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        code, stderr = results.pop(0) if results else (0, "")
        if code == 0:
            Image.new("RGB", (4, 2)).save(cmd[-1])
        return subprocess.CompletedProcess(cmd, code, stdout="", stderr=stderr)

    clock = [0.0]
    monkeypatch.setattr(capture_mod.subprocess, "run", run)
    monkeypatch.setattr(capture_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(capture_mod.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    return calls, results


def test_retries_until_the_window_is_readable(fake_screencapture, tmp_path):
    calls, results = fake_screencapture
    results += [(1, NOT_READY), (1, NOT_READY)]
    capture_mod._screencapture(42, tmp_path / "raw.png")
    assert len(calls) == 3
    assert (tmp_path / "raw.png").exists()


def test_other_failures_are_not_retried(fake_screencapture, tmp_path):
    calls, results = fake_screencapture
    results += [(1, "invalid window id")]
    with pytest.raises(BridgeError, match="invalid window id"):
        capture_mod._screencapture(42, tmp_path / "raw.png")
    assert len(calls) == 1


def test_gives_up_after_the_deadline(fake_screencapture, tmp_path):
    calls, results = fake_screencapture
    results += [(1, NOT_READY)] * 100
    with pytest.raises(BridgeError, match="Space that is not showing"):
        capture_mod._screencapture(42, tmp_path / "raw.png")
    expected = int(capture_mod.NOT_READY_RETRY_S / capture_mod.NOT_READY_INTERVAL_S) + 1
    assert len(calls) == expected


def test_a_hung_screencapture_is_a_bridge_error(monkeypatch, tmp_path):
    def hang(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(capture_mod.subprocess, "run", hang)
    with pytest.raises(BridgeError, match="did not finish within 15s"):
        capture_mod._screencapture(42, tmp_path / "raw.png")
