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
    arrondissement_bord: Couleur   # encre des contours (plan de gare, pictos de la carte)
    epaisseur_bord: int
    limite_arrondissement: Couleur  # limites des arrondissements sur la carte : fines et claires (le décor
    epaisseur_limite: float         # ne doit jamais dominer l'itinéraire)
    # fond réaliste OSM (décor discret : jamais une donnée ; les parcs restent loin du vert « occupation »)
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
    # --- palette sémantique : UNE couleur = UN sens, sur toutes les pages (docs/CONVENTIONS.md) ---
    accent: Couleur            # JAUNE « interface » : bouton principal, page courante, sélection, gares cliquables
    itineraire: Couleur        # BLEU FONCÉ « itinéraire le plus court » (trait plein épais)
    itineraire_clair: Couleur  # BLEU CLAIR « itinéraire le moins encombré » (tirets)
    bas: Couleur               # VERT « fluide / sûr » : occupation < 40 %, sortie libre, évacuation
    moyen: Couleur             # AMBRE « attention » : occupation 40 à 80 %
    haut: Couleur              # ROUGE « danger » : occupation ≥ 80 %, feu, zone bloquée, voyageurs bloqués, alarme
    couloir: Couleur           # structure neutre du plan (couloirs, zones hors page Flux)
    fumee: Couleur             # GRIS « fumée »
    feu: Couleur               # = haut (rouge danger)
    evacuation: Couleur        # = bas (vert sûr)
    lueur: bool                # effets additifs (néon)


NUIT = Theme(
    nom="Nuit", sombre=True,
    fond=hexa("#050B16"), fond_2=hexa("#0B1A2E"),
    panneau=hexa("#0A1424"), panneau_bord=hexa("#1B2C45"),
    arrondissement=hexa("#0F2036"), arrondissement_2=hexa("#122641"), arrondissement_bord=hexa("#27466E"),
    epaisseur_bord=1, limite_arrondissement=hexa("#1B3150"), epaisseur_limite=1,
    parc=hexa("#12283A"), rue=hexa("#1D3654"), voie_ferree=hexa("#3A5578"), batiment=hexa("#0D1B2E"),
    seine=hexa("#16385C"), seine_bord=hexa("#2A5E92"),   # décor : bleu-gris sourd, jamais confondu avec l'itinéraire
    texte=hexa("#E8F0FA"), texte_doux=hexa("#7C8DA8"), texte_inverse=hexa("#050B16"), sur_accent=hexa("#050B16"),
    accent=hexa("#FFC93C"), itineraire=hexa("#2E6BFF"), itineraire_clair=hexa("#8FD8FF"),
    bas=hexa("#2EF2A0"), moyen=hexa("#FFB02E"), haut=hexa("#FF3D5A"),
    couloir=hexa("#1A2C46"),
    fumee=hexa("#9AA3B8"), feu=hexa("#FF3D5A"), evacuation=hexa("#2EF2A0"),
    lueur=True,
)

SIGNALETIQUE = Theme(
    nom="Signalétique", sombre=False,
    fond=hexa("#EEF2F5"), fond_2=hexa("#E2E9EF"),
    panneau=hexa("#FFFFFF"), panneau_bord=hexa("#111418"),
    arrondissement=hexa("#BDD4E6"), arrondissement_2=hexa("#A7C4DA"), arrondissement_bord=hexa("#111418"),
    epaisseur_bord=4, limite_arrondissement=hexa("#8DA9C0"), epaisseur_limite=1.5,
    parc=hexa("#C4D6D3"), rue=hexa("#E6EEF4"), voie_ferree=hexa("#7D8B99"), batiment=hexa("#E3E9EE"),
    seine=hexa("#FFFFFF"), seine_bord=hexa("#111418"),
    texte=hexa("#111418"), texte_doux=hexa("#5A6472"), texte_inverse=hexa("#FFFFFF"), sur_accent=hexa("#111418"),
    accent=hexa("#FFD02E"), itineraire=hexa("#123C9C"), itineraire_clair=hexa("#1FA6F0"),
    bas=hexa("#16A06A"), moyen=hexa("#F28C1B"), haut=hexa("#E0243C"),
    couloir=hexa("#2B323B"),
    fumee=hexa("#6B7280"), feu=hexa("#E0243C"), evacuation=hexa("#16A06A"),
    lueur=False,
)

THEMES = [NUIT, SIGNALETIQUE]

# palette alternative pour le mode daltonien (Okabe-Ito : bleu ciel / jaune / vermillon)
DALTONIEN = (hexa("#56B4E9"), hexa("#F0E442"), hexa("#D55E00"))

# VIOLET « accessible en fauteuil roulant (PMR) » : itinéraire PMR, évacuation PMR, ascenseurs (deux thèmes)
PMR = hexa("#A35CF5")

# forme du trait de chaque itinéraire : reconnaissable même en noir et blanc
# (couleur du thème ou style.PMR, forme, épaisseur en px)
TRAITS_ITINERAIRE = {"court": ("itineraire", "plein", 6.0), "fluide": ("itineraire_clair", "tirets", 4.5),
                     "pmr": (PMR, "etapes", 2.5)}
TIRET, ESPACE_TIRET = 12, 7      # px, itinéraire « moins encombré »
RAYON_ETAPE = 4.5                # px, petit rond à chaque étape de l'itinéraire accessible

# pictos des sources : panneaux monochromes (encre / blanc), pour ne pas réutiliser une couleur de sens
PICTO_ENCRE = hexa("#111418")
PICTO_BLANC = hexa("#FFFFFF")
# les pastilles de ligne (M4, RER D, Bus 91) sont neutres : encre sur fond clair (thème jour), clair sur sombre

# --- visite 3D (gares/visite3d) : une couleur par TYPE d'élément (docs/CONVENTIONS.md, « Palette 3D ») ---
# Le sens des couleurs du site est gardé : VERT = sortie (sûr), VIOLET = ascenseur (accessible), BLEU FONCÉ =
# signalétique. Le ROUGE et l'AMBRE ne servent JAMAIS au décor (réservés à l'occupation et au feu, J3 / J4).
VISITE3D: dict[str, Couleur] = {
    # quais et voies
    "beton": hexa("#AEB2B5"),          # quai : béton gris clair
    "eveil": hexa("#F3EBC0"),          # bande d'éveil le long du bord : blanc / jaune pâle
    "ballast": hexa("#4F4842"),        # ballast brun-gris foncé
    "traverse": hexa("#6A4A34"),       # traverses brunes
    "rail": hexa("#C9D1D9"),           # rails : gris métal brillant
    # sols des halls (carrelage beige chaud) : une teinte par NIVEAU, comme les plateaux de la vue Étages
    "sol1": hexa("#EAD5BC"), "sol0": hexa("#E3CDA8"), "sol-1": hexa("#D6CBB4"), "sol-2": hexa("#CBC6B6"),
    "sol-3": hexa("#C1C2B9"), "sol-4": hexa("#B8BDB9"),
    # bâtiment
    "pierre": hexa("#E6DBC2"),         # murs : pierre crème des façades parisiennes
    "metal": hexa("#3D4B45"),          # verrière : arches et piliers vert-gris foncé
    "verre": hexa("#A9CFEA"),          # vitrage bleu clair (semi-transparent, ALPHA_VERRE)
    # circulations
    "escalier": hexa("#4A4F56"),       # escaliers et escalators : gris foncé
    "lisere": hexa("#F2C434"),         # liseré jaune au bord de chaque marche
    "ascenseur": PMR,                  # violet = accessible, comme sur le site
    "sortie": SIGNALETIQUE.bas,        # vert = sortie / sûr, comme sur le site
    "signal": hexa("#17305E"),         # panneaux de quai et de direction : bleu foncé, texte blanc
    "texte_panneau": hexa("#FFFFFF"),
    "tableau": hexa("#121722"),        # tableau des départs
    # mobilier, commerces, trains (génériques : aucun logo, aucune marque)
    "banc": hexa("#55625C"), "wc": hexa("#B7BEC6"), "poteau": hexa("#2E3338"),
    "vitrine_1": hexa("#2F6FD6"), "vitrine_2": hexa("#D9468F"), "vitrine_3": hexa("#139FB2"),
    "vitrine_4": hexa("#8A5A3B"), "vitrine_5": hexa("#3D4FB0"), "vitrine_6": hexa("#E37AA8"),
    "train_1": hexa("#C9CED4"), "train_2": hexa("#2B4A7E"), "train_3": hexa("#EDEFF2"), "train_4": hexa("#4A535D"),
    "train_5": hexa("#6E8DA6"), "vitre_train": hexa("#1B242C"), "toit_train": hexa("#8F979F"),
    # ciel et lumière
    "ciel_haut": hexa("#6FA6DE"), "ciel_bas": hexa("#DCEAF6"),   # dégradé ; brouillard = ciel_bas
    "soleil": hexa("#FFF3DE"), "ambiante": hexa("#9FA9B8"),
}
VITRINES = 6                 # vitrine_1 … vitrine_6
TRAINS = 5                   # train_1 … train_5
ALPHA_VERRE = 0.32
BROUILLARD = (60.0, 650.0)   # m : début et fin du brouillard de distance (linéaire)

# tailles de texte
T_ENORME, T_TITRE, T_SOUS_TITRE, T_TEXTE, T_PETIT, T_MINI = 44, 26, 17, 14, 12, 10

# durées (secondes)
D_TRANSITION = 0.9
D_SURVOL = 0.15
D_ITINERAIRE = 0.3   # fondu quand on change de départ (pages Chemin)
