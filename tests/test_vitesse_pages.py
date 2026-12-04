"""Vitesse des changements de page : état de départ des gares calculé une fois et réutilisé, préparation
progressive, indicateur, un seul pas de simulation par image.  pytest"""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

from gares.ui import app as A  # noqa: E402
from gares.ui import scenario as S  # noqa: E402


@pytest.fixture()
def appli():
    pygame.init()
    a = A.App(pygame.display.set_mode((1600, A.H)))
    a.departs.clear()          # sans états précalculés : on teste le calcul
    return a


def test_etat_de_depart_identique_a_la_mise_en_route(appli):
    """Repartir d'un état de départ = exactement l'état atteint après la mise en route (même simulation)."""
    gid = "GARE_EST"
    d = appli.depart(gid)
    assert d["t"] == S.MISE_EN_ROUTE
    sc = S.scenario_gare(appli, gid, appli.macro.g, d)
    i = sc.sim.instantane()
    assert i["t"] == d["t"] and i["pop"] == d["pop"] and i["transit"] == d["transit"]
    assert sc.sim.total() > 0                       # la gare est déjà en service
    assert sc.historique[0]["t"] == S.MISE_EN_ROUTE  # la timeline commence à l'état de départ


def test_depart_partage_et_non_modifie(appli):
    """Flux et Incendie partent du même état ; faire avancer l'un ne change ni l'autre ni l'état gardé."""
    appli.ouvrir_gare("GARE_EST")
    flux, feu = appli.sc_flux["GARE_EST"], appli.sc_feu["GARE_EST"]
    d = appli.depart("GARE_EST")
    avant = {v: dict(p) for v, p in d["pop"].items()}
    for _ in range(5):
        flux.avancer()
    assert feu.sim.t == S.MISE_EN_ROUTE and d["pop"] == avant
    assert flux.g is not feu.g                      # deux graphes distincts (statuts, fumée)


def test_recommencer_et_scenarios_sans_nouvelle_mise_en_route(appli, monkeypatch):
    appli.ouvrir_gare("GARE_LYON")
    appli.aller("f_sim")
    appels = []
    monkeypatch.setattr(S, "mettre_en_route", lambda *a, **k: appels.append(1) or {})
    appli.lancer_scenario("hall")
    appli.reinitialiser()
    appli._regler_detecteurs(False)
    assert appels == []                              # l'état de départ est réutilisé
    assert appli.scenario_page.sim.t == S.MISE_EN_ROUTE


def test_cle_et_empreinte(appli):
    """Un autre réglage (heure, critère) donne une autre clé ; un état d'une autre empreinte est ignoré."""
    k = appli._cle_depart("GARE_NORD")
    appli.heure = 18
    assert appli._cle_depart("GARE_NORD") != k
    assert k[-1] == S.empreinte()


def test_lire_departs_ignore_un_etat_perime(tmp_path):
    f = tmp_path / "d.pickle"
    S.ecrire_departs({("GARE_NORD", 1.0, "court", "globale", "autre empreinte"): {"t": 0},
                      ("GARE_NORD", 1.0, "court", "globale", S.empreinte()): {"t": 60}}, f)
    d = S.lire_departs(f, tmp_path / "absent.pickle")
    assert list(d.values()) == [{"t": 60}]


def test_preparation_progressive(appli):
    """Mode appli : la page s'affiche tout de suite, la mise en route se fait image par image, l'indicateur
    s'affiche, puis Flux et Incendie repartent de l'état atteint."""
    appli.progressif = True
    appli.ouvrir_gare("GARE_ST_LAZARE")
    assert appli.en_preparation() and appli.scenario_page.sim.t == 0
    appli.aller("g_flux")
    assert not appli.page_prete() and appli.vgare.neutre      # pas de couleurs tant qu'elle se prépare
    appli.t_pas = 1.0                                         # attente estimée > 200 ms : indicateur
    appli.dessiner()
    assert appli._indicateur
    for _ in range(400):
        if not appli.en_preparation():
            break
        appli.maj(1 / 60)
    assert not appli.en_preparation() and appli.page_prete()
    assert appli.sc_flux["GARE_ST_LAZARE"].sim.t >= S.MISE_EN_ROUTE
    assert appli.sc_feu["GARE_ST_LAZARE"].sim.t == S.MISE_EN_ROUTE


def test_action_pendant_la_preparation(appli):
    """Allumer un feu pendant la mise en route : elle est d'abord terminée (jamais un feu dans une gare vide)."""
    appli.progressif = True
    appli.ouvrir_gare("GARE_EST")
    appli.aller("f_sim")
    v = next(iter(appli.scenario_page.g.noeuds))
    appli.basculer_foyer(v)
    assert not appli.en_preparation()
    assert appli.scenario_page.sim.t == S.MISE_EN_ROUTE and appli.scenario_page.sim.incendie


def test_un_seul_pas_par_image(appli):
    """Une image en retard ne déclenche pas une rafale de pas de simulation (saccades)."""
    appli.ouvrir_gare("GARE_EST")
    appli.aller("g_flux")
    t = appli.scenario_page.sim.t
    appli.maj(2.0)                   # 2 s d'un coup : 12 pas « dus »
    assert appli.scenario_page.sim.t - t <= 1
