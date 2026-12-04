"""Écran de test des conventions : la palette (une couleur = un sens), la légende unique, les formats.

    python -m gares --palette   ->  docs/captures/palette_signaletique.png, palette_nuit.png
Pas une page de l'appli : un contrôle visuel pour le groupe (docs/rapport/CONVENTIONS.md).
"""
from __future__ import annotations

import os
from pathlib import Path

import pygame

from .. import conventions as C
from .. import style
from . import rendu as R

# (token du thème ou couleur fixe, nom, sens, où on la voit)
ROLES = [
    ("accent", "Jaune · interface", "ce sur quoi on agit", "bouton principal, page courante, gare choisie, pictos des gares"),
    ("itineraire", "Bleu foncé · plus court", "itinéraire le plus court (trait plein épais)", "page Itinéraire le plus court"),
    ("itineraire_clair", "Bleu clair · moins encombré", "itinéraire le moins encombré (tirets)", "page Itinéraire le moins encombré"),
    (style.PMR, "Violet · accessible", "praticable en fauteuil roulant (trait fin, un rond par étape)", "itinéraire PMR, évacuation accessible, ascenseurs"),
    ("bas", "Vert · fluide, sûr", "tout va bien / on peut sortir par là", "occupation < 40 %, sortie libre, flèches d'évacuation"),
    ("moyen", "Ambre · attention", "ça se remplit", "occupation de 40 à 80 %"),
    ("haut", "Rouge · danger", "saturé, bloqué, dangereux", "occupation ≥ 80 % (Flux) ; Incendie : feu et zone bloquée seulement"),
    ("fumee", "Gris · fumée", "la fumée", "fumée, zone enfumée"),
    ("couloir", "Encre · structure", "le plan, sans état", "couloirs, zones (hors Flux), pastilles de ligne, pictos"),
    ("seine", "Décor", "aucun sens", "Seine, arrondissements"),
]


def couleur(th, cle):
    return getattr(th, cle) if isinstance(cle, str) else cle


def dessiner_palette(app, surf: pygame.Surface) -> None:
    th = app.theme
    surf.fill(th.fond)
    W, H = surf.get_size()
    R.texte(surf, f"Conventions · thème {th.nom}", (48, 36), 30, th.texte, style.TITRE)
    R.texte(surf, "Une couleur = un sens, sur toutes les pages. Contrôle visuel : python -m gares --palette",
            (50, 80), 14, th.texte_doux)
    # 1. palette
    y = 124
    for cle, nom, sens, usage in ROLES:
        c = couleur(th, cle)
        R.rect_arrondi(surf, c, pygame.Rect(50, y, 64, 34), 8, 1 if th.sombre else 2, th.texte_doux)
        R.texte(surf, nom, (132, y + 2), 16, th.texte, style.TITRE)
        R.texte(surf, sens, (132, y + 21), 12, th.texte_doux)
        R.texte(surf, usage, (470, y + 10), 13, th.texte)
        y += 48
    # 2. la légende unique, telle qu'elle apparaît sur chaque page (même composant, même place)
    x0 = 1010
    R.texte(surf, "LA LÉGENDE (toujours en haut à gauche du plan ou de la carte)", (x0, 124), 10, th.texte_doux,
            style.CHIFFRES_GRAS)
    exemples = [
        ("Accueil, Flux", app.items_occupation()),
        ("Incendie", [("feu", "feu"), ("fumee", "fumée"), ("bloque", "zone bloquée"), ("evac", "évacuation"),
                      ("evac_pmr", "évacuation accessible")]),
        ("Itinéraires (une page chacun)", [("iti_court", "le plus court"), ("iti_fluide", "le moins encombré"),
                                           ("iti_pmr", "accessible en fauteuil")]),
    ]
    yy = 150
    for titre, items in exemples:
        R.texte(surf, titre, (x0, yy), 12, th.texte, style.TITRE)
        app._legende(surf, items, pygame.Rect(x0 - 4, yy + 14, 10, 10))
        yy += 64
    # 3. éléments témoins
    R.texte(surf, "TÉMOINS", (x0, yy + 6), 10, th.texte_doux, style.CHIFFRES_GRAS)
    yy += 30
    b = pygame.Rect(x0, yy, 150, 34)
    R.rect_arrondi(surf, th.accent, b, 10)
    R.texte(surf, "Recommencer", b.center, 13, th.sur_accent, style.TEXTE, "center")
    p = pygame.Rect(x0 + 170, yy + 6, 46, 22)
    R.rect_arrondi(surf, th.texte, p, 9)
    R.texte(surf, "M4", p.center, 11, th.fond, style.CHIFFRES_GRAS, "center")
    for k, t in enumerate(("parking", "quartier", "gare_RER", "gare_routiere")):
        R.picto(surf, t, (x0 + 240 + k * 30, yy + 17), 22, th)
    # les trois traits d'itinéraire sur la carte (fond réel des deux thèmes), et en niveaux de gris
    from .vue_carte import tracer_itineraire
    yy += 50
    R.texte(surf, "ITINÉRAIRES SUR LA CARTE · en couleur, puis en noir et blanc", (x0, yy), 10, th.texte_doux,
            style.CHIFFRES_GRAS)
    carte = pygame.Rect(x0, yy + 16, 520, 120)
    R.rect_arrondi(surf, th.arrondissement, carte, 8)
    clip = surf.get_clip()
    surf.set_clip(carte)
    R.ligne(surf, th.seine_bord, (carte.x - 20, carte.bottom - 14), (carte.right + 20, carte.bottom - 26), 14)
    R.ligne(surf, th.seine, (carte.x - 20, carte.bottom - 14), (carte.right + 20, carte.bottom - 26), 9)
    surf.set_clip(clip)
    R.texte(surf, "Seine", (carte.right - 40, carte.bottom - 40), 10, th.texte_doux, style.TEXTE)
    for k, crit in enumerate(("court", "fluide", "pmr")):
        y_ = carte.y + 22 + k * 30
        pts = [(carte.x + 20, y_), (carte.x + 120, y_ + 8), (carte.x + 230, y_)]
        tracer_itineraire(surf, th, crit, pts, pts if crit == "pmr" else ())
        gris = pygame.Surface((240, 26))
        gris.blit(surf, (0, 0), pygame.Rect(carte.x + 10, y_ - 13, 240, 26))
        gris = pygame.transform.grayscale(gris)
        surf.blit(gris, (carte.x + 270, y_ - 13))
    yy = carte.bottom - 44   # les formats viennent sous l'échantillon de carte
    # 4. formats
    yy += 64
    R.texte(surf, "FORMATS", (x0, yy), 10, th.texte_doux, style.CHIFFRES_GRAS)
    formats = [("nombre", C.nombre(4257)), ("pourcentage", C.pourcent(.853)), ("durée", C.duree(6.33)),
               ("durée longue", C.duree(65)), ("distance", f"{C.distance(.65)} · {C.distance(5.83)}"),
               ("heure", f"{C.heure(8)} · {C.heure(18.5)}"), ("débit", C.debit(12.4)), ("facteur", C.facteur(1))]
    for k, (lab, val) in enumerate(formats):
        R.texte(surf, lab, (x0, yy + 24 + k * 22), 13, th.texte_doux)
        R.texte(surf, val, (x0 + 150, yy + 24 + k * 22), 13, th.texte, style.CHIFFRES_GRAS)
    R.texte(surf, "Glossaire complet et règles : docs/rapport/CONVENTIONS.md", (50, H - 40), 12, th.texte_doux)


def capturer_palette(dossier: str = "docs/captures") -> list[Path]:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    from .app import App, H
    pygame.init()
    app = App(pygame.display.set_mode((1600, H)))
    out = Path(dossier)
    out.mkdir(parents=True, exist_ok=True)
    fichiers = []
    for k, th in enumerate(style.THEMES):
        app.theme_idx = k
        dessiner_palette(app, app.ecran)
        f = out / f"palette_{'nuit' if th.sombre else 'signaletique'}.png"
        pygame.image.save(app.ecran, str(f))
        fichiers.append(f)
    return fichiers
