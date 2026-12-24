import fcntl
import logging
import os
import subprocess
import time

import pygame

log = logging.getLogger("ps1.intro")

# O boot do Pi termina ~38s depois de a BIOS perguntar pelo disco.
BOOT_TIMEOUT = 60.0


def system_ready() -> bool:
    """O boot do sistema terminou? (fora do Pi, sempre)

    O launcher sobe cedo no boot, e a tela da Sony segura até o systemd sair
    de "starting" — é a nossa espera do disco. Qualquer outro estado (running,
    degraded, erro) libera: o menu nunca pode ficar refém de um unit quebrado.
    """
    if not os.path.exists("/dev/fb0"):
        return True
    try:
        result = subprocess.run(["systemctl", "is-system-running"], capture_output=True, text=True, timeout=5)
        state = result.stdout.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        state = "unknown"
    if state == "starting":
        return False
    log.info("Sistema pronto: estado=%s", state)
    return True


def wait_system_ready(timeout: float = BOOT_TIMEOUT) -> None:
    """Segura no quadro atual até o boot terminar, para quando não há intro."""
    end = time.monotonic() + timeout
    while not system_ready() and time.monotonic() < end:
        pygame.event.get()
        time.sleep(0.5)


_KDSETMODE = 0x4B3A
_KD_GRAPHICS = 0x01
_KD_TEXT = 0x00


def hide_tty() -> None:
    try:
        with open("/dev/tty1", "w") as tty:
            tty.write("\033[?25l\033[2J\033[H")
        with open("/dev/tty1", "wb") as tty:
            fcntl.ioctl(tty, _KDSETMODE, _KD_GRAPHICS)
    except OSError:
        pass


def restore_tty() -> None:
    try:
        with open("/dev/tty1", "wb") as tty:
            fcntl.ioctl(tty, _KDSETMODE, _KD_TEXT)
    except OSError:  # the service's user may not be allowed to change it
        pass
    try:
        with open("/dev/tty1", "wb") as tty:  # hide_tty took the cursor and the prompt away
            tty.write(b"\033[?25hLauncher fechado. Enter mostra o prompt; para abrir de novo:\r\n"
                      b"sudo systemctl start ps1-osd-laucher\r\n")
    except OSError:
        pass
