import gc
import weakref

import pygame
import pytest

from src import controller


class FakeController:
    # Como no pygame-ce: o controle só fica aberto enquanto o objeto existe
    opened: list = []

    def __init__(self, index):
        FakeController.opened.append(weakref.ref(self))


@pytest.fixture
def fake_sdl2(monkeypatch):
    FakeController.opened = []
    monkeypatch.setattr(controller, "_controllers", [])
    monkeypatch.setattr(controller.sdl2_ctrl, "init", lambda: None)
    monkeypatch.setattr(controller.sdl2_ctrl, "get_count", lambda: 1)
    monkeypatch.setattr(controller.sdl2_ctrl, "is_controller", lambda i: True)
    monkeypatch.setattr(controller.sdl2_ctrl, "Controller", FakeController)


def _alive() -> int:
    gc.collect()
    return sum(ref() is not None for ref in FakeController.opened)


def test_init_keeps_controllers_open(fake_sdl2):
    controller.init()
    assert _alive() == 1


def test_hotplugged_controller_stays_open(fake_sdl2):
    event = pygame.event.Event(pygame.CONTROLLERDEVICEADDED, device_index=0)
    assert controller.get_action(event) is None
    assert _alive() == 1


def test_reopen_picks_up_controller_swapped_while_app_was_running(fake_sdl2):
    controller.init()
    controller.reopen()
    # O antigo é solto e o que está conectado agora fica aberto
    assert len(FakeController.opened) == 2
    assert _alive() == 1


def _stick(kind, button, pad=0):
    return controller.get_action(pygame.event.Event(kind, button=button, instance_id=pad))


def test_l3_and_r3_together_quit(monkeypatch):
    monkeypatch.setattr(controller, "_held", set())
    down, up = pygame.CONTROLLERBUTTONDOWN, pygame.CONTROLLERBUTTONUP

    assert _stick(down, 7) is None
    assert _stick(up, 7) is None
    assert _stick(down, 8) is None  # one after the other isn't together
    assert _stick(down, 7, pad=1) is None  # nor is another controller's
    assert _stick(down, 7) is controller.Action.QUIT


def test_stick_held_when_an_app_opened_is_forgotten(fake_sdl2, monkeypatch):
    monkeypatch.setattr(controller, "_held", {(0, 7)})
    controller.reopen()

    assert _stick(pygame.CONTROLLERBUTTONDOWN, 8) is None
