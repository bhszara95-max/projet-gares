"""Règles réelles d'une évacuation incendie : pas d'ascenseur, escalator = escalier, répartition entre
les sorties (coût « moins encombré »).  pytest"""
import importlib.util
from pathlib import Path

import pytest

from gares.core.chemins import DEBIT_ESCALIER, capacite_evacuation, cout, pmr_evacuation
from gares.core.flux import SORTIE, Simulation
from gares.core.graphe import Arete, Graphe, Noeud


def _sortie(i: str) -> Noeud:
    return Noeud(i, "sortie", 10_000, statut="sortie")


# --- a) pas d'ascenseur ; voyageurs en fauteuil « en attente d'assistance » -------------------------------
def test_ascenseur_jamais_utilise_en_evacuation():
    """Quai relié à la sortie par un escalier (long) et un ascenseur (court) : en évacuation, personne ne
    prend l'ascenseur, même les valides pour qui il est bien plus court."""
    g = Graphe([Noeud("Q", "quai", 1000, 200), Noeud("H", "carrefour", 1000), _sortie("E")],
               [Arete("Q", "H", 110, 200, type_passage="escalier", pmr=False, largeur=2),
                Arete("Q", "E", 12, 5, type_passage="ascenseur", pmr=True, largeur=1),
                Arete("H", "E", 500, 10)])
    sim = Simulation(g, part_pmr=0.0)
    sim.declencher_evacuation()
    vu_ascenseur = 0.0
    for _ in range(200):
        sim.pas()
        vu_ascenseur += g.arete("Q", "E").flux
    assert vu_ascenseur == 0.0
    assert sim.total() < 1e-6


def test_fauteuil_sans_ascenseur_en_attente_d_assistance_pas_bloque():
    """Quai : un escalier vers E, un ascenseur vers E2. En évacuation, les valides prennent l'escalier ; les
    voyageurs en fauteuil n'ont plus de sortie : ils attendent une assistance, comptés à part des bloqués."""
    g = Graphe([Noeud("Q", "quai", 1000, 100), _sortie("E"), _sortie("E2")],
               [Arete("Q", "E", 110, 20, type_passage="escalier", pmr=False, largeur=2),
                Arete("Q", "E2", 12, 5, type_passage="ascenseur", pmr=True, largeur=1)])
    sim = Simulation(g, part_pmr=0.1)
    sim.declencher_evacuation()
    for _ in range(100):
        sim.pas()
    assert sim.attente_assistance["Q"] == pytest.approx(10)       # les 10 % en fauteuil
    assert sim.bloques == {}                                        # pas comptés avec les bloqués
    assert sim.total() == pytest.approx(10)                         # conservation : ils sont toujours là
    assert sim.compteurs.t_fin_evacuation is not None               # l'évacuation des autres est finie


def test_couloir_de_quai_mixte_perd_sa_part_d_ascenseur():
    """Couloir de quai regroupant un escalier (2 m) et un ascenseur (1 m) : en évacuation, il garde la
    capacité de l'escalier seul, et il n'est plus praticable en fauteuil."""
    a = Arete("Q", "H", 165, 15, type_passage="rampe", pmr=True, largeur=3,
              extra={"acces": [{"type": "escalier"}, {"type": "ascenseur"}]})
    assert capacite_evacuation(a) == pytest.approx(110)
    assert not pmr_evacuation(a)
    tete = Arete("Q", "H", 600, 15, type_passage="rampe", pmr=True, largeur=8,
                 extra={"acces": [{"type": "tete"}, {"type": "ascenseur"}]})
    assert pmr_evacuation(tete)


# --- b) escalator = escalier de même largeur ----------------------------------------------------------------
def test_escalator_compte_comme_un_escalier():
    esc = Arete("A", "B", 55, 15, type_passage="escalator", pmr=False, largeur=1)
    escalier = Arete("A", "B", 55, 15, type_passage="escalier", pmr=False, largeur=1)
    assert capacite_evacuation(esc) == capacite_evacuation(escalier) == DEBIT_ESCALIER * 1
    g = Graphe([Noeud("A", "carrefour", 100), Noeud("B", "carrefour", 100)], [esc])
    assert cout("fluide", g, esc, "B", evacuation=True) == cout("fluide", g, escalier, "B", evacuation=True)


def test_generateur_donne_aux_escalators_la_capacite_d_un_escalier():
    racine = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("gen", racine / "scripts" / "generer_donnees.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert gen.DEBIT_ESCALIER == DEBIT_ESCALIER
    for largeur in (1.0, 2.0, 3.5):
        assert gen.capacite_arete("escalator", largeur) == gen.capacite_arete("escalier", largeur)


# --- c) répartition entre les sorties (coût « moins encombré ») --------------------------------------------
def _deux_sorties():
    """Hall de 600 voyageurs ; sortie E1 à 10 m, sortie E2 à 14 m, même couloir (60 / min)."""
    return Graphe([Noeud("H", "carrefour", 1000, 600), _sortie("E1"), _sortie("E2")],
                  [Arete("H", "E1", 60, 10), Arete("H", "E2", 60, 14)])


def test_evacuation_repartie_entre_les_sorties():
    g = _deux_sorties()
    sim = Simulation(g, part_pmr=0.0)
    sim.declencher_evacuation()
    par_sortie = {"E1": 0.0, "E2": 0.0}
    for _ in range(300):
        sim.pas()
        for s in par_sortie:
            par_sortie[s] += g.arete("H", s).flux
    assert sim.total() < 1e-6
    assert par_sortie["E2"] > 0.25 * 600     # la sortie un peu plus loin sert vraiment


def test_hors_evacuation_le_critere_choisi_reste():
    """Sans évacuation, rien ne change : au plus court, tout le monde vise la sortie la plus proche."""
    g = _deux_sorties()
    sim = Simulation(g, part_pmr=0.0)
    sim.pas()
    assert sim.tables[(SORTIE, False)]["H"] == "E1"
    assert g.arete("H", "E2").flux == 0.0


def test_une_zone_se_vide_par_plusieurs_sorties_dans_le_meme_pas():
    """Cour : une petite sortie proche (156 / min, 15 m) et une grande un peu plus loin (1 092 / min, 20 m).
    À chaque pas, les deux servent en même temps, au prorata de leur capacité : plus de bascule de toute la
    foule d'une sortie à l'autre (ce qui laissait la grande sortie inutilisée)."""
    g = Graphe([Noeud("C", "carrefour", 2000, 900), _sortie("P"), _sortie("G")],
               [Arete("C", "P", 156, 15), Arete("C", "G", 1092, 20)])
    sim = Simulation(g, part_pmr=0.0)
    sim.declencher_evacuation()
    for _ in range(4):
        sim.pas()
        p, gr = g.arete("C", "P").flux, g.arete("C", "G").flux
        assert p > 0 and gr > 0
        assert gr / p == pytest.approx(1092 / 156, rel=0.01)


def test_bilan_compte_l_attente_d_assistance_a_part():
    from gares import conventions as C
    g = Graphe([Noeud("Q", "quai", 1000, 100), _sortie("E"), _sortie("E2")],
               [Arete("Q", "E", 110, 20, type_passage="escalier", pmr=False, largeur=2),
                Arete("Q", "E2", 12, 5, type_passage="ascenseur", pmr=True, largeur=1)])
    sim = Simulation(g, part_pmr=0.1)
    sim.declencher_evacuation()
    while sim.compteurs.t_fin_evacuation is None:
        sim.pas()
    phrase = C.phrase_bilan(sim)
    assert "90 % des voyageurs évacués, aucun bloqué" in phrase
    assert "10 voyageurs en fauteuil en attente d'assistance" in phrase


def test_encombrement_mesure_sur_la_capacite_reelle_d_un_couloir_enfume():
    """Un couloir enfumé n'a que la moitié de sa capacité : saturé, il doit paraître plein (taux 1), pas à
    moitié vide, sinon le coût « moins encombré » ne voit pas le bouchon."""
    from gares.core.fumee import Incendie
    g = Graphe([Noeud("H", "carrefour", 1000, 600), _sortie("E")], [Arete("H", "E", 60, 10)])
    for n in g.noeuds.values():
        n.niveau_fumee = 40.0          # au-dessus de θ1, sous θ2 ; égal partout : ne bouge pas
    sim = Simulation(g, part_pmr=0.0)
    sim.incendie = Incendie(g)
    sim.declencher_evacuation()
    sim.pas()
    a = g.arete("H", "E")
    assert a.flux == pytest.approx(60 * sim.dt / 2)
    assert a.taux == pytest.approx(1.0)
