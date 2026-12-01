"""Attente des voyageurs grandes lignes dans le hall principal (affichage de la voie).  pytest"""
import pytest

from gares import config
from gares.core.flux import ReglesGare, Simulation, flux_entrees_gare
from gares.core.graphe import charger_gare, charger_macro

GARES = ["GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"]


def _sim(gid, part_hall=config.PART_ATTENTE_HALL):
    g = charger_gare(gid)
    regles = ReglesGare(flux_entrees_gare(charger_macro(), gid, g), facteur=1.0, hall=config.HALL_PRINCIPAL[gid],
                        part_hall=part_hall, attente_hall=config.DUREE_ATTENTE_HALL)
    return g, Simulation(g, dt=config.DT, part_pmr=config.PART_PMR, graine=2, regles=regles)


@pytest.mark.parametrize("gid", GARES)
def test_le_hall_principal_n_est_plus_vide_a_l_heure_de_pointe(gid):
    g, sim = _sim(gid)
    h = config.HALL_PRINCIPAL[gid]
    occ = []
    for k in range(90):
        sim.pas()
        if k >= 30:
            occ.append(sim.occupation(h))
    assert min(occ) >= 1          # jamais « 0 voyageur »
    assert sum(occ) / len(occ) >= 10


@pytest.mark.parametrize("gid", ["GARE_NORD", "GARE_MONTPARNASSE"])
def test_invariants_de_capacite_avec_l_attente(gid):
    g, sim = _sim(gid)
    for _ in range(120):
        sim.pas()
        for v, n in g.noeuds.items():
            assert sim.occupation(v) <= n.capacite_max + 1e-6
        for a in g.aretes:
            assert a.flux <= a.capacite_max * sim.dt + 1e-6


def test_conservation_des_voyageurs_avec_l_attente():
    """Entrés + présents au départ = présents + sortis + partis en train, à chaque pas."""
    g, sim = _sim("GARE_NORD")
    depart = sim.total()
    for _ in range(120):
        sim.pas()
        c = sim.compteurs
        assert depart + c.entres == pytest.approx(sim.total() + c.sortis + c.partis_train, rel=1e-9, abs=1e-6)


def test_l_attente_se_vide_vers_les_quais():
    """Tous les voyageurs d'un train passent par le hall (part 1) : l'attente se vide au rythme Δt / durée, et
    ils finissent par prendre leur train (aucun ne reste coincé dans le hall)."""
    g, sim = _sim("GARE_EST", part_hall=1.0)
    h = config.HALL_PRINCIPAL["GARE_EST"]
    for _ in range(60):
        sim.pas()
    assert sum(q for (d, _), q in sim.pop[h].items() if d == h) > 0
    assert sim.compteurs.partis_train > 0
    sim.regles.flux_entrees = {}          # plus d'entrées : le hall doit se vider
    for _ in range(400):
        sim.pas()
    assert sum(q for (d, _), q in sim.pop[h].items() if d == h) < 0.5


def test_sans_hall_rien_ne_change():
    g, sim = _sim("GARE_NORD", part_hall=0.0)
    for _ in range(60):
        sim.pas()
    assert sim.occupation(config.HALL_PRINCIPAL["GARE_NORD"]) < 5
