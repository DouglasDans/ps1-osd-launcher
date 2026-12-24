import pygame
import pytest

from src import menu
from src.bios_intro import picture_size
from src.bios_shell import ITEM_X, ITEM_Y, NATIVE_H, NATIVE_W
from src.config import load_stretch
from src.display import Display

WIDE = (960, 540)
APPS = [("Memory Card", ""), ("CD Player", "")]


@pytest.fixture
def screen(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    yield pygame.display.set_mode(WIDE)
    pygame.display.quit()


@pytest.mark.parametrize("text, expected", [
    ("[bios]\nstretch_intro = yes\n", True),
    ("[bios]\nstretch_intro = no\n", False),
    ("[bios]\nstretch_intro = talvez\n", False),
    ("[apps]\nStats = x\n", False),
])
def test_stretch_comes_from_the_ini(tmp_path, text, expected):
    ini = tmp_path / "apps.ini"
    ini.write_text(text)

    assert load_stretch(str(ini), "intro") is expected


def test_each_screen_has_its_own_stretch(tmp_path):
    ini = tmp_path / "apps.ini"
    ini.write_text("[bios]\nstretch_intro = yes\nstretch_menu = no\n")

    assert load_stretch(str(ini), "intro") is True
    assert load_stretch(str(ini), "menu") is False


def test_intro_picture_fills_the_screen_only_when_stretched():
    assert picture_size((1920, 1080)) == (1440, 1080)
    assert picture_size((1920, 1080), stretch=True) == (1920, 1080)


def test_stretched_menu_reaches_the_edges_of_the_screen(screen):
    scene = menu.make_scene(WIDE, APPS, seed=1, stretch=True)

    assert (scene.ox, scene.oy) == (0, 0)
    assert scene.k == (WIDE[0] / NATIVE_W, WIDE[1] / NATIVE_H)


def test_stretched_menu_is_the_same_menu_only_wider(screen):
    shots = []
    for size, stretch in (((720, 540), False), (WIDE, True)):
        surface = pygame.Surface(size)
        scene = menu.make_scene(size, APPS, seed=1, stretch=stretch)
        scene.draw(Display(surface), grown=0, cursor=(ITEM_X, ITEM_Y))
        shots.append(pygame.transform.smoothscale(surface, (NATIVE_W, NATIVE_H)))

    difference = pygame.surfarray.array3d(shots[0]).astype(int) - pygame.surfarray.array3d(shots[1])
    assert abs(difference).mean() < 2
