import pygame
import pytest

from src import bios_intro, menu
from src.display import Display, open_display


@pytest.fixture
def display(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    d = open_display((960, 540))
    yield d
    d.close()


def _image(color) -> pygame.Surface:
    s = pygame.Surface((40, 40), pygame.SRCALPHA)
    s.fill(color)
    return s


def test_graphics_card_and_surface_draw_the_menu_alike(display):
    assert display.renderer is not None
    scene = menu.make_scene((960, 540), [(n, "") for n in "ABCD"], seed=1)
    plain = Display(pygame.Surface((960, 540)))
    view = dict(first=1, grown=1, cursor=(160, 232), shift=30, dim=(1, 64))

    scene.draw(display, **view)
    scene.draw(plain, **view)

    a = pygame.surfarray.array3d(display.renderer.to_surface()).astype(int)
    b = pygame.surfarray.array3d(plain.surface).astype(int)
    assert abs(a - b).max() <= 4


def test_opacity_and_level(display):
    display.image(_image((0, 0, 0, 255)), (0, 0))
    display.image(_image((200, 100, 50, 255)), (0, 0), opacity=128, level=128)

    r, g, b = display.renderer.to_surface().get_at((20, 20))[:3]
    assert (r, g, b) == (pytest.approx(50, abs=2), pytest.approx(25, abs=2), pytest.approx(13, abs=2))


def test_the_window_is_the_same_from_the_intro_to_the_menu(display, monkeypatch):
    opened = []
    monkeypatch.setattr(pygame.display, "set_mode", lambda *a, **k: opened.append(a))
    monkeypatch.setattr(bios_intro, "LiveAudio", _Silent)
    monkeypatch.setattr(bios_intro, "_run", lambda trace, gpu, show, wait: show(gpu.frame()))

    assert bios_intro.play(pygame.display.get_surface(), "assets/bios_intro.trace", renderer=display.renderer)
    display.image(_image((1, 2, 3, 255)), (0, 0))

    assert opened == []
    assert display.renderer.to_surface().get_at((5, 5))[:3] == (1, 2, 3)
    bios_intro.stop_audio()


class _Silent:
    def __init__(self, *a, **k) -> None:
        pass

    wait_ready = start = stop = lambda self, *a: True


def test_stretches_an_image_the_same_way_in_both(display):
    plain = Display(pygame.Surface((960, 540)))
    dot = pygame.Surface((1, 1))
    dot.fill((57, 57, 140))
    for d in (display, plain):
        d.image(_image((0, 0, 0, 255)), (0, 0), size=(300, 300))
        d.image(dot, (100, 100), 128, 255, (50, 20))

    screen = display.renderer.to_surface()
    for at in ((101, 101), (148, 118), (151, 110), (299, 299)):
        assert screen.get_at(at)[:3] == pytest.approx(plain.surface.get_at(at)[:3], abs=2)
    assert screen.get_at((125, 110))[2] == pytest.approx(70, abs=2)
