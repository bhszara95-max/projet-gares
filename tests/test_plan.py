"""Plan de gare (phase 2) : quais réels d'OSM, accès réels et sourcés, repli sans données.  pytest"""
import importlib.util
import json
from pathlib import Path

import pytest

from gares.core.graphe import charger_gare

RACINE = Path(__file__).resolve().parent.parent
GARES = ["GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"]
QUAIS = RACINE / "gares" / "data" / "osm" / "quais.json"


def _module(nom: str):
    spec = importlib.util.spec_from_file_location(nom, RACINE / "scripts" / f"{nom}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


gen = _module("generer_donnees")
avec_osm = pytest.mark.skipif(gen.charger_quais() is None, reason="pas de quais.json (extraire_osm.py --quais)")


@avec_osm
@pytest.mark.parametrize("gid", GARES)
def test_quais_viennent_d_osm(gid):
    g = charger_gare(gid)
    quais = [n for n in g.noeuds.values() if n.type == "quai"]
    assert len(quais) >= 10
    for n in quais:
        assert n.extra["source"].startswith("OSM ") and "plan" in n.extra and n.extra["longueur_m"] >= 80


@avec_osm
@pytest.mark.parametrize("gid", GARES)
def test_aucun_acces_invente(gid):
    """Chaque couloir qui touche un quai liste ses accès réels, et chaque accès cite au moins une source
    (objet OSM ou équipement SNCF). Aucun couloir de quai « du modèle »."""
    g = charger_gare(gid)
    quais = {v for v, n in g.noeuds.items() if n.type == "quai"}
    for a in g.aretes:
        if {a.source, a.cible} & quais:
            assert a.extra.get("acces"), (a.source, a.cible)
            for acc in a.extra["acces"]:
                assert acc["sources"] and all(s.startswith(("OSM ", "SNCF élévatique")) for s in acc["sources"])
    # chaque quai a au moins un accès relié
    relies = {v for a in g.aretes for v in (a.source, a.cible) if v in quais}
    assert relies == quais


@avec_osm
@pytest.mark.parametrize("gid", GARES)
def test_nombre_de_quais_egal_a_osm_moins_les_ecartes(gid):
    osm = json.loads(QUAIS.read_text("utf-8"))["gares"][gid]["quais"]
    journal = json.loads((RACINE / "gares" / "data" / "osm" / "journal_quais.json").read_text("utf-8"))[gid]
    ecartes = sum(1 for e in journal if "acces" not in e)
    assert sum(1 for n in charger_gare(gid).noeuds.values() if n.type == "quai") == len(osm) - ecartes


def test_regles_de_raccordement():
    tete = {"type": "tete", "vers_niveau": 0, "part": 0}
    assert gen.zone_cible("GARE_NORD", {"ref": "32", "niveau": 0}, tete, "est") == "H2"   # hall banlieue (SNCF)
    assert gen.zone_cible("GARE_NORD", {"ref": "5;6", "niveau": 0}, tete, "ouest") == "H1"
    assert gen.zone_cible("GARE_LYON", {"ref": "M;N", "niveau": 1}, dict(tete, vers_niveau=1), "est") == "H2"
    assert gen.zone_cible("GARE_LYON", {"ref": "11;13", "niveau": 1}, dict(tete, vers_niveau=1), "est") == "H1"
    # accès vers un niveau absent du modèle : non relié (jamais rattaché « au plus près »)
    assert gen.zone_cible("GARE_NORD", {"ref": "5;6", "niveau": 0},
                          {"type": "passerelle", "vers_niveau": 1.0, "part": .5}, "ouest") is None
    assert gen.zone_cible("GARE_EST", {"ref": "5;6", "niveau": 0},
                          {"type": "passage", "vers_niveau": 0, "part": .5}, "ouest") is None


def test_repli_sans_quais_osm(tmp_path):
    assert gen.charger_quais(tmp_path / "absent.json") is None
    spec = gen.GARES_INTERNES["GARE_ST_LAZARE"]
    g = gen.construire_graphe_interne("GARE_ST_LAZARE", spec, __import__("random").Random(1))
    assert [n["nom"] for n in g["noeuds"] if n["type"] == "quai"] == ["Quais (27 voies)"]


def test_acces_sncf_rattache_au_bon_quai(tmp_path):
    (tmp_path / "accessibilite.json").write_text(json.dumps({"gares": {"GARE_NORD": {"equipements": [
        {"type": "escalier_mecanique", "libelle": "Esc mec - EM 25 / Mezzanine - Quai voies 32/33", "localisation": ""},
        {"type": "ascenseur", "libelle": "Ascenseur - AS 15 Transmanche voies 5/6", "localisation": ""},
        {"type": "ascenseur", "libelle": "Ascenseur - Lounge 2", "localisation": "Lounge 2"}]}}}), "utf-8")
    quais = [{"ref": "32;33", "niveau": 0, "acces": []}, {"ref": "5;6", "niveau": 0,
                                                          "acces": [{"type": "ascenseur"}]}]
    res = gen.acces_sncf("GARE_NORD", quais, tmp_path)
    assert [a["type"] for a in res[0]] == ["escalator"] and res[0][0]["sources"][0].startswith("SNCF élévatique")
    assert 1 not in res   # le quai 5-6 a déjà son ascenseur dans OSM : rien n'est ajouté


avec_entrees = pytest.mark.skipif(gen.charger_entrees() is None, reason="pas d'entrees.json (extraire_osm.py --entrees)")


@avec_entrees
@pytest.mark.parametrize("gid", GARES)
def test_sorties_reelles_sourcees(gid):
    """Toutes les sorties réelles ajoutées citent leurs sources (portes OSM, libellés SNCF), et elles le sont
    toutes (aucune perdue en route)."""
    g = charger_gare(gid)
    ajoutees = [n for n in g.noeuds.values() if n.type == "sortie" and n.extra.get("sortie_reelle")]
    assert len(ajoutees) == len(gen.SORTIES_REELLES[gid])
    for n in ajoutees:
        assert all(s.startswith(("OSM ", "SNCF élévatique")) for s in n.extra["source"].split("; "))


@avec_entrees
@pytest.mark.parametrize("gid", GARES)
def test_pas_de_doublon_avec_les_sorties_du_modele(gid):
    """Une porte OSM déjà représentée par une sortie du modèle (DEJA_MODELE) n'est pas ajoutée une 2e fois."""
    deja = set(gen.DEJA_MODELE[gid])
    for _, _, _, _, _, osm, _ in gen.SORTIES_REELLES[gid]:
        for nom, niveau in osm:
            assert nom not in deja or (nom == "" and gid in ("GARE_MONTPARNASSE", "GARE_LYON", "GARE_EST")) \
                or (nom == "" and niveau == "0")
