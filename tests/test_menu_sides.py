import pygame
import pytest

from src import menu
from src.bios_shell import ITEM_X, ITEM_Y
from src.config import load_use_sides
from src.display import Display

NARROW, WIDE = (640, 478), (960, 478)  # both at one pixel per BIOS pixel
APPS = [(name, "") for name in ("Memory Card", "CD Player", "Stats")]


@pytest.fixture
def shots(monkeypatch):
    """The same menu in 4:3, and on a wide screen using the sides."""
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.display.set_mode(WIDE)
    surfaces = []
    for size in (NARROW, WIDE):
        surface = pygame.Surface(size)
        scene = menu.make_scene(size, APPS, seed=1, use_sides=True)
        scene.draw(Display(surface), grown=0, cursor=(ITEM_X, ITEM_Y))
        surfaces.append(surface)
    yield surfaces
    pygame.display.quit()


@pytest.mark.parametrize("text, expected", [
    ("[bios]\nmenu_uses_sides = yes\n", True),
    ("[bios]\nmenu_uses_sides = talvez\n", False),
    ("[apps]\nStats = x\n", False),
])
def test_option_comes_from_the_ini(tmp_path, text, expected):
    ini = tmp_path / "apps.ini"
    ini.write_text(text)

    assert load_use_sides(str(ini)) is expected


def _white_columns(surface, columns):
    pixels = pygame.surfarray.array3d(surface)[columns]
    return [x for x, column in enumerate((pixels > 250).all(axis=2)) if column.any()]


def test_list_keeps_its_distance_from_the_left_edge(shots):
    narrow, wide = (_white_columns(s, slice(0, 280)) for s in shots)

    assert narrow and wide == narrow


def test_title_keeps_its_distance_from_the_right_edge(shots):
    narrow, wide = (_white_columns(s, slice(-200, None)) for s in shots)

    assert narrow and wide == narrow


def test_background_and_spheres_stay_in_the_middle(shots):
    x, y = 239 + 60, 420  # inside the big sphere

    assert shots[1].get_at((x + 160, y)) == shots[0].get_at((x, y))
