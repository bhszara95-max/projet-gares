"""Widgets du panneau : bouton, interrupteur, curseur, segments. Dessinés à la main (aucun widget système)."""
from __future__ import annotations

from typing import Callable

import pygame

from .. import style
from . import rendu as R


class Widget:
    def __init__(self, rect: pygame.Rect) -> None:
        self.rect = pygame.Rect(rect)
        self.survol = 0.0  # 0 → 1, animé
        self.visible: Callable[[], bool] | None = None   # None : toujours visible

    def est_visible(self) -> bool:
        return self.visible is None or self.visible()

    def maj(self, dt: float, souris: tuple[int, int]) -> None:
        cible = 1.0 if self.rect.collidepoint(souris) else 0.0
        self.survol += (cible - self.survol) * min(1.0, dt / style.D_SURVOL)

    def evenement(self, e: pygame.event.Event) -> bool:
        return False

    def dessiner(self, surf: pygame.Surface, th) -> None: ...


class Bouton(Widget):
    def __init__(self, rect, libelle: str, action: Callable[[], None], principal: bool = False,
                 actif: Callable[[], bool] | None = None, icone: str | None = None,
                 visible: Callable[[], bool] | None = None) -> None:
        super().__init__(rect)
        self.libelle, self.action, self.principal, self.actif, self.icone = libelle, action, principal, actif, icone
        self.visible = visible

    def evenement(self, e) -> bool:
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.rect.collidepoint(e.pos):
            self.action()
            return True
        return False

    def dessiner(self, surf, th) -> None:
        on = self.actif() if self.actif else False
        rayon = 6
        if self.principal or on:
            fond = R.melange(th.accent, (0, 0, 0), .12 * self.survol)   # Apple : le bouton fonce au survol
            R.rect_arrondi(surf, fond, self.rect, rayon)
            coul = th.sur_accent
        else:
            fond = R.melange(th.panneau, th.texte, .07 + .05 * self.survol)
            R.rect_arrondi(surf, fond, self.rect, rayon)
            coul = th.accent
        lab = (self.icone + "  " if self.icone else "") + self.libelle
        R.texte(surf, lab, self.rect.center, style.T_PETIT + 1, coul, style.CHIFFRES_GRAS, "center")


class Repli(Widget):
    """En-tête cliquable d'une section repliable (« Réglages avancés ») : trait fin, libellé, chevron."""

    def __init__(self, rect, libelle: str, lire: Callable[[], bool], basculer: Callable[[], None]) -> None:
        super().__init__(rect)
        self.libelle, self.lire, self.basculer = libelle, lire, basculer
        self.angle = 1.0 if lire() else 0.0   # 0 : fermé (chevron →), 1 : ouvert (chevron ↓)

    def maj(self, dt, souris) -> None:
        super().maj(dt, souris)
        self.angle += ((1.0 if self.lire() else 0.0) - self.angle) * min(1.0, dt / style.D_SURVOL)

    def evenement(self, e) -> bool:
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.rect.collidepoint(e.pos):
            self.basculer()
            return True
        return False

    def dessiner(self, surf, th) -> None:
        trait = R.melange(th.panneau, th.texte, .08)
        pygame.draw.line(surf, trait, (self.rect.x, self.rect.y), (self.rect.right, self.rect.y), 1)
        coul = R.melange(th.texte_doux, th.texte, self.survol)
        R.texte(surf, self.libelle.upper(), (self.rect.x, self.rect.centery + 2), style.T_MINI, coul,
                style.CHIFFRES_GRAS, "midleft")
        R.chevron(surf, coul, (self.rect.right - 6, self.rect.centery + 2), self.angle * 1.5708, 5, 2)


class Interrupteur(Widget):
    def __init__(self, rect, libelle: str, lire: Callable[[], bool], basculer: Callable[[], None]) -> None:
        super().__init__(rect)
        self.libelle, self.lire, self.basculer = libelle, lire, basculer
        self.pos = 1.0 if lire() else 0.0

    def maj(self, dt, souris) -> None:
        super().maj(dt, souris)
        self.pos += ((1.0 if self.lire() else 0.0) - self.pos) * min(1.0, dt * 14)

    def evenement(self, e) -> bool:
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.rect.collidepoint(e.pos):
            self.basculer()
            return True
        return False

    def dessiner(self, surf, th) -> None:
        R.texte(surf, self.libelle, (self.rect.x, self.rect.centery), style.T_PETIT + 1, th.texte, style.TEXTE, "midleft")
        piste = pygame.Rect(0, 0, 44, 26)
        piste.midright = self.rect.midright
        coul = R.melange(R.melange(th.panneau, th.texte, .14), th.accent, self.pos)
        R.rect_arrondi(surf, coul, piste, 13)
        cx = piste.x + 13 + self.pos * (piste.w - 26)
        R.disque(surf, R.melange(coul, (0, 0, 0), .2), (cx, piste.centery + 1), 11)   # petite ombre
        R.disque(surf, (255, 255, 255), (cx, piste.centery), 11)


class Curseur(Widget):
    def __init__(self, rect, libelle: str, mini: float, maxi: float, lire: Callable[[], float],
                 ecrire: Callable[[float], None], fmt: str = "{:.2f}", pas: float | None = None) -> None:
        super().__init__(rect)
        self.libelle, self.mini, self.maxi, self.lire, self.ecrire, self.fmt, self.pas = libelle, mini, maxi, lire, ecrire, fmt, pas
        self.glisse = False

    def _piste(self) -> pygame.Rect:
        return pygame.Rect(self.rect.x, self.rect.bottom - 10, self.rect.w, 4)

    def _depuis_x(self, x: int) -> None:
        p = self._piste()
        t = max(0.0, min(1.0, (x - p.x) / p.w))
        v = self.mini + t * (self.maxi - self.mini)
        if self.pas:
            v = round(v / self.pas) * self.pas
        self.ecrire(v)

    def evenement(self, e) -> bool:
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.rect.inflate(0, 8).collidepoint(e.pos):
            self.glisse = True
            self._depuis_x(e.pos[0])
            return True
        if e.type == pygame.MOUSEBUTTONUP and e.button == 1:
            self.glisse = False
        if e.type == pygame.MOUSEMOTION and self.glisse:
            self._depuis_x(e.pos[0])
            return True
        return False

    def dessiner(self, surf, th) -> None:
        R.texte(surf, self.libelle, (self.rect.x, self.rect.y), style.T_PETIT, th.texte_doux, style.TEXTE)
        R.texte(surf, self.fmt.format(self.lire()).replace(".", ","), (self.rect.right, self.rect.y), style.T_PETIT, th.texte,
                style.CHIFFRES, "topright")
        p = self._piste()
        R.rect_arrondi(surf, R.melange(th.panneau, th.texte, .12), p, 2)
        t = (self.lire() - self.mini) / ((self.maxi - self.mini) or 1)
        plein = pygame.Rect(p.x, p.y, max(2, int(p.w * t)), p.h)
        R.rect_arrondi(surf, th.accent, plein, 2)
        R.disque(surf, R.melange(th.panneau, (0, 0, 0), .25), (plein.right, p.centery + 1), 10)   # petite ombre
        R.disque(surf, (255, 255, 255), (plein.right, p.centery), 9 + self.survol)


class Segments(Widget):
    def __init__(self, rect, options: list[tuple[str, str]], lire: Callable[[], str], ecrire: Callable[[str], None]) -> None:
        super().__init__(rect)
        self.options, self.lire, self.ecrire = options, lire, ecrire
        self.x_anim: float | None = None

    def _cases(self) -> list[pygame.Rect]:
        w = self.rect.w / len(self.options)
        return [pygame.Rect(round(self.rect.x + i * w), self.rect.y, round(w), self.rect.h) for i in range(len(self.options))]

    def evenement(self, e) -> bool:
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.rect.collidepoint(e.pos):
            for (cle, _), r in zip(self.options, self._cases()):
                if r.collidepoint(e.pos):
                    self.ecrire(cle)
            return True
        return False

    def maj(self, dt, souris) -> None:
        super().maj(dt, souris)
        cases = self._cases()
        idx = [c for c, _ in self.options].index(self.lire()) if self.lire() in [c for c, _ in self.options] else 0
        cible = cases[idx].x
        self.x_anim = cible if self.x_anim is None else self.x_anim + (cible - self.x_anim) * min(1.0, dt * 16)

    def dessiner(self, surf, th) -> None:
        # contrôle segmenté d'Apple : piste grise, case choisie blanche avec une ombre légère
        R.rect_arrondi(surf, R.melange(th.panneau, th.texte, .08), self.rect, 6)
        cases = self._cases()
        sel = pygame.Rect(round(self.x_anim or cases[0].x), self.rect.y, cases[0].w, self.rect.h).inflate(-4, -4)
        R.ombre(surf, sel, 4, 4, 60, 1)
        R.rect_arrondi(surf, (255, 255, 255), sel, 4)
        for (cle, lab), r in zip(self.options, cases):
            on = cle == self.lire()
            R.texte(surf, lab, r.center, style.T_PETIT, th.texte if on else th.texte_doux,
                    style.CHIFFRES_GRAS if on else style.TEXTE, "center")

