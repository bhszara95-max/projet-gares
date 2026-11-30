"""Évacuation : conservation des personnes, plus d'entrées après l'alarme, fumée figée à la fin.  pytest"""
import pytest

from gares import config
from gares.core.flux import ReglesGare, Simulation, flux_entrees_gare
from gares.core.fumee import Incendie, ParametresIncendie
from gares.core.graphe import charger_gare, charger_macro

GARES = ["GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"]


def _scenario(gid: str, type_feu: str):
    """Gare en vie normale pendant 60 pas, puis feu dans la première zone du type demandé."""
    g = charger_gare(gid)
    sim = Simulation(g, dt=config.DT, part_pmr=config.PART_PMR, graine=3,
                     regles=ReglesGare(flux_entrees_gare(charger_macro(), gid, g), facteur=1.0))
    for _ in range(60):
        sim.pas()
    p = ParametresIncendie(config.ALPHA, config.THETA1, config.THETA2, config.DELTA, config.SOURCE_FEU)
    sim.incendie = Incendie(g, p)
    sim.incendie.allumer(next(v for v, n in g.noeuds.items() if n.type == type_feu))
    return g, sim


@pytest.mark.parametrize("gid", GARES)
@pytest.mark.parametrize("type_feu", ["magasin", "quai"])
def test_evacues_plus_dedans_egale_presents_a_l_alarme(gid, type_feu):
    """évacués + bloqués + encore dedans (non bloqués) = présents à l'alarme, à chaque pas après l'alarme."""
    g, sim = _scenario(gid, type_feu)
    while not sim.evacuation:
        sim.pas()
    c = sim.compteurs
    presents, entres = c.presents_alarme, c.entres
    # l'alarme se déclenche au début d'un pas : des personnes sortent déjà pendant ce pas
    assert presents == pytest.approx(c.evacues + sim.total(), rel=1e-6, abs=1e-3)
    for _ in range(900):
        sim.pas()
        bloques = sum(sim.bloques.values()) + sum(sim.pieges_couloir.values())
        dedans = sim.total() - bloques
        assert c.evacues + bloques + dedans == pytest.approx(presents, rel=1e-6, abs=1e-3)
        assert c.entres == entres                     # plus aucune entrée après l'alarme
        if c.t_fin_evacuation is not None:
            break
    assert c.t_fin_evacuation is not None, "l'évacuation doit se terminer"


@pytest.mark.parametrize("gid", ["GARE_ST_LAZARE", "GARE_MONTPARNASSE"])
def test_bilan_donne_duree_et_bloques(gid):
    """Le bilan donne toujours la durée ET le nombre de bloqués, et ses chiffres sont cohérents."""
    from gares import conventions as C
    g, sim = _scenario(gid, "magasin")
    while sim.compteurs.t_fin_evacuation is None:
        sim.pas()
    phrase = C.phrase_bilan(sim)
    assert phrase.startswith("En ") and " min" in phrase
    assert ("aucun bloqué" in phrase) or ("bloqué" in phrase and "des voyageurs évacués" in phrase)


def test_fumee_figee_apres_la_fin_de_l_evacuation():
    g, sim = _scenario("GARE_NORD", "magasin")
    while sim.compteurs.t_fin_evacuation is None:
        sim.pas()
    fumee = {v: n.niveau_fumee for v, n in g.noeuds.items()}
    statuts = {v: n.statut for v, n in g.noeuds.items()}
    for _ in range(200):
        sim.pas()
    assert fumee == {v: n.niveau_fumee for v, n in g.noeuds.items()}
    assert statuts == {v: n.statut for v, n in g.noeuds.items()}
    # la gare n'est pas « entièrement bloquée » au moment du bilan
    assert sum(1 for n in g.noeuds.values() if n.statut == "bloqué") < len(g.noeuds)
