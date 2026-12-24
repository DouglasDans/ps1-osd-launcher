import logging
import os
import sys

import pygame

from src import bios_intro, controller, logger
from src import menu
from src.config import load_apps, load_disc_check, load_stretch, load_use_sides
from src.display import open_display
from src.intro import BOOT_TIMEOUT, hide_tty, restore_tty, system_ready, wait_system_ready

log = logging.getLogger("ps1.launcher")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
APPS_INI = os.path.join(BASE_DIR, "apps.ini")
BIOS_TRACE = os.path.join(BASE_DIR, "assets", "bios_intro.trace")
BIOS_TEXTURES = os.path.join(BASE_DIR, "assets", "bios_textures")
# A intro é desenhada pela GPU (renderer do SDL) na resolução da tela. Se o
# renderer não abrir, ela cai pro desenho na CPU, com esta resolução interna:
# None = a da imagem na tela; (1280, 960) é 2x a resolução da tela da Sony.
BIOS_INTRO_RESOLUTION = None

WIDTH, HEIGHT = 1920, 1080

IS_PI = os.path.exists("/dev/fb0")


GAMECONTROLLERDB = os.path.join(BASE_DIR, "assets", "gamecontrollerdb.txt")


def setup_environment() -> None:
    if os.path.exists(GAMECONTROLLERDB):
        os.environ["SDL_GAMECONTROLLERCONFIG_FILE"] = GAMECONTROLLERDB

    if IS_PI:
        os.environ["SDL_VIDEODRIVER"] = "kmsdrm"
        os.environ["SDL_FBDEV"] = "/dev/fb0"
        os.environ["SDL_AUDIODRIVER"] = "alsa"


def main() -> None:
    logger.setup()
    log.info("Launcher iniciado")

    setup_environment()

    try:
        apps = load_apps(APPS_INI)
    except (FileNotFoundError, KeyError) as e:
        log.error("Erro ao carregar apps.ini: %s", e)
        sys.exit(1)

    if IS_PI:
        hide_tty()

    # Inicializa só o necessário — sem mixer para não ocupar o ALSA
    # (o menu da BIOS não tem som; a intro abre o áudio e o libera antes do menu)
    pygame.font.init()
    display = open_display((WIDTH, HEIGHT), pygame.FULLSCREEN if IS_PI else 0)

    scene = menu.make_scene(display.size, apps, stretch=load_stretch(APPS_INI, "menu"),
                            use_sides=load_use_sides(APPS_INI))
    # a "leitura do disco" dura até o sistema terminar de subir
    if not bios_intro.play(pygame.display.get_surface(), BIOS_TRACE, resolution=BIOS_INTRO_RESOLUTION,
                           textures_dir=BIOS_TEXTURES, renderer=display.renderer, use_gpu=False,
                           disc_check=load_disc_check(APPS_INI), ready=system_ready, max_wait=BOOT_TIMEOUT,
                           stretch=load_stretch(APPS_INI, "intro")):
        wait_system_ready()
    menu.hold_background(display, scene)
    bios_intro.stop_audio()  # a BIOS também corta o fim do jingle quando o menu aparece

    controller.init()
    menu.run(display, apps, scene)

    pygame.display.quit()
    pygame.font.quit()
    restore_tty()
    log.info("Launcher encerrado")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.getLogger("ps1.launcher").exception("Exceção não tratada")
        sys.exit(1)
