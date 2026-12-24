"""The one window of the launcher, from the Sony screen to the menu.

Everything is drawn by the graphics card: the intro through
src.psx.gpurender, on this same renderer, and the menu as textures. If the
platform has no renderer, both fall back to a plain pygame surface. The window
is only closed to hand the screen over to an app.
"""

import logging

import pygame
from pygame._sdl2 import video

from src.psx.gpurender import open_renderer

log = logging.getLogger("ps1.display")

_BLEND = 1  # SDL_BLENDMODE_BLEND


class Display:
    def __init__(self, surface: pygame.Surface | None, renderer: video.Renderer | None = None,
                 size: tuple[int, int] | None = None) -> None:
        self.surface = surface
        self.renderer = renderer
        self.size = size or surface.get_size()
        # by the surface itself, which the entry keeps alive
        self._textures: dict[int, tuple[pygame.Surface, video.Texture]] = {}

    def image(self, image: pygame.Surface, pos: tuple[int, int], opacity: int = 255, level: int = 255,
              size: tuple[int, int] | None = None) -> None:
        """Draws an image that never changes. opacity and level (brightness) go
        from 0 to 255; size stretches it."""
        size = size or image.get_size()
        if self.renderer is None:
            if size != image.get_size():
                image = pygame.transform.smoothscale(image.convert(32, pygame.SRCALPHA), size)
            if level < 255:
                image = image.copy()
                image.fill((level, level, level, 255), special_flags=pygame.BLEND_RGBA_MULT)
            image.set_alpha(opacity)
            self.surface.blit(image, pos)
            return
        if id(image) not in self._textures:
            texture = video.Texture(self.renderer, image.get_size(), static=True, scale_quality=1)
            texture.update(image.convert(32, pygame.SRCALPHA))
            texture.blend_mode = _BLEND
            self._textures[id(image)] = image, texture
        texture = self._textures[id(image)][1]
        texture.alpha = opacity
        texture.color = (level, level, level)
        self.renderer.blit(texture, pygame.Rect(pos, size))

    def present(self) -> None:
        if self.renderer is None:
            pygame.display.flip()
        else:
            self.renderer.present()

    def close(self) -> None:
        """Lets go of the screen. The textures go before their renderer."""
        self._textures.clear()
        self.renderer = self.surface = None
        pygame.display.quit()


def open_display(size: tuple[int, int], flags: int = 0) -> Display:
    pygame.display.init()
    renderer = open_renderer(size, flags)
    pygame.display.set_caption("PS1 Launcher")
    pygame.mouse.set_visible(False)
    return Display(None if renderer else pygame.display.get_surface(), renderer, size)
