import subprocess

import pytest

from src import intro
from src.bios_intro import _DiscWait


def test_never_answers_before_the_minimum():
    wait = _DiscWait(4.8, lambda: True, 60)

    assert not wait.over(4.7)
    assert wait.over(4.8)


def test_waits_for_the_system_and_asks_only_now_and_then():
    asked = []
    wait = _DiscWait(1.0, lambda: asked.append(1) or len(asked) == 3, 60)

    answered = next(t / 100 for t in range(1000) if wait.over(t / 100))

    assert answered == pytest.approx(2.0, abs=0.03)
    assert len(asked) == 3


def test_gives_up_on_a_system_that_never_gets_ready():
    wait = _DiscWait(1.0, lambda: False, 60)

    assert not wait.over(59.9)
    assert wait.over(60)


@pytest.mark.parametrize("state, ready", [("starting", False), ("running", True), ("degraded", True), ("", True)])
def test_system_is_ready_once_systemd_leaves_starting(monkeypatch, state, ready):
    monkeypatch.setattr(intro.os.path, "exists", lambda p: True)
    monkeypatch.setattr(intro.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=state + "\n"))

    assert intro.system_ready() is ready


def test_a_stuck_systemctl_does_not_hold_the_menu(monkeypatch):
    def stuck(*a, **k):
        raise subprocess.TimeoutExpired("systemctl", 2)

    monkeypatch.setattr(intro.os.path, "exists", lambda p: True)
    monkeypatch.setattr(intro.subprocess, "run", stuck)

    assert intro.system_ready() is True
