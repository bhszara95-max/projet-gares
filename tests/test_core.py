"""Tests des algorithmes (gares/core). networkx sert uniquement de référence."""
import itertools

import networkx as nx
import pytest

from gares.core import chemins, proprietes
from gares.core.flux import SORTIE, ReglesGare, ReglesMacro, Simulation, flux_entrees_gare
from gares.core.fumee import Incendie, ParametresIncendie
from gares.core.graphe import INFINI, Arete, Graphe, Noeud, charger_gare, charger_macro, ids_gares

GARES = ids_gares()


def petit_graphe():
    """S1 — C1 — E1 (exemple du sujet) + raccourci S1—E1 par un escalier."""
    n = [Noeud("S1", "magasin", 40, 12), Noeud("C1", "carrefour", 60, 5), Noeud("E1", "sortie", 100, 0, statut="sortie")]
    a = [Arete("S1", "C1", 10, 8.0), Arete("C1", "E1", 15, 12.0), Arete("S1", "E1", 5, 15.0, pmr=False)]
    return Graphe(n, a)


def vers_nx(g: Graphe, critere="court"):
    G = nx.DiGraph()
    G.add_nodes_from(g.noeuds)
    for u in g.noeuds:
        for v, a in g.voisins(u):
            c = chemins.cout(critere, g, a, v)
            if c != INFINI:
                G.add_edge(u, v, weight=c)
    return G


# --- format ----------------------------------------------------------------
def test_aller_retour_json_format_impose():
    g = charger_gare("GARE_NORD")
    d = g.vers_json_interne()
    assert set(d) == {"noeuds", "aretes"}
    assert set(d["noeuds"][0]) == {"id", "type", "capacite_max", "occupation", "capteur_fumee", "niveau_fumee", "statut"}
    assert set(d["aretes"][0]) == {"source", "cible", "capacite_max", "longueur", "statut", "sens", "pmr"}


# --- chemins ---------------------------------------------------------------
def test_plus_court_chemin_petit_graphe():
    g = petit_graphe()
    assert chemins.itineraire(g, "S1", "E1", "court") == (["S1", "E1"], 15.0)
    assert chemins.itineraire(g, "S1", "E1", "pmr") == (["S1", "C1", "E1"], 20.0)


@pytest.mark.parametrize("gare", GARES)
@pytest.mark.parametrize("critere", ["court", "fluide", "pmr"])
def test_dijkstra_egale_networkx(gare, critere):
    g = charger_gare(gare)
    G = vers_nx(g, critere)
    for s, t in itertools.product(list(g.noeuds)[:6], g.sorties()):
        _, c = chemins.itineraire(g, s, t, critere)
        attendu = nx.dijkstra_path_length(G, s, t) if nx.has_path(G, s, t) else INFINI
        assert c == pytest.approx(attendu)


def test_fluide_evite_le_noeud_sature():
    g = Graphe([Noeud("A", "carrefour", 10), Noeud("B", "carrefour", 10, 10), Noeud("C", "carrefour", 10),
                Noeud("E", "sortie", 10, statut="sortie")],
               [Arete("A", "B", 10, 1), Arete("B", "E", 10, 1), Arete("A", "C", 10, 1.5), Arete("C", "E", 10, 1.5)])
    assert chemins.itineraire(g, "A", "E", "court")[0] == ["A", "B", "E"]
    assert chemins.itineraire(g, "A", "E", "fluide")[0] == ["A", "C", "E"]


def test_noeud_bloque_retire_et_sens_unique():
    g = petit_graphe()
    g.noeuds["C1"].statut = "bloqué"
    assert chemins.itineraire(g, "S1", "E1", "pmr") == ([], INFINI)
    g2 = Graphe([Noeud("A", "carrefour", 1), Noeud("B", "carrefour", 1)], [Arete("A", "B", 1, 1, sens="unique")])
    assert chemins.itineraire(g2, "A", "B")[0] == ["A", "B"]
    assert chemins.itineraire(g2, "B", "A")[0] == []


def test_prochains_pas_menent_a_une_sortie():
    g = charger_gare("GARE_LYON")
    suiv, dist = chemins.prochains_pas_vers(g, g.sorties())
    for v in g.noeuds:
        if dist[v] == INFINI:
            continue
        x, pas = v, 0
        while x not in g.sorties():
            x, pas = suiv[x], pas + 1
            assert pas < 50


def test_macro_pmr_evite_les_metros_non_accessibles():
    g = charger_macro()
    ch, _ = chemins.itineraire(g, "GARE_ST_LAZARE", "GARE_MONTPARNASSE", "pmr")
    assert ch == ["GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"]
    assert chemins.itineraire(g, "GARE_ST_LAZARE", "GARE_MONTPARNASSE", "court")[0] == ["GARE_ST_LAZARE", "GARE_MONTPARNASSE"]


# --- flux --------------------------------------------------------------------
@pytest.mark.parametrize("gare", GARES)
def test_invariants_capacite(gare):
    macro, g = charger_macro(), charger_gare(gare)
    sim = Simulation(g, regles=ReglesGare(flux_entrees_gare(macro, gare, g), facteur=3.0))
    for _ in range(200):
        sim.pas()
        for n in g.noeuds.values():
            assert n.occupation <= n.capacite_max + 1e-6
            assert n.occupation >= -1e-9
        for a in g.aretes:
            assert a.flux <= a.capacite_max * sim.dt + 1e-6


def test_conservation_des_personnes():
    g = charger_gare("GARE_EST")
    sim = Simulation(g)  # pas d'entrées ni de départs
    sim.declencher_evacuation()
    avant = sim.total()
    for _ in range(20):
        sim.pas()
        assert sim.total() + sim.compteurs.sortis == pytest.approx(avant)


def test_evacuation_complete_sans_incendie():
    g = charger_gare("GARE_NORD")
    sim = Simulation(g)
    sim.declencher_evacuation()
    for _ in range(400):
        sim.pas()
    # tout le monde est sorti, sauf les voyageurs en fauteuil des quais RER (accès par ascenseur seulement,
    # pas d'ascenseur en évacuation) : ils attendent une assistance sur place
    assert sim.total() == pytest.approx(sum(sim.attente_assistance.values()), abs=1e-6)
    assert all(g.noeuds[v].type == "quai" for v in sim.attente_assistance)
    assert sim.compteurs.t_fin_evacuation is not None


def test_pmr_coince_au_restaurant_lyon():
    g = charger_gare("GARE_LYON")
    sim = Simulation(g)
    sim.declencher_evacuation()
    for _ in range(400):
        sim.pas()
    reste = sim.pop["LYON_M1"]
    assert reste.get((SORTIE, True), 0) > 0 and reste.get((SORTIE, False), 0) == pytest.approx(0, abs=1e-6)


def test_capacite_arete_limite_le_debit():
    g = Graphe([Noeud("A", "carrefour", 1000, 600), Noeud("E", "sortie", 1000, statut="sortie")],
               [Arete("A", "E", 60, 10)])
    sim = Simulation(g, dt=1.0, part_pmr=0)
    sim.declencher_evacuation()
    sim.pas()
    assert sim.compteurs.sortis == pytest.approx(60)


def test_macro_simulation_tourne():
    g = charger_macro()
    sim = Simulation(g, regles=ReglesMacro())
    for _ in range(60):
        sim.pas()
    assert any(a.flux > 0 for a in g.aretes)
    for n in g.noeuds.values():
        assert n.occupation <= n.capacite_max + 1e-6


# --- fumée -------------------------------------------------------------------
def test_regle_de_diffusion():
    g = Graphe([Noeud("A", "carrefour", 1), Noeud("B", "carrefour", 1), Noeud("C", "carrefour", 1)],
               [Arete("A", "B", 1, 1), Arete("B", "C", 1, 1)])
    inc = Incendie(g, ParametresIncendie(alpha=0.5, source=20))
    inc.allumer("A")
    inc.pas()
    assert [g.noeuds[v].niveau_fumee for v in "ABC"] == [20, 0, 0]
    inc.pas()  # B reçoit 0,5·(20−0) ; A reçoit sa source
    assert [g.noeuds[v].niveau_fumee for v in "ABC"] == [40, 10, 0]
    for _ in range(100):
        inc.pas()
    assert all(g.noeuds[v].niveau_fumee <= 100 for v in "ABC")


def test_retard_de_detection_sans_capteur():
    g = Graphe([Noeud("A", "carrefour", 1, capteur_fumee=True), Noeud("B", "carrefour", 1, capteur_fumee=False)],
               [Arete("A", "B", 1, 1)])
    p = ParametresIncendie(alpha=0.0, theta1=10, theta2=90, delta=3, source=20)
    inc = Incendie(g, p)
    inc.allumer("A")
    inc.allumer("B")
    inc.pas()
    assert "A" in inc.detectes and "B" not in inc.detectes
    for _ in range(3):
        inc.pas()
    assert "B" in inc.detectes


def test_statuts_et_aretes():
    g = petit_graphe()
    inc = Incendie(g, ParametresIncendie(alpha=0, theta1=10, theta2=50, source=60))
    inc.allumer("C1")
    inc.pas()
    assert g.noeuds["C1"].statut == "bloqué"
    assert g.arete("S1", "C1").statut == "bloqué" and g.arete("S1", "E1").statut == "libre"


def test_evacuation_recalcule_les_chemins():
    g = charger_gare("GARE_NORD")
    sim = Simulation(g, part_pmr=0)
    sim.incendie = Incendie(g)
    sim.incendie.allumer("NORD_H1")
    for _ in range(300):
        sim.pas()
    assert sim.evacuation
    assert sim.compteurs.evacues > 0


# --- propriétés ----------------------------------------------------------------
REL, _ = proprietes.charger_relation()


def nx_gp():
    G = nx.Graph()
    G.add_nodes_from(GARES)
    for parts in REL.values():
        G.add_edges_from(itertools.combinations(parts, 2))
    return G


def test_proprietes_contre_networkx():
    adj = proprietes.graphe_proprietes(REL, GARES)
    G = nx_gp()
    assert proprietes.nb_aretes(adj) == G.number_of_edges()
    assert sorted(map(sorted, proprietes.composantes_connexes(adj))) == sorted(map(sorted, nx.connected_components(G)))
    assert proprietes.points_articulation(adj) == set(nx.articulation_points(G))
    assert proprietes.nb_aretes(adj) <= proprietes.borne_aretes(REL)


def test_portefeuilles_sont_des_cliques():
    adj = proprietes.graphe_proprietes(REL, GARES)
    for parts in REL.values():
        assert proprietes.est_clique(adj, list(parts))


def test_cfc_et_graphe_reduit():
    succ = proprietes.graphe_controle(REL, GARES)
    D = nx.DiGraph([(u, v) for u in succ for v in succ[u]])
    D.add_nodes_from(GARES)
    assert sorted(map(sorted, proprietes.cfc_tarjan(succ))) == sorted(map(sorted, nx.strongly_connected_components(D)))
    _, red = proprietes.graphe_reduit(succ)
    assert proprietes.tri_topologique(red) is not None
    assert proprietes.tri_topologique({1: {2}, 2: {1}}) is None


def test_temps_de_traversee_et_reservation():
    g = Graphe([Noeud("A", "carrefour", 100, 50), Noeud("B", "carrefour", 60), Noeud("E", "sortie", 100, statut="sortie")],
               [Arete("A", "B", 600, 10, temps_traversee=1.0), Arete("B", "E", 600, 10)])
    sim = Simulation(g, dt=1 / 6, part_pmr=0)
    sim.declencher_evacuation()
    sim.pas()
    assert sim.occupation("B") == 0 and sim.reserve["B"] == pytest.approx(50)  # en route (6 pas)
    assert sim.total() == pytest.approx(50)
    for _ in range(10):
        sim.pas()
        assert g.noeuds["B"].occupation + sim.reserve["B"] <= 60 + 1e-6
    assert sim.compteurs.sortis == pytest.approx(50)


def test_evacuation_change_la_destination_des_personnes_en_route():
    macro, g = charger_macro(), charger_gare("GARE_ST_LAZARE")
    sim = Simulation(g, regles=ReglesGare(flux_entrees_gare(macro, "GARE_ST_LAZARE", g)))
    for _ in range(120):
        sim.pas()
    sim.declencher_evacuation()
    for _ in range(300):
        sim.pas()
    assert sim.total() < 1
