import logging
import os

import pygame
from pygame._sdl2 import controller as sdl2_ctrl
from enum import Enum, auto

log = logging.getLogger("ps1.controller")

GAMECONTROLLERDB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "assets", "gamecontrollerdb.txt"
)


class Action(Enum):
    UP = auto()
    DOWN = auto()
    LEFT = auto()
    RIGHT = auto()
    PREVIOUS = auto()
    NEXT = auto()
    CONFIRM = auto()
    BACK = auto()
    QUIT = auto()


_DEBOUNCE_MS = 150
_last_ms: dict = {}
# O pygame-ce fecha o controle quando o objeto é coletado (o pygame original
# segurava uma referência interna) — guardamos as nossas.
_controllers: list = []
_QUIT_BUTTONS = {7, 8}  # SDL_CONTROLLER_BUTTON_LEFTSTICK e RIGHTSTICK: L3 + R3
_held: set[tuple[int, int]] = set()  # (controle, botão) dos _QUIT_BUTTONS apertados agora


def init() -> None:
    # Carrega banco de mapeamentos comunitário (mesmo usado pelo RetroArch)
    if os.path.exists(GAMECONTROLLERDB):
        os.environ["SDL_GAMECONTROLLERCONFIG_FILE"] = GAMECONTROLLERDB

    sdl2_ctrl.init()

    _open_all()
    log.info("Controles detectados na inicialização: %d", len(_controllers))


def reopen() -> None:
    """Reabre os controles conectados agora, na volta de um app.

    O CONTROLLERDEVICEADDED de um controle trocado durante o app se perde
    enquanto o display é fechado e reaberto; sem isso o menu fica surdo.
    """
    _controllers.clear()
    _held.clear()  # o que foi solto durante o app não chegou aqui
    _open_all()
    log.info("Controles reabertos na volta do app: %d", len(_controllers))


def _open_all() -> None:
    for i in range(sdl2_ctrl.get_count()):
        if sdl2_ctrl.is_controller(i):
            _controllers.append(sdl2_ctrl.Controller(i))


def get_action(event: pygame.event.Event, can_go_back: bool = False) -> Action | None:
    """can_go_back: circle and triangle leave the screen instead of confirming."""
    if event.type == pygame.QUIT:
        return Action.QUIT

    # Novo controle conectado em runtime
    if event.type == pygame.CONTROLLERDEVICEADDED:
        if sdl2_ctrl.is_controller(event.device_index):
            _controllers.append(sdl2_ctrl.Controller(event.device_index))
            log.info("Controle conectado: índice=%d", event.device_index)
        return None

    # L3 + R3 juntos, no mesmo controle, fecham o launcher em qualquer tela
    if event.type in (pygame.CONTROLLERBUTTONDOWN, pygame.CONTROLLERBUTTONUP) and event.button in _QUIT_BUTTONS:
        pad = getattr(event, "instance_id", 0)
        if event.type == pygame.CONTROLLERBUTTONUP:
            _held.discard((pad, event.button))
            return None
        _held.add((pad, event.button))
        if all((pad, button) in _held for button in _QUIT_BUTTONS):
            log.info("L3 + R3: fechando o launcher")
            return Action.QUIT
        return None

    action = None

    # Teclado (fallback dev)
    if event.type == pygame.KEYDOWN:
        if event.key == pygame.K_UP:
            action = Action.UP
        elif event.key == pygame.K_DOWN:
            action = Action.DOWN
        elif event.key == pygame.K_LEFT:
            action = Action.LEFT
        elif event.key == pygame.K_RIGHT:
            action = Action.RIGHT
        elif event.key == pygame.K_PAGEUP:
            action = Action.PREVIOUS
        elif event.key == pygame.K_PAGEDOWN:
            action = Action.NEXT
        elif event.key == pygame.K_RETURN:
            action = Action.CONFIRM
        elif event.key == pygame.K_ESCAPE:
            action = Action.BACK

    # GameController API — PS, Xbox, 8BitDo e qualquer controle no SDL_GameControllerDB
    # Valores inteiros SDL2 estáveis (constantes nomeadas indisponíveis em algumas versões)
    # Ref: https://wiki.libsdl.org/SDL2/SDL_GameControllerButton
    elif event.type == pygame.CONTROLLERBUTTONDOWN:
        if event.button == 11:   # SDL_CONTROLLER_BUTTON_DPAD_UP
            action = Action.UP
        elif event.button == 12:   # SDL_CONTROLLER_BUTTON_DPAD_DOWN
            action = Action.DOWN
        elif event.button == 13:   # SDL_CONTROLLER_BUTTON_DPAD_LEFT
            action = Action.LEFT
        elif event.button == 14:   # SDL_CONTROLLER_BUTTON_DPAD_RIGHT
            action = Action.RIGHT
        elif event.button == 9:   # SDL_CONTROLLER_BUTTON_LEFTSHOULDER
            action = Action.PREVIOUS
        elif event.button == 10:   # SDL_CONTROLLER_BUTTON_RIGHTSHOULDER
            action = Action.NEXT
        elif can_go_back and event.button in (1, 3):  # B/Y
            action = Action.BACK
        elif event.button in (0, 1, 2, 3):  # A/B/X/Y: na BIOS qualquer um dos quatro confirma
            action = Action.CONFIRM

    if action is None:
        return None

    now = pygame.time.get_ticks()
    if now - _last_ms.get(action, 0) < _DEBOUNCE_MS:
        return None
    _last_ms[action] = now
    return action
