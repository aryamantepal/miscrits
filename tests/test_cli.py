import pytest

from screenbridge import cli
from screenbridge.targets.miscrits import agent


@pytest.mark.parametrize("args, battles", [([], 3), (["--minutes", "120"], 0), (["--minutes", "5", "--battles", "2"], 2)])
def test_minutes_alone_means_no_battle_limit(monkeypatch, tmp_path, args, battles):
    seen = {}
    monkeypatch.setattr(agent, "play", lambda bridge, config: seen.setdefault("config", config) and {})
    cli.main(["play", "--state", "none", "--run-dir", str(tmp_path), *args])
    assert seen["config"].battles == battles
