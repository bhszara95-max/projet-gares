"""Tokens de design : couleurs, polices, tailles, durées."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

POLICES = Path(__file__).resolve().parent.parent / "assets" / "polices"
# style Apple : une seule famille (Inter, très proche de San Francisco)
TITRE = POLICES / "Inter-Bold.ttf"
TEXTE = POLICES / "Inter-Medium.ttf"
TEXTE_LEGER = POLICES / "Inter-Regular.ttf"
CHIFFRES = POLICES / "Inter-Medium.ttf"
CHIFFRES_GRAS = POLICES / "Inter-SemiBold.ttf"

Couleur = tuple[int, int, int]


def hexa(h: str) -> Couleur:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


@dataclass(frozen=True)
class Theme:
    nom: str
    fond: Couleur
    panneau: Couleur
    panneau_bord: Couleur
    arrondissement: Couleur
    arrondissement_2: Couleur
    arrondissement_bord: Couleur   # encre des contours (plan de gare, pictos de la carte)
    epaisseur_bord: int
    limite_arrondissement: Couleur  # limites des arrondissements sur la carte : fines et claires (le décor
    epaisseur_limite: float         # ne doit jamais dominer l'itinéraire)
    # fond réaliste OSM
    parc: Couleur
    rue: Couleur
    voie_ferree: Couleur
    batiment: Couleur
    seine: Couleur
    seine_bord: Couleur
    texte: Couleur
    texte_doux: Couleur
    texte_inverse: Couleur
    sur_accent: Couleur        # texte posé sur la couleur d'accent
    # --- palette sémantique : UNE couleur = UN sens, sur toutes les pages ---
    accent: Couleur            # BLEU APPLE « interface » : bouton principal
    itineraire: Couleur        # INDIGO « itinéraire le plus court » (trait plein épais)
    itineraire_clair: Couleur  # TURQUOISE « itinéraire le moins encombré » (tirets)
    bas: Couleur               # VERT « fluide / sûr » : occupation < 40 %, sortie libre, évacuation
    moyen: Couleur             # AMBRE « attention » : occupation 40 à 80 %
    haut: Couleur              # ROUGE « danger » : occupation ≥ 80 %
    couloir: Couleur           # structure neutre du plan (couloirs, zones hors page Flux)
    fumee: Couleur             # GRIS « fumée »
    feu: Couleur               # = haut (rouge danger)
    evacuation: Couleur        # = bas (vert sûr)


# couleurs système d'Apple (mode clair)
SIGNALETIQUE = Theme(
    nom="Signalétique",
    fond=hexa("#F5F5F7"),
    panneau=hexa("#FFFFFF"), panneau_bord=hexa("#D2D2D7"),
    arrondissement=hexa("#F2F0EB"), arrondissement_2=hexa("#ECE9E3"), arrondissement_bord=hexa("#3A3A3C"),
    epaisseur_bord=2, limite_arrondissement=hexa("#DCD8CF"), epaisseur_limite=1,
    parc=hexa("#DCEAD2"), rue=hexa("#FFFFFF"), voie_ferree=hexa("#BDBDC2"), batiment=hexa("#E7E4DE"),
    seine=hexa("#D3E8F8"), seine_bord=hexa("#A9CDEB"),
    texte=hexa("#1D1D1F"), texte_doux=hexa("#6E6E73"), texte_inverse=hexa("#FFFFFF"), sur_accent=hexa("#FFFFFF"),
    accent=hexa("#007AFF"), itineraire=hexa("#5856D6"), itineraire_clair=hexa("#30B0C7"),
    bas=hexa("#34C759"), moyen=hexa("#FF9500"), haut=hexa("#FF3B30"),
    couloir=hexa("#48484A"),
    fumee=hexa("#8E8E93"), feu=hexa("#FF3B30"), evacuation=hexa("#34C759"),
)

THEMES = [SIGNALETIQUE]

# palette alternative pour le mode daltonien
DALTONIEN = (hexa("#56B4E9"), hexa("#F0E442"), hexa("#D55E00"))

# VIOLET « accessible en fauteuil roulant (PMR) » : itinéraire PMR, évacuation PMR, ascenseurs
PMR = hexa("#AF52DE")

# ligne survolée sur la carte de Paris : jaune d'Apple
SURVOL_LIGNE = hexa("#FFCC00")

# forme du trait de chaque itinéraire : reconnaissable même en noir et blanc
TRAITS_ITINERAIRE = {"court": ("itineraire", "plein", 6.0), "fluide": ("itineraire_clair", "tirets", 4.5),
                     "pmr": (PMR, "etapes", 2.5)}
TIRET, ESPACE_TIRET = 12, 7      # px, itinéraire « moins encombré »
RAYON_ETAPE = 4.5                # px, petit rond à chaque étape de l'itinéraire accessible

# pictos des sources : panneaux monochromes
PICTO_ENCRE = hexa("#1D1D1F")
PICTO_BLANC = hexa("#FFFFFF")
# les pastilles de ligne

# tailles de texte
T_ENORME, T_TITRE, T_SOUS_TITRE, T_TEXTE, T_PETIT, T_MINI = 44, 26, 17, 14, 12, 10

# durées (secondes)
D_TRANSITION = 0.9
D_SURVOL = 0.15
D_ITINERAIRE = 0.3   # fondu quand on change de départ (pages Chemin)
D_CLIGNOTE = 2.4     # légende cliquée : les éléments concernés clignotent (3 battements)
