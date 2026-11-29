"""Génère les fichiers JSON du projet (rendu intermédiaire).

- gares/data/gares_paris.json          : macro-graphe (sources, gares, connexions)
- gares/data/<gare>_interne.json       : graphe interne de chaque gare (format imposé, section 2.3)
- gares/data/proprietaires.json        : relation de propriété (FICTIVE, section 4)

Lancer :  python scripts/generer_donnees.py

Données OpenStreetMap : si gares/data/osm/distances.json existe (produit par
scripts/extraire_osm.py), les positions des gares et des sources, les longueurs
source -> gare et la marche Nord <-> Est viennent d'OSM (temps de marche à
VITESSE_MARCHE). Sinon (repli), on garde les valeurs estimées ci-dessous.
Données © contributeurs OpenStreetMap, licence ODbL.
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "gares" / "data"
OSM = DATA / "osm" / "distances.json"
OPENDATA = DATA / "opendata"   # produit par scripts/extraire_opendata.py (facultatif)
# liaisons GTFS : capacité (pers/min) par mode ; lignes de métro accessibles en fauteuil (les RER le sont)
CAPACITE_MODE = {"RER": 800, "Métro": 500}
METRO_PMR = {"Métro 14"}
OCCUPATION_MAX_POINTE = 0.8   # mise à l'échelle : à son heure de pointe, aucune gare ne dépasse ~80 % de sa capacité
DUREE_TEST_POINTE = 360       # pas simulés (1 h à Δt = 10 s) pour mesurer l'occupation de pointe

# ---------------------------------------------------------------------------
# Constantes de modélisation (justifiées dans docs/NOTE_RENDU_INTERMEDIAIRE.md)
# ---------------------------------------------------------------------------
DEBIT_COULOIR = 78   # pers / (m · min) : ~1,3 pers/(m·s), débit piéton max (Fruin)
DEBIT_ESCALIER = 55  # pers / (m · min) : ~0,9 pers/(m·s) dans un escalier
DEBIT_ASCENSEUR = 12  # pers / min : une cabine de ~8 pers toutes les 40 s
VITESSE_MARCHE = 1.2  # m/s
VITESSE_ESCALIER = 0.6  # m/s (vitesse horizontale équivalente)
TEMPS_ASCENSEUR = 40  # s par trajet

PASSAGES_PMR = {"couloir": True, "rampe": True, "ascenseur": True, "tapis_roulant": True,
                "escalier": False, "escalator": False}


def capacite_arete(type_passage: str, largeur: float) -> int:
    if type_passage == "ascenseur":
        return DEBIT_ASCENSEUR
    if type_passage in ("escalier", "escalator"):
        return round(DEBIT_ESCALIER * largeur)
    return round(DEBIT_COULOIR * largeur)


def temps_traversee(type_passage: str, longueur: float) -> float:
    if type_passage == "ascenseur":
        return float(TEMPS_ASCENSEUR)
    v = VITESSE_ESCALIER if type_passage in ("escalier", "escalator") else VITESSE_MARCHE
    return round(longueur / v, 1)


# ---------------------------------------------------------------------------
# Graphes internes des gares
# noeud : (suffixe_id, type, nom, x, y, capacite_max, capteur_fumee, connecte_a)
# arête : (a, b, type_passage, largeur[, sens][, longueur_forcee])
# Coordonnées locales en mètres (plan simplifié).
# ---------------------------------------------------------------------------
GARES_INTERNES = {
    "GARE_NORD": {
        "prefixe": "NORD",
        "noeuds": [
            ("H1", "carrefour", "Hall grandes lignes", 0, 0, 600, True, None),
            ("H2", "carrefour", "Hall Transilien", 60, 0, 400, True, None),
            ("C1", "carrefour", "Mezzanine RER (niveau -1)", 30, -40, 300, True, None),
            ("Q1", "quai", "Quais grandes lignes / Eurostar", 0, 80, 1200, True, None),
            ("Q2", "quai", "Quais banlieue", 60, 80, 900, True, None),
            ("Q3", "quai", "Quais RER B / D (niveau -2)", -15, -80, 800, True, None),
            ("M1", "magasin", "Presse", -30, 10, 40, True, None),
            ("M2", "magasin", "Boulangerie", -30, -15, 50, True, None),
            ("M3", "magasin", "Boutique", 90, 10, 60, False, None),
            ("M4", "magasin", "Espace restauration", 30, 30, 120, True, None),
            ("W1", "sanitaire", "Sanitaires hall", -20, 40, 30, False, None),
            ("W2", "sanitaire", "Sanitaires RER", 45, -55, 20, True, None),
            ("E1", "sortie", "Sortie parvis (rue de Dunkerque)", 0, -30, 1000, True, "QUARTIER_NORD"),
            ("E2", "sortie", "Sortie parking", -50, 60, 400, True, "PARKING_NORD"),
            ("E3", "sortie", "Sortie bus / taxis", 90, 50, 400, True, "ROUTIERE_NORD"),
            ("E4", "sortie", "Accès métro / RER", 30, -110, 800, True, "RER_NORD"),
            ("E5", "sortie", "Sortie rue d'Alsace (vers Gare de l'Est)", 100, -20, 300, True, "GARE_EST"),
        ],
        "aretes": [
            ("H1", "E1", "couloir", 12), ("H1", "H2", "couloir", 10), ("H1", "Q1", "couloir", 15),
            ("H2", "Q2", "couloir", 10), ("H1", "M1", "couloir", 4), ("H1", "M2", "couloir", 4),
            ("H2", "M3", "couloir", 4), ("H1", "M4", "couloir", 6), ("M4", "Q1", "couloir", 6),
            ("H1", "W1", "couloir", 2), ("Q1", "E2", "couloir", 6), ("H2", "E3", "couloir", 6),
            ("Q2", "E3", "couloir", 4, "unique"), ("H2", "E5", "couloir", 5),
            ("H1", "C1", "escalier", 6), ("H2", "C1", "ascenseur", 2),
            ("C1", "Q3", "rampe", 3), ("C1", "E4", "couloir", 8), ("C1", "W2", "couloir", 2),
        ],
    },
    "GARE_EST": {
        "prefixe": "EST",
        "noeuds": [
            ("H1", "carrefour", "Hall départs", 0, 0, 500, True, None),
            ("H2", "carrefour", "Hall arrivées", 50, 0, 350, True, None),
            ("C1", "carrefour", "Couloir métro (niveau -1)", 25, -40, 250, True, None),
            ("Q1", "quai", "Quais grandes lignes", 0, 70, 900, True, None),
            ("Q2", "quai", "Quais Transilien", 50, 70, 600, True, None),
            ("M1", "magasin", "Presse", -25, 5, 40, True, None),
            ("M2", "magasin", "Café", 75, 5, 60, False, None),
            ("M3", "magasin", "Boutique quais", -25, 40, 40, True, None),
            ("W1", "sanitaire", "Sanitaires", 25, 25, 25, False, None),
            ("E1", "sortie", "Sortie parvis (place du 11-Novembre)", 0, -25, 700, True, "QUARTIER_EST"),
            ("E2", "sortie", "Sortie rue d'Alsace (vers Gare du Nord)", -45, -10, 300, True, "GARE_NORD"),
            ("E3", "sortie", "Sortie bus / taxis", 80, -20, 300, True, "ROUTIERE_EST"),
            ("E4", "sortie", "Accès métro / RER", 25, -70, 500, True, "RER_EST"),
            ("E5", "sortie", "Sortie parking", 90, 60, 300, True, "PARKING_EST"),
        ],
        "aretes": [
            ("H1", "E1", "couloir", 12), ("H1", "H2", "couloir", 10), ("H1", "Q1", "couloir", 14),
            ("H2", "Q2", "couloir", 10), ("H1", "M1", "couloir", 4), ("H2", "M2", "couloir", 4),
            ("Q1", "M3", "couloir", 4), ("H1", "W1", "couloir", 2), ("H1", "E2", "couloir", 5),
            ("H2", "E3", "couloir", 6), ("Q2", "E5", "couloir", 5),
            ("H1", "C1", "escalier", 5), ("H2", "C1", "ascenseur", 2), ("C1", "E4", "couloir", 6),
        ],
    },
    "GARE_ST_LAZARE": {
        "prefixe": "LAZ",
        "noeuds": [
            ("H1", "carrefour", "Cour du Havre", 0, 0, 600, True, None),
            ("H2", "carrefour", "Cour de Rome", 80, 0, 500, True, None),
            ("G1", "carrefour", "Galerie commerciale (niveau -1)", 40, -30, 700, True, None),
            ("G2", "carrefour", "Salle des pas perdus", 40, 40, 800, True, None),
            ("Q1", "quai", "Quais (27 voies)", 40, 100, 1500, True, None),
            ("M1", "magasin", "Boutiques mode", -15, -45, 80, True, None),
            ("M2", "magasin", "Restauration", 95, -45, 120, True, None),
            ("M3", "magasin", "Supermarché", 75, -80, 150, False, None),
            ("W1", "sanitaire", "Sanitaires", 60, 55, 30, True, None),
            ("C1", "carrefour", "Couloir métro / RER E (niveau -2)", 40, -90, 300, True, None),
            ("E1", "sortie", "Sortie cour du Havre", -70, 0, 800, True, "QUARTIER_ST_LAZ"),
            ("E2", "sortie", "Sortie cour de Rome (bus / taxis)", 150, 0, 500, True, "ROUTIERE_ST_LAZ"),
            ("E3", "sortie", "Sortie parking", 120, 65, 300, True, "PARKING_ST_LAZ"),
            ("E4", "sortie", "Accès métro / RER", 40, -120, 900, True, "RER_ST_LAZ"),
        ],
        "aretes": [
            ("H1", "E1", "couloir", 14), ("H2", "E2", "couloir", 12),
            ("H1", "G2", "escalier", 10), ("H2", "G2", "escalier", 8),
            ("H1", "G1", "rampe", 8), ("H2", "G1", "couloir", 8), ("G1", "G2", "ascenseur", 2),
            ("G1", "M1", "couloir", 5), ("G1", "M2", "couloir", 5), ("G1", "M3", "couloir", 5),
            ("G2", "Q1", "couloir", 20), ("G2", "W1", "couloir", 2), ("G2", "E3", "couloir", 5),
            ("G1", "C1", "escalator", 8), ("C1", "E4", "couloir", 10),
        ],
    },
    "GARE_LYON": {
        "prefixe": "LYON",
        "noeuds": [
            ("H1", "carrefour", "Hall 1", 0, 0, 700, True, None),
            ("H2", "carrefour", "Hall 2", 80, 20, 500, True, None),
            ("C1", "carrefour", "Salle d'échanges RER / métro (niveau -1)", 40, -50, 900, True, None),
            ("Q1", "quai", "Quais hall 1", 0, 90, 1200, True, None),
            ("Q2", "quai", "Quais hall 2", 80, 90, 800, True, None),
            ("M1", "magasin", "Restaurant (étage)", -45, 60, 100, True, None),
            ("M2", "magasin", "Boutiques", 40, 10, 80, True, None),
            ("M3", "magasin", "Presse", 110, 20, 30, False, None),
            ("W1", "sanitaire", "Sanitaires hall 1", -40, 20, 30, True, None),
            ("W2", "sanitaire", "Sanitaires RER", 60, -60, 20, False, None),
            ("E1", "sortie", "Sortie parvis (bd Diderot)", -75, -10, 800, True, "QUARTIER_LYON"),
            ("E2", "sortie", "Sortie bus / taxis", 120, 0, 400, True, "ROUTIERE_LYON"),
            ("E3", "sortie", "Accès parking souterrain", -35, -55, 300, True, "PARKING_LYON"),
            ("E4", "sortie", "Accès RER A / D, métro", 40, -90, 1000, True, "RER_LYON"),
        ],
        "aretes": [
            ("H1", "E1", "couloir", 14), ("H1", "H2", "couloir", 10), ("H1", "Q1", "couloir", 18),
            ("H2", "Q2", "couloir", 12), ("H1", "M1", "escalier", 3), ("H1", "M2", "couloir", 5),
            ("H2", "M3", "couloir", 3), ("H1", "W1", "couloir", 2), ("H2", "E2", "couloir", 6),
            ("H1", "E3", "ascenseur", 2), ("H1", "C1", "escalator", 6), ("H2", "C1", "rampe", 5),
            ("C1", "E4", "couloir", 12), ("C1", "W2", "couloir", 2),
        ],
    },
    "GARE_MONTPARNASSE": {
        "prefixe": "MONT",
        "noeuds": [
            ("H1", "carrefour", "Hall Maine (rez-de-chaussée)", 0, 0, 600, True, None),
            ("A1", "carrefour", "Batterie d'ascenseurs", 35, 30, 40, True, None),
            ("C1", "carrefour", "Mezzanine (niveau +1)", 0, 60, 500, True, None),
            ("Q1", "quai", "Quais grandes lignes", 0, 120, 1300, True, None),
            ("H2", "carrefour", "Hall Pasteur", 0, 180, 400, True, None),
            ("C2", "carrefour", "Couloir métro (tapis roulant)", 0, -70, 300, True, None),
            ("M1", "magasin", "Boutiques", -55, 25, 80, True, None),
            ("M2", "magasin", "Restauration", 60, -5, 120, True, None),
            ("M3", "magasin", "Presse", 50, 85, 30, False, None),
            ("W1", "sanitaire", "Sanitaires", -50, 80, 30, True, None),
            ("E1", "sortie", "Sortie place Raoul-Dautry", -75, -10, 800, True, "QUARTIER_MONTPARNASSE"),
            ("E2", "sortie", "Sortie bus / taxis", 55, -45, 400, True, "ROUTIERE_MONTPARNASSE"),
            ("E3", "sortie", "Sortie parking", 60, 195, 300, True, "PARKING_MONTPARNASSE"),
            ("E4", "sortie", "Accès métro (Montparnasse-Bienvenüe)", 0, -115, 800, True, "RER_MONTPARNASSE"),
            ("E5", "sortie", "Sortie Pasteur / Vaugirard", -60, 195, 300, True, "QUARTIER_MONTPARNASSE"),
        ],
        "aretes": [
            ("H1", "E1", "couloir", 12), ("H1", "E2", "couloir", 8), ("H1", "C1", "escalier", 8),
            ("H1", "A1", "couloir", 3), ("A1", "C1", "ascenseur", 2), ("C1", "Q1", "couloir", 16),
            ("Q1", "H2", "couloir", 10), ("H2", "E3", "couloir", 5), ("H2", "E5", "couloir", 6),
            ("H1", "M1", "couloir", 4), ("H1", "M2", "couloir", 4), ("C1", "M3", "couloir", 3),
            ("C1", "W1", "couloir", 2),
            # tapis roulant vers Montparnasse-Bienvenüe : ~180 m réels, raccourci sur le plan
            ("H1", "C2", "tapis_roulant", 4, "bidirectionnel", 180.0),
            ("C2", "E4", "escalier", 6),
        ],
    },
}


def construire_graphe_interne(gare_id: str, spec: dict, rng: random.Random) -> dict:
    p = spec["prefixe"]
    coords = {}
    noeuds = []
    for suf, typ, nom, x, y, cap, capteur, connecte in spec["noeuds"]:
        nid = f"{p}_{suf}"
        coords[nid] = (x, y)
        if typ == "sortie":
            occ, statut = 0, "sortie"
        else:
            # occupation initiale variée pour illustrer les 3 couleurs
            occ, statut = round(cap * rng.choice([0.15, 0.25, 0.35, 0.5, 0.6, 0.7, 0.85, 0.9])), "libre"
        n = {"id": nid, "type": typ, "nom": nom, "capacite_max": cap, "occupation": occ,
             "capteur_fumee": capteur, "niveau_fumee": 0, "statut": statut, "x": x, "y": y}
        if connecte:
            n["connecte_a"] = connecte
        noeuds.append(n)

    aretes = []
    for a in spec["aretes"]:
        src, dst, typ, larg = a[0], a[1], a[2], a[3]
        sens = a[4] if len(a) > 4 else "bidirectionnel"
        s_id, d_id = f"{p}_{src}", f"{p}_{dst}"
        (x1, y1), (x2, y2) = coords[s_id], coords[d_id]
        lg = a[5] if len(a) > 5 else max(5.0, round(math.dist((x1, y1), (x2, y2)), 1))
        aretes.append({
            "source": s_id, "cible": d_id,
            "capacite_max": capacite_arete(typ, larg), "longueur": lg,
            "statut": "libre", "sens": sens, "pmr": PASSAGES_PMR[typ],
            "largeur": larg, "type_passage": typ,
            "temps_traversee": temps_traversee(typ, lg),
        })
    return {"gare": gare_id, "unites": {"capacite_noeud": "personnes", "capacite_arete": "personnes / min",
                                        "longueur": "m", "temps_traversee": "s"},
            "noeuds": noeuds, "aretes": aretes}


# ---------------------------------------------------------------------------
# Macro-graphe
# ---------------------------------------------------------------------------
GARES = [
    # id, nom, lat, lon, frequentation_journaliere (valeur du groupe, à vérifier), suffixe sources
    ("GARE_NORD", "Paris Nord", 48.8809, 2.3553, 500000, "NORD"),
    ("GARE_EST", "Paris Est", 48.8768, 2.3592, 350000, "EST"),
    ("GARE_ST_LAZARE", "Paris Saint-Lazare", 48.8763, 2.3253, 450000, "ST_LAZ"),
    ("GARE_LYON", "Paris Gare de Lyon", 48.8443, 2.3743, 400000, "LYON"),
    ("GARE_MONTPARNASSE", "Paris Montparnasse", 48.8412, 2.3209, 300000, "MONTPARNASSE"),
]

# flux_generation en personnes / min ; (valeur, origine) avec origine "groupe" ou "estime"
FLUX = {
    "NORD": {"parking": (10, "groupe"), "quartier": (50, "groupe"), "gare_RER": (200, "groupe"), "gare_routiere": (30, "groupe")},
    "EST": {"parking": (15, "estime"), "quartier": (50, "groupe"), "gare_RER": (100, "groupe"), "gare_routiere": (50, "groupe")},
    "ST_LAZ": {"parking": (30, "corrige"), "quartier": (200, "groupe"), "gare_RER": (250, "groupe"), "gare_routiere": (60, "estime")},
    "LYON": {"parking": (25, "estime"), "quartier": (80, "estime"), "gare_RER": (200, "groupe"), "gare_routiere": (120, "groupe")},
    "MONTPARNASSE": {"parking": (30, "corrige"), "quartier": (120, "estime"), "gare_RER": (180, "estime"), "gare_routiere": (60, "estime")},
}
LIBELLES = {"parking": "Parking", "quartier": "Quartier (piétons, vélos)",
            "gare_RER": "Station RER / métro / Transilien", "gare_routiere": "Gare routière (bus, taxis)"}
PREFIXE_ID = {"parking": "PARKING", "quartier": "QUARTIER", "gare_RER": "RER", "gare_routiere": "ROUTIERE"}
# décalage approximatif (lat, lon) de chaque source par rapport à sa gare
DECALAGE = {"parking": (0.0012, -0.0015), "quartier": (-0.0018, 0.0), "gare_RER": (-0.0008, 0.0012),
            "gare_routiere": (0.0006, 0.0020)}
# source -> gare : longueur (km), pmr, type de transport
ACCES = {"parking": (0.2, True, "marche"), "quartier": (0.3, True, "marche"),
         "gare_RER": (0.15, False, "correspondance"), "gare_routiere": (0.1, True, "marche")}
PMR_RER = {"LYON": True}  # seule correspondance RER entièrement accessible dans notre modèle

# connexions inter-gares : a, b, longueur km, temps min, capacite pers/min, pmr, type, ligne
INTER_GARES = [
    ("GARE_NORD", "GARE_EST", 0.6, 8, 150, True, "marche", "rue d'Alsace"),
    ("GARE_NORD", "GARE_ST_LAZARE", 2.4, 6, 600, True, "RER", "RER E"),
    ("GARE_NORD", "GARE_LYON", 3.6, 9, 800, True, "RER", "RER D"),
    ("GARE_NORD", "GARE_MONTPARNASSE", 5.5, 20, 500, False, "metro", "Métro 4"),
    ("GARE_EST", "GARE_MONTPARNASSE", 5.0, 18, 500, False, "metro", "Métro 4"),
    ("GARE_ST_LAZARE", "GARE_LYON", 4.6, 10, 900, True, "metro", "Métro 14"),
    ("GARE_ST_LAZARE", "GARE_MONTPARNASSE", 3.6, 12, 500, False, "metro", "Métro 13"),
    ("GARE_LYON", "GARE_MONTPARNASSE", 5.0, 30, 60, True, "bus", "Bus 91"),
]


def charger_osm(chemin: Path = OSM) -> dict | None:
    """Données OSM (gares/data/osm/distances.json), ou None si absentes / illisibles (repli sur les estimations)."""
    try:
        return json.loads(chemin.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def charger_opendata(dossier: Path = OPENDATA) -> dict:
    """Données ouvertes utiles au générateur : {"frequentation": {...} | None, "lignes": [...]}.
    Fichiers absents ou illisibles -> None / [] (repli : valeurs du groupe et INTER_GARES)."""
    def lire(nom):
        try:
            return json.loads((dossier / nom).read_text("utf-8"))
        except (OSError, ValueError):
            return None
    f = lire("frequentation.json")
    l = lire("lignes.json")
    freq = (f or {}).get("gares") or None
    if freq and set(freq) != {g[0] for g in GARES}:
        freq = None  # calibrage seulement si les 5 gares sont présentes (sinon poids faussés)
    return {"frequentation": freq, "lignes": (l or {}).get("liaisons", [])}


def calibrer_flux(flux_par_gare: dict[str, dict[str, float]], voyageurs_an: dict[str, float]) -> dict[str, float]:
    """Facteur multiplicatif par gare pour que le débit total de chaque gare soit proportionnel à sa
    fréquentation réelle, en gardant le débit total des 5 gares inchangé. O(G)."""
    tot_flux = sum(sum(v.values()) for v in flux_par_gare.values())
    tot_voy = sum(voyageurs_an.values())
    return {g: (tot_flux * voyageurs_an[g] / tot_voy) / sum(v.values()) for g, v in flux_par_gare.items()}


def liaisons_inter_gares(lignes: list[dict]) -> list[tuple]:
    """INTER_GARES, où les liaisons métro / RER sont remplacées par celles du GTFS IDFM si elles existent
    (temps médian réel, longueur du tracé). Marche et bus restent ceux du modèle."""
    if not lignes:
        return list(INTER_GARES)
    res = [x for x in INTER_GARES if x[6] not in ("metro", "RER")]
    for l in lignes:
        a, b = l["gares"]
        mode = l["mode"]
        pmr = mode == "RER" or l["ligne"] in METRO_PMR
        res.append((a, b, l["km"], l["minutes"], CAPACITE_MODE.get(mode, 500), pmr,
                    "RER" if mode == "RER" else "metro", l["ligne"]))
    return res


def minutes_a_pied(longueur_km: float) -> float:
    """Temps de marche (min) à VITESSE_MARCHE m/s."""
    return round(longueur_km * 1000 / VITESSE_MARCHE / 60, 1)


def occupation_max(macro: dict, gid: str, facteur: float, pas: int = DUREE_TEST_POINTE) -> float:
    """Occupation maximale (personnes présentes / capacité de la gare) atteinte en `pas` pas de simulation
    de la gare `gid`, avec ce facteur d'entrée (affluence × profil horaire). Utilise les graphes internes
    déjà écrits dans gares/data/. O(pas · (V + E))."""
    sys.path.insert(0, str(DATA.parent.parent))
    from gares import config
    from gares.core.flux import ReglesGare, Simulation, flux_entrees_gare
    from gares.core.graphe import Graphe, charger_gare
    m = Graphe.depuis_json_macro(macro)
    g = charger_gare(gid)
    cap = sum(n.capacite_max for n in g.noeuds.values() if n.type != "sortie")
    sim = Simulation(g, dt=config.DT, part_pmr=config.PART_PMR, graine=1,
                     regles=ReglesGare(flux_entrees_gare(m, gid, g), facteur=facteur))
    pic = 0.0
    for _ in range(pas):
        sim.pas()
        pic = max(pic, sim.total() / cap)
    return pic


def facteur_pointe(gid: str, dossier: Path = OPENDATA) -> float:
    """Profil horaire le plus fort de la journée (6 h – 23 h) pour cette gare, 1 sans données."""
    sys.path.insert(0, str(DATA.parent.parent))
    from gares import opendata
    return max(opendata.facteur_horaire(gid, h, dossier=dossier) for h in opendata.HEURES_SERVICE)


def borner_pointe(capacites: dict, osm: dict | None, opendata: dict, essais: int = 12) -> tuple[dict, dict]:
    """Macro-graphe calibré sur la fréquentation, puis mis à l'échelle par UN SEUL facteur k commun
    aux 5 gares (l'ordre et les proportions de la fréquentation réelle sont donc conservés).
    k est calé sur la gare la plus contrainte : à son heure de pointe, aucune gare (Nord compris) ne
    dépasse OCCUPATION_MAX_POINTE. Renvoie (macro, {"k", "reference", "gares": {gare: occupation}})."""
    k = 1.0
    for _ in range(essais):
        macro = construire_macro(capacites, osm, opendata, {g: k for g, *_ in GARES})
        occ = {g: occupation_max(macro, g, facteur_pointe(g)) for g, *_ in GARES}
        pire = max(occ.values())   # la gare la plus contrainte fixe k : aucune ne dépasse la cible
        if abs(pire - OCCUPATION_MAX_POINTE) < .01:
            break
        k *= OCCUPATION_MAX_POINTE / pire   # l'occupation croît avec k : on corrige proportionnellement
    return macro, {"k": round(k, 4), "reference": max(occ, key=occ.get),
                   "gares": {g: round(o, 3) for g, o in occ.items()}}


def construire_macro(capacites: dict, osm: dict | None = None, opendata: dict | None = None,
                     bride: dict | None = None) -> dict:
    """Macro-graphe. Avec `osm` : positions, longueurs source -> gare et marche entre gares venant d'OSM.
    Chaque gare, source et connexion porte `origine_geo` = "OpenStreetMap" ou "estimee".
    Avec `opendata` (charger_opendata) : débits calibrés sur la fréquentation SNCF réelle, liaisons
    métro / RER du GTFS IDFM. Sans : valeurs du groupe (repli). `bride` : multiplicateur des débits
    (facteur commun, voir borner_pointe), appliqué seulement avec la fréquentation réelle."""
    osm_gares = (osm or {}).get("gares", {})
    osm_paires = (osm or {}).get("paires_marche_km", {})
    freq_reelle = (opendata or {}).get("frequentation")
    calibrage = {}
    if freq_reelle:
        calibrage = calibrer_flux({gid: {t: FLUX[suf][t][0] for t in FLUX[suf]} for gid, *_, suf in GARES},
                                  {g: v["voyageurs_an"] for g, v in freq_reelle.items()})
    sources, connexions, gares = [], [], []
    for gid, nom, lat, lon, freq, suf in GARES:
        if freq_reelle:
            freq = round(freq_reelle[gid]["voyageurs_an"] / 365)
        og = osm_gares.get(gid)
        if og:
            lat, lon = round(og["lat"], 5), round(og["lon"], 5)
        gares.append({"id": gid, "nom": nom, "type": "macro_noeud", "lat": lat, "lon": lon,
                      "origine_geo": "OpenStreetMap" if og else "estimee",
                      "frequentation_journaliere": freq, "capacite_max": capacites[gid],
                      "origine_frequentation": "SNCF (annuelle / 365)" if freq_reelle else "groupe",
                      "fichier_graphe_interne": f"{gid.lower()}_interne.json"})
        for typ in ("parking", "quartier", "gare_RER", "gare_routiere"):
            sid = f"{PREFIXE_ID[typ]}_{suf}"
            flux, origine = FLUX[suf][typ]
            if calibrage:  # même répartition entre sources, total de la gare ∝ fréquentation réelle
                flux, origine = round(flux * calibrage[gid] * (bride or {}).get(gid, 1.0), 1), "SNCF (calibré)"
            lg, pmr, transport = ACCES[typ]
            if typ == "gare_RER":
                pmr = PMR_RER.get(suf, False)
            so = (og or {}).get("sources", {}).get(typ)
            if so:   # position et longueur réelles (règles de longueur appliquées par extraire_osm.py)
                slat, slon, lg = round(so["lat"], 5), round(so["lon"], 5), round(so["longueur_m"] / 1000, 3)
            else:    # repli : décalage approximatif autour de la gare
                dlat, dlon = DECALAGE[typ]
                slat, slon = round(lat + dlat, 5), round(lon + dlon, 5)
            src = {"id": sid, "type": typ, "gare": gid, "flux_generation": flux,
                   "origine_valeur": origine, "lat": slat, "lon": slon,
                   "origine_geo": "OpenStreetMap" if so else "estimee",
                   "description": f"{LIBELLES[typ]} — {nom}"}
            if so and (so.get("nom") or so.get("tag")):
                src["nom_osm"] = so.get("nom") or so["tag"]
            sources.append(src)
            connexions.append({"source": sid, "cible": gid, "capacite_max": max(2 * flux, 40),
                               "longueur": lg, "temps_traversee": minutes_a_pied(lg),
                               "accessibilite_pmr": pmr, "type_transport": transport,
                               "origine_geo": "OpenStreetMap" if so else "estimee",
                               "sens": "bidirectionnel", "statut": "libre"})
    gtfs = bool((opendata or {}).get("lignes"))
    for a, b, lg, t, cap, pmr, transport, ligne in liaisons_inter_gares((opendata or {}).get("lignes", [])):
        origine_geo = "IDFM GTFS" if gtfs and transport in ("metro", "RER") else "estimee"
        if transport == "marche" and osm_paires.get(f"{a}|{b}"):   # métro / RER / bus : valeurs gardées
            lg, origine_geo = osm_paires[f"{a}|{b}"], "OpenStreetMap"
            t = minutes_a_pied(lg)
        connexions.append({"source": a, "cible": b, "capacite_max": cap, "longueur": lg, "temps_traversee": t,
                           "accessibilite_pmr": pmr, "type_transport": transport, "ligne": ligne,
                           "origine_geo": origine_geo, "sens": "bidirectionnel", "statut": "libre"})
    return {"zone": "Paris",
            "unites": {"flux_generation": "personnes / min", "capacite_max (connexions)": "personnes / min",
                       "capacite_max (gares)": "personnes simultanées (somme du graphe interne)",
                       "longueur": "km", "temps_traversee": "min",
                       "frequentation_journaliere": "voyageurs / jour (ordre de grandeur, à vérifier)"},
            "noeuds_sources": sources, "gares": gares, "connexions": connexions}


# ---------------------------------------------------------------------------
# Propriétaires (FICTIF)
# ---------------------------------------------------------------------------
PROPRIETAIRES = [
    ("P1", "Foncière Lumière", {"GARE_NORD": 60, "GARE_EST": 25, "GARE_ST_LAZARE": 10}),
    ("P2", "Rail Patrimoine", {"GARE_EST": 45}),
    ("P3", "Holding Haussmann", {"GARE_ST_LAZARE": 55, "GARE_LYON": 15}),
    ("P4", "Capital Maine", {"GARE_MONTPARNASSE": 70}),
    ("P5", "Fonds Bercy Capital", {"GARE_LYON": 75, "GARE_NORD": 5}),
    ("P6", "Actionnaires Nord", {"GARE_NORD": 35}),
    ("P7", "Rive Gauche Partners", {"GARE_LYON": 10, "GARE_MONTPARNASSE": 30}),
    ("P8", "Est Immobilier", {"GARE_EST": 30}),
    ("P9", "Commerces Saint-Lazare", {"GARE_ST_LAZARE": 35}),
]


def construire_proprietaires() -> dict:
    return {"avertissement": "Données FICTIVES créées pour le projet (section 4). Noms inventés.",
            "proprietaires": [{"id": pid, "nom": nom,
                               "parts": [{"centre": c, "pourcentage": pct} for c, pct in parts.items()]}
                              for pid, nom, parts in PROPRIETAIRES]}


def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)
    capacites = {}
    for gid, spec in GARES_INTERNES.items():
        g = construire_graphe_interne(gid, spec, rng)
        capacites[gid] = sum(n["capacite_max"] for n in g["noeuds"] if n["type"] != "sortie")
        (DATA / f"{gid.lower()}_interne.json").write_text(json.dumps(g, ensure_ascii=False, indent=2), "utf-8")
    osm = charger_osm()
    print("Données OpenStreetMap :", "utilisées (gares/data/osm/)" if osm else "absentes -> valeurs estimées")
    opendata = charger_opendata()
    print("Données ouvertes :", ", ".join(k for k, v in opendata.items() if v) or "absentes -> valeurs du groupe")
    if opendata["frequentation"]:   # calibrage sur la fréquentation réelle, mis à l'échelle (facteur commun)
        macro, bilan = borner_pointe(capacites, osm, opendata)
        macro["mise_a_echelle"] = {"facteur_commun": bilan["k"], "reference": bilan["reference"],
                                   "occupation_cible": OCCUPATION_MAX_POINTE,
                                   "occupation_pointe": bilan["gares"]}
        print(f"  facteur commun k = {bilan['k']} (calé sur {bilan['reference']}, la plus contrainte)")
        for g, o in bilan["gares"].items():
            print(f"  {g:18s} occupation à son heure de pointe : {o * 100:.0f} %")
    else:
        macro = construire_macro(capacites, osm, opendata)
    if osm:
        macro["licence_geo"] = "Positions et distances à pied : © contributeurs OpenStreetMap, ODbL"
    (DATA / "gares_paris.json").write_text(json.dumps(macro, ensure_ascii=False, indent=2), "utf-8")
    (DATA / "proprietaires.json").write_text(json.dumps(construire_proprietaires(), ensure_ascii=False, indent=2), "utf-8")
    print("Fichiers générés dans", DATA)


if __name__ == "__main__":
    main()
