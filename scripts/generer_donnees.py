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
import re
import random
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "gares" / "data"
OSM = DATA / "osm" / "distances.json"
OPENDATA = DATA / "opendata"   # produit par scripts/extraire_opendata.py (facultatif)
QUAIS_OSM = DATA / "osm" / "quais.json"   # quais réels et leurs accès (scripts/extraire_osm.py --quais)
ENTREES_OSM = DATA / "osm" / "entrees.json"   # entrées réelles des gares (scripts/extraire_osm.py --entrees)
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
            ("C1", "carrefour", "Mezzanine RER (niveaux -1 et -2)", 30, -40, 300, True, None),
            ("Q1", "quai", "Quais grandes lignes / Eurostar", 0, 80, 1200, True, None),
            ("Q2", "quai", "Quais banlieue", 60, 80, 900, True, None),
            ("Q3", "quai", "Quais RER B / D (niveau -2)", -15, -80, 800, True, None),
            ("M1", "magasin", "Presse", -30, 10, 40, True, None),
            ("M2", "magasin", "Boulangerie", -30, -15, 50, True, None),
            ("M3", "magasin", "Boutique", 90, 10, 60, False, None),
            ("M4", "magasin", "Espace restauration", 30, 30, 120, True, None),
            ("W1", "sanitaire", "Sanitaires hall", -20, 40, 30, False, None),
            ("W2", "sanitaire", "Sanitaires RER", 45, -55, 20, True, None),
            ("E1", "sortie", "Sortie parvis (rue de Dunkerque)", -30, -30, 1000, True, "QUARTIER_NORD"),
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
            ("H1", "carrefour", "Cour du Havre", 80, 0, 600, True, None),     # à l'est (rue du Havre)
            ("H2", "carrefour", "Cour de Rome", 0, 0, 500, True, None),       # à l'ouest (rue de Rome)
            ("G1", "carrefour", "Galerie commerciale (niveau -1)", 40, -30, 700, True, None),
            ("G2", "carrefour", "Salle des pas perdus", 40, 40, 800, True, None),
            ("Q1", "quai", "Quais (27 voies)", 40, 100, 1500, True, None),
            ("M1", "magasin", "Boutiques mode", 95, -45, 80, True, None),
            ("M2", "magasin", "Restauration", -15, -45, 120, True, None),
            ("M3", "magasin", "Supermarché", 75, -80, 150, False, None),
            ("W1", "sanitaire", "Sanitaires", 60, 55, 30, True, None),
            ("C1", "carrefour", "Couloir métro / RER E (niveau -2)", 40, -90, 300, True, None),
            ("E1", "sortie", "Sortie cour du Havre", 150, 0, 800, True, "QUARTIER_ST_LAZ"),
            ("E2", "sortie", "Sortie cour de Rome (bus / taxis)", -70, 0, 500, True, "ROUTIERE_ST_LAZ"),
            ("E3", "sortie", "Sortie parking", -40, 65, 300, True, "PARKING_ST_LAZ"),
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
            ("C1", "carrefour", "Salle d'échanges RER / métro (niveaux -1 et -2)", 40, -50, 900, True, None),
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


# ---------------------------------------------------------------------------
# Quais réels (OSM) et leurs accès réels (OSM + SNCF) — phase 2
# ---------------------------------------------------------------------------
QUAI_MIN_SURFACE = 80       # m : plus court, c'est un morceau de quai (fragment OSM)
QUAI_MIN_SOUTERRAIN = 120   # m : plus court en souterrain, c'est un quai de métro (pas de la gare)
NIVEAU_PROFOND = -5         # en dessous : RER E (Magenta, Haussmann-Saint-Lazare), gares distinctes
# type d'accès réel -> (type de couloir, largeur m, longueur m)
PASSAGE_ACCES = {"tete": ("couloir", None, 20), "escalier": ("escalier", 2.0, 15),
                 "escalator": ("escalator", 1.0, 15), "ascenseur": ("ascenseur", 1.0, 10),
                 "souterrain": ("escalier", 2.5, 25), "passerelle": ("escalier", 2.5, 25)}
# zones du modèle qui n'étaient reliées qu'aux quais du modèle : rattachées à un hall (lien du modèle)
RECONNEXIONS = {"GARE_NORD": [("H1", "E2", "couloir", 6)],
                "GARE_EST": [("H1", "M3", "couloir", 4), ("H2", "E5", "couloir", 5)]}


def charger_quais(chemin: Path = QUAIS_OSM) -> dict | None:
    """Quais réels d'OSM (quais.json) ou None (repli : quais du modèle)."""
    try:
        d = json.loads(chemin.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return d if any(q.get("acces") for g in d.get("gares", {}).values() for q in g.get("quais", [])) else None


def voies(ref: str) -> list[str]:
    return [v for v in ref.split(";") if v]


def nom_quai(ref: str) -> str:
    v = voies(ref)
    if not v:
        return "Quai sans numéro"
    return f"Quai voie {v[0]}" if len(v) == 1 else f"Quai voies {', '.join(v[:-1])} et {v[-1]}"


def zone_cible(gid: str, q: dict, a: dict, cote: str) -> str | None:
    """Zone du MODÈLE à laquelle mène un accès RÉEL (suffixe du nœud), ou None si le modèle n'a pas de
    zone à ce niveau (l'accès reste listé dans les données, non relié). Règles et raisons :
    docs/CORRECTIONS.md (phase 2). cote : « ouest » / « est » (position du quai dans la gare)."""
    typ, vers, part, niv = a["type"], a.get("vers_niveau"), a.get("part", .5), q["niveau"]
    descend = vers is None or vers < niv
    if typ == "passage":
        return None
    if gid == "GARE_NORD":
        if niv < 0:   # RER B / D (voies 41 à 44) : mezzanine (niveau -2) ou hall banlieue (niveau 0, SNCF « Hall 3B »)
            return "H2" if (vers is not None and vers >= 0) else ("C1" if typ != "tete" else None)
        if typ == "tete":   # SNCF : « Hall 3B - Niv0 - Voies 30 à 36 » = hall banlieue
            return "H2" if voies(q["ref"]) and int(voies(q["ref"])[0]) >= 30 else "H1"
        return "C1" if descend else None   # vers le haut : terminal Transmanche (+1), absent du modèle
    if gid == "GARE_EST":
        if typ == "tete":
            return "H1" if cote == "ouest" else "H2"   # hall départs à l'ouest (rue d'Alsace), arrivées à l'est
        return "C1" if descend else None
    if gid == "GARE_ST_LAZARE":
        if typ == "tete" or (vers is not None and vers >= niv):
            return "G2"                                 # salle des pas perdus, au niveau des quais
        return "H2" if cote == "ouest" else "H1"        # niveau rue : cour de Rome (ouest), cour du Havre (est)
    if gid == "GARE_LYON":
        if niv < 0:
            return "C1" if typ != "tete" else None       # RER A / D -> salle d'échanges
        if typ == "tete":
            return "H2" if voies(q["ref"]) and voies(q["ref"])[0].isalpha() else "H1"  # voies à lettres = hall 2
        return "C1" if descend else None
    if gid == "GARE_MONTPARNASSE":
        # quais à 2 ; hall Pasteur au niveau 3, en travers des voies (35 à 45 % de la longueur des quais) ;
        # niveaux 4 et 5 : jardin Atlantique sur la dalle, absent du modèle
        if typ == "tete":
            return "H2" if niv >= 3 or part > .5 else "C1"   # quais 25 à 28 (niveau 3) : hall Pasteur / Vaugirard
        if vers is None:
            return "C1" if part < .25 else "H2"              # ascenseurs : au bout des quais, ou vers Pasteur
        if vers > niv:
            return "H2" if vers <= 3.5 else None
        return "C1" if vers >= 1 else "H1"                   # descente : mezzanine (+1) ou hall Maine (0)
    return None


REGEX_VOIES = re.compile(r"(?:voies?|quai(?:\s+voies?)?)\s+([0-9]{1,2}|[A-Z])\b(?:\s*(?:/|et|-)\s*([0-9]{1,2}|[A-Z])\b)?",
                         re.I)


def acces_sncf(gid: str, quais: list[dict], dossier: Path = OPENDATA) -> dict[int, list[dict]]:
    """Ascenseurs et escalators SNCF qui nomment un quai (« Quai voies 32/33 », « Voie 27 », « Quai N »),
    ajoutés au quai s'il en a plus que ce qu'OSM connaît. Source : libellé SNCF. {index du quai: [accès]}."""
    try:
        eq = json.loads((dossier / "accessibilite.json").read_text("utf-8"))["gares"][gid]["equipements"]
    except (OSError, ValueError, KeyError):
        return {}
    par_quai: dict = {}
    for e in eq:
        typ = {"ascenseur": "ascenseur", "escalier_mecanique": "escalator"}.get(e["type"])
        m = REGEX_VOIES.search(e["libelle"]) or REGEX_VOIES.search(e.get("localisation", ""))
        if not typ or not m:
            continue
        jetons = {t.upper() for t in m.groups() if t}
        cand = [k for k, q in enumerate(quais) if jetons <= set(voies(q["ref"]))]
        if len(cand) == 1:
            par_quai.setdefault(cand[0], []).append((typ, e["libelle"]))
    res: dict = {}
    for k, lst in par_quai.items():
        q = quais[k]
        for typ in ("ascenseur", "escalator"):
            sncf = [lib for t, lib in lst if t == typ]
            osm = sum(1 for a in q["acces"] if a["type"] == typ)
            for lib in sncf[osm:]:
                res.setdefault(k, []).append({"type": typ, "part": .5, "position_m": None,
                                              "vers_niveau": None if typ == "ascenseur" else q["niveau"] - 1,
                                              "sources": [f"SNCF élévatique : {lib}"]})
    return res


def quais_reels(gid: str, spec: dict, osm: dict) -> tuple[dict, list[dict]]:
    """Remplace les quais du modèle par les quais réels d'OSM et leurs accès réels.

    - capacité totale des quais du modèle répartie entre les quais réels au prorata de leur surface ;
    - chaque accès réel relie son quai à une zone du modèle (zone_cible) ; les accès d'un même quai vers
      une même zone forment un seul couloir (capacités additionnées, liste des accès et sources gardée) ;
    - aucun accès n'est ajouté s'il n'existe pas dans OSM ou dans les données SNCF.
    Renvoie (spec modifiée, journal des quais / accès écartés ou non reliés)."""
    p = spec["prefixe"]
    journal: list[dict] = []
    quais = []
    for q in osm["quais"]:
        if q["niveau"] <= NIVEAU_PROFOND:
            journal.append({"quai": q["ref"], "raison": f"niveau {q['niveau']:g} : gare RER E distincte"})
        elif q["souterrain"] and q["longueur_m"] < QUAI_MIN_SOUTERRAIN:
            journal.append({"quai": q["ref"], "raison": f"souterrain de {q['longueur_m']} m : quai de métro"})
        elif not q["souterrain"] and q["longueur_m"] < QUAI_MIN_SURFACE:
            journal.append({"quai": q["ref"], "raison": f"{q['longueur_m']} m : morceau de quai"})
        else:
            quais.append(dict(q, acces=list(q["acces"])))
    for k, extra in acces_sncf(gid, quais).items():
        quais[k]["acces"] += extra
    modele_quais = [n for n in spec["noeuds"] if n[1] == "quai"]
    autres = [n for n in spec["noeuds"] if n[1] != "quai"]
    coords = {n[0]: (n[3], n[4]) for n in autres}
    surface = [q for q in quais if not q["souterrain"]]
    mediane = sorted(q["x_m"] for q in surface)[len(surface) // 2] if surface else 0
    # 1. accès -> couloirs (regroupés par zone cible)
    couloirs: dict = {}
    for k, q in enumerate(quais):
        cote = "ouest" if q["x_m"] < mediane else "est"
        for a in q["acces"]:
            z = zone_cible(gid, q, a, cote)
            if z is None:
                journal.append({"quai": q["ref"], "acces": a["type"], "vers_niveau": a.get("vers_niveau"),
                                "raison": "pas de zone du modèle à ce niveau (accès réel non relié)",
                                "sources": a["sources"]})
                continue
            couloirs.setdefault((k, z), []).append(a)
    relies = {k for k, _ in couloirs}
    for k, q in enumerate(quais):
        if k not in relies:
            journal.append({"quai": q["ref"], "raison": "aucun accès relié (données OSM insuffisantes) : quai écarté"})
    quais = [q for k, q in enumerate(quais) if k in relies]
    index = {old: new for new, old in enumerate(sorted(relies))}
    # 2. capacités : total du modèle, au prorata de la surface
    cap_tot = sum(n[5] for n in modele_quais)
    aire = [q["longueur_m"] * q["largeur_m"] for q in quais]
    # 3. disposition sur le plan : quais de surface en bandes parallèles d'ouest en est, têtes alignées
    #    juste au-dessus des zones du modèle ; les zones situées au-delà des quais (ex. hall Pasteur)
    #    sont repoussées au-dessus des bandes ; quais souterrains sous toutes les zones.
    L_MAX = 70
    ETIREMENT = 1.8   # les zones du modèle s'écartent en largeur : place pour leurs noms et formes
    lmax = max(q["longueur_m"] for q in quais)
    cx_ = sum(c[0] for c in coords.values()) / len(coords)
    autres = [n[:3] + (round(cx_ + (n[3] - cx_) * ETIREMENT, 1),) + n[4:] for n in autres]
    coords = {n[0]: (n[3], n[4]) for n in autres}
    y_modele = sum(n[4] for n in modele_quais if n[4] >= 0) / max(1, sum(1 for n in modele_quais if n[4] >= 0))
    dessous = [c[1] for c in coords.values() if c[1] <= y_modele]
    y_t = max(dessous) + 24
    dessus = {suf for suf, c in coords.items() if c[1] > y_modele}
    if dessus:
        decal = y_t + L_MAX + 30 - min(coords[s_][1] for s_ in dessus)
        autres = [tuple(n[:4]) + (n[4] + decal,) + tuple(n[5:]) if n[0] in dessus else n for n in autres]
        coords = {n[0]: (n[3], n[4]) for n in autres}
    xs = [c[0] for c in coords.values()]
    y_sous = min(c[1] for c in coords.values()) - 40
    noeuds = list(autres)
    plan = {}
    for groupe, souterrain in ((sorted([q for q in quais if not q["souterrain"]], key=lambda q: q["x_m"]), False),
                               (sorted([q for q in quais if q["souterrain"]], key=lambda q: q["x_m"]), True)):
        if not groupe:
            continue
        pas = min(14.0, (max(xs) - min(xs)) / max(1, len(groupe) - 1))
        x0 = (max(xs) + min(xs)) / 2 - pas * (len(groupe) - 1) / 2
        for i, q in enumerate(groupe):
            k = quais.index(q)
            L = max(25.0, L_MAX * q["longueur_m"] / lmax)
            if souterrain:   # sous le plan : extrémité « de référence » en haut, vers les zones
                sens, y_ref = 1, y_sous
            else:            # tête du côté de la zone où elle mène (vers le bas en général)
                zt = [z for (kk, z), acc in couloirs.items() if index[kk] == k and any(a["type"] == "tete" for a in acc)]
                sens = 1 if zt and coords[zt[0]][1] > y_t + L_MAX / 2 else -1
                y_ref = y_t if sens < 0 else y_t + L_MAX
            plan[k] = {"x": round(x0 + i * pas, 1), "y": round(y_ref - sens * L / 2, 1), "longueur": round(L, 1),
                       "sens": sens}
    for k, q in enumerate(quais):
        cap = round(cap_tot * aire[k] / sum(aire))
        noeuds.append((f"Q{k + 1}", "quai", nom_quai(q["ref"]), plan[k]["x"], plan[k]["y"], cap, True, None,
                       {"voies": voies(q["ref"]), "longueur_m": q["longueur_m"], "largeur_m": q["largeur_m"],
                        "niveau": q["niveau"], "source": f"OSM {q['osm_id']}",
                        "plan": {"longueur": plan[k]["longueur"], "sens": plan[k]["sens"]}}))
    aretes = [a for a in spec["aretes"] if not ({a[0], a[1]} & {n[0] for n in modele_quais})]
    aretes += RECONNEXIONS.get(gid, [])
    for (k_old, z), acc in sorted(couloirs.items()):
        k = index[k_old]
        q = quais[k]
        types = [a["type"] for a in acc]
        pmr_possible = any(t in ("tete", "ascenseur") for t in types)
        principal = "tete" if "tete" in types else ("ascenseur" if set(types) == {"ascenseur"} else
                                                     max(dict.fromkeys(t for t in types if t != "ascenseur"), key=types.count))
        # (à égalité : le premier dans l'ordre des données, pour une génération reproductible)
        typ, larg, lg = PASSAGE_ACCES[principal]
        largeur = 0.0
        for a in acc:
            t, l, _ = PASSAGE_ACCES[a["type"]]
            largeur += min(q["largeur_m"], 8.0) if a["type"] == "tete" else l
        if pmr_possible and typ not in ("couloir", "ascenseur"):
            typ = "rampe"   # un couloir qui contient un accès de plain-pied ou un ascenseur reste accessible
        detail = [{"type": a["type"], "part": a.get("part", .5), "position_m": a.get("position_m"),
                   "vers_niveau": a.get("vers_niveau"), "sources": a["sources"]} for a in acc]
        aretes.append((f"Q{k + 1}", z, typ, round(largeur, 1), "bidirectionnel", float(lg),
                       {"acces": detail, "source": "; ".join(s for a in acc for s in a["sources"])}))
    return dict(spec, noeuds=noeuds, aretes=aretes), journal


# ---------------------------------------------------------------------------
# Sorties réelles absentes du modèle (OSM railway=train_station_entrance + inventaire SNCF)
# ---------------------------------------------------------------------------
# Une ligne par sortie ajoutée : suffixe, nom, zone du modèle où elle mène (ou « QUAI:27 » pour un quai réel),
# type de passage, nombre de passages (portes, escalators…), entrées OSM (nom, niveau) qui la composent,
# libellés SNCF. Zone : même niveau et même côté de la gare (position OSM), ou celle que cite l'inventaire SNCF.
# Les sorties DÉJÀ dans le modèle sont listées dans DEJA_MODELE (même lieu, autre nom).
SORTIES_REELLES = {
    "GARE_NORD": [
        ("X1", "Sortie place Napoléon-III", "H1", "couloir", 7, [("Place Napoléon III", "0")], []),
        ("X2", "Sortie rue de Maubeuge", "C1", "escalator", 2, [("Rue de Maubeuge", "0")],
         ["Esc mec - Maubeuge Gauche", "Esc mec - Maubeuge Droit", "Sortie 9 - Rue de Maubeuge"]),
        ("X3", "Sortie rue du Faubourg-Saint-Denis (niveau +1)", "H2", "escalier", 1,
         [("Rue du Faubourg Saint-Denis", "1")], []),
        ("X4", "Sorties 1 et 8 (niveau +1, dalle routière)", "C1", "ascenseur", 3, [],
         ["Ascenseur - Triplex EOLE / AS1A, AS1B, AS1C : Niv+1 - Sorties 1 et 8 / Hall 4 - Niv-2 - Mezzanine"]),
        ("X5", "Portes sans nom (niveau 0, côté ouest)", "H1", "couloir", 5, [("", "0")], []),
    ],
    "GARE_EST": [
        ("X1", "Sortie rue du Faubourg-Saint-Martin", "H2", "couloir", 3, [("Rue du Faubourg Saint-Martin", "0")], []),
        ("X2", "Sortie rue du Château-Landon", "H2", "couloir", 1, [("Gare de l'Est - Château-Landon", "0")],
         ["esc mec - Château Landon : Métro Château Landon / Sortie rue Château Landon"]),
        ("X3", "Porte sans nom (niveau 0, côté est)", "H2", "couloir", 1, [("", "0")], []),
    ],
    "GARE_ST_LAZARE": [
        ("X1", "Sortie cour de Rome - rue Saint-Lazare", "H2", "couloir", 2, [("Cour de Rome - Rue Saint-Lazare", "0")], []),
        ("X2", "Sortie cour du Havre - rue Saint-Lazare", "H1", "couloir", 2,
         [("Cour du Havre - Rue Saint-Lazare", "0")], []),
        ("X3", "Sortie rue Saint-Lazare", "H1", "couloir", 1, [("Rue Saint-Lazare", "0")], []),
        ("X4", "Sortie place Georges-Berry", "H1", "couloir", 1, [("Place Georges Berry", "0")], []),
        ("X5", "Sortie rue du Havre", "H1", "couloir", 1, [("Rue du Havre", "0")], []),
        ("X6", "Sortie rue de Rome (niveau 0)", "H2", "couloir", 1, [("Rue de Rome", "0")],
         ["esc mec - EM 26 / EM 27 - sortie 34 rue de Rome : Souterrain / Sortie 34 Rue de Rome"]),
        ("X7", "Sortie rue de Rome (niveau des quais)", "G2", "couloir", 2, [("Rue de Rome", "1")],
         ["esc mec - EM 1 - QT vers Rue 20 rue de Rome : Sortie 20 Rue de Rome / Hall Niveau Quais"]),
        ("X8", "Sortie rue d'Amsterdam (niveau des quais)", "G2", "couloir", 4, [("Rue d'Amsterdam", "1")], []),
        ("X9", "Sortie rue de Londres (depuis la voie 27)", "QUAI:27", "escalator", 3,
         [("Gare Saint-Lazare - Rue de Londres", "2")],
         ["esc mec - EM 28 / EM 29 - sortie Londres haut : Voie 27 / Sortie Rue de Londres",
          "Ascenseur - 11 Sortie Londres : Voie 27 / Sortie rue de Londres"]),
    ],
    "GARE_LYON": [
        ("X1", "Sortie tour de l'Horloge", "H1", "couloir", 1, [("Tour de l'Horloge", "1")], []),
        ("X2", "Sortie Centre Gamma", "H1", "couloir", 1, [("Centre Gamma", "1")], []),
        ("X3", "Sortie cour Chalon", "H1", "escalier", 1, [("Cour Chalon", "0")], []),
        ("X4", "Sortie rue de Bercy", "H2", "escalier", 3, [("Rue de Bercy", "0"), ("Gare de Lyon - Rue de Bercy", "0")], []),
        ("X5", "Sortie place Henri-Frenay", "H2", "couloir", 1, [("Place Henri Frenay", "1")], []),
        ("X6", "Sortie rue du Charolais", "H2", "couloir", 1, [("Sortie vers rue du Charolais", "1")], []),
        ("X7", "Sortie rue Van-Gogh (niveau -2)", "C1", "couloir", 1, [("Rue Van Gogh", "-2")], []),
        ("X8", "Portes sans nom (niveau 0, côté est)", "H2", "escalier", 6, [("", "0")], []),
        ("X9", "Portes sans nom (niveau 1, côté est)", "H2", "couloir", 5, [("", "1")], []),
    ],
    "GARE_MONTPARNASSE": [
        ("X1", "Sortie rue du Commandant-Mouchotte", "C1", "escalator", 2, [("Porte Mouchotte", "0")],
         ["Esc mec - AC 05 - Sortie rue du Commandant Mouchotte vers Hall 1",
          "Esc mec - AC 06 - Hall 1 sortie vers rue du Commandant Mouchotte"]),
        ("X2", "Sortie boulevard de Vaugirard", "C1", "escalator", 2, [("Porte Vaugirard", "0")],
         ["Esc mec - AC 14 - Hall 1 sortie bd de Vaugirard", "Esc mec - AC15 - Hall 1 sortie Bd de Vaugirard"]),
        ("X3", "Sortie boulevard Pasteur (niveau 4)", "H2", "escalier", 2, [("Boulevard Pasteur", "4")], []),
        ("X4", "Sortie rue du Cotentin (niveau 4)", "H2", "escalier", 1, [("Rue du Cotentin", "4")], []),
        ("X5", "Portes sans nom (niveau 2, têtes de quai)", "C1", "couloir", 2, [("", "2")], []),
        ("X6", "Porte sans nom (niveau 4)", "H2", "escalier", 1, [("", "4")], []),
    ],
}
# sorties réelles déjà présentes dans le modèle sous un autre nom (rien à ajouter)
DEJA_MODELE = {
    "GARE_NORD": {"Rue de Dunkerque": "E1 parvis", "Gare routière – Parking vélos": "E3 bus / taxis",
                  "Gare du Nord": "E4 métro / RER", "": "E4 (niveaux -1, -2)"},
    "GARE_EST": {"Place du 11 Novembre 1918": "E1 parvis", "Rue d'Alsace": "E2"},
    "GARE_ST_LAZARE": {"Cour de Rome": "E2", "Cour du Havre": "E1", "Parking Saint-Lazare": "E3",
                       "Parking Saint-Lazare Paris": "E3", "Gare Saint-Lazare": "E4 métro",
                       "Gare Saint-Lazare - Métro niveau -1": "E4 métro", "Gare Haussman Saint-Lazare": "E4 (RER E)",
                       "": "E4 (niveau -1)"},
    "GARE_LYON": {"Place Louis Armand": "E1 parvis (bd Diderot)"},
    "GARE_MONTPARNASSE": {"Porte Océane": "E1 place Raoul-Dautry", "Hall 2 - Pasteur": "E5 Pasteur / Vaugirard"},
}
# écartées, avec la raison (inventaire SNCF)
SORTIES_ECARTEES = {"GARE_EST": [("Sortie Perchoir", "accès au bar-terrasse du toit, pas une sortie vers la rue")]}
LARGEUR_PASSAGE = {"couloir": 2.0, "escalier": 2.5, "escalator": 1.0, "ascenseur": 1.0}


def charger_entrees(chemin: Path = ENTREES_OSM) -> dict | None:
    try:
        return json.loads(chemin.read_text("utf-8"))["gares"]
    except (OSError, ValueError, KeyError):
        return None


# encombrement sur le plan, en unités du plan (≈ 1,5 px) : (demi-largeur, bas, haut). L'étiquette d'une sortie
# est sous son badge (vers les y négatifs du plan) ; celle d'un commerce est à sa droite.
BOITE = {"sortie": (60, 50, 12), "carrefour": (50, 20, 20), "magasin": (12, 10, 10), "sanitaire": (12, 10, 10)}


def place_libre(zone: tuple[float, float], cote: int, noeuds: list, aretes: list) -> tuple[float, float]:
    """Position d'une sortie ajoutée sur le plan (purement visuel, les longueurs des couloirs sont fixées à
    part) : la place la plus proche de sa zone où son badge et son étiquette ne recouvrent ni une zone, ni
    une étiquette, ni une bande de quai, ni un couloir. Du côté réel de la porte (cote : -1 ouest, +1 est)
    de préférence. Recherche sur une grille de pas 6, case la plus proche d'abord : O(grille log grille + cases testées × (n + m))."""
    boites, pos = [], {}
    for n in noeuds:
        x, y = n[3], n[4]
        pos[n[0]] = (x, y)
        plan = n[8].get("plan") if len(n) > 8 and isinstance(n[8], dict) else None
        if plan:   # bande de quai et son numéro
            boites.append((x - 9, y - plan["longueur"] / 2 - 12, x + 9, y + plan["longueur"] / 2 + 12))
        else:
            dx, bas, haut = BOITE.get(n[1], (14, 12, 12))
            boites.append((x - dx if n[1] != "magasin" else x - 12, y - bas, x + dx if n[1] != "magasin" else x + 60, y + haut))
    for ar in aretes:   # couloirs : quelques points le long du trait
        if ar[0] in pos and ar[1] in pos:
            (x1, y1), (x2, y2) = pos[ar[0]], pos[ar[1]]
            for t in (.25, .5, .75):
                x, y = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
                boites.append((x - 3, y - 3, x + 3, y + 3))
    xs = [b[0] for b in boites] + [b[2] for b in boites]
    ys = [b[1] for b in boites] + [b[3] for b in boites]
    zx, zy = zone
    dx, bas, haut = BOITE["sortie"]
    cases = [(math.dist((gx, gy), zone) + (0 if (gx - zx) * cote >= 0 else 40), gx, gy)
             for gx in range(int(min(xs)) - 60, int(max(xs)) + 61, 6)
             for gy in range(int(min(ys)) - 50, int(max(ys)) + 51, 6)]
    meilleur = (zx + cote * 80, zy)
    for _, gx, gy in sorted(cases):   # la moins chère d'abord : la première libre est la bonne
        if not any(gx - dx < b[2] and b[0] < gx + dx and gy - bas < b[3] and b[1] < gy + haut for b in boites):
            meilleur = (gx, gy)
            break
    return float(meilleur[0]), float(meilleur[1])


def niveau_porte(nom: str, osm: list) -> float | None:
    """Niveau de la porte d'une sortie ajoutée : celui de ses entrées OSM (tag level), sinon celui que cite
    son nom (« Sorties 1 et 8 (niveau +1, …) », d'après l'inventaire SNCF « Niv+1 »), sinon inconnu."""
    niveaux = {float(niv) for _, niv in osm if niv not in ("", None)}
    if len(niveaux) == 1:
        return niveaux.pop()
    m = re.search(r"niveau ([+-]?\d+)", nom)
    return float(m.group(1)) if m else None


def sorties_reelles(gid: str, spec: dict, entrees: dict | None, quais_ids: dict[str, str]) -> dict:
    """Ajoute au modèle les sorties réelles absentes (SORTIES_REELLES), chacune avec ses sources : ids OSM des
    portes (entrees.json) et libellés SNCF. Placées sur le plan à côté de leur zone. Aucune entrée de voyageurs
    (pas de source du macro-graphe) : ce sont des sorties en plus."""
    lignes = SORTIES_REELLES.get(gid, [])
    if not lignes or entrees is None:
        return spec
    portes = entrees.get(gid, [])
    noeuds, aretes = list(spec["noeuds"]), list(spec["aretes"])
    coords = {n[0]: (n[3], n[4]) for n in noeuds}
    for suf, nom, zone, passage, nb, osm, sncf in lignes:
        z = quais_ids.get(zone[5:]) if zone.startswith("QUAI:") else zone
        if z is None or z not in coords:
            continue
        ids = [f"OSM {e['osm_id']}" for e in portes for (n_, niv) in osm if e["nom"] == n_ and e["niveau"] == niv]
        sources = ids + [f"SNCF élévatique : {l}" for l in sncf]
        if not sources:
            continue   # jamais de sortie sans source
        cote = -1 if any(e["x_m"] < 0 for e in portes for (n_, niv) in osm if e["nom"] == n_) else 1
        x, y = place_libre(coords[z], cote, noeuds, aretes)
        coords[suf] = (x, y)
        noeuds.append((suf, "sortie", nom, x, y, 200 + 100 * nb, True, None,
                       {"source": "; ".join(sources), "sortie_reelle": True, "niveau_porte": niveau_porte(nom, osm)}))
        typ = passage
        larg = LARGEUR_PASSAGE[typ] * nb
        extra = {"source": "; ".join(sources)}
        if zone.startswith("QUAI:"):   # couloir d'un quai : ses accès réels, comme tous les autres
            extra["acces"] = [{"type": typ, "part": .5, "position_m": None, "vers_niveau": None, "sources": sources}]
        # longueur : distance sur le plan entre la zone et la sortie, même méthode que les sorties d'origine
        # (construire_graphe_interne), au lieu d'une valeur fixe
        lg = max(5.0, round(math.dist(coords[z], (x, y)), 1))
        aretes.append((z, suf, typ, round(larg, 1), "bidirectionnel", lg, extra))
    return dict(spec, noeuds=noeuds, aretes=aretes)


def construire_graphe_interne(gare_id: str, spec: dict, rng: random.Random) -> dict:
    p = spec["prefixe"]
    coords = {}
    noeuds = []
    for suf, typ, nom, x, y, cap, capteur, connecte, *extra in spec["noeuds"]:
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
        if extra:
            n.update(extra[0])
        noeuds.append(n)

    aretes = []
    for a in spec["aretes"]:
        src, dst, typ, larg = a[0], a[1], a[2], a[3]
        sens = a[4] if len(a) > 4 else "bidirectionnel"
        s_id, d_id = f"{p}_{src}", f"{p}_{dst}"
        (x1, y1), (x2, y2) = coords[s_id], coords[d_id]
        lg = a[5] if len(a) > 5 else max(5.0, round(math.dist((x1, y1), (x2, y2)), 1))
        extra = a[6] if len(a) > 6 else {"source": "modèle"}
        aretes.append({**extra,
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
                     regles=ReglesGare(flux_entrees_gare(m, gid, g), facteur=facteur,
                                       hall=config.HALL_PRINCIPAL.get(gid), part_hall=config.PART_ATTENTE_HALL,
                                       attente_hall=config.DUREE_ATTENTE_HALL))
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


def borner_pointe(capacites: dict, osm: dict | None, opendata: dict, essais: int = 14) -> tuple[dict, dict]:
    """Macro-graphe calibré sur la fréquentation, puis mis à l'échelle par UN SEUL facteur k commun
    aux 5 gares (l'ordre et les proportions de la fréquentation réelle sont donc conservés).
    k est calé sur la gare la plus contrainte : à son heure de pointe, aucune gare (Nord compris) ne
    dépasse OCCUPATION_MAX_POINTE. Renvoie (macro, {"k", "reference", "gares": {gare: occupation}})."""
    def mesurer(k: float) -> tuple[dict, dict]:
        macro = construire_macro(capacites, osm, opendata, {g: k for g, *_ in GARES})
        return macro, {g: occupation_max(macro, g, facteur_pointe(g)) for g, *_ in GARES}

    # dichotomie sur k : l'occupation maximale croît avec k (mais pas linéairement)
    bas, haut = 0.0, 1.0
    while max(mesurer(haut)[1].values()) < OCCUPATION_MAX_POINTE and haut < 16:
        bas, haut = haut, haut * 2
    for _ in range(essais):
        milieu = (bas + haut) / 2
        if max(mesurer(milieu)[1].values()) > OCCUPATION_MAX_POINTE:
            haut = milieu
        else:
            bas = milieu
        if haut - bas < .005:
            break
    macro, occ = mesurer(bas)   # le plus grand k qui respecte la cible : on mesure CE k
    return macro, {"k": round(bas, 4), "reference": max(occ, key=occ.get),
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
    quais_osm = charger_quais()
    entrees_osm = charger_entrees()
    print("Sorties réelles (OSM / SNCF) :", "ajoutées" if entrees_osm else "absentes -> sorties du modèle")
    print("Quais réels (OSM) :", "utilisés" if quais_osm else "absents -> quais du modèle")
    journaux = {}
    for gid, spec in GARES_INTERNES.items():
        if quais_osm and gid in quais_osm["gares"]:
            spec, journaux[gid] = quais_reels(gid, spec, quais_osm["gares"][gid])
        quais_ids = {}
        for n in spec["noeuds"]:   # quai réel -> suffixe (pour une sortie qui part d'un quai précis)
            if n[1] == "quai" and len(n) > 8:
                for v in n[8].get("voies", []):
                    quais_ids[v] = n[0]
        spec = sorties_reelles(gid, spec, entrees_osm, quais_ids)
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
    if journaux:   # quais / accès réels écartés ou non reliés : trace pour CORRECTIONS.md et le rapport
        (DATA / "osm" / "journal_quais.json").write_text(json.dumps(journaux, ensure_ascii=False, indent=1), "utf-8")
    (DATA / "proprietaires.json").write_text(json.dumps(construire_proprietaires(), ensure_ascii=False, indent=2), "utf-8")
    print("Fichiers générés dans", DATA)


if __name__ == "__main__":
    main()
