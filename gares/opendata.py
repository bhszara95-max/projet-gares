"""Données ouvertes réelles (SNCF, IDFM, OpenStreetMap), lues hors ligne.

Les fichiers sont produits une fois pour toutes par scripts/extraire_opendata.py (à partir de
fichiers téléchargés à la main dans data_brut/) et scripts/extraire_osm.py --quais :

    gares/data/opendata/frequentation.json     fréquentation annuelle des 5 gares (SNCF)
    gares/data/opendata/profils_horaires.json  coefficients 0–1 par heure et par jour type (IDFM)
    gares/data/opendata/lignes.json            lignes RER / métro entre nos gares : tracé, temps (IDFM GTFS)
    gares/data/opendata/accessibilite.json     ascenseurs, escaliers mécaniques (SNCF, IDFM)
    gares/data/osm/quais.json                  quais de chaque gare (OpenStreetMap)

Aucun appel réseau. Chaque fichier est facultatif : s'il manque ou s'il est illisible, les
fonctions renvoient None (ou une valeur neutre) et l'appli garde son modèle actuel (repli).
Ce module n'importe pas pygame : il sert au générateur, à l'appli et aux tests.
"""
from __future__ import annotations

import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
DOSSIER = DATA / "opendata"
JOUR_DEFAUT = "JOHV"       # jour ouvré hors vacances scolaires (nomenclature IDFM)
HEURES_SERVICE = range(6, 24)  # 6 h – 23 h : heures retenues pour la moyenne du profil

# fichier, ce qu'il apporte, producteur, licence (fiche officielle de chaque jeu), lien de la licence
# (affichés sur l'écran « Sources » et dans le README)
LICENCE_SNCF = "https://data.sncf.com/pages/licence"
LICENCE_OUVERTE = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
LICENCE_MOBILITE = "https://cloud.fabmob.io/s/eYWWJBdM3fQiFNm"
ODBL = "https://opendatacommons.org/licenses/odbl/"
SOURCES = [
    ("frequentation.json", "Fréquentation annuelle des gares", "SNCF Gares & Connexions", "ODbL", LICENCE_SNCF),
    ("profils_horaires.json", "Profils horaires de validation par jour type", "Île-de-France Mobilités",
     "Licence Ouverte 2.0", LICENCE_OUVERTE),
    ("lignes.json", "Lignes RER et métro, tracés et temps de trajet (GTFS)", "Île-de-France Mobilités",
     "Licence Mobilités (IDFM)", LICENCE_MOBILITE),
    ("accessibilite.json", "Ascenseurs, escaliers mécaniques, accessibilité",
     "SNCF Gares & Connexions (ODbL) · Île-de-France Mobilités (Licence Ouverte 2.0)", "ODbL, Licence Ouverte 2.0",
     LICENCE_SNCF),
    ("../osm/quais.json", "Nombre et disposition des quais", "contributeurs OpenStreetMap", "ODbL", ODBL),
    ("../osm/distances.json", "Positions, distances à pied, Seine", "contributeurs OpenStreetMap", "ODbL", ODBL),
]


def charger(nom: str, dossier: Path | None = None) -> dict | None:
    """Contenu d'un fichier de gares/data/opendata/ (ou None s'il est absent ou illisible). O(taille)."""
    chemin = (dossier or DOSSIER) / nom
    try:
        d = json.loads(chemin.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def sources(dossier: Path | None = None) -> list[dict]:
    """Liste des sources avec, pour chacune, si le fichier est présent (écran « Sources »)."""
    base = dossier or DOSSIER
    res = []
    for f, c, p, lic, url in SOURCES:
        d = None if f.startswith("../") else charger(f, base)
        res.append({"fichier": f, "contenu": c, "producteur": p, "licence": lic, "lien": url,
                    "present": (base / f).exists(), "manquantes": list((d or {}).get("manquantes", []))})
    return res


# --- fréquentation --------------------------------------------------------------------------
def poids_gares(dossier: Path | None = None) -> dict[str, float] | None:
    """Part de chaque gare dans la fréquentation totale des 5 gares (somme = 1), ou None (repli).

    Lit frequentation.json : {"gares": {"GARE_NORD": {"voyageurs_an": ...}, ...}}."""
    d = charger("frequentation.json", dossier)
    if not d:
        return None
    v = {g: float(x.get("voyageurs_an") or 0) for g, x in d.get("gares", {}).items()}
    total = sum(v.values())
    if total <= 0 or any(x <= 0 for x in v.values()):
        return None
    return {g: x / total for g, x in v.items()}


# --- profils horaires --------------------------------------------------------------------------
def profil(gare: str, jour: str = JOUR_DEFAUT, dossier: Path | None = None) -> list[float] | None:
    """24 coefficients 0–1 (1 = heure la plus chargée) pour cette gare et ce jour type, ou None."""
    d = charger("profils_horaires.json", dossier)
    try:
        p = d["gares"][gare][jour]
    except (TypeError, KeyError):
        return None
    if not isinstance(p, list) or len(p) != 24:
        return None
    return [float(x) for x in p]


def facteur_horaire(gare: str, heure: int, jour: str = JOUR_DEFAUT, dossier: Path | None = None) -> float:
    """Multiplicateur du débit d'entrée à cette heure : profil[h] / moyenne du profil sur 6 h – 23 h.

    Vaut 1 en moyenne sur la journée de service : les débits du modèle restent la « moyenne »,
    l'heure de pointe les augmente, le creux les diminue. Sans données : 1 (repli, comportement actuel).
    """
    p = profil(gare, jour, dossier)
    if not p:
        return 1.0
    moy = sum(p[h] for h in HEURES_SERVICE) / len(HEURES_SERVICE)
    return p[heure % 24] / moy if moy > 0 else 1.0


# --- lignes --------------------------------------------------------------------------------
def lignes(dossier: Path | None = None) -> list[dict]:
    """Liaisons RER / métro entre nos gares (liste vide sans données).

    Chaque élément : {"ligne": "RER D", "mode": "RER", "couleur": "#00643C", "gares": [A, B],
    "minutes": 9.0, "km": 3.6, "trace": [[lon, lat], ...]}."""
    d = charger("lignes.json", dossier)
    return list(d.get("liaisons", [])) if d else []


def trace(ligne: str, a: str, b: str, dossier: Path | None = None) -> list[tuple[float, float]] | None:
    """Tracé réel [(lon, lat), ...] de `ligne` de la gare a vers la gare b, ou None."""
    for l in lignes(dossier):
        if l.get("ligne") == ligne and set(l.get("gares", [])) == {a, b} and len(l.get("trace", [])) >= 2:
            pts = [tuple(p) for p in l["trace"]]
            return pts if l["gares"][0] == a else pts[::-1]
    return None


# --- accessibilité, quais ----------------------------------------------------------------------
def accessibilite(gare: str, dossier: Path | None = None) -> dict | None:
    """{"ascenseurs": n, "escaliers_mecaniques": n, "niveau_idfm": "...", ...} ou None (modèle gardé)."""
    d = charger("accessibilite.json", dossier)
    g = (d or {}).get("gares", {}).get(gare)
    return g if g and g.get("statut") == "donnees" else None


def quais(gare: str, dossier: Path | None = None) -> dict | None:
    """Quais d'une gare d'après OSM ({"nombre": n, "quais": [...]}) ou None. Lu dans gares/data/osm/."""
    d = charger("quais.json", (dossier or DOSSIER).parent / "osm")
    g = (d or {}).get("gares", {}).get(gare)
    return g if g and g.get("nombre") else None
