"""Tokens de design : couleurs, polices, tailles, durées. Toute l'interface passe par ce fichier.

Deux directions artistiques :
- NUIT          : « salle de contrôle de nuit » — Paris en verre sombre, Seine lumineuse, flux néon.
- SIGNALETIQUE  : reprise de notre carte d'origine — bleus clairs, contours noirs épais, aplats francs.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

POLICES = Path(__file__).resolve().parent.parent / "assets" / "polices"
TITRE = POLICES / "SpaceGrotesk-Bold.ttf"
TEXTE = POLICES / "SpaceGrotesk-Medium.ttf"
TEXTE_LEGER = POLICES / "SpaceGrotesk-Regular.ttf"
CHIFFRES = POLICES / "JetBrainsMono-Medium.ttf"
CHIFFRES_GRAS = POLICES / "JetBrainsMono-Bold.ttf"

Couleur = tuple[int, int, int]


def hexa(h: str) -> Couleur:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


@dataclass(frozen=True)
class Theme:
    nom: str
    sombre: bool
    fond: Couleur
    fond_2: Couleur            # dégradé du fond
    panneau: Couleur
    panneau_bord: Couleur
    arrondissement: Couleur
    arrondissement_2: Couleur
    arrondissement_bord: Couleur
    epaisseur_bord: int
    seine: Couleur
    seine_bord: Couleur
    texte: Couleur
    texte_doux: Couleur
    texte_inverse: Couleur
    sur_accent: Couleur        # texte posé sur la couleur d'accent
    accent: Couleur            # gares
    accent_2: Couleur          # sélection, interactions
    bas: Couleur               # τ < 0,4
    moyen: Couleur             # 0,4 ≤ τ < 0,8
    haut: Couleur              # τ ≥ 0,8
    couloir: Couleur           # arêtes dans la vue gare
    fumee: Couleur
    feu: Couleur
    evacuation: Couleur
    lueur: bool                # effets additifs (néon)


NUIT = Theme(
    nom="Nuit", sombre=True,
    fond=hexa("#050B16"), fond_2=hexa("#0B1A2E"),
    panneau=hexa("#0A1424"), panneau_bord=hexa("#1B2C45"),
    arrondissement=hexa("#0F2036"), arrondissement_2=hexa("#122641"), arrondissement_bord=hexa("#27466E"),
    epaisseur_bord=1,
    seine=hexa("#1BA8FF"), seine_bord=hexa("#7FD6FF"),
    texte=hexa("#E8F0FA"), texte_doux=hexa("#7C8DA8"), texte_inverse=hexa("#050B16"), sur_accent=hexa("#050B16"),
    accent=hexa("#FFC93C"), accent_2=hexa("#5CE1FF"),
    bas=hexa("#2EF2A0"), moyen=hexa("#FFB02E"), haut=hexa("#FF3D5A"),
    couloir=hexa("#1A2C46"),
    fumee=hexa("#9AA3B8"), feu=hexa("#FF6A1F"), evacuation=hexa("#2EF2A0"),
    lueur=True,
)

SIGNALETIQUE = Theme(
    nom="Signalétique", sombre=False,
    fond=hexa("#EEF2F5"), fond_2=hexa("#E2E9EF"),
    panneau=hexa("#FFFFFF"), panneau_bord=hexa("#111418"),
    arrondissement=hexa("#BDD4E6"), arrondissement_2=hexa("#A7C4DA"), arrondissement_bord=hexa("#111418"),
    epaisseur_bord=4,
    seine=hexa("#FFFFFF"), seine_bord=hexa("#111418"),
    texte=hexa("#111418"), texte_doux=hexa("#5A6472"), texte_inverse=hexa("#FFFFFF"), sur_accent=hexa("#111418"),
    accent=hexa("#FFD02E"), accent_2=hexa("#1F5FD1"),
    bas=hexa("#16A06A"), moyen=hexa("#F28C1B"), haut=hexa("#E0243C"),
    couloir=hexa("#2B323B"),
    fumee=hexa("#6B7280"), feu=hexa("#FF5A1F"), evacuation=hexa("#0E9F6E"),
    lueur=False,
)

THEMES = [NUIT, SIGNALETIQUE]

# palette alternative pour le mode daltonien (Okabe-Ito : bleu ciel / jaune / vermillon)
DALTONIEN = (hexa("#56B4E9"), hexa("#F0E442"), hexa("#D55E00"))

# chemin / évacuation accessibles PMR (identique dans les deux thèmes)
PMR = hexa("#C484FC")

# couleurs des lignes de transport (vue carte)
LIGNES = {"metro": hexa("#9B6BFF"), "RER": hexa("#3D8BFF"), "bus": hexa("#2EC48A"),
          "marche": hexa("#8C9BB0"), "correspondance": hexa("#8C9BB0")}

# tailles de texte
T_ENORME, T_TITRE, T_SOUS_TITRE, T_TEXTE, T_PETIT, T_MINI = 44, 26, 17, 14, 12, 10

# durées (secondes)
D_TRANSITION = 0.9
D_SURVOL = 0.15
D_ITINERAIRE = 0.3   # fondu quand on change de départ (pages Chemin)
