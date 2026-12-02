"""Caméra commune de la carte et des plans : zoom + décalage.

La caméra ne grossit pas l'image : elle déplace les POSITIONS (gares, zones, couloirs, quais), puis chaque vue
recalcule sa mise en page en pixels. Les textes, les pictos et les cadres des zones gardent donc leur taille
(toujours lisibles), et la place gagnée au zoom laisse afficher plus de détails (par exemple tous les numéros
de voies au lieu d'un sur deux).

Transformation (c = centre du cadre, z = zoom, d = décalage) :
    écran = c + (p − c) · z + d          monde = c + (écran − c − d) / z
Bornes : z ∈ [ZOOM_MIN, ZOOM_MAX] ; |d| ≤ (z − 1) · demi-taille du cadre, si bien que le cadre zoomé couvre
toujours le cadre visible : on ne peut pas perdre le plan hors de l'écran (à z = 1, aucun décalage).
"""
from __future__ import annotations

import math
import time

ZOOM_MIN, ZOOM_MAX = 1.0, 6.0
PAS_MOLETTE = 1.2      # facteur de zoom par cran de molette
ZOOM_DOUBLE_CLIC = 2.0
PAS_BOUTON = 1.5       # facteur des boutons + / −


class Camera:
    def __init__(self, zmin: float = ZOOM_MIN, zmax: float = ZOOM_MAX) -> None:
        self.zmin, self.zmax = zmin, zmax
        self.z, self.dx, self.dy = 1.0, 0.0, 0.0
        self.cx = self.cy = 0.0
        self.w = self.h = 1.0

    # -- cadre et transformation ------------------------------------------------------------------
    def cadrer(self, x: float, y: float, w: float, h: float) -> None:
        """Le cadre visible (en pixels logiques). Le zoom et le décalage sont gardés, puis bornés."""
        self.cx, self.cy, self.w, self.h = x + w / 2, y + h / 2, max(1.0, w), max(1.0, h)
        self.borner()

    def vers_ecran(self, p: tuple[float, float]) -> tuple[float, float]:
        return (self.cx + (p[0] - self.cx) * self.z + self.dx, self.cy + (p[1] - self.cy) * self.z + self.dy)

    def vers_monde(self, s: tuple[float, float]) -> tuple[float, float]:
        return (self.cx + (s[0] - self.cx - self.dx) / self.z, self.cy + (s[1] - self.cy - self.dy) / self.z)

    @property
    def etat(self) -> tuple[float, float, float]:
        return (round(self.z, 4), round(self.dx, 2), round(self.dy, 2))

    @property
    def identite(self) -> bool:
        return self.z == 1.0 and self.dx == 0.0 and self.dy == 0.0

    # -- actions (renvoient True si la vue a changé) ------------------------------------------------
    def borner(self) -> None:
        self.z = min(self.zmax, max(self.zmin, self.z))
        mx, my = (self.z - 1) * self.w / 2, (self.z - 1) * self.h / 2
        self.dx = min(mx, max(-mx, self.dx))
        self.dy = min(my, max(-my, self.dy))

    def zoomer(self, facteur: float, centre: tuple[float, float]) -> bool:
        """Zoom centré sur un point de l'écran : ce point reste sous la souris (sauf aux bornes)."""
        avant = self.etat
        p = self.vers_monde(centre)
        self.z = min(self.zmax, max(self.zmin, self.z * facteur))
        self.dx = centre[0] - self.cx - (p[0] - self.cx) * self.z
        self.dy = centre[1] - self.cy - (p[1] - self.cy) * self.z
        self.borner()
        return self.etat != avant

    def deplacer(self, ddx: float, ddy: float) -> bool:
        avant = self.etat
        self.dx += ddx
        self.dy += ddy
        self.borner()
        return self.etat != avant

    def recentrer(self) -> bool:
        avant = self.etat
        self.z, self.dx, self.dy = 1.0, 0.0, 0.0
        return self.etat != avant


class Gestes:
    """Molette = zoom centré sur la souris ; glisser = déplacer ; double-clic sur le fond = zoomer ;
    pincement (écran tactile, pavé tactile du navigateur) = zoom. Un appui relâché sans glisser est un clic,
    renvoyé à la vue. La vue fournit : rect, camera, app.souris, element_sous(pos), camera_changee()."""
    SEUIL_GLISSER = 5      # px avant qu'un appui devienne un glisser
    DOUBLE_CLIC = .35      # s

    def __init__(self, vue) -> None:
        self.vue = vue
        self.appui: tuple[float, float] | None = None
        self.prec: tuple[float, float] = (0.0, 0.0)
        self.glisse = False
        self.dernier: tuple[float, tuple[float, float]] = (-1.0, (0.0, 0.0))

    @property
    def en_cours(self) -> bool:
        return self.glisse

    def _changer(self, ok: bool) -> None:
        if ok:
            self.vue.camera_changee()

    def evenement(self, e) -> tuple[str, tuple[float, float]] | None:
        """« clic » (à transmettre à la vue), « consomme » (geste de caméra) ou None (pas pour la caméra)."""
        import pygame
        v, cam = self.vue, self.vue.camera
        if e.type == pygame.MOUSEWHEEL:
            pos = v.app.souris
            if not v.rect.collidepoint(pos):
                return None
            crans = getattr(e, "precise_y", e.y)
            self._changer(cam.zoomer(PAS_MOLETTE ** max(-3.0, min(3.0, crans)), pos))
            return ("consomme", pos)
        if e.type == getattr(pygame, "MULTIGESTURE", -1) and abs(getattr(e, "pinched", 0.0)) > 1e-4:
            pos = v.app.souris
            if v.rect.collidepoint(pos):
                self._changer(cam.zoomer(1 + max(-.5, min(.5, e.pinched * 4)), pos))
                return ("consomme", pos)
            return None
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and v.rect.collidepoint(e.pos):
            t = time.monotonic()
            t0, p0 = self.dernier
            if t - t0 < self.DOUBLE_CLIC and math.dist(e.pos, p0) < 8 and v.element_sous(e.pos) is None:
                self.dernier, self.appui = (-1.0, (0.0, 0.0)), None
                self._changer(cam.zoomer(ZOOM_DOUBLE_CLIC, e.pos))
                return ("consomme", e.pos)
            self.dernier = (t, e.pos)
            self.appui, self.prec, self.glisse = e.pos, e.pos, False
            return ("consomme", e.pos)
        if e.type == pygame.MOUSEMOTION and self.appui is not None:
            if not self.glisse and math.dist(e.pos, self.appui) > self.SEUIL_GLISSER:
                self.glisse = True
            if self.glisse:
                self._changer(cam.deplacer(e.pos[0] - self.prec[0], e.pos[1] - self.prec[1]))
                self.prec = e.pos
                return ("consomme", e.pos)
            return None
        if e.type == pygame.MOUSEBUTTONUP and e.button == 1 and self.appui is not None:
            clic = not self.glisse
            self.appui, self.glisse = None, False
            return ("clic", e.pos) if clic else ("consomme", e.pos)
        return None
