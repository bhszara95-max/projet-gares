"""Tests des données du rendu intermédiaire :  pytest"""
import pytest

from gares import validation as v

MACRO = v.charger_macro()
INTERNES = v.charger_internes()


@pytest.mark.parametrize("gare_id", list(INTERNES))
def test_graphe_interne_valide(gare_id):
    assert v.erreurs_graphe_interne(INTERNES[gare_id]) == []


@pytest.mark.parametrize("gare_id", list(INTERNES))
def test_format_impose_section_2_3(gare_id):
    g = INTERNES[gare_id]
    assert set(g) >= {"noeuds", "aretes"}
    for n in g["noeuds"]:
        assert v.CLES_NOEUD <= n.keys()
    for a in g["aretes"]:
        assert v.CLES_ARETE <= a.keys()


@pytest.mark.parametrize("gare_id", list(INTERNES))
def test_au_moins_deux_sorties(gare_id):
    assert sum(n["type"] == "sortie" for n in INTERNES[gare_id]["noeuds"]) >= 2


def test_macro_graphe_valide():
    assert v.erreurs_macro(MACRO, INTERNES) == []


def test_capacite_gare_egale_somme_interne():
    for g in MACRO["gares"]:
        interne = INTERNES[g["id"]]
        attendu = sum(n["capacite_max"] for n in interne["noeuds"] if n["type"] != "sortie")
        assert g["capacite_max"] == attendu


def test_proprietaires_valides():
    prop = v.charger("proprietaires.json")
    assert v.erreurs_proprietaires(prop, {g["id"] for g in MACRO["gares"]}) == []


def test_bfs_sortie_respecte_le_sens_unique():
    g = {"noeuds": [{"id": "A", "type": "carrefour"}, {"id": "E", "type": "sortie"}],
         "aretes": [{"source": "E", "cible": "A", "sens": "unique", "pmr": True}]}
    assert v.peut_sortir(g) == {"A": False, "E": True}


def test_bfs_pmr_ignore_les_escaliers():
    g = {"noeuds": [{"id": "A", "type": "carrefour"}, {"id": "E", "type": "sortie"}],
         "aretes": [{"source": "A", "cible": "E", "sens": "bidirectionnel", "pmr": False}]}
    assert v.peut_sortir(g, pmr_seulement=True)["A"] is False
    assert v.peut_sortir(g)["A"] is True
