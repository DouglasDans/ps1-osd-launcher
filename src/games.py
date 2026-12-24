"""The game library: which games there are, their covers and how to open them.

Everything comes from games.ini and from what is on disk, read again each time
(load_systems), so new games, playlists and systems need no code.
"""

import configparser
import glob
import json
import logging
import os
import re
import shlex
from collections import Counter
from dataclasses import dataclass, replace

log = logging.getLogger("ps1.games")

_RETROARCH = "retroarch"  # the section with RetroArch's folders and command
_TAGS = re.compile(r"\s*[(\[][^)\]]*[)\]]")
# what tells the discs of a game apart: (Disc 1), (CD 2), (Arcade Mode), (Bonus Disc)
_DISC = re.compile(r"[(\[]((?:disc|disk|cd)\s*(?:\d+|[a-d])\b[^)\]]*|[^)\]]*\b(?:disc|disk|mode))[)\]]", re.I)
_SERIAL = re.compile(rb"[A-Z]{4}-\d{5}")
_SERIAL_REACH = 64  # bytes after a path where DuckStation's cache has the serial


@dataclass(frozen=True)
class Disc:
    label: str
    path: str
    command: str


@dataclass(frozen=True)
class Game:
    title: str
    path: str  # the first disc's, like the command, if there are several
    command: str
    cover: str | None = None
    has_icon: bool = False  # a PSP game, with the XMB's icon inside its file
    discs: tuple[Disc, ...] = ()  # only when there is more than one to choose from


@dataclass(frozen=True)
class System:
    name: str
    games: list[Game]
    log_tag: str


def clean_title(name: str) -> str:
    """'Legend of Zelda, The - Ocarina of Time (USA)' -> 'The Legend of Zelda: Ocarina of Time'"""
    title = _TAGS.sub("", name).strip() or name
    title = re.sub(r"^(.*?), (The|A|An)\b", r"\2 \1", title)
    return title.replace(" - ", ": ", 1).strip()


def load_systems(ini_path: str) -> list[System]:
    """The systems that have games, in alphabetical order; RetroArch's playlists that
    aren't in the file count too."""
    ini = configparser.ConfigParser(interpolation=None)
    try:
        read = ini.read(ini_path)
    except configparser.Error:
        log.exception("games.ini inválido: %s", ini_path)
        return []
    if not read:
        log.warning("games.ini não encontrado: %s", ini_path)
        return []
    retroarch = ini[_RETROARCH] if ini.has_section(_RETROARCH) else {}
    sections = [(name, ini[name]) for name in ini.sections() if name != _RETROARCH]

    claimed = {section.get("playlist") for _, section in sections}
    for path in sorted(glob.glob(os.path.join(_path(retroarch, "playlists"), "*.lpl"))):
        name = os.path.splitext(os.path.basename(path))[0]
        if name not in claimed:
            sections.append((name.rsplit(" - ", 1)[-1], {"playlist": name}))

    systems = []
    for name, section in sections:
        try:
            games = _games(section, retroarch)
        except (OSError, ValueError):  # one bad system doesn't hide the others
            log.exception("Sistema ignorado: %s", name)
            continue
        if games:
            systems.append(System(name, games, section.get("log") or name))
    systems.sort(key=lambda system: system.name.casefold())
    log.info("Biblioteca: %s", ", ".join(f"{s.name} ({len(s.games)})" for s in systems) or "nenhum jogo encontrado")
    return systems


def _path(section, key: str) -> str:
    return os.path.expanduser(section.get(key) or "")


def _games(section, retroarch) -> list[Game]:
    playlist = section.get("playlist")
    command = section.get("command") or retroarch.get("command")
    if not command:
        raise ValueError("sem command")

    entries = []  # (name, path, core)
    default_core = section.get("core") or ""
    if playlist:
        listed, playlist_core = [], ""
        try:
            listed, playlist_core = _read_playlist(os.path.join(_path(retroarch, "playlists"), playlist + ".lpl"))
        except (OSError, ValueError, KeyError, AttributeError, TypeError):  # the folder may still have games
            log.warning("Playlist ilegível: %s", playlist, exc_info=True)
        entries += [entry for entry in listed if os.path.exists(entry[1].split("#")[0])]  # file.zip#inside
        default_core = default_core or playlist_core
    known = {os.path.realpath(path) for _, path, _ in entries}
    for path in _scan(_path(section, "folder"), (section.get("extensions") or "").split()):
        if os.path.realpath(path) not in known:
            entries.append((os.path.splitext(os.path.basename(path))[0], path, ""))

    covers = _Covers(section, retroarch)
    has_icon = section.get("icons") == "psp"
    games = []
    for name, path, core in entries:
        core = os.path.join(_path(retroarch, "cores"), os.path.expanduser(core or default_core))
        if "{core}" in command and not os.path.isfile(core):
            log.warning("Jogo sem core, ignorado: %s", path)
            continue
        opened = command.replace("{core}", shlex.quote(core)).replace("{rom}", shlex.quote(path))
        games.append((name, Game(clean_title(name), path, opened, covers.find(name, path), has_icon)))
    return sorted(_tell_apart(_group_discs(games)), key=lambda game: game.title.casefold())


def _group_discs(games: list[tuple[str, Game]]) -> list[tuple[str, Game]]:
    """One game for all its discs: the files with the same name up to the disc's tag."""
    sets: dict[str, list[tuple[str, Game]]] = {}
    for name, game in games:
        tag = _DISC.search(name)
        key = name[:tag.start()].strip().casefold() if tag else game.path
        sets.setdefault(key, []).append((name, game))

    result = []
    for files in sets.values():
        if len(files) == 1:
            result += files
            continue
        tags = [_DISC.search(name) for name, _ in files]
        count = Counter(tag[1].casefold() for tag in tags)
        discs = []
        for tag, (name, game) in zip(tags, files):
            label = tag[1].strip()
            if count[tag[1].casefold()] > 1:  # two versions of one disc
                label = " ".join([label, *(t.strip(" ()[]") for t in _TAGS.findall(name[tag.end():]))])
            discs.append((Disc(label, game.path, game.command), game))
        discs.sort(key=lambda d: re.sub(r"\d+", lambda n: n[0].zfill(3), d[0].label.casefold()))
        name = files[0][0][:tags[0].start()].strip()
        cover = next((game.cover for _, game in discs if game.cover), None)
        result.append((name, replace(discs[0][1], title=clean_title(name), cover=cover,
                                     discs=tuple(disc for disc, _ in discs))))
    return result


def _tell_apart(games: list[tuple[str, Game]]) -> list[Game]:
    """Games with the same title get back the tags that only they have."""
    count = Counter(game.title for _, game in games)
    tags = {game.path: [t.strip(" ()[]") for t in _TAGS.findall(name)] for name, game in games}
    result = []
    for _, game in games:
        if count[game.title] > 1:
            others = [tags[o.path] for _, o in games if o.title == game.title and o is not game]
            own = [t for t in tags[game.path] if not all(t in other for other in others)]
            game = replace(game, title=" ".join([game.title, *own]))
        result.append(game)
    return result


def _read_playlist(path: str) -> tuple[list[tuple[str, str, str]], str]:
    """(name, path, core) of each item, and a core for those without one."""
    with open(path, encoding="utf-8") as f:
        playlist = json.load(f)

    def core(value: str | None) -> str:
        return "" if value in (None, "", "DETECT") else value

    items = [(i.get("label") or os.path.splitext(os.path.basename(i["path"]))[0],
              os.path.expanduser(i["path"]), core(i.get("core_path"))) for i in playlist["items"]]
    used = Counter(c for _, _, c in items if c)
    return items, core(playlist.get("default_core_path")) or (used.most_common(1)[0][0] if used else "")


def _scan(folder: str, extensions: list[str]) -> list[str]:
    if not folder or not os.path.isdir(folder):
        return []
    names = sorted(n for n in os.listdir(folder) if not n.startswith("."))
    sheets = {os.path.splitext(n)[0] for n in names if n.lower().endswith(".cue")}
    found = []
    for name in names:
        stem, extension = os.path.splitext(name)
        if extension[1:].lower() not in extensions or (extension.lower() == ".bin" and stem in sheets):
            continue  # a .bin with a .cue is a disc track
        found.append(os.path.join(folder, name))
    return found


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", clean_title(name).lower())


class _Covers:
    """Looks covers up: DuckStation's by the disc's serial, RetroArch's by name."""

    def __init__(self, section, retroarch) -> None:
        self._by_serial = _images(_path(section, "covers"))
        self._serials = b""
        if section.get("serials") and os.path.isfile(_path(section, "serials")):
            with open(_path(section, "serials"), "rb") as f:
                self._serials = f.read()
        system = section.get("thumbnails") or section.get("playlist") or ""
        self._by_name = _images(os.path.join(_path(retroarch, "thumbnails"), system, "Named_Boxarts")) if system else {}
        self._by_key: dict[str, str] = {}
        for name, path in self._by_name.items():
            self._by_key.setdefault(_key(name), path)

    def find(self, name: str, path: str) -> str | None:
        at = self._serials.find(os.fsencode(path))
        if at >= 0:
            start = at + len(os.fsencode(path))
            serial = _SERIAL.search(self._serials, start, start + _SERIAL_REACH)
            if serial and (cover := self._by_serial.get(serial.group().decode())):
                return cover
        # RetroArch swaps the characters a file name can't have
        return self._by_name.get(re.sub(r'[&*/:`<>?\\|"]', "_", name)) or self._by_key.get(_key(name))


def _images(folder: str) -> dict[str, str]:
    if not folder or not os.path.isdir(folder):
        return {}
    return {os.path.splitext(n)[0]: os.path.join(folder, n) for n in sorted(os.listdir(folder))
            if n.lower().endswith((".png", ".jpg", ".jpeg"))}
