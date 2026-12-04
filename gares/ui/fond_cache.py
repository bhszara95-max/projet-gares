"""Fond (carte de Paris, plan réel) rendu UNE fois dans une image en mémoire, puis seulement déplacé pendant
un geste (glisser, deux doigts, pincement) : il n'est redessiné qu'à la fin du geste ou si sa clé change
(thème, cadre). Pendant un pincement, l'image est agrandie ou réduite (rapide, sans lissage) le temps du geste.

Si l'image a été rendue avec la caméra (z0, d0), un point de l'image en s0 est, pour la caméra (z, d), en
    s = c + (s0 − c − d0) · z / z0 + d          (c : centre du cadre de la caméra)
d'où la position et l'échelle de l'image à coller. O(1) par image pendant le geste, au lieu de tout redessiner.
"""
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
        z0, dx0, dy0 = self.etat
        f = camera.z / z0
        cx, cy = camera.cx, camera.cy
        x = cx + (rect.x - cx - dx0) * f + camera.dx
        y = cy + (rect.y - cy - dy0) * f + camera.dy
        clip = surf.get_clip()
        surf.set_clip(rect)
        if fond is not None:
            surf.fill(fond, rect)   # bords découverts pendant le geste : couleur du fond
        if abs(f - 1) < 1e-6:
            surf.blit(self.image, (round(x), round(y)))
        else:
            w, h = self.image.get_size()
            surf.blit(pygame.transform.scale(self.image, (max(1, round(w * f)), max(1, round(h * f)))),
                      (round(x), round(y)))
        surf.set_clip(clip)
