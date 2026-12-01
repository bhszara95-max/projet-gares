"""Information locale / globale : seul l'état CONNU guide les voyageurs ; l'état réel reste physique.  pytest

Graphe de test :   S1 ─ C ─ B ─ A ─ D ─ E ─ F ─ S2      (S1 est la sortie la plus proche de A, mais bloquée)
"""
import pytest

from gares.core.flux import SORTIE, Simulation
from gares.core.fumee import Incendie, ParametresIncendie
from gares.core.graphe import Arete, Graphe, Noeud


def _graphe(s1_detectee: bool = True) -> Graphe:
    noeuds = [Noeud(v, "carrefour", 100) for v in "ABCDEF"]
    # S1 non détectée : pas de détecteur (sinon l'incendie la détecte dès le premier pas)
    noeuds += [Noeud("S1", "sortie", 100, statut="bloqué" if s1_detectee else "sortie", niveau_fumee=100,
                     capteur_fumee=s1_detectee),
               Noeud("S2", "sortie", 100, statut="sortie")]
    liens = [("S1", "C", 10), ("C", "B", 10), ("B", "A", 10), ("A", "D", 20), ("D", "E", 20), ("E", "F", 20),
             ("F", "S2", 20)]
    aretes = [Arete(u, v, 100, L) for u, v, L in liens]
    return Graphe(noeuds, aretes, "test")


def _sim(connaissance: str, s1_detectee: bool = True) -> Simulation:
    g = _graphe(s1_detectee)
    sim = Simulation(g, dt=1 / 6, connaissance=connaissance, part_pmr=0.0, graine=1)
    # S1 : niveau de fumée 100 = physiquement bloquée ; sans détecteur, détection après δ = 1000 pas
    sim.incendie = Incendie(g, ParametresIncendie(delta=1000))
    return sim


def _prochain(sim: Simulation, u: str) -> str:
    choix = sim._tables({(SORTIE, False)})[(SORTIE, False)][u]
    return choix[0][0] if choix else None


def test_globale_evite_tout_de_suite_une_sortie_bloquee_connue():
    sim = _sim("globale")
    assert _prochain(sim, "A") == "D"      # S1 est à 3 couloirs, mais connue bloquée : on part vers S2
    assert _prochain(sim, "B") == "A"


def test_locale_n_evite_pas_une_sortie_bloquee_a_2_couloirs_ou_plus():
    sim = _sim("locale")
    assert _prochain(sim, "A") == "B"      # S1 à 3 couloirs : ignorée, elle paraît libre
    assert _prochain(sim, "B") == "C"      # S1 à 2 couloirs : toujours ignorée
    assert _prochain(sim, "C") == "B"      # à côté de S1 : on la voit bloquée, on fait demi-tour


def test_sortie_bloquee_non_detectee_decouverte_en_butant_dessus():
    """Sans détection, même l'information globale ne connaît pas le blocage ; un voyageur qui bute sur la
    zone la découvre (contrainte physique : on ne peut pas y entrer) et l'itinéraire est recalculé."""
    sim = _sim("globale", s1_detectee=False)
    assert _prochain(sim, "A") == "B"      # S1 paraît libre : rien n'est détecté
    sim.pop["C"][(SORTIE, False)] = 10.0
    sim.pas()                              # les 10 voyageurs en C butent sur S1 (fumée 100)
    assert "S1" in sim.decouverts and sim.occupation("S1") == 0   # personne n'est entré dans S1
    assert _prochain(sim, "A") == "D"      # désormais connue bloquée : itinéraire recalculé vers S2


def test_cout_n_utilise_que_l_etat_connu():
    """Une zone réellement bloquée mais non détectée ne coûte rien de plus tant qu'elle n'est pas connue."""
    sim = _sim("globale")
    sim.g.noeuds["S1"].statut = "sortie"           # S1 bloquée réellement, inconnue
    sim.g.noeuds["B"].niveau_fumee = 100.0         # B aussi, inconnue
    assert _prochain(sim, "A") == "B"
    sim.g.noeuds["B"].statut = "bloqué"            # B détectée : évitée
    assert _prochain(sim, "A") == "D"


@pytest.mark.parametrize("connaissance", ["globale", "locale"])
def test_on_n_entre_jamais_dans_une_zone_bloquee(connaissance):
    sim = _sim(connaissance, s1_detectee=False)
    sim.pop["B"][(SORTIE, False)] = 30.0
    for _ in range(30):
        sim.pas()
        assert sim.occupation("S1") == 0
