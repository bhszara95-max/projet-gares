"""Tests du branchement OpenStreetMap et du repli sans données OSM :  pytest"""
import importlib.util
import json
from pathlib import Path

import pytest

from gares.ui.vue_carte import charger_seine

RACINE = Path(__file__).resolve().parent.parent


def _module(nom: str):
    spec = importlib.util.spec_from_file_location(nom, RACINE / "scripts" / f"{nom}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


gen = _module("generer_donnees")
CAPACITES = {gid: 1000 for gid, *_ in gen.GARES}

OSM_FACTICE = {
    "gares": {"GARE_NORD": {"lat": 48.8804, "lon": 2.35497, "sources": {
        "parking": {"lat": 48.881, "lon": 2.356, "nom": "Parking test", "tag": "amenity=parking",
                    "longueur_m": 121}}}},
    "paires_marche_km": {"GARE_NORD|GARE_EST": 0.65, "GARE_NORD|GARE_LYON": 4.54},
}


def _connexion(macro, a, b):
    return next(c for c in macro["connexions"] if c["source"] == a and c["cible"] == b)


# -- repli : pas de données OSM -----------------------------------------------------------------
def test_charger_osm_absent_renvoie_none(tmp_path):
    assert gen.charger_osm(tmp_path / "osm" / "distances.json") is None


def test_charger_osm_illisible_renvoie_none(tmp_path):
    f = tmp_path / "distances.json"
    f.write_text("{pas du json", "utf-8")
    assert gen.charger_osm(f) is None


def test_repli_garde_les_valeurs_estimees():
    macro = gen.construire_macro(CAPACITES, None)
    assert "licence_geo" not in macro
    for s in macro["noeuds_sources"]:
        assert s["origine_geo"] == "estimee"
        c = _connexion(macro, s["id"], s["gare"])
        assert c["longueur"] == gen.ACCES[s["type"]][0]
    assert _connexion(macro, "GARE_NORD", "GARE_EST")["longueur"] == 0.6
    assert _connexion(macro, "GARE_NORD", "GARE_EST")["temps_traversee"] == 8


def test_seine_repli_sans_osm(tmp_path):
    (tmp_path / "carte").mkdir()
    (tmp_path / "carte" / "seine.json").write_text(json.dumps({"seine": [[2.3, 48.85], [2.4, 48.83]], "iles": []}))
    seine, osm = charger_seine(tmp_path)
    assert not osm and len(seine["seine"]) == 2


# -- avec données OSM ---------------------------------------------------------------------------
def test_osm_remplace_positions_et_longueurs():
    macro = gen.construire_macro(CAPACITES, OSM_FACTICE)
    nord = next(g for g in macro["gares"] if g["id"] == "GARE_NORD")
    assert (nord["lat"], nord["lon"], nord["origine_geo"]) == (48.8804, 2.35497, "OpenStreetMap")
    park = next(s for s in macro["noeuds_sources"] if s["id"] == "PARKING_NORD")
    assert park["origine_geo"] == "OpenStreetMap" and park["nom_osm"] == "Parking test"
    c = _connexion(macro, "PARKING_NORD", "GARE_NORD")
    assert c["longueur"] == 0.121
    assert c["temps_traversee"] == pytest.approx(121 / 1.2 / 60, abs=0.05)   # marche à 1,2 m/s
    # source sans point OSM : repli sur l'estimation, gare sans OSM : position estimée
    assert _connexion(macro, "QUARTIER_NORD", "GARE_NORD")["origine_geo"] == "estimee"
    assert next(g for g in macro["gares"] if g["id"] == "GARE_EST")["origine_geo"] == "estimee"


def test_osm_marche_nord_est_mais_pas_les_metros():
    macro = gen.construire_macro(CAPACITES, OSM_FACTICE)
    ne = _connexion(macro, "GARE_NORD", "GARE_EST")
    assert ne["longueur"] == 0.65 and ne["temps_traversee"] == 9.0 and ne["origine_geo"] == "OpenStreetMap"
    rer = _connexion(macro, "GARE_NORD", "GARE_LYON")   # RER D : valeur gardée, OSM ignoré
    assert (rer["longueur"], rer["temps_traversee"], rer["origine_geo"]) == (3.6, 9, "estimee")


def test_seine_osm_prioritaire(tmp_path):
    (tmp_path / "carte").mkdir()
    (tmp_path / "osm").mkdir()
    (tmp_path / "carte" / "seine.json").write_text(json.dumps({"seine": [[0, 0], [1, 1]], "iles": []}))
    (tmp_path / "osm" / "seine_carte.json").write_text(json.dumps({"seine": [[2.39, 48.82], [2.33, 48.86],
                                                                             [2.26, 48.83]], "iles": []}))
    seine, osm = charger_seine(tmp_path)
    assert osm and len(seine["seine"]) == 3


# -- données OSM réellement extraites (si présentes) -------------------------------------------
VRAIES = gen.charger_osm()


@pytest.mark.skipif(VRAIES is None, reason="gares/data/osm/ absent : repli testé ci-dessus")
def test_vraies_donnees_plausibles():
    for gid, g in VRAIES["gares"].items():
        assert 48.81 < g["lat"] < 48.91 and 2.22 < g["lon"] < 2.47, gid
        for typ, s in g["sources"].items():
            assert 50 <= s["longueur_m"] <= 950, (gid, typ, s["longueur_m"])   # décisions du groupe (étape 2)
    assert 0.5 <= VRAIES["paires_marche_km"]["GARE_NORD|GARE_EST"] <= 0.8


def test_regles_de_longueur():
    pytest.importorskip("osmnx")   # extraire_osm.py dépend d'osmnx (optionnel)
    ext = _module("extraire_osm")
    assert ext.longueur_retenue(4, 0) == (50, "minimum 50 m")             # parking sous la gare
    assert ext.longueur_retenue(48, 351)[0] == 62                         # 48 × 1,3 : détour > 3×
    assert ext.longueur_retenue(128, 333) == (333, "à pied OSM")          # détour 2,6× : gardé
    assert ext.longueur_retenue(200, 700) == (700, "à pied OSM")          # au-delà de 150 m : gardé
    assert ext.longueur_retenue(100, None)[0] == 130                      # pas de chemin OSM
