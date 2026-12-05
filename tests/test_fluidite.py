"""Fluidité des gestes : image figée pendant un geste, caches du plan, simulation en pause.  pytest"""
import os
import time

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

from gares.ui import app as A  # noqa: E402


@pytest.fixture(scope="module")
def appli():
    pygame.init()
    a = A.App(pygame.display.set_mode((1600, A.H)))
    a.transition = None
    return a


def _page(appli, gid, page, mode="plan"):
    appli.ouvrir_gare(gid)
    appli.aller(page)
    appli.transition = None
    appli._regler_mode(mode)
    for _ in range(3):
        appli.maj(1 / 60)
    return appli.vgare


def _sans_geste(v):
    v.gestes.t_geste = -1.0
    v.gestes.glisse = False


def _image(appli, v):
    appli.ecran.fill((0, 0, 0))
    v.dessiner(appli.ecran)
    return pygame.image.tobytes(appli.ecran.subsurface(v.rect), "RGB")


@pytest.mark.parametrize("mode", ["plan", "etages"])
def test_cache_du_plan_identique_au_rendu_complet(appli, mode):
    """Le plan recollé depuis le cache est exactement le plan redessiné."""
    v = _page(appli, "GARE_NORD", "g_flux", mode)
    _sans_geste(v)
    appli.lecture = False
    v.cache_dessous = None
    a = _image(appli, v)
    n = v.rendus_dessous
    b = _image(appli, v)
    assert v.rendus_dessous == n          # deuxième image : rien n'a changé, le cache est recollé
    assert a == b
    appli.lecture = True


def test_cache_refait_quand_le_contenu_change(appli):
    v = _page(appli, "GARE_ST_LAZARE", "g_flux")
    _sans_geste(v)
    _image(appli, v)
    n = v.rendus_dessous
    appli.scenario_page.avancer()          # un pas de simulation : les occupations changent
    _image(appli, v)
    assert v.rendus_dessous == n + 1
    v.survol = next(iter(v.sc.g.noeuds))   # le survol change aussi le dessin
    _image(appli, v)
    assert v.rendus_dessous == n + 2
    v.survol = None


def test_pendant_un_geste_l_image_est_seulement_deplacee(appli):
    """Au début du geste, une image ; ensuite ni mise en page ni rendu, et la simulation est en pause."""
    v = _page(appli, "GARE_LYON", "g_flux", "etages")
    appli.lecture = True
    sim = appli.scenario_page.sim
    v.gestes.t_geste = time.monotonic()
    v.gestes._changer(v.camera.zoomer(1.1, v.rect.center))
    appli.maj(1 / 60)
    appli.dessiner()                       # première image du geste : rendue puis gardée
    assert v.image_geste.prete
    version, rendus, t_sim = v.version, v.rendus_dessous, sim.t
    for _ in range(10):
        v.gestes.t_geste = time.monotonic()
        v.gestes._changer(v.camera.deplacer(5, 3))
        appli.maj(.2)
        appli.dessiner()
    assert v.version == version            # aucune mise en page pendant le geste
    assert v.rendus_dessous == rendus      # aucun rendu du plan
    assert sim.t == t_sim                  # simulation en pause
    _sans_geste(v)                          # fin du geste : tout est refait proprement
    appli.maj(1 / 60)
    appli.dessiner()
    assert not v.image_geste.prete and v.version == version + 1


def test_geste_sur_la_carte(appli):
    appli.accueil()
    appli.transition = None
    c = appli.carte
    c.gestes.t_geste = time.monotonic()
    c.gestes._changer(c.camera.zoomer(1.2, c.rect.center))
    appli.maj(1 / 60)
    appli.dessiner()
    assert c.image_geste.prete
    n = c.image_geste.captures
    c.gestes.t_geste = time.monotonic()
    c.gestes._changer(c.camera.deplacer(10, 0))
    appli.maj(1 / 60)
    appli.dessiner()
    assert c.image_geste.captures == n     # même image, seulement déplacée
    c.gestes.t_geste = -1.0
    appli.maj(1 / 60)
    appli.dessiner()
    assert not c.image_geste.prete
    appli.recentrer()


def test_fin_du_geste_rapide():
    from gares.ui.camera import Gestes
    assert Gestes.FIN_GESTE == pytest.approx(.15)
