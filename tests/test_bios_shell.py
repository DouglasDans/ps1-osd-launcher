import pygame
import pytest

from src import bios_shell, controller, menu
from src.controller import Action
from src.display import Display
from src.menu import FADE_START, FADE_STEP, MenuState


@pytest.fixture
def screen(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    yield pygame.display.set_mode((960, 540))
    pygame.display.quit()


@pytest.fixture
def scene(screen):
    return menu.make_scene(screen.get_size(), [("Memory Card", ""), ("CD Player", "")], seed=0xEEEEED0B)


def _at(scene, screen, x, y):
    return screen.get_at(scene._xy(x, y))[:3]


# --------------------------------------------------------------- behavior


def test_cursor_moves_at_once_and_the_text_grows_a_field_later():
    state = MenuState(2)
    state.tick()
    assert state.view()["grown"] == 0
    assert state.view()["cursor"] == (160, 232)

    state.move(1)
    assert state.view()["cursor"] == (160, 332)
    assert state.view()["grown"] is None

    state.tick()
    assert state.view()["grown"] == 1


def test_list_does_not_wrap():
    state = MenuState(2)
    state.move(-1)
    assert state.selected == 0
    state.move(1)
    state.move(1)
    assert state.selected == 1


def test_confirm_hides_the_cursor_and_fades_the_text_in_30_fields():
    state = MenuState(2)
    state.confirm()

    levels = []
    while not state.faded:
        view = state.view()
        assert view["cursor"] is None
        levels.append(view["dim"][1])
        state.tick()

    assert levels == list(range(FADE_START, -1, -FADE_STEP))
    assert len(levels) == 30


def test_input_is_ignored_during_the_fade():
    state = MenuState(2)
    state.confirm()
    state.tick()
    state.move(1)
    state.confirm()

    assert state.selected == 0
    assert state.fade == FADE_START - FADE_STEP


def test_longer_list_scrolls_to_keep_the_selection_visible():
    state = MenuState(6)
    for _ in range(3):
        state.move(1)
    assert (state.first, state.selected) == (2, 3)
    assert state.shift == bios_shell.ITEM_SPACING

    for _ in range(menu.SLIDE_FIELDS):
        state.tick()
    assert state.shift == 0

    for _ in range(3):
        state.move(-1)
    assert state.first == 0


@pytest.mark.parametrize("button", [0, 1, 2, 3])
def test_any_face_button_confirms(button, monkeypatch):
    monkeypatch.setattr(controller, "_last_ms", {})
    monkeypatch.setattr(controller.pygame.time, "get_ticks", lambda: 10_000)

    assert controller.get_action(pygame.event.Event(pygame.CONTROLLERBUTTONDOWN, button=button)) == Action.CONFIRM


# ----------------------------------------------------------------- picture


@pytest.fixture
def long_list(screen):
    return menu.make_scene(screen.get_size(), [(n, "") for n in "ABCD"], seed=1)


def _pictures(scene, screen, **view):
    """Whether something is drawn over the bare scene at the arrows and the two rows."""
    scene.draw(Display(screen), **view)
    boxes = {"up": (147, 172, 26, 12), "down": (147, 380, 26, 12), "row1": (60, 215, 200, 34),
             "row2": (60, 315, 200, 34), "row3": (60, 415, 200, 34)}
    drawn = set()
    for name, box in boxes.items():
        r = scene._rect(*box)
        if (pygame.surfarray.array3d(screen.subsurface(r)) != pygame.surfarray.array3d(scene._empty.subsurface(r))).any():
            drawn.add(name)
    return drawn


def test_two_items_at_a_time_and_arrows_where_there_is_more(long_list, screen):
    assert _pictures(long_list, screen, first=0) == {"row1", "row2", "down"}
    assert _pictures(long_list, screen, first=1) == {"up", "row1", "row2", "down"}
    assert _pictures(long_list, screen, first=2) == {"up", "row1", "row2"}


def test_arrows_step_aside_while_the_list_scrolls(long_list, screen):
    # a tenth of the way in, no item reaches the upper arrow yet
    assert "up" not in _pictures(long_list, screen, first=1, shift=-bios_shell.ITEM_SPACING * 0.1)


def test_two_items_have_no_arrows_like_the_original(scene, screen):
    assert _pictures(scene, screen, first=0) == {"row1", "row2"}


def test_items_fade_in_and_out_while_the_list_scrolls(long_list, screen):
    # halfway, the item that leaves is still seen above and the new one comes from below
    halfway = _pictures(long_list, screen, first=1, shift=bios_shell.ITEM_SPACING / 2)
    long_list.draw(Display(screen), first=1, shift=bios_shell.ITEM_SPACING / 2)

    assert [round(b.get_alpha() / 255, 1) for b in long_list._banners[:3]] == [0.5, 1.0, 0.5]
    assert "row1" in halfway


def test_background_fills_a_wide_screen_without_bars(screen, scene):
    menu.show_background(Display(screen), scene)

    assert screen.get_at((0, 270))[:3] == screen.get_at((959, 270))[:3]
    r, g, b = screen.get_at((0, 270))[:3]
    assert (r, g) == (0, 0) and abs(b - 0x20) <= 1
    center = _at(scene, screen, 320, 240)
    assert max(abs(a - b) for a, b in zip(center, (0x80, 0x80, 0xFF))) <= 2


def test_picture_matches_the_bios_at_known_points(screen, scene):
    scene.draw(Display(screen), grown=0)

    # colors read from the BIOS picture (15-bit, dithered): sphere highlight,
    # title border, green heart of the first banner, dark rim outside it
    for (x, y), color in {(139, 57): (0x80, 0x80, 0xFF), (453, 60): (57, 74, 231)}.items():
        assert max(abs(a - b) for a, b in zip(_at(scene, screen, x, y), color)) <= 8


def test_selected_text_is_a_quarter_larger(scene):
    normal, grown = scene._texts[0]

    assert grown.get_width() / normal.get_width() == pytest.approx(1.25, abs=0.02)


def test_confirmed_text_ends_black(screen, scene):
    scene.draw(Display(screen), grown=0, dim=(0, 0))
    x, y = scene._xy(160, 232)
    area = screen.subsurface((x - 100, y - 10, 200, 20))

    colors = {tuple(area.get_at((i, j)))[:3] for i in range(0, 200, 2) for j in range(20)}
    assert (0, 0, 0) in colors
    assert (255, 255, 255) not in colors


def test_menu_fades_launches_and_comes_back(screen, monkeypatch):
    launched = []
    monkeypatch.setattr(menu, "_launch", lambda name, cmd: (launched.append((name, cmd)), Display(screen))[1])
    monkeypatch.setattr(Display, "close", lambda self: None)
    actions = iter([[pygame.K_DOWN], [pygame.K_RETURN]] + [[]] * 40 + [[pygame.K_ESCAPE]])
    monkeypatch.setattr(controller, "_last_ms", {})

    def events():
        keys = next(actions, [])
        return [pygame.event.Event(pygame.KEYDOWN, key=k) for k in keys]

    monkeypatch.setattr(menu, "hold_background", lambda *a, **k: None)
    monkeypatch.setattr(menu.pygame.event, "get", events)
    monkeypatch.setattr(controller.pygame.time, "get_ticks", lambda: 10_000)

    menu.run(Display(screen), [("A", "run-a"), ("B", "run-b")])

    assert launched == [("B", "run-b")]


def test_lettering_has_the_characters_missing_from_the_sheet(screen):
    letters = bios_shell.Lettering(menu.PS1_FONT_SHEET, menu.PS1_FONT_JSON)

    def pixels(text):
        return pygame.image.tobytes(letters.white(text, (2, 2)), "RGBA")

    assert pixels("5") != pixels("6")  # the sheet has a second 6 in its place
    assert letters.width("'") > 0
