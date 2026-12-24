import pygame
import pytest
from src import menu
from src.menu import _cursor_position


def test_cursor_position_sits_below_text_baseline():
    x, y = _cursor_position(splash_x=210, splash_w=500, text_y=340, text_h=60, cursor_h=50)

    assert y > 340 + 60 - 50
    assert y < 340 + 60 + 50


def test_cursor_position_sits_at_splash_center_x():
    x, y = _cursor_position(splash_x=210, splash_w=500, text_y=340, text_h=60, cursor_h=50)

    assert x == 210 + 500 // 2


def test_cursor_position_ignores_text_height_horizontally():
    x_short, _ = _cursor_position(splash_x=210, splash_w=500, text_y=340, text_h=40, cursor_h=50)
    x_tall, _ = _cursor_position(splash_x=210, splash_w=500, text_y=340, text_h=80, cursor_h=50)

    assert x_short == x_tall


def test_cursor_position_follows_splash_width():
    x_narrow, _ = _cursor_position(splash_x=210, splash_w=200, text_y=340, text_h=60, cursor_h=50)
    x_wide, _ = _cursor_position(splash_x=210, splash_w=800, text_y=340, text_h=60, cursor_h=50)

    assert x_wide > x_narrow


def test_journal_tag_is_lowercase_slug_of_app_name():
    assert menu._journal_tag("Duckstation") == "duckstation"
    assert menu._journal_tag("PPSSPP") == "ppsspp"
    assert menu._journal_tag("Mega Drive (Genesis)") == "mega-drive-genesis"


def test_launch_argv_wraps_command_in_systemd_cat_with_app_tag():
    argv = menu._launch_argv("PPSSPP", "cage ~/emulators/ppsspp/PPSSPPSDL")
    assert argv == ["systemd-cat", "-t", "ppsspp", "--", "sh", "-c", "cage ~/emulators/ppsspp/PPSSPPSDL"]


def test_launch_reopens_controllers_after_the_event_queue_is_cleared(monkeypatch):
    # O aviso de um controle trocado durante o app se perde na volta: sem
    # reabrir, o menu fica sem nenhum controle.
    calls = []
    monkeypatch.setattr(menu, "IS_PI", False)
    monkeypatch.setattr(menu.subprocess, "run",
                        lambda *a, **k: menu.subprocess.CompletedProcess(a, 0))
    monkeypatch.setattr(menu.pygame.display, "quit", lambda: None)
    monkeypatch.setattr(menu.pygame.display, "init", lambda: None)
    monkeypatch.setattr(menu.pygame.display, "set_mode", lambda *a, **k: None)
    monkeypatch.setattr(menu.pygame.mouse, "set_visible", lambda v: None)
    monkeypatch.setattr(menu.pygame.event, "clear", lambda: calls.append("clear"))
    monkeypatch.setattr(menu.controller, "reopen", lambda: calls.append("reopen"), raising=False)

    menu._launch("Stats", "true")

    assert calls == ["clear", "reopen"]


def test_waits_for_the_screen_an_app_still_holds(monkeypatch):
    answers = [pygame.error("kmsdrm not available")] * 2 + ["display"]

    def open_display(*args):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(menu, "open_display", open_display)
    monkeypatch.setattr(menu.time, "sleep", lambda s: None)

    assert menu._reopen_display() == "display"


def test_gives_up_on_a_screen_that_never_comes_back(monkeypatch):
    def open_display(*args):
        raise pygame.error("kmsdrm not available")

    monkeypatch.setattr(menu, "open_display", open_display)
    monkeypatch.setattr(menu, "DISPLAY_TIMEOUT", 0)

    with pytest.raises(pygame.error):
        menu._reopen_display()
