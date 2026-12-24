import numpy as np
import pygame
import pytest

from src import menu
from src.bios_shell import ITEM_SPACING
from src.config import load_use_sides
from src.display import Display

SIZE = (1920, 1080)
APPS = [(name, "") for name in ("One", "Two", "Three", "Four")]


@pytest.fixture(scope="module")
def shots():
    """The background alone, the BIOS layout and the one for widescreen."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SDL_VIDEODRIVER", "dummy")
        pygame.display.init()
        pygame.display.set_mode(SIZE)
        images = []
        for use_sides in (False, True):
            surface = pygame.Surface(SIZE)
            scene = menu.make_scene(SIZE, APPS, seed=1, use_sides=use_sides)
            scene.draw(Display(surface), **menu.MenuState(len(APPS), scene.visible).view())
            images.append(pygame.surfarray.array3d(surface).astype(int))
        background = pygame.surfarray.array3d(scene.background).astype(int)
        yield background, *images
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


def _drawn(shot, background, area):
    """First and last column and row that differ from the background."""
    columns, rows = np.nonzero((abs(shot - background) > 40).any(axis=2)[area])
    return columns.min(), columns.max(), rows.min(), rows.max()


def test_list_starts_where_the_old_menu_had_it(shots):
    background, _, wide = shots
    left, *_ = _drawn(wide, background, np.s_[:400, 250:900])

    assert left == pytest.approx(210, abs=4)


def test_title_has_a_margin_on_the_right(shots):
    background, _, wide = shots
    _, right, *_ = _drawn(wide, background, np.s_[1300:, :300])

    assert 1920 - (1300 + right + 1) == pytest.approx(100, abs=2)


def test_background_and_spheres_do_not_move(shots):
    _, bios, wide = shots
    middle = np.s_[860:1200, :]  # the big sphere and the center of the gradient

    assert np.array_equal(bios[middle], wide[middle])


def test_three_items_show_before_the_list_scrolls():
    state = menu.MenuState(4, visible=3)
    state.move(1)
    state.move(1)
    assert (state.selected, state.first) == (2, 0)

    state.move(1)
    assert (state.selected, state.first, state.shift) == (3, 1, ITEM_SPACING)
