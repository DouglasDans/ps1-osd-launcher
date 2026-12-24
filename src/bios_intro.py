"""Sony intro recreated from the PS1 BIOS.

Replays assets/bios_intro.trace (recorded from the BIOS by tools/psxtrace):
the GPU commands are drawn field by field, against the wall clock, the way an
upscaling emulator would (output resolution, progressive, true color;
textures replaced by HD versions when available, JINC2-filtered otherwise).
They are drawn by the graphics card (src.psx.gpurender) when SDL can open a
renderer on the display, or on the CPU (src.psx.hires) otherwise. The jingle
is synthesized from the same trace while it plays (src.psx.live_audio).

The Sony screen holds while the BIOS waits for the drive. Here the wait stands
for the system's own boot: the drive answers "no disc" once ready() says so,
and never before disc_check seconds. The BIOS then needs ~2.6s more to
generate its menu banners and cuts to the menu; the trace ends at that cut,
with the end of the jingle still sounding. The caller stops the audio with
stop_audio(). It draws on the renderer it is given, in the window that is
already open, and leaves the last picture there; without one, it opens its own
and leaves the display as a plain surface (pygame.display.get_surface()).

The picture keeps the console's 4:3 proportions. Its edges are a flat color,
which is extended to the sides of a wider screen.
"""

import logging
import os
import time
from collections.abc import Callable

import pygame
from pygame._sdl2 import video

from src.psx import replay, textures
from src.psx.gpurender import RendererGPU, close_renderer, display_flags, open_renderer
from src.psx.hires import HiResGPU
from src.psx.live_audio import LiveAudio
from src.psx.spu import SAMPLE_RATE
from src.psx.trace import Field, load

log = logging.getLogger("ps1.bios_intro")

# the Sony screen is 640x480 (interlaced on the console)
_NATIVE_W, _NATIVE_H = 640, 480

# The recording is of the SCPH-5501, with the TM under the diamond. It goes where
# the SCPH-7001 has it, after "ENTERTAINMENT": same baseline and same spacing,
# in proportion to the size of the lettering.
_TM_CORNERS = ((340, 359), (364, 359), (340, 371), (364, 371))
_TM_MOVE = (109, 69)

_READY_POLL = 0.5  # seconds between calls to ready()

_live: LiveAudio | None = None


def picture_size(screen_size: tuple[int, int], stretch: bool = False) -> tuple[int, int]:
    """The largest 4:3 picture that fits the screen, or all of it."""
    w, h = screen_size
    if stretch:
        return w, h
    scale = min(w / _NATIVE_W, h / _NATIVE_H)
    return round(_NATIVE_W * scale), round(_NATIVE_H * scale)


def move_trademark(fields: list[Field]) -> int:
    """Changes the corners of the TM's quads. Returns how many there were."""
    old = [y << 16 | x for x, y in _TM_CORNERS]
    new = [y + _TM_MOVE[1] << 16 | x + _TM_MOVE[0] for x, y in _TM_CORNERS]
    moved = 0
    for field in fields:
        for i in range(len(field.gpu) - 6):  # corners alternate with texture coordinates
            if field.gpu[i][1] == old[0] and [word for _, word in field.gpu[i:i + 7:2]] == old:
                for n, corner in enumerate(new):
                    field.gpu[i + 2 * n] = field.gpu[i][0], corner
                moved += 1
    return moved


def play(screen: pygame.Surface, trace_path: str, audio_path: str | None = None,
         resolution: tuple[int, int] | None = None, texture_filter: str = "jinc2",
         background: str | None = None, background_seconds: float = 0.0,
         textures_dir: str | None = None, use_gpu: bool = True, disc_check: float = 0.0,
         ready: Callable[[], bool] | None = None, max_wait: float = 60.0,
         renderer: video.Renderer | None = None, stretch: bool = False) -> bool:
    """Plays the intro up to the cut to the BIOS menu, then shows background
    for background_seconds. Returns False when the trace isn't available, so
    the caller can fall back to something else.

    audio_path is a recording to play instead of synthesizing the jingle.
    disc_check is how many seconds the drive takes to answer "no disc", at
    least: it also waits for ready(), up to max_wait seconds.
    renderer is the one already open on the screen's window, which stays as
    it is; without it, the display is switched to one and back (use_gpu).
    textures_dir holds HD texture replacements (src.psx.textures).
    stretch fills the screen, like a 4:3 console on a widescreen TV.
    resolution is the internal rendering resolution of the CPU renderer
    (default: the picture's); a lower one is scaled up to the screen."""
    if not os.path.exists(trace_path):
        log.warning("Trace da intro não encontrado: %s", trace_path)
        return False
    try:
        trace = load(trace_path)
    except (OSError, ValueError):
        log.exception("Trace da intro inválido: %s", trace_path)
        return False
    move_trademark(trace.fields)

    global _live
    stop_audio()
    if audio_path is None:  # starts synthesizing while the textures load
        _live = LiveAudio(trace_path, trace, max_wait=max(max_wait, disc_check))
    size, flags = screen.get_size(), display_flags(screen)
    hd = textures.load(textures_dir) if textures_dir else {}
    shared = renderer is not None
    if renderer is None and use_gpu:
        renderer = open_renderer(size, flags)
    if renderer is not None:
        w, h = picture_size(size, stretch)
        gpu = RendererGPU(renderer, (w, h), screen_size=size, texture_filter=texture_filter, replacements=hd)
    else:
        w, h = resolution or picture_size(size, stretch)
        gpu = HiResGPU(scale=(w / _NATIVE_W, h / _NATIVE_H), texture_filter=texture_filter, replacements=hd)
    t0 = time.perf_counter()
    gpu.prepare(trace)
    log.info("Reproduzindo intro da BIOS: %d fields, %dx%d na %s, %d texturas HD, filtro %s (preparo %.2fs)",
             len(trace.fields), w, h, "GPU" if renderer else "CPU", len(hd), texture_filter,
             time.perf_counter() - t0)
    if _live is not None:
        if not _live.wait_ready():
            log.warning("Síntese de áudio lenta para começar")
        _live.start()
    else:
        sound = _load_sound(audio_path)
        if sound:
            sound.play()

    wait = _DiscWait(disc_check, ready, max(max_wait, disc_check))
    if renderer is not None:
        _run(trace, gpu, gpu.show, wait)
        image = _load_background(background, size) if background else None
        if image is not None:
            bg = video.Texture.from_surface(renderer, image)
            renderer.target = None
            renderer.blit(bg, pygame.Rect((0, 0), size))
            renderer.present()
            _wait(background_seconds)
        gpu.release()
        if shared:
            log.info("Intro da BIOS encerrada")
            return True
        del gpu, renderer
        screen = close_renderer(size, flags)
        if image is not None:  # keep the background up while the menu loads
            screen.blit(image, (0, 0))
            pygame.display.flip()
    else:
        _run(trace, gpu, lambda frame: _blit(screen, frame, stretch), wait)
        image = _load_background(background, size) if background else None
        if image is not None:
            screen.blit(image, (0, 0))
            pygame.display.flip()
            _wait(background_seconds)
    log.info("Intro da BIOS encerrada")
    return True


def stop_audio() -> None:
    """Silences the jingle and frees the audio device for the apps."""
    global _live
    if _live is not None:
        _live.stop()
        _live = None
    if pygame.mixer.get_init():
        pygame.mixer.quit()


def _load_background(path: str, size: tuple[int, int]) -> pygame.Surface | None:
    try:
        return pygame.transform.smoothscale(pygame.image.load(path), size)
    except (pygame.error, FileNotFoundError):
        log.warning("Fundo da BIOS não encontrado: %s", path)
        return None


def _wait(seconds: float) -> None:
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        pygame.event.get()
        time.sleep(min(0.01, max(0.0, end - time.perf_counter())))


def _load_sound(path: str) -> pygame.mixer.Sound | None:
    if not os.path.exists(path):
        log.warning("Áudio da intro não encontrado: %s — intro sem som", path)
        return None
    try:
        pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=2, buffer=1024)
        return pygame.mixer.Sound(path)
    except pygame.error:
        log.exception("Mixer indisponível — intro sem som")
        return None


def _blit(screen: pygame.Surface, image, stretch: bool = False) -> None:
    h, w = image.shape[:2]
    surf = pygame.image.frombuffer(image, (w, h), "RGB")
    size = picture_size(screen.get_size(), stretch)
    if (w, h) != size:
        surf = pygame.transform.smoothscale(surf, size)
    screen.fill(image[0, 0].tolist())  # the flat edge color, extended to the sides
    screen.blit(surf, ((screen.get_width() - size[0]) // 2, (screen.get_height() - size[1]) // 2))
    pygame.display.flip()


class _DiscWait:
    """Decides when the drive answers."""

    def __init__(self, at_least: float, ready: Callable[[], bool] | None, at_most: float) -> None:
        self._at_least, self._at_most = at_least, at_most
        self._ready = ready
        self._next_poll = 0.0

    def over(self, waited: float) -> bool:
        if waited < self._at_least:
            return False
        if self._ready is None:
            return True
        if waited >= self._at_most:
            log.warning("Sistema não ficou pronto em %.0fs — seguindo para o menu", self._at_most)
            return True
        if waited < self._next_poll:
            return False
        self._next_poll = waited + _READY_POLL
        return self._ready()


def _run(trace, gpu, show, wait: _DiscWait) -> None:
    """Replays the fields against the wall clock; show(frame) puts a changed
    picture on screen. The clock of the recording stops during the disc wait."""
    rate = replay.field_rate(trace)
    total = len(trace.fields)
    hold_at = replay.disc_check_field(trace)  # None once the drive has answered
    behind = [0]  # fields before this one won't be shown: draw only the latest
    frames = replay.video(trace, gpu=gpu, skip=lambda i: i < behind[0])

    shown, image, drawn = -1, None, None
    flips, worst_late = 0, 0.0
    t0 = time.perf_counter()
    while True:
        pygame.event.get()
        elapsed = time.perf_counter() - t0

        if hold_at is not None and elapsed * rate >= hold_at:
            waited = elapsed - hold_at / rate
            if shown == hold_at - 1 and wait.over(waited):
                waited = time.perf_counter() - t0 - hold_at / rate  # ready() may take a while
                if _live is not None:
                    _live.release(waited)
                t0 += waited
                hold_at = None
                log.info("Espera do disco: %.1fs", waited)
                continue
            elapsed = (hold_at - 0.5) / rate

        target = min(int(elapsed * rate), total - 1)
        behind[0] = target
        while shown < target:
            image = next(frames)
            shown += 1

        if image is not drawn:
            show(image)
            drawn = image
            flips += 1
            worst_late = max(worst_late, time.perf_counter() - (t0 + (shown + 1) / rate))

        if elapsed >= total / rate:
            # late = drawn after the next field was due (frames were skipped)
            log.info("Intro: %d quadros desenhados, pior atraso %.0f ms", flips, worst_late * 1000)
            return
        next_field = t0 + (shown + 1) / rate
        time.sleep(max(0.0, min(next_field - time.perf_counter(), 0.01)) or (0.01 if hold_at == shown + 1 else 0.0))
