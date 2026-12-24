import json

import pytest

from src.games import clean_title, load_systems


@pytest.fixture
def library(tmp_path):
    """A RetroArch with one core, and helpers to add games, playlists and the ini."""
    for folder in ("lists", "thumbs", "cores", "roms"):
        (tmp_path / folder).mkdir()
    (tmp_path / "cores" / "good.so").touch()

    class Library:
        root = tmp_path

        def rom(self, name):
            path = tmp_path / "roms" / name
            path.touch()
            return str(path)

        def playlist(self, name, items, default=""):
            (tmp_path / "lists" / f"{name}.lpl").write_text(json.dumps({
                "default_core_path": default,
                "items": [{"label": label, "path": path, "core_path": core} for label, path, core in items]}))

        def cover(self, system, name):
            folder = tmp_path / "thumbs" / system / "Named_Boxarts"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{name}.png").touch()
            return str(folder / f"{name}.png")

        def load(self, text=""):
            (tmp_path / "games.ini").write_text(
                f"[retroarch]\nplaylists = {tmp_path}/lists\nthumbnails = {tmp_path}/thumbs\n"
                f"cores = {tmp_path}/cores\ncommand = ra -L {{core}} {{rom}}\n" + text)
            return load_systems(str(tmp_path / "games.ini"))

    return Library()


@pytest.mark.parametrize("name, title", [
    ("Crash Bandicoot (USA)", "Crash Bandicoot"),
    ("Legend of Zelda, The - Ocarina of Time (USA)", "The Legend of Zelda: Ocarina of Time"),
    ("Sonic Spinball (U) [!]", "Sonic Spinball"),
    ("Banjo-Kazooie", "Banjo-Kazooie"),
])
def test_titles_lose_the_tags(name, title):
    assert clean_title(name) == title


def test_folder_games_open_with_their_path_quoted(library):
    rom = library.rom("Tony's Game (USA).chd")
    library.rom("readme.txt")
    system, = library.load(f"[PS]\nfolder = {library.root}/roms\nextensions = chd\ncommand = duck -- {{rom}}\nlog = duck\n")

    assert (system.name, system.log_tag) == ("PS", "duck")
    assert [g.title for g in system.games] == ["Tony's Game"]
    assert system.games[0].command == "duck -- '" + rom.replace("'", "'\"'\"'") + "'"


def test_disc_tracks_are_not_games(library):
    for name in ("Disc.bin", "Disc.cue", "Cartridge.bin"):
        library.rom(name)
    system, = library.load(f"[MD]\nfolder = {library.root}/roms\nextensions = bin\ncommand = x {{rom}}\n")

    assert [g.title for g in system.games] == ["Cartridge"]


def test_playlist_skips_missing_files_and_fills_in_the_core(library):
    good = f"{library.root}/cores/good.so"
    library.playlist("Maker - Console", [("With", library.rom("a.sfc"), good), ("Without", library.rom("b.sfc"), "DETECT"),
                                         ("Gone", "/nowhere/c.sfc", good)])
    system, = library.load()

    assert system.name == "Console"  # not in the ini: gets a tab by itself
    assert [g.title for g in system.games] == ["With", "Without"]
    assert all(g.command.startswith(f"ra -L {good} ") for g in system.games)


def test_folder_adds_what_the_playlist_does_not_have(library):
    listed = library.rom("Listed (USA).gba")
    library.rom("New Game (USA).gba")
    library.playlist("GBA", [("Listed", listed, "DETECT")])
    system, = library.load(f"[Advance]\nplaylist = GBA\nfolder = {library.root}/roms\nextensions = gba\ncore = good.so\n")

    assert system.name == "Advance"
    assert [g.title for g in system.games] == ["Listed", "New Game"]


def test_game_without_a_core_is_left_out(library):
    library.playlist("GBA", [("Game", library.rom("a.gba"), "DETECT")])

    assert library.load() == []


def test_same_titles_are_told_apart(library):
    for region in ("Europe", "USA"):
        library.rom(f"Gran Turismo 2 ({region}) (Rev 1).chd")
    system, = library.load(f"[PS]\nfolder = {library.root}/roms\nextensions = chd\ncommand = x {{rom}}\n")

    assert [g.title for g in system.games] == ["Gran Turismo 2 Europe", "Gran Turismo 2 USA"]


def test_covers_by_name_even_with_other_tags(library):
    exact = library.cover("Box", "Sonic _ Knuckles")
    similar = library.cover("Box", "Patapon (Europe)")
    library.playlist("List", [("Sonic & Knuckles", library.rom("a.x"), "DETECT"),
                              ("Patapon (USA)", library.rom("b.x"), "DETECT"), ("Other", library.rom("c.x"), "DETECT")])
    system, = library.load("[S]\nplaylist = List\nthumbnails = Box\ncore = good.so\n")

    assert {g.title: g.cover for g in system.games} == {"Sonic & Knuckles": exact, "Patapon": similar, "Other": None}


def test_covers_by_the_serial_in_duckstation_cache(library):
    rom = library.rom("Game (USA).chd")
    (library.root / "covers").mkdir()
    (library.root / "covers" / "SCUS-94900.jpg").touch()
    (library.root / "cache").write_bytes(b"\x01\x00" + rom.encode() + b"\x0a\x00\x00\x00SCUS-94900\x00")
    system, = library.load(f"[PS]\nfolder = {library.root}/roms\nextensions = chd\ncommand = x {{rom}}\n"
                           f"covers = {library.root}/covers\nserials = {library.root}/cache\n")

    assert system.games[0].cover == f"{library.root}/covers/SCUS-94900.jpg"


def test_broken_system_does_not_hide_the_others(library):
    (library.root / "lists" / "Bad.lpl").write_text("{")
    library.playlist("Good", [("Game", library.rom("a.x"), "good.so")])

    assert [s.name for s in library.load()] == ["Good"]


def test_missing_ini_is_an_empty_library(tmp_path):
    assert load_systems(str(tmp_path / "none.ini")) == []


def test_unreadable_playlist_still_shows_the_folder(library):
    library.rom("Game (USA).gba")
    system, = library.load(f"[GBA]\nplaylist = None\nfolder = {library.root}/roms\nextensions = gba\ncore = good.so\n")

    assert [g.title for g in system.games] == ["Game"]


def test_systems_are_in_alphabetical_order(library):
    library.rom("Game.x")
    entry = f"folder = {library.root}/roms\nextensions = x\ncommand = open {{rom}}\n"
    systems = library.load(f"[PSP]\n{entry}[Arcade]\n{entry}[game Boy]\n{entry}")

    assert [s.name for s in systems] == ["Arcade", "game Boy", "PSP"]


def test_only_systems_that_ask_have_icons_in_their_games(library):
    library.rom("Game.iso")
    entry = f"folder = {library.root}/roms\nextensions = iso\ncommand = open {{rom}}\n"
    disc, psp = library.load(f"[Disc]\n{entry}[PSP]\n{entry}icons = psp\n")

    assert (disc.games[0].has_icon, psp.games[0].has_icon) == (False, True)


_PS = "[PS]\nfolder = {}/roms\nextensions = chd\ncommand = duck {{rom}}\nthumbnails = PS\n"


def test_discs_of_a_game_become_one(library):
    for name in ("FF VII (USA) (Disc 10).chd", "FF VII (USA) (Disc 2) (Rev 1).chd", "FF VII (USA) (Disc 1).chd",
                 "GT 2 (USA) (Simulation Mode) (Rev 1).chd", "GT 2 (USA) (Arcade Mode) (Rev 1).chd",
                 "Tomb Raider (USA).chd"):
        library.rom(name)
    cover = library.cover("PS", "GT 2 (USA) (Simulation Mode)")
    system, = library.load(_PS.format(library.root))
    ff, gt, tomb = system.games

    assert [g.title for g in system.games] == ["FF VII", "GT 2", "Tomb Raider"]
    assert [d.label for d in ff.discs] == ["Disc 1", "Disc 2", "Disc 10"]
    assert [d.label for d in gt.discs] == ["Arcade Mode", "Simulation Mode"]
    assert "Simulation" in gt.discs[1].command and "Simulation" in gt.discs[1].path
    assert (gt.path, gt.command) == (gt.discs[0].path, gt.discs[0].command)
    assert gt.cover == cover  # any disc's will do
    assert tomb.discs == ()


def test_a_disc_alone_is_a_plain_game(library):
    library.rom("Shenmue (USA) (Disc 1).chd")
    system, = library.load(_PS.format(library.root))

    assert [(g.title, g.discs) for g in system.games] == [("Shenmue", ())]


def test_discs_of_other_regions_are_another_game(library):
    for name in ("MGS (USA) (Disc 1).chd", "MGS (USA) (Disc 2).chd", "MGS (Europe) (Disc 1).chd", "MGS (Europe) (Disc 2).chd"):
        library.rom(name)
    system, = library.load(_PS.format(library.root))

    assert [(g.title, len(g.discs)) for g in system.games] == [("MGS Europe", 2), ("MGS USA", 2)]


def test_versions_of_the_same_disc_keep_their_tags(library):
    for name in ("RE 2 (USA) (Disc 1) (Leon).chd", "RE 2 (USA) (Disc 1) (Claire).chd"):
        library.rom(name)
    system, = library.load(_PS.format(library.root))

    assert [d.label for d in system.games[0].discs] == ["Disc 1 Claire", "Disc 1 Leon"]
