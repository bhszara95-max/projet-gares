"""Caméra commune de la carte et des plans : zoom + décalage."""
from __future__ import annotations

import math
import os
import sys
import time

ZOOM_MIN, ZOOM_MAX = 1.0, 6.0
PAS_MOLETTE = 1.2      # facteur de zoom par cran de molette
ZOOM_DOUBLE_CLIC = 2.0
PIXELS_PAR_UNITE = 40  # glisser à deux doigts : px de déplacement par unité de défilement
PAS_MAX = 80           # px au plus par événement
WEB = sys.platform == "emscripten"
# Pincement : zoom continu, facteur = exp(K · y). Windows et le navigateur n'envoient pas la même échelle, d'où deux constantes
K_PINCEMENT_PC = 2 * math.log(PAS_MOLETTE)   # 0,36 par cran : comme avant, mais sans grands sauts
K_PINCEMENT_WEB = 1.0                         # 1 % de zoom par pixel de deltaY (comme le zoom du navigateur)
PINCEMENT_MAX = 1.25   # facteur au plus par événement : jamais de grand saut


def interpreter_molette(px: float, py: float, ctrl: bool, web: bool = WEB) -> tuple:
    """Que veut dire un événement MOUSEWHEEL ?"""
    if ctrl:
        k = K_PINCEMENT_WEB if web else K_PINCEMENT_PC
        f = math.exp(k * py)
        return ("zoom", max(1 / PINCEMENT_MAX, min(PINCEMENT_MAX, f)))
    cran_entier = abs(px) < 1e-6 and abs(py) >= 1 - 1e-6 and abs(py - round(py)) < 1e-6
    if cran_entier:
        return ("zoom", PAS_MOLETTE ** max(-3.0, min(3.0, py)))
    borne = lambda d: max(-PAS_MAX, min(PAS_MAX, d))  # noqa: E731
    return ("deplacer", borne(-px * PIXELS_PAR_UNITE), borne(py * PIXELS_PAR_UNITE))


def installer_pincement_navigateur() -> None:
    """Navigateur : un pincement du pavé tactile arrive comme un événement wheel avec ctrlKey, mais SDL ne transmet pas ce Ctrl."""
    if not WEB:
        return
    try:
        __import__("platform").window.eval(
            "window.garesPince = -1e9; window.addEventListener('wheel', function (e) {"
            " if (e.ctrlKey) { window.garesPince = performance.now(); e.preventDefault(); } },"
            " {passive: false, capture: true});")
    except Exception:
        pass


def pincement_navigateur() -> bool:
    """Navigateur : l'événement de molette en cours vient-il d'un pincement (wheel avec ctrlKey) ?"""
    if not WEB:
        return False
    try:
        w = __import__("platform").window
        return float(w.performance.now()) - float(w.garesPince) < 100
    except Exception:
        return False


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
    """Molette = zoom centré sur la souris."""
    SEUIL_GLISSER = 5      # px avant qu'un appui devienne un glisser
    DOUBLE_CLIC = .35      # s
    FIN_GESTE = .15        # s sans défilement ni pincement : le geste est fini

    def __init__(self, vue) -> None:
        self.vue = vue
        self.appui: tuple[float, float] | None = None
        self.prec: tuple[float, float] = (0.0, 0.0)
        self.glisse = False
        self.dernier: tuple[float, tuple[float, float]] = (-1.0, (0.0, 0.0))
        self.t_geste = -1.0   # instant du dernier défilement / pincement
        self.deja_bouge = False  # premier zoom ou déplacement fait : plus d'indication des gestes
        self.sale = False     # la caméra a bougé : mise en page à refaire
        self.journal = bool(os.environ.get("GARES_GESTES"))   # python main.py --gestes : diagnostic

    @property
    def en_cours(self) -> bool:
        return self.glisse

    @property
    def geste_actif(self) -> bool:
        """Glisser, défilement à deux doigts ou pincement en cours : le fond est seulement déplacé (FondCache)."""
        return self.glisse or time.monotonic() - self.t_geste < self.FIN_GESTE

    def _changer(self, ok: bool) -> None:
        if ok:
            self.sale = True
            self.deja_bouge = True   # l'indication « Pincez… glissez… » disparaît

    def appliquer(self) -> None:
        """Refait la mise en page si la caméra a bougé."""
        if self.sale:
            self.sale = False
            self.vue.camera_changee()

    def evenement(self, e) -> tuple[str, tuple[float, float]] | None:
        """« clic » (à transmettre à la vue), « consomme » (geste de caméra) ou None (pas pour la caméra)."""
        import pygame
        v, cam = self.vue, self.vue.camera
        if e.type == pygame.MOUSEWHEEL:
            pos = v.app.souris
            if not v.rect.collidepoint(pos):
                return None
            px, py = getattr(e, "precise_x", float(e.x)), getattr(e, "precise_y", float(e.y))
            ctrl = bool(pygame.key.get_mods() & pygame.KMOD_CTRL) or pincement_navigateur()
            sens = interpreter_molette(px, py, ctrl)
            self.t_geste = time.monotonic()
            if self.journal:
                print(f"molette x={px:+.3f} y={py:+.3f} ctrl={ctrl} flipped={getattr(e, 'flipped', '?')} -> {sens}")
            if sens[0] == "zoom":
                self._changer(cam.zoomer(sens[1], pos))
            else:
                self._changer(cam.deplacer(sens[1], sens[2]))
            return ("consomme", pos)
        if e.type == getattr(pygame, "MULTIGESTURE", -1) and abs(getattr(e, "pinched", 0.0)) > 1e-4:
            pos = v.app.souris
            if v.rect.collidepoint(pos):
                self.t_geste = time.monotonic()
                self._changer(cam.zoomer(1 + max(-.5, min(.5, e.pinched * 4)), pos))
                return ("consomme", pos)
            return None
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and v.rect.collidepoint(e.pos):
            self.appliquer()   # un clic vise ce qui est à l'écran : la mise en page doit être à jour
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
            self.appliquer()
            clic = not self.glisse
            self.appui, self.glisse = None, False
            return ("clic", e.pos) if clic else ("consomme", e.pos)
        return None
