import logging
import os
import sys
import time

import pygame

from src import bios_intro, controller, logger
from src import menu
from src.config import load_apps, load_disc_check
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
    pygame.display.init()
    pygame.font.init()
    flags = pygame.FULLSCREEN if IS_PI else 0
    screen = pygame.display.set_mode((WIDTH, HEIGHT), flags)
    pygame.display.set_caption("PS1 Launcher")
    pygame.mouse.set_visible(False)

    scene = menu.make_scene(screen.get_size(), apps)
    # a "leitura do disco" dura até o sistema terminar de subir
    if not bios_intro.play(screen, BIOS_TRACE, resolution=BIOS_INTRO_RESOLUTION, textures_dir=BIOS_TEXTURES,
                           disc_check=load_disc_check(APPS_INI), ready=system_ready, max_wait=BOOT_TIMEOUT):
        wait_system_ready()
    cut = time.perf_counter()
    screen = pygame.display.get_surface()  # a intro reabre a tela (renderer de GPU)
    menu.hold_background(screen, scene, since=cut)
    bios_intro.stop_audio()  # a BIOS também corta o fim do jingle quando o menu aparece

    controller.init()
    menu.run(screen, apps, scene)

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
