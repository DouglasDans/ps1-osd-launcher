import pygame
import pytest

from src import controller, library, library_shell, menu
from src.controller import Action
from src.display import Display
from src.games import Disc, Game, System
from src.library import FADE_FIELDS, WINDOW_FIELDS, LibraryState
from src.library_shell import COLUMNS, LibraryScene


def _system(name: str, count: int) -> System:
    return System(name, [Game(f"{name} {i}", f"/{name}/{i}", f"open {name} {i}") for i in range(count)], name)


@pytest.fixture
def state():
    state = LibraryState()
    state.update([_system("A", 30), _system("B", 9), _system("C", 1), _system("D", 3)])
    return state


# -------------------------------------------------------------- navigation


def test_moves_stop_at_the_ends(state):
    state.move(-1)
    assert state.selected == 0
    state.move(-COLUMNS)
    assert state.selected == 0
    for _ in range(40):
        state.move(1)
    assert state.selected == 29


def test_down_reaches_a_shorter_last_row(state):
    state.change_system(1)
    state.move(5)
    state.move(COLUMNS)
    assert state.selected == 8
    state.move(COLUMNS)
    assert state.selected == 8


def test_rows_scroll_to_keep_the_game_on_screen(state):
    for _ in range(3):
        state.move(COLUMNS)
    assert (state.first_row, state.view()["row_shift"]) == (1, 1)
    for _ in range(library.SLIDE_FIELDS):
        state.tick()
    assert state.view()["row_shift"] == 0


def test_tabs_slide_and_do_not_wrap(state):
    state.change_system(-1)
    assert (state.system, state.view()["tab_shift"]) == (0, 0)
    state.change_system(1)
    assert state.view()["tab_shift"] == 1  # it was one place to the right of the middle
    for _ in range(5):
        state.change_system(1)
    assert state.system == 3


def test_each_system_remembers_its_game(state):
    state.move(4)
    state.change_system(1)
    assert state.selected == 0
    state.change_system(-1)
    assert state.selected == 4


def test_new_games_do_not_move_the_selection(state):
    state.change_system(1)
    state.move(3)
    chosen = state.game
    b = _system("B", 9)
    state.update([_system("New", 2), System("B", [Game("First", "/new", "x"), *b.games], "B")])

    assert (state.current.name, state.game) == ("B", chosen)


def test_system_that_is_gone_goes_back_to_the_first(state):
    state.change_system(1)
    state.update([_system("A", 1)])

    assert (state.system, state.selected) == (0, 0)


def test_chosen_game_fades_before_it_opens(state):
    state.confirm()
    state.move(1)
    assert state.selected == 0  # too late to change
    for _ in range(FADE_FIELDS):
        assert not state.faded
        state.tick()
    assert state.faded and state.view()["level"] == 0


# ------------------------------------------------------------------- discs


def _discs(name: str = "GT 2", count: int = 2) -> Game:
    discs = tuple(Disc(f"Disc {i + 1}", f"/{name}/{i}", f"open {name} {i}") for i in range(count))
    return Game(name, discs[0].path, discs[0].command, discs=discs)


@pytest.fixture
def with_discs():
    state = LibraryState()
    state.update([System("A", [_discs(), Game("One disc", "/one", "open one")], "A"), _system("B", 3)])
    return state


def test_game_with_discs_asks_for_one_first(with_discs):
    with_discs.confirm()
    assert with_discs.picking and with_discs.fade is None
    with_discs.move(COLUMNS)
    with_discs.confirm()

    assert with_discs.fade == FADE_FIELDS
    assert with_discs.chosen.command == "open GT 2 1"


def test_game_with_one_disc_opens_at_once(with_discs):
    with_discs.move(1)
    with_discs.confirm()

    assert not with_discs.picking
    assert with_discs.fade == FADE_FIELDS
    assert with_discs.chosen.command == "open one"


def test_window_holds_the_rest_still(with_discs):
    with_discs.confirm()
    with_discs.move(-COLUMNS)
    assert with_discs.disc == 0
    for _ in range(3):
        with_discs.move(COLUMNS)
    assert with_discs.disc == 1
    with_discs.move(1)
    with_discs.change_system(1)
    assert (with_discs.system, with_discs.selected, with_discs.disc) == (0, 0, 1)


def test_back_closes_the_window_and_then_leaves(with_discs):
    with_discs.confirm()
    assert with_discs.back() and not with_discs.picking
    assert not with_discs.back()


def test_back_does_nothing_once_a_disc_is_opening(with_discs):
    with_discs.confirm()
    with_discs.confirm()
    assert with_discs.back() and with_discs.picking


def test_window_opens_and_closes_little_by_little(with_discs):
    with_discs.confirm()
    for _ in range(WINDOW_FIELDS):
        assert with_discs.view()["window"] < 1
        with_discs.tick()
    assert with_discs.view()["window"] == 1
    with_discs.back()
    for _ in range(WINDOW_FIELDS):
        with_discs.tick()
    assert with_discs.view()["window"] == 0


def test_window_starts_on_the_disc_opened_last(with_discs):
    with_discs.confirm()
    with_discs.move(COLUMNS)
    with_discs.confirm()
    with_discs.update(with_discs.systems)  # back from the game
    assert (with_discs.picking, with_discs.view()["window"]) == (False, 0)
    with_discs.confirm()

    assert with_discs.disc == 1


# ----------------------------------------------------------------- buttons


@pytest.mark.parametrize("button, action", [
    (0, Action.CONFIRM), (1, Action.BACK), (2, Action.CONFIRM), (3, Action.BACK),
    (9, Action.PREVIOUS), (10, Action.NEXT), (13, Action.LEFT), (14, Action.RIGHT)])
def test_buttons_in_the_library(monkeypatch, button, action):
    monkeypatch.setattr(controller, "_last_ms", {})
    monkeypatch.setattr(controller.pygame.time, "get_ticks", lambda: 1000)
    event = pygame.event.Event(pygame.CONTROLLERBUTTONDOWN, button=button)

    assert controller.get_action(event, can_go_back=True) is action


# ------------------------------------------------------------------ screen


@pytest.fixture
def display(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    yield Display(pygame.display.set_mode((960, 540)))
    pygame.display.quit()


@pytest.fixture
def scene(display, tmp_path):
    shell = menu.make_scene(display.size, [("Games", "")], seed=1)
    return LibraryScene(shell, menu.PS1_FONT_SHEET, menu.PS1_FONT_JSON, 1, str(tmp_path / "cache"))


def _cover_game(tmp_path, color) -> Game:
    image = pygame.Surface((300, 300))
    image.fill(color)
    pygame.image.save(image, str(tmp_path / "cover.png"))
    return Game("Red", "/red", "open", str(tmp_path / "cover.png"))


def test_cover_fills_its_block_and_is_cached(display, scene, tmp_path):
    system = System("S", [Game("No cover", "/none", "x"), _cover_game(tmp_path, (200, 30, 30))], "S")
    for game in system.games:
        scene.load(game)
    scene.draw(display, [system], system=0, selected=0, first_row=0)

    color = display.surface.get_at(scene._xy(211 + 214 * 1.5, 222 + 107))[:3]
    assert color == pytest.approx((200, 30, 30), abs=6)  # each scaling rounds down a little
    assert len(list((tmp_path / "cache").iterdir())) == 1


def test_unreadable_cover_becomes_a_block_with_the_name(scene, tmp_path):
    (tmp_path / "bad.png").write_text("not a picture")
    game = Game("Name", "/x", "x", str(tmp_path / "bad.png"))
    scene.load(game)

    assert scene.loaded(game)


def test_library_opens_games_and_returns_to_itself(display, monkeypatch):
    """Menu > Games > a game > back to the library, on the same game > back to the menu."""
    opened, screens = [], []
    systems = [_system("A", 3)]

    def choose(display, scene, state):
        screens.append(state.selected)
        if len(screens) == 1:
            state.move(2)
            return state.game
        return None

    monkeypatch.setattr(menu.games, "load_systems", lambda path: systems)
    monkeypatch.setattr(menu.library, "choose", choose)
    monkeypatch.setattr(menu, "hold_background", lambda *a: None)
    monkeypatch.setattr(menu, "_launch", lambda name, cmd: opened.append((name, cmd)) or display)
    monkeypatch.setattr(display, "close", lambda: None)

    shelf = menu._Shelf(menu.make_scene(display.size, [("Games", "")], seed=1))
    assert shelf.open(display) is display
    assert opened == [("A", "open A 2")]
    assert screens == [0, 2]


def test_picks_a_disc_with_the_buttons(display, scene, with_discs, monkeypatch):
    now = iter(range(1000, 10**9, 1000))
    monkeypatch.setattr(controller, "_last_ms", {})
    monkeypatch.setattr(controller.pygame.time, "get_ticks", lambda: next(now))
    pygame.event.clear()
    for button in (0, 1, 0, 12, 0):  # open the window, close it, open it again, down, confirm
        pygame.event.post(pygame.event.Event(pygame.CONTROLLERBUTTONDOWN, button=button))

    assert library.choose(display, scene, with_discs) == with_discs.game.discs[1]


@pytest.mark.parametrize("count", [2, 4, 12])
def test_window_with_discs_fits_the_screen(display, scene, monkeypatch, count):
    game, places = _discs(count=count), []
    center = scene._center
    monkeypatch.setattr(scene, "_center", lambda d, image, x, y, *a: (places.append((x, y)), center(d, image, x, y, *a)))
    scene.load(game)
    scene._draw_window(display, game, count - 1, 1.0)

    assert all(0 < x < 1920 and 0 < y < 1080 for x, y in places)


def test_arrow_does_not_depend_on_the_length_of_the_name(display, scene, monkeypatch):
    """At the end of a long name it ended up on the window's edge."""
    places = []
    monkeypatch.setattr(scene, "_draw_cursor", lambda d, x, y, *a: places.append((x, y)))
    for label in ("Disc 1", "Simulation Mode"):
        discs = (Disc(label, "/a", "a"), Disc("Other", "/b", "b"))
        scene._draw_window(display, Game("GT 2", "/a", "a", discs=discs), 0, 1.0)

    assert len(places) == 2 and places[0] == places[1]


def test_window_opens_without_new_pictures(display, scene, monkeypatch):
    """Making them takes long enough on the Pi to be seen as a flash."""
    system = System("S", [_discs()], "S")
    scene.load(system.games[0])
    used = set()
    image = display.image
    monkeypatch.setattr(display, "image", lambda im, *a: (used.add(id(im)), image(im, *a)))
    scene.draw(display, [system], system=0, selected=0, first_row=0)
    ready = set(used)
    scene.draw(display, [system], system=0, selected=0, first_row=0, window=0.5)
    scene.draw(display, [system], system=0, selected=0, first_row=0, window=1.0, disc=1)

    assert used == ready


def test_window_closes_while_the_game_opens(with_discs):
    with_discs.confirm()
    for _ in range(WINDOW_FIELDS):
        with_discs.tick()
    with_discs.confirm()
    while not with_discs.faded:
        with_discs.tick()

    assert with_discs.view()["window"] == 0
    assert with_discs.chosen == with_discs.game.discs[0]


def test_circle_leaves_the_library(display, scene, state, monkeypatch):
    monkeypatch.setattr(controller, "_last_ms", {})
    monkeypatch.setattr(controller.pygame.time, "get_ticks", lambda: 1000)
    pygame.event.clear()
    pygame.event.post(pygame.event.Event(pygame.CONTROLLERBUTTONDOWN, button=1))

    assert library.choose(display, scene, state) is None


def test_selected_system_is_always_in_the_middle(display, scene, monkeypatch):
    names = []
    monkeypatch.setattr(scene, "_banner", lambda name: name)
    monkeypatch.setattr(scene, "_text", lambda *a: "text")
    monkeypatch.setattr(scene, "_center", lambda d, image, x, y, *a: names.append((image, x)))
    systems = [_system(name, 1) for name in "ABCDE"]
    for selected in range(5):
        names.clear()
        scene._draw_tabs(display, systems, selected, 0)
        assert dict(names)["ABCDE"[selected]] == 960


def test_only_the_selected_system_is_large_and_bright(display, scene, monkeypatch):
    light = {}
    monkeypatch.setattr(scene, "_banner", lambda name: name)
    monkeypatch.setattr(scene, "_text", lambda *a: "text")
    monkeypatch.setattr(scene, "_center", lambda d, image, x, y, *a: light.update({image: a}))
    systems = [_system(name, 1) for name in "ABC"]

    scene._draw_tabs(display, systems, 1, 0)
    assert light["B"] == (255, 255, 1)
    assert light["A"] == light["C"]
    opacity, _, scale = light["A"]
    assert opacity < 128 and scale < 0.8

    scene._draw_tabs(display, systems, 1, 0.5)  # halfway from A to B
    assert light["A"] == light["B"]


def test_psp_game_shows_its_icon_or_else_the_cover(scene, tmp_path, monkeypatch):
    (tmp_path / "game.iso").write_bytes(b"disc")
    with_cover = _cover_game(tmp_path, (200, 30, 30))
    game = Game("P", str(tmp_path / "game.iso"), "x", with_cover.cover, has_icon=True)
    icon = pygame.Surface((144, 80))
    icon.fill((20, 200, 20))
    pygame.image.save(icon, str(tmp_path / "icon.png"))

    monkeypatch.setattr(library_shell.psp, "icon", lambda path: (tmp_path / "icon.png").read_bytes())
    scene.load(game)
    big = scene._covers[game.path][1]
    assert big.get_at(big.get_rect().center)[1] > 150
    assert big.get_width() > big.get_height()

    monkeypatch.setattr(library_shell.psp, "icon", lambda path: None)
    other = Game("Q", str(tmp_path / "icon.png"), "x", with_cover.cover, has_icon=True)
    scene.load(other)
    big = scene._covers[other.path][1]
    assert big.get_at(big.get_rect().center)[0] > 150


def test_quitting_in_the_library_closes_the_launcher(display, monkeypatch):
    """The background between the screens must not lose it."""
    monkeypatch.setattr(controller, "_held", set())
    monkeypatch.setattr(controller, "_last_ms", {})
    monkeypatch.setattr(menu.games, "load_systems", lambda path: [_system("A", 3)])
    shelf = menu._Shelf(menu.make_scene(display.size, [("Games", "")], seed=1))
    pygame.event.clear()
    for button in (7, 8):
        pygame.event.post(pygame.event.Event(pygame.CONTROLLERBUTTONDOWN, button=button, instance_id=0))

    shelf.open(display)
    assert pygame.event.peek(pygame.QUIT)
