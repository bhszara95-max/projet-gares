"""Caméra (zoom + déplacement) de la carte et des plans.  pytest"""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

from gares.ui import app as A  # noqa: E402
from gares.ui.camera import ZOOM_MAX, ZOOM_MIN, Camera  # noqa: E402


def _cam(z=1.0, dx=0.0, dy=0.0):
    c = Camera()
    c.cadrer(100, 50, 800, 600)
    c.z, c.dx, c.dy = z, dx, dy
    c.borner()
    return c


@pytest.mark.parametrize("z,dx,dy", [(1, 0, 0), (2, 120, -80), (3.7, -500, 400), (6, 1000, 1000)])
def test_inverse(z, dx, dy):
    c = _cam(z, dx, dy)
    for p in [(100, 50), (500, 350), (899, 649), (0, 0), (1234.5, -77.25)]:
        q = c.vers_monde(c.vers_ecran(p))
        assert q == pytest.approx(p)
        s = c.vers_ecran(c.vers_monde(p))
        assert s == pytest.approx(p)


def test_bornes_du_zoom():
    c = _cam()
    for _ in range(40):
        c.zoomer(1.5, (300, 200))
    assert c.z == ZOOM_MAX
    for _ in range(40):
        c.zoomer(1 / 1.5, (300, 200))
    assert c.z == ZOOM_MIN and (c.dx, c.dy) == (0, 0)   # à z = 1, aucun décalage possible


def test_on_ne_perd_pas_le_plan():
    """Quel que soit le déplacement, le cadre zoomé couvre toujours le cadre visible."""
    c = _cam(3)
    c.deplacer(10 ** 6, -10 ** 6)
    x0, y0 = c.vers_ecran((100, 50))           # coin haut-gauche du cadre, une fois zoomé
    x1, y1 = c.vers_ecran((900, 650))          # coin bas-droit
    assert x0 <= 100 + 1e-9 and y0 <= 50 + 1e-9 and x1 >= 900 - 1e-9 and y1 >= 650 - 1e-9
    assert not _cam().deplacer(50, 50)         # sans zoom, le plan ne bouge pas


def test_zoom_centre_sur_la_souris():
    c = _cam()
    souris = (700, 200)
    sous = c.vers_monde(souris)
    c.zoomer(2, souris)
    assert c.vers_ecran(sous) == pytest.approx(souris)


@pytest.fixture(scope="module")
def appli():
    pygame.init()
    return A.App(pygame.display.set_mode((1600, A.H)))


def _cliquer(appli, pos):
    for t in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        appli.evenement(pygame.event.Event(t, button=1, pos=pos))


@pytest.mark.parametrize("z", [1, 2, 4.5, 6])
def test_clic_sur_une_zone_a_tout_niveau_de_zoom(appli, z):
    appli.ouvrir_gare("GARE_LYON")
    appli.aller("g_flux")
    v = appli.vgare
    v.camera.recentrer()
    hall = "LYON_H1"
    v.camera.zoomer(z, v.pos[hall])            # le hall reste sous la souris pendant le zoom
    v.camera_changee()
    assert v.camera.z == pytest.approx(z)
    pos = tuple(map(round, v.pos[hall]))
    assert v.rect.collidepoint(pos)
    assert v.element_sous(pos) == hall
    appli.selection = None
    appli.souris = pos
    _cliquer(appli, pos)
    assert appli.selection == hall
    v.camera.recentrer()
    v.camera_changee()


def test_glisser_deplace_sans_cliquer(appli):
    appli.ouvrir_gare("GARE_EST")
    appli.aller("g_flux")
    v = appli.vgare
    v.camera.zoomer(3, v.rect.center)
    v.camera_changee()
    avant = v.camera.etat
    appli.selection = None
    p = v.rect.center
    appli.evenement(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=p))
    for k in range(1, 6):
        appli.evenement(pygame.event.Event(pygame.MOUSEMOTION, pos=(p[0] + 20 * k, p[1]), rel=(20, 0), buttons=(1, 0, 0)))
    appli.evenement(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(p[0] + 100, p[1])))
    assert v.camera.etat != avant and appli.selection is None    # un glisser n'est pas un clic
    appli.recentrer()
    assert v.camera.identite


@pytest.mark.parametrize("z", [1, 3, 6])
def test_clic_sur_une_gare_de_la_carte_zoomee(appli, z):
    appli.accueil()
    c = appli.carte
    c.camera.recentrer()
    c.camera.zoomer(z, c.pos["GARE_NORD"])
    c.camera_changee()
    pos = tuple(map(round, c.pos["GARE_NORD"]))
    assert c.element_sous(pos) == "GARE_NORD"


@pytest.mark.parametrize("reel", [False, True])
def test_au_zoom_plus_de_numeros_de_voies(appli, monkeypatch, reel):
    """Les textes gardent leur taille : au zoom, la place gagnée affiche plus de numéros de voies (tous, sur le
    plan schématique ; sur le plan réel, certains quais sortent de l'écran)."""
    from gares import fond as F
    if not reel:
        monkeypatch.setattr(F, "positions", lambda gid: None)
    elif F.positions("GARE_NORD") is None or F.plan("GARE_NORD") is None:
        pytest.skip("pas de fond réel")
    appli.ouvrir_gare("GARE_EST")
    appli.ouvrir_gare("GARE_NORD")
    assert appli.vgare.reel == reel
    v = appli.vgare
    v.camera.recentrer()
    v.camera_changee()
    visibles_1 = sum(d["visible"] for d in v.voies.values())
    v.camera.zoomer(4, v.rect.center)
    v.camera_changee()
    visibles_4 = sum(d["visible"] for d in v.voies.values())
    if not reel:
        assert visibles_4 == len(v.voies) > visibles_1
    else:   # plan réel : un numéro masqué à × 1 apparaît quand on zoome sur la tête de son quai
        v.camera.recentrer()
        v.camera_changee()
        caches = [w for w, d in v.voies.items() if not d["visible"]]
        apparus = 0
        for w in caches:
            v.camera.recentrer()
            v.camera_changee()   # la tête du quai, à l'échelle × 1
            v.camera.zoomer(4, v.bouts_quai[w][0])
            v.camera_changee()
            apparus += v.voies[w]["visible"]
        assert caches and apparus >= len(caches) / 2
    v.camera.recentrer()
    v.camera_changee()
