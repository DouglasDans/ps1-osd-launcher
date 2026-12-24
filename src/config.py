import configparser
import logging
import os

log = logging.getLogger("ps1.config")


def load_apps(ini_path: str) -> list[tuple[str, str]]:
    if not os.path.exists(ini_path):
        raise FileNotFoundError(f"Arquivo de configuração não encontrado: {ini_path}")

    parser = configparser.ConfigParser()
    parser.optionxform = str  # preserva capitalização das chaves
    parser.read(ini_path)

    if "apps" not in parser:
        raise KeyError("Seção [apps] não encontrada no arquivo de configuração")

    apps = [(name, command) for name, command in parser["apps"].items()]
    log.info("apps.ini carregado: %d entradas", len(apps))
    return apps


# How long the empty drive takes to answer the BIOS, at least: at power-on it
# also waits for the system to finish booting. The Sony screen holds for that
# long, plus the ~2.6s the BIOS spends generating its menu banners.
DEFAULT_DISC_CHECK = 0.0


def load_disc_check(ini_path: str) -> float:
    """[bios] disc_check_seconds."""
    parser = configparser.ConfigParser()
    parser.read(ini_path)
    try:
        return parser.getfloat("bios", "disc_check_seconds", fallback=DEFAULT_DISC_CHECK)
    except ValueError:
        log.warning("disc_check_seconds inválido — usando %.1fs", DEFAULT_DISC_CHECK)
        return DEFAULT_DISC_CHECK


def _load_flag(ini_path: str, option: str) -> bool:
    parser = configparser.ConfigParser()
    parser.read(ini_path)
    try:
        return parser.getboolean("bios", option, fallback=False)
    except ValueError:
        log.warning("%s inválido — usando no", option)
        return False


def load_stretch(ini_path: str, screen: str) -> bool:
    """[bios] stretch_intro / stretch_menu: fill a widescreen TV instead of keeping 4:3."""
    return _load_flag(ini_path, f"stretch_{screen}")


def load_use_sides(ini_path: str) -> bool:
    """[bios] menu_uses_sides: the list and the title at the edges of the screen."""
    return _load_flag(ini_path, "menu_uses_sides")
