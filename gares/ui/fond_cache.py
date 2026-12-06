"""Fond (carte de Paris, plan réel) rendu UNE fois dans une image en mémoire, puis seulement déplacé pendant un geste."""
from __future__ import annotations

from typing import Callable

import pygame


class FondCache:
    def __init__(self) -> None:
        self.image: pygame.Surface | None = None
        self.cle = None
        self.etat: tuple[float, float, float] | None = None   # caméra (z, dx, dy) au moment du rendu
        self.rendus = 0                                        # nombre de rendus complets (tests, mesures)

    def invalider(self) -> None:
        self.image = None

    def dessiner(self, surf: pygame.Surface, rect: pygame.Rect, cle, camera, rendre: Callable[[], pygame.Surface],
                 geste_en_cours: bool, fond=None) -> None:
        """Colle le fond dans rect. `rendre()` produit l'image complète (taille de rect) pour la caméra actuelle."""
        etat = (camera.z, camera.dx, camera.dy)
        if self.image is None or self.cle != cle or (not geste_en_cours and etat != self.etat):
            self.image, self.cle, self.etat = rendre(), cle, etat
            self.rendus += 1
            surf.blit(self.image, rect.topleft)
            return
        coller_transforme(surf, self.image, rect, self.etat, camera, fond)


def coller_transforme(surf: pygame.Surface, image: pygame.Surface, rect: pygame.Rect, etat0, camera, fond) -> None:
    """Colle l'image rendue avec l'ancienne caméra, déplacée et mise à l'échelle pour la caméra actuelle."""
    z0, dx0, dy0 = etat0
    f = camera.z / z0
    cx, cy = camera.cx, camera.cy
    x = cx + (rect.x - cx - dx0) * f + camera.dx
    y = cy + (rect.y - cy - dy0) * f + camera.dy
    clip = surf.get_clip()
    surf.set_clip(rect)
    if fond is not None:
        surf.fill(fond, rect)   # bords découverts pendant le geste : couleur du fond
    if abs(f - 1) < 1e-6:
        surf.blit(image, (round(x), round(y)))
    else:
        w, h = image.get_size()
        surf.blit(pygame.transform.scale(image, (max(1, round(w * f)), max(1, round(h * f)))), (round(x), round(y)))
    surf.set_clip(clip)


class ImageGeste:
    """Pendant un geste (glisser, deux doigts, pincement, molette) : la vue entière (carte ou plan) n'est rendue qu'UNE fois, au début du geste."""

    def __init__(self) -> None:
        self.image: pygame.Surface | None = None
        self.etat: tuple[float, float, float] | None = None
        self.cle = None
        self.captures = 0   # nombre d'images capturées (tests, mesures)

    @property
    def prete(self) -> bool:
        return self.image is not None

    def coller(self, surf: pygame.Surface, vue, cle, fond) -> bool:
        """Vrai si l'image du geste a été collée (rien d'autre à dessiner) ; faux hors geste."""
        if not vue.gestes.geste_actif:
            self.image = None
            return False
        if self.image is None or self.cle != cle:
            return False
        coller_transforme(surf, self.image, vue.rect, self.etat, vue.camera, fond)
        return True

    def capturer(self, surf: pygame.Surface, vue, cle) -> None:
        """Au début d'un geste, garde l'image qui vient d'être rendue (si la mise en page est à jour)."""
        if not vue.gestes.geste_actif or vue.gestes.sale or (self.image is not None and self.cle == cle):
            return
        r = vue.rect.clip(surf.get_rect())
        if r.size != vue.rect.size:
            return
        self.image, self.etat, self.cle = surf.subsurface(r).copy(), (vue.camera.z, vue.camera.dx, vue.camera.dy), cle
        self.captures += 1
