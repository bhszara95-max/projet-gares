"""« Où suis-je ? » (gares/ui/guide.py) : chemin vers la sortie d'un voyageur placé sur le plan.  pytest

- sans feu : le chemin est un plus court chemin (même coût qu'un Dijkstra vers la sortie la plus proche) ;
- pendant le feu : recalcul quand une zone du chemin devient bloquée, phrase d'explication, historique ;
- plus aucun chemin : rester sur place (en fauteuil : en attente d'assistance) ;
- en fauteuil : jamais d'escalier ni d'escalator ;
- information locale : seulement la zone du voyageur et ses voisines ;
- « Suivre » : le voyageur arrive à la sortie en marchant à la vitesse du modèle.
"""
import ast
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pytest  # noqa: E402

from gares import config  # noqa: E402
from gares.core.chemins import cout, dijkstra  # noqa: E402
from gares.core.flux import Simulation  # noqa: E402
from gares.core.fumee import Incendie, ParametresIncendie  # noqa: E402
from gares.core.graphe import INFINI, charger_gare  # noqa: E402
from gares.ui.guide import Guide, accord, nom_zone  # noqa: E402

GARES = ["GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"]


def _cout_chemin(g, chemin, critere="court"):
    return sum(cout(critere, g, g.arete(u, v), v) for u, v in zip(chemin, chemin[1:]))


def _sim_en_feu(g):
    """Une simulation avec un incendie (pas encore allumé) : le guide passe en mode « feu » (état connu)."""
    sim = Simulation(g, dt=config.DT)
    sim.incendie = Incendie(g, ParametresIncendie(config.ALPHA, config.THETA1, config.THETA2, config.DELTA,
                                                  config.SOURCE_FEU))
    return sim


@pytest.mark.parametrize("gid", GARES)
def test_sans_feu_plus_court_chemin(gid):
    """Sans feu, le chemin de chaque zone a le coût d'un Dijkstra vers la sortie la plus proche."""
    g = charger_gare(gid)
    sorties = g.sorties()
    dist, _ = dijkstra(g, sorties, lambda a, u, v: cout("court", g, a, v), inverse=True)
    for v, n in g.noeuds.items():
        if n.type == "source":
            continue
        gd = Guide(g, v)
        gd.calculer()
        if dist[v] == INFINI:
            assert gd.chemin == []
            continue
        assert gd.chemin[0] == v and gd.chemin[-1] in sorties
        assert all(g.arete(a, b) is not None for a, b in zip(gd.chemin, gd.chemin[1:]))
        assert _cout_chemin(g, gd.chemin) == pytest.approx(dist[v])
        assert gd.distance() == pytest.approx(sum(g.arete(a, b).longueur for a, b in zip(gd.chemin, gd.chemin[1:])))


@pytest.mark.parametrize("gid", GARES)
def test_fauteuil_sans_escalier(gid):
    """En fauteuil : seulement des couloirs accessibles, jamais d'escalier ni d'escalator."""
    g = charger_gare(gid)
    for v, n in g.noeuds.items():
        if n.type == "source":
            continue
        gd = Guide(g, v, fauteuil=True)
        gd.calculer()
        for a, b in zip(gd.chemin, gd.chemin[1:]):
            ar = g.arete(a, b)
            assert ar.pmr and ar.type_passage not in ("escalier", "escalator"), (v, a, b, ar.type_passage)


def _depart_avec_detour(g):
    """Une zone dont le chemin passe par une zone intermédiaire qu'on peut bloquer en gardant une autre sortie."""
    for v, n in g.noeuds.items():
        if n.type not in ("carrefour", "quai"):
            continue
        gd = Guide(g, v, sim=_sim_en_feu(g))
        gd.calculer()
        if len(gd.chemin) < 3:
            continue
        milieu = gd.chemin[1]
        g.noeuds[milieu].statut = "bloqué"
        autre = gd._calcul(v)
        g.noeuds[milieu].statut = "libre"
        if autre:
            return v, milieu
    return None, None


@pytest.mark.parametrize("gid", GARES)
def test_recalcul_quand_une_zone_devient_bloquee(gid):
    """Une zone du chemin devient bloquée (détecteur) : le chemin est recalculé, l'évite, et une phrase
    l'explique dans l'historique."""
    g = charger_gare(gid)
    v, milieu = _depart_avec_detour(g)
    if v is None:
        pytest.skip("aucune zone avec un détour possible")
    sim = _sim_en_feu(g)
    gd = Guide(g, v)
    gd.calculer(sim, "globale")
    avant = list(gd.chemin)
    assert milieu in avant
    g.noeuds[milieu].statut = "bloqué"
    phrase = gd.calculer(sim, "globale", "1 min après le départ du feu")
    assert gd.chemin and milieu not in gd.chemin and gd.chemin != avant
    assert phrase and phrase.startswith("Itinéraire modifié : ")
    assert "chemin" not in phrase and ("nouvel itinéraire par" in phrase or "sortie par" in phrase)
    assert accord(nom_zone(g, milieu), "bloqué") in phrase
    assert gd.historique[-1].phrase == phrase and gd.historique[-1].instant == "1 min après le départ du feu"
    assert gd.calculer(sim, "globale") is None   # rien n'a changé : pas de nouvelle ligne
    assert len(gd.historique) == 1


def test_recalcul_avec_l_etat_connu_de_la_simulation():
    """Pendant le feu, le guide utilise l'état CONNU (Simulation.statut_connu) : une zone découverte bloquée
    par les voyageurs est évitée, même si son statut affiché est encore « libre »."""
    g = charger_gare("GARE_ST_LAZARE")
    v, milieu = _depart_avec_detour(g)
    sim = _sim_en_feu(g)
    gd = Guide(g, v)
    gd.calculer(sim, "globale")
    sim.decouverts.add(milieu)
    gd.calculer(sim, "globale")
    assert milieu not in gd.chemin


@pytest.mark.parametrize("fauteuil", [False, True])
def test_message_quand_plus_de_chemin(fauteuil):
    g = charger_gare("GARE_ST_LAZARE")
    v = "LAZ_G1"
    sim = _sim_en_feu(g)
    gd = Guide(g, v, fauteuil=fauteuil)
    gd.calculer(sim, "globale")
    assert gd.chemin
    for w in g.voisinage(v):
        g.noeuds[w].statut = "bloqué"
    phrase = gd.calculer(sim, "globale")
    assert gd.chemin == []
    lieu = nom_zone(g, v)
    if fauteuil:
        assert phrase == f"Aucune sortie accessible sans ascenseur : restez dans {lieu}, en attente d'assistance"
    else:
        assert phrase == f"Aucune sortie accessible : restez dans {lieu} et attendez les secours"
    assert gd.historique[-1].phrase == phrase


def test_information_locale():
    """En information locale, une zone bloquée loin du voyageur lui est inconnue : son chemin ne change pas ;
    en information globale, il l'évite."""
    g = charger_gare("GARE_ST_LAZARE")
    for v, n in g.noeuds.items():
        sim = _sim_en_feu(g)
        gd = Guide(g, v)
        gd.calculer(sim, "globale")
        loin = [w for w in gd.chemin[2:-1] if w not in g.voisinage(v)]
        if not loin:
            continue
        g.noeuds[loin[0]].statut = "bloqué"
        locale, globale = Guide(g, v), Guide(g, v)
        locale.calculer(sim, "locale")
        globale.calculer(sim, "globale")
        g.noeuds[loin[0]].statut = "libre"
        assert loin[0] in locale.chemin
        assert loin[0] not in globale.chemin
        return
    pytest.skip("aucun chemin assez long")


def test_suivre_jusqu_a_la_sortie():
    """« Suivre » : le voyageur marche le long du chemin et atteint la sortie après le temps de marche prévu."""
    g = charger_gare("GARE_ST_LAZARE")
    gd = Guide(g, "LAZ_G1")
    gd.calculer()
    sortie, duree = gd.sortie(), gd.duree()
    gd.demarrer()
    t = 0.0
    while not gd.arrive and t < 60:
        gd.avancer(.05)
        t += .05
        if gd.en_route:
            assert 0 <= gd.en_route[2] < 1
    assert gd.arrive and gd.zone == sortie
    assert t == pytest.approx(duree, abs=.06)
    gd.pause = True
    gd.avancer(1.0)   # en pause, il ne bouge plus
    assert gd.zone == sortie


def test_demi_tour_si_la_zone_devant_est_bloquee():
    g = charger_gare("GARE_ST_LAZARE")
    v, milieu = _depart_avec_detour(g)
    sim = _sim_en_feu(g)
    gd = Guide(g, v)
    gd.calculer(sim, "globale")
    gd.demarrer()
    while not gd.en_route:
        gd.avancer(.01)
    assert gd.en_route[:2] == (v, milieu)
    g.noeuds[milieu].statut = "bloqué"
    gd.calculer(sim, "globale")
    assert gd.en_route[:2] == (milieu, v) and gd.origine == v and milieu not in gd.chemin


def test_guide_sans_pygame():
    """Le guide reste testable sans fenêtre : il n'importe pas pygame."""
    from pathlib import Path
    src = Path(__file__).resolve().parents[1] / "gares" / "ui" / "guide.py"
    noms = set()
    for n in ast.walk(ast.parse(src.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            noms |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            noms.add(n.module.split(".")[0])
    assert "pygame" not in noms


def test_accord():
    assert accord("Galerie commerciale", "enfumé") == "Galerie commerciale enfumée"
    assert accord("Quai 5–6", "enfumé") == "Quai 5–6 enfumé"
    assert accord("Hall 1", "bloqué") == "Hall 1 bloqué"


def test_interface_epingle_et_suivre():
    """Vue de la gare et Incendie : un clic sur une zone pose l'épingle (il n'allume plus de feu), la colonne
    montre « Suivre », « Retirer » et la case « en fauteuil » ; le voyageur marche, en Plan et en Étages."""
    import pygame
    from gares.ui import app as A
    pygame.init()
    app = A.App(pygame.display.set_mode((1600, A.H)))
    app.ouvrir_gare("GARE_ST_LAZARE")
    for page in ("gare", "f_sim"):
        app.aller(page)
        if page == "f_sim":
            app._choisir_outil("ici")   # sélecteur d'outil : « Où suis-je ? »
        assert app.vgare.activer("LAZ_G1")
        assert app.guide is not None and app.guide.depart == "LAZ_G1" and app.guide.chemin
        assert app.scenario_page.sim.incendie is None
        lib = [w.libelle for w in app.widgets if hasattr(w, "libelle")]
        assert "Suivre" in lib and "Retirer" in lib and "en fauteuil" in lib
        for mode in ("plan", "etages"):
            app._regler_mode(mode)
            app._basculer_suivre()
            for _ in range(20):
                app.maj(1 / 30)
            app.dessiner()
            assert app.guide.suivre and app.vgare.position_marcheur() is not None
            assert len(app.vgare.polyligne_guide()) >= 2
            app._basculer_suivre()   # pause
            assert app.guide.pause
        app._regler_mode("plan")
        app.retirer_epingle()
        assert app.guide is None


def _appli():
    import pygame
    from gares.ui import app as A
    pygame.init()
    return A, A.App(pygame.display.set_mode((1600, A.H)))


def test_deux_foyers_simultanes():
    """Sujet 3.1 : feu sur un ou plusieurs nœuds. Outil « Allumer un feu » : chaque clic ajoute un foyer, un
    nouveau clic le retire ; au premier foyer la simulation attend Lecture ; les deux foyers brûlent ensemble."""
    A, app = _appli()
    app.ouvrir_gare("GARE_ST_LAZARE")
    app.aller("f_sim")
    assert app.outil_incendie == "feu"
    assert [o for o, _ in A.OUTILS_INCENDIE] == ["feu", "ici"]
    a, b, c = "LAZ_M1", "LAZ_Q5", "LAZ_H1"
    for v in (a, b, c):
        assert app.vgare.activer(v)
    sim = app.scenario_page.sim
    assert sim.incendie.foyers == {a, b, c} and not app.lecture and app.guide is None
    app.vgare.activer(c)   # re-clic : retiré
    assert sim.incendie.foyers == {a, b}
    t0 = sim.t
    for _ in range(10):
        app.maj(1 / 30)
    assert sim.t == t0      # en pause : rien ne brûle avant Lecture
    app._basculer_lecture()
    assert app.lecture
    while sim.t < t0 + 5:
        app.maj(1 / 30)
    assert sim.incendie.foyers == {a, b}
    assert sim.g.noeuds[a].niveau_fumee > 0 and sim.g.noeuds[b].niveau_fumee > 0
    assert [lab for _, lab in app.scenario_page.evenements].count("feu") == 1
    app.dessiner()


def test_un_seul_foyer_retire_plus_de_feu():
    A, app = _appli()
    app.ouvrir_gare("GARE_EST")
    app.aller("f_sim")
    app.vgare.activer("EST_H1")
    app.vgare.activer("EST_H1")
    assert app.scenario_page.sim.incendie is None
    assert "feu" not in [lab for _, lab in app.scenario_page.evenements]


@pytest.mark.parametrize("facteur", [0.5, 1.0, 2.0])
def test_vitesse_suivre(facteur):
    """« Suivre » : environ 10 s réelles pour 1 min simulée à × 1 (× 0,5 : deux fois plus lent) ; la
    simulation suit cette vitesse pendant le Suivre, puis reprend sa vitesse de lecture."""
    A, app = _appli()
    app.ouvrir_gare("GARE_ST_LAZARE")
    app.poser_epingle("LAZ_G2")
    app.vitesse_suivi = facteur
    app._basculer_suivre()
    assert app.pps_effectif == pytest.approx(0.6 * facteur)
    sim = app.scenario_page.sim
    t0 = sim.t
    for _ in range(round(10 / facteur * 30)):   # 10 s réelles à × 1 (20 s à × 0,5, 5 s à × 2)
        app.maj(1 / 30)
        if app.guide.arrive:
            break
    assert (sim.t - t0) * A.config.DT == pytest.approx(1.0, abs=.2)
    app.guide.pause = True
    assert app.pps_effectif == app.pas_par_seconde
