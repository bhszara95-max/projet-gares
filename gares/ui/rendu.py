"""Primitives de dessin : texte, traits épais anticrénelés, lueurs, formes arrondies, pictogrammes."""
from __future__ import annotations

import math
from functools import lru_cache

import pygame
from pygame import gfxdraw as gfx

from .. import style

Pt = tuple[float, float]


# --- polices -----------------------------------------------------------------------
@lru_cache(maxsize=64)
def police(chemin: str, taille: int) -> pygame.font.Font:
    return pygame.font.Font(chemin, taille)


# Inter a tous les glyphes utilisés : plus besoin de police de secours
MANQUANTS_GROTESK: set[str] = set()


def _fonte(s: str, fonte):
    if fonte in (style.TITRE, style.TEXTE, style.TEXTE_LEGER) and any(c in MANQUANTS_GROTESK for c in s):
        return style.CHIFFRES_GRAS if fonte == style.TITRE else style.CHIFFRES
    return fonte


def texte(surf: pygame.Surface, s: str, pos: Pt, taille: int = style.T_TEXTE, couleur=(255, 255, 255),
          fonte=style.TEXTE, ancre: str = "topleft", alpha: int = 255) -> pygame.Rect:
    fonte = _fonte(s, fonte)
    img = police(str(fonte), taille).render(s, True, couleur)
    if alpha < 255:
        img.set_alpha(alpha)
    r = img.get_rect(**{ancre: (round(pos[0]), round(pos[1]))})
    surf.blit(img, r)
    return r


def taille_texte(s: str, taille: int, fonte=style.TEXTE) -> tuple[int, int]:
    return police(str(_fonte(s, fonte)), taille).size(s)


def etiquette(surf, s: str, pos: Pt, taille: int, couleur, fond, fonte=style.TEXTE, ancre: str = "midtop",
              alpha: int = 200, marge: int = 10) -> pygame.Rect:
    """Texte sur un petit fond semi-opaque (opacité `alpha`, lisible par-dessus les couloirs et les particules)."""
    w, h = taille_texte(s, taille, fonte)
    r = pygame.Rect(0, 0, w + marge, h + 2)
    setattr(r, ancre, (round(pos[0]), round(pos[1])))
    plaque = pygame.Surface(r.size, pygame.SRCALPHA)
    pygame.draw.rect(plaque, (*fond[:3], alpha), plaque.get_rect(), border_radius=5)
    surf.blit(plaque, r)
    texte(surf, s, r.center, taille, couleur, fonte, "center")
    return r


# --- couleurs ------------------------------------------------------------------------
def melange(a, b, t: float):
    t = max(0.0, min(1.0, t))
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def avec_alpha(c, a: int):
    return (*c[:3], max(0, min(255, int(a))))


# --- lueurs (glow) ---------------------------------------------------------------------
@lru_cache(maxsize=256)
def _degrade(couleur: tuple, rayon: int, additif: bool) -> pygame.Surface:
    """Disque flou radial. Additif : surface RGB (noir = transparent) ; sinon SRCALPHA."""
    base = 48
    s = pygame.Surface((base * 2, base * 2), 0 if additif else pygame.SRCALPHA)
    if additif:
        s.fill((0, 0, 0))
    for r in range(base, 0, -1):
        t = 1 - r / base
        k = t ** 2.2
        if additif:
            pygame.draw.circle(s, tuple(int(c * k) for c in couleur), (base, base), r)
        else:
            pygame.draw.circle(s, (*couleur, int(255 * k)), (base, base), r)
    return pygame.transform.smoothscale(s, (rayon * 2, rayon * 2))


def lueur(surf: pygame.Surface, couleur, centre: Pt, rayon: float, intensite: float = 1.0, additif: bool = True) -> None:
    rayon = max(2, int(rayon))
    c = tuple(int(min(255, x * intensite)) for x in couleur[:3]) if additif else tuple(couleur[:3])
    img = _degrade(c, rayon, additif)
    pos = (centre[0] - rayon, centre[1] - rayon)
    if additif:
        surf.blit(img, pos, special_flags=pygame.BLEND_RGB_ADD)
    else:
        if intensite < 1:
            img = img.copy()
            img.set_alpha(int(255 * intensite))
        surf.blit(img, pos)


# --- traits -----------------------------------------------------------------------------
def ligne(surf: pygame.Surface, couleur, a: Pt, b: Pt, ep: float = 1.0, bouts_ronds: bool = True) -> None:
    """Trait épais anticrénelé (polygone + bords AA), couleur RGB ou RGBA."""
    if ep <= 1.5:
        pygame.draw.aaline(surf, couleur, a, b)
        return
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L * ep / 2, dx / L * ep / 2
    pts = [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)]
    ipts = [(round(x), round(y)) for x, y in pts]
    gfx.aapolygon(surf, ipts, couleur)
    gfx.filled_polygon(surf, ipts, couleur)
    if bouts_ronds:
        disque(surf, couleur, a, ep / 2)
        disque(surf, couleur, b, ep / 2)


def polyligne(surf, couleur, pts: list[Pt], ep: float = 1.0) -> None:
    for a, b in zip(pts, pts[1:]):
        ligne(surf, couleur, a, b, ep)


def polyligne_tirets(surf, couleur, pts: list[Pt], ep: float = 2, tiret: float = 12, espace: float = 7) -> None:
    """Polyligne en tirets réguliers sur toute sa longueur (les tirets ne recommencent pas à chaque sommet)."""
    reste, plein = tiret, True
    for a, b in zip(pts, pts[1:]):
        L = math.dist(a, b)
        s = 0.0
        while s < L:
            d = min(reste, L - s)
            if plein:
                p = (a[0] + (b[0] - a[0]) * s / L, a[1] + (b[1] - a[1]) * s / L)
                q = (a[0] + (b[0] - a[0]) * (s + d) / L, a[1] + (b[1] - a[1]) * (s + d) / L)
                ligne(surf, couleur, p, q, ep)
            s += d
            reste -= d
            if reste <= 1e-6:
                plein = not plein
                reste = tiret if plein else espace


def pointilles(surf, couleur, a: Pt, b: Pt, ep: float = 2, tiret: float = 8, espace: float = 6, phase: float = 0) -> None:
    L = math.dist(a, b)
    if L < 1:
        return
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    s = -(phase % (tiret + espace))
    while s < L:
        s0, s1 = max(0, s), min(L, s + tiret)
        if s1 > s0:
            ligne(surf, couleur, (a[0] + ux * s0, a[1] + uy * s0), (a[0] + ux * s1, a[1] + uy * s1), ep)
        s += tiret + espace


def disque(surf, couleur, c: Pt, r: float) -> None:
    if r < 0.5:
        return
    x, y, r = round(c[0]), round(c[1]), max(1, round(r))
    gfx.aacircle(surf, x, y, r, couleur)
    gfx.filled_circle(surf, x, y, r, couleur)


def cercle(surf, couleur, c: Pt, r: float, ep: float = 1) -> None:
    if ep <= 1:
        gfx.aacircle(surf, round(c[0]), round(c[1]), round(r), couleur)
        return
    arc(surf, couleur, c, r, 0, 2 * math.pi, ep)


def arc(surf, couleur, c: Pt, r: float, a0: float, a1: float, ep: float = 3) -> None:
    """Arc épais (angles en radians, sens horaire à l'écran depuis le haut si a0 = -π/2)."""
    n = max(8, int(abs(a1 - a0) * r / 4))
    ext = [(c[0] + (r + ep / 2) * math.cos(a0 + (a1 - a0) * i / n), c[1] + (r + ep / 2) * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]
    inte = [(c[0] + (r - ep / 2) * math.cos(a0 + (a1 - a0) * i / n), c[1] + (r - ep / 2) * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n, -1, -1)]
    pts = [(round(x), round(y)) for x, y in ext + inte]
    if len(pts) >= 3:
        gfx.aapolygon(surf, pts, couleur)
        gfx.filled_polygon(surf, pts, couleur)


def rect_arrondi(surf, couleur, rect: pygame.Rect, rayon: int = 8, bord: int = 0, couleur_bord=None) -> None:
    rect = pygame.Rect(rect)
    if couleur is not None:
        pygame.draw.rect(surf, couleur, rect, border_radius=rayon)
    if bord and couleur_bord is not None:
        pygame.draw.rect(surf, couleur_bord, rect, width=bord, border_radius=rayon)


@lru_cache(maxsize=128)
def _ombre(w: int, h: int, rayon: int, flou: int, alpha: int) -> pygame.Surface:
    """Ombre douce : plusieurs rectangles arrondis de plus en plus grands et transparents."""
    img = pygame.Surface((w + 2 * flou, h + 2 * flou), pygame.SRCALPHA)
    for k in range(flou, 0, -1):
        a = round(alpha * (1 - k / (flou + 1)) ** 2 / flou * 2.5)
        pygame.draw.rect(img, (0, 0, 0, max(0, min(255, a))), pygame.Rect(flou - k, flou - k, w + 2 * k, h + 2 * k),
                         border_radius=rayon + k)
    return img


def ombre(surf, rect: pygame.Rect, rayon: int = 12, flou: int = 14, alpha: int = 40, dy: int = 4) -> None:
    rect = pygame.Rect(rect)
    surf.blit(_ombre(rect.w, rect.h, rayon, flou, alpha), (rect.x - flou, rect.y - flou + dy))


def carte(surf, th, rect: pygame.Rect, rayon: int = 14, fond=None) -> None:
    """Carte façon Apple : fond blanc, ombre douce, contour très fin."""
    rect = pygame.Rect(rect)
    rayon = max(4, rayon // 2)   # coins peu arrondis
    ombre(surf, rect, rayon, 16, 34, 6)
    pygame.draw.rect(surf, th.panneau if fond is None else fond, rect, border_radius=rayon)
    pygame.draw.rect(surf, melange(th.panneau_bord, th.panneau, .35), rect, width=1,
                     border_radius=rayon)


def polygone(surf, couleur, pts: list[Pt], bord: float = 0, couleur_bord=None) -> None:
    ipts = [(round(x), round(y)) for x, y in pts]
    if len(ipts) < 3:
        return
    if couleur is not None:
        gfx.filled_polygon(surf, ipts, couleur)
        gfx.aapolygon(surf, ipts, couleur)
    if bord and couleur_bord is not None:
        if bord <= 1:
            gfx.aapolygon(surf, ipts, couleur_bord)
        else:
            for a, b in zip(ipts, ipts[1:] + ipts[:1]):
                ligne(surf, couleur_bord, a, b, bord)


def hachures(surf, couleur, rect: pygame.Rect, pas: int = 7, ep: int = 2) -> None:
    clip = surf.get_clip()
    surf.set_clip(rect.clip(clip))   # sans sortir de la zone de dessin en cours (le plan)
    for k in range(-rect.h, rect.w, pas):
        pygame.draw.line(surf, couleur, (rect.x + k, rect.bottom), (rect.x + k + rect.h, rect.y), ep)
    surf.set_clip(clip)


def chevron(surf, couleur, c: Pt, angle: float, taille: float = 6, ep: float = 2.5) -> None:
    ca, sa = math.cos(angle), math.sin(angle)
    pointe = (c[0] + ca * taille, c[1] + sa * taille)
    for s in (1, -1):
        b = (c[0] - ca * taille * 0.3 + s * -sa * taille, c[1] - sa * taille * 0.3 + s * ca * taille)
        ligne(surf, couleur, b, pointe, ep)


def bezier(p0: Pt, p1: Pt, p2: Pt, n: int = 24) -> list[Pt]:
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]) for t in (i / n for i in range(n + 1))]


def point_sur(pts: list[Pt], s: float) -> tuple[Pt, float]:
    """Point à l'abscisse relative s ∈ [0, 1] d'une polyligne, et l'angle de la tangente."""
    longueurs = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
    tot = sum(longueurs) or 1.0
    cible, acc = s * tot, 0.0
    for (a, b), L in zip(zip(pts, pts[1:]), longueurs):
        if acc + L >= cible and L > 0:
            t = (cible - acc) / L
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), math.atan2(b[1] - a[1], b[0] - a[0])
        acc += L
    a, b = pts[-2], pts[-1]
    return b, math.atan2(b[1] - a[1], b[0] - a[0])


# --- animations ---------------------------------------------------------------------------
def ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4 * t ** 3 if t < .5 else 1 - (-2 * t + 2) ** 3 / 2


# --- pictogrammes des sources (repris de notre carte) -----------------------------------------
def picto(surf, type_source: str, c: Pt, taille: float, theme) -> None:
    x, y, t = c[0], c[1], taille
    r = pygame.Rect(0, 0, t, t)
    r.center = (round(x), round(y))
    encre = style.PICTO_ENCRE
    if type_source == "parking":
        disque(surf, encre, c, t / 2)
        cercle(surf, style.PICTO_BLANC, c, t / 2 - 2)
        texte(surf, "P", (x, y + 1), int(t * .62), style.PICTO_BLANC, style.TITRE, "center")
    elif type_source == "gare_RER":
        rect_arrondi(surf, style.PICTO_BLANC, r, 4, 2, encre)
        texte(surf, "RER", (x, y + 1), max(7, int(t * .36)), encre, style.CHIFFRES_GRAS, "center")
    elif type_source == "gare_routiere":
        rect_arrondi(surf, style.PICTO_BLANC, r, 5, 2, encre)
        bus = pygame.Rect(0, 0, t * .62, t * .5)
        bus.center = (round(x), round(y - t * .04))
        rect_arrondi(surf, encre, bus, 3)
        vitre = pygame.Rect(bus.x + 2, bus.y + 2, bus.w - 4, bus.h * .42)
        rect_arrondi(surf, style.PICTO_BLANC, vitre, 1)
        disque(surf, encre, (bus.x + bus.w * .25, bus.bottom + 1), max(1.5, t * .07))
        disque(surf, encre, (bus.right - bus.w * .25, bus.bottom + 1), max(1.5, t * .07))
    elif type_source == "quartier":
        rect_arrondi(surf, encre, r, 3)
        tri = [(x, r.y + t * .16), (r.right - t * .14, r.bottom - t * .16), (r.x + t * .14, r.bottom - t * .16)]
        polygone(surf, style.PICTO_BLANC, tri)
        # petit piéton
        disque(surf, encre, (x + t * .02, y - t * .05), max(1.2, t * .06))
        ligne(surf, encre, (x, y), (x - t * .07, y + t * .2), max(1.5, t * .07))
        ligne(surf, encre, (x, y), (x + t * .09, y + t * .19), max(1.5, t * .07))
        for k in range(3):  # passage piéton
            ligne(surf, encre, (r.x + t * (.28 + k * .16), r.bottom - t * .22), (r.x + t * (.34 + k * .16), r.bottom - t * .22), 1.6)
