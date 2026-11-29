"""Carte d'information affichée à droite des pages d'itinéraire."""
from __future__ import annotations

import pygame

from .. import style
from . import rendu as R


def couper(s: str, largeur: int, taille: int, fonte=style.TEXTE) -> list[str]:
    mots, lignes, cur = s.split(" "), [], ""
    for m in mots:
        essai = (cur + " " + m).strip()
        if R.taille_texte(essai, taille, fonte)[0] > largeur and cur:
            lignes.append(cur)
            cur = m
        else:
            cur = essai
    return lignes + ([cur] if cur else [])


def fond_carte(surf, th, r) -> None:
    if th.sombre:
        R.rect_arrondi(surf, R.melange(th.fond, th.texte, .05), r, 14)
    else:
        R.rect_arrondi(surf, (255, 255, 255), r, 14, 2, th.texte)


def carte_reponse(surf, th, r: pygame.Rect, blocs: list[tuple], titre: str = "NOTRE RÉPONSE") -> int:
    """Blocs : ("titre", s) ("texte", s) ("formule", s) ("puces", [s]) ("valeur", (libellé, valeur)) ("espace", n)."""
    fond_carte(surf, th, r)
    x, y, w = r.x + 22, r.y + 20, r.w - 44
    R.texte(surf, titre, (x, y), 10, th.accent if th.sombre else th.texte_doux, style.CHIFFRES_GRAS)
    y += 26
    for kind, val in blocs:
        if kind == "titre":
            y += 6
            R.texte(surf, val.upper(), (x, y), 10, th.texte_doux, style.CHIFFRES_GRAS)
            y += 20
        elif kind == "texte":
            for l in couper(val, w, 13):
                R.texte(surf, l, (x, y), 13, th.texte)
                y += 19
            y += 4
        elif kind == "puces":
            for p in val:
                lignes = couper(p, w - 16, 13)
                R.disque(surf, th.accent if th.sombre else th.texte, (x + 4, y + 9), 2.5)
                for l in lignes:
                    R.texte(surf, l, (x + 16, y), 13, th.texte)
                    y += 19
                y += 3
            y += 2
        elif kind == "formule":
            lignes = couper(val, w - 24, 13, style.CHIFFRES)
            boite = pygame.Rect(x, y, w, 14 + 19 * len(lignes))
            R.rect_arrondi(surf, R.melange(th.fond, th.texte, .07 if th.sombre else .05), boite, 8)
            for k, l in enumerate(lignes):
                R.texte(surf, l, (x + 12, y + 8 + 19 * k), 13, th.itineraire, style.CHIFFRES_GRAS)
            y += boite.h + 10
        elif kind == "valeur":
            lab, v = val
            R.texte(surf, lab, (x, y), 13, th.texte_doux)
            R.texte(surf, v, (x + w, y), 13, th.texte, style.CHIFFRES_GRAS, "topright")
            y += 22
        elif kind == "espace":
            y += val
    return y
