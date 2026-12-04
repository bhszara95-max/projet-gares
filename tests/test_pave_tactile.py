"""Pavé tactile et molette, comme sur Google Maps : deux doigts = déplacer, pincer = zoomer, molette = zoomer.
pytest"""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

from gares.ui import app as A  # noqa: E402
from gares.ui import camera as K  # noqa: E402
from gares.ui.camera import PIXELS_PAR_UNITE, PINCEMENT_MAX, interpreter_molette  # noqa: E402


def test_pincement_avec_ctrl_zoome():
    sens, f = interpreter_molette(0.0, 0.25, True)
    assert sens == "zoom" and f > 1
    sens, f = interpreter_molette(0.0, -0.25, True)
    assert sens == "zoom" and f < 1


@pytest.mark.parametrize("web", [False, True])
def test_ecarter_les_doigts_zoome(web):
    """Écarter les doigts = ZOOMER (comme Google Maps). Windows : « molette vers le haut + Ctrl » (y > 0) ;
    navigateur : wheel avec ctrlKey et deltaY < 0, transmis par SDL en y = −deltaY / 100 > 0."""
    y = 0.25 if not web else -(-6) / 100      # Windows : 0,25 cran ; navigateur : deltaY = −6 px
    sens, f = interpreter_molette(0.0, y, True, web=web)
    assert sens == "zoom" and f > 1


@pytest.mark.parametrize("web", [False, True])
def test_rapprocher_les_doigts_dezoome(web):
    """Rapprocher les doigts = DÉZOOMER."""
    y = -0.25 if not web else -(6) / 100      # navigateur : deltaY = +6 px
    sens, f = interpreter_molette(0.0, y, True, web=web)
    assert sens == "zoom" and f < 1


@pytest.mark.parametrize("web", [False, True])
def test_pincement_continu_sans_grand_saut(web):
    """Le zoom suit les doigts de façon continue : facteur proportionnel au mouvement (deux petits
    mouvements = un grand), très proche de 1 pour un tout petit mouvement, jamais plus de PINCEMENT_MAX."""
    f = lambda y: interpreter_molette(0.0, y, True, web=web)[1]  # noqa: E731
    assert f(.02) * f(.03) == pytest.approx(f(.05))
    assert f(-.02) * f(-.03) == pytest.approx(f(-.05))
    assert 1 < f(.01) < 1.02 and 0.98 < f(-.01) < 1
    for y in (.5, 2, 10, -.5, -2, -10):
        assert 1 / PINCEMENT_MAX - 1e-9 <= f(y) <= PINCEMENT_MAX + 1e-9
    zoom = 1.0
    for _ in range(30):                        # un geste réel : une rafale de petits événements
        zoom *= f(.04 if not web else .03)
    assert 1.2 < zoom < 6                      # progressif, et on atteint un vrai zoom


def test_pincement_reconnu_dans_le_navigateur(monkeypatch):
    """Navigateur : SDL ne transmet pas le Ctrl d'un pincement ; on le lit dans l'événement wheel (ctrlKey)."""
    pygame.init()
    a = A.App(pygame.display.set_mode((1600, A.H)))
    a.accueil()
    c = a.carte
    c.camera.recentrer()
    a.souris = c.rect.center
    monkeypatch.setattr(K, "pincement_navigateur", lambda: True)
    monkeypatch.setattr(K, "WEB", True)
    monkeypatch.setattr(K.interpreter_molette, "__defaults__", (True,))
    a.evenement(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=0, precise_x=0.0, precise_y=.04, flipped=False))
    assert c.camera.z > 1                      # un zoom, pas un déplacement
    a.evenement(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=0, precise_x=0.0, precise_y=-.04, flipped=False))
    assert c.camera.z == pytest.approx(1.0)
    c.camera.recentrer()


def test_molette_par_crans_zoome():
    assert interpreter_molette(0.0, 1.0, False)[0] == "zoom"
    sens, f = interpreter_molette(0.0, -2.0, False)
    assert sens == "zoom" and f < 1


@pytest.mark.parametrize("px,py", [(0.0, 0.4), (0.3, 0.0), (-0.6, 0.25), (1.0, 0.0), (0.5, 1.5)])
def test_deux_doigts_deplacent(px, py):
    """Petites valeurs fines ou composante horizontale : la vue se déplace, y compris en diagonale."""
    sens, dx, dy = interpreter_molette(px, py, False)
    assert sens == "deplacer"
    assert (dx, dy) == (pytest.approx(-px * PIXELS_PAR_UNITE), pytest.approx(py * PIXELS_PAR_UNITE))


@pytest.fixture(scope="module")
def appli():
    pygame.init()
    a = A.App(pygame.display.set_mode((1600, A.H)))
    a.ouvrir_gare("GARE_LYON")
    a.aller("g_flux")
    return a


def _molette(appli, px, py):
    appli.evenement(pygame.event.Event(pygame.MOUSEWHEEL, x=int(px), y=int(py), precise_x=px, precise_y=py,
                                       flipped=False))


def test_evenements_deux_doigts_puis_pincement_puis_molette(appli, monkeypatch):
    v = appli.vgare
    v.camera.recentrer()
    v.camera_changee()
    appli.souris = v.rect.center
    _molette(appli, 0.0, 2.0)                         # molette : zoom × 1,44
    assert v.camera.z == pytest.approx(1.44)
    avant = (v.camera.dx, v.camera.dy)
    _molette(appli, 0.35, -0.2)                       # deux doigts, en diagonale : déplacement, pas de zoom
    assert v.camera.z == pytest.approx(1.44)
    assert v.camera.dx == pytest.approx(avant[0] - .35 * PIXELS_PAR_UNITE)
    assert v.camera.dy == pytest.approx(avant[1] - .2 * PIXELS_PAR_UNITE)
    souris = (v.rect.centerx + 120, v.rect.centery - 80)
    appli.souris = souris
    sous = v.camera.vers_monde(souris)
    monkeypatch.setattr(pygame.key, "get_mods", lambda: pygame.KMOD_LCTRL)   # pincement = molette + Ctrl
    _molette(appli, 0.0, 0.3)
    assert v.camera.z > 1.44
    assert v.camera.vers_ecran(sous) == pytest.approx(souris)   # zoom centré sous le curseur
    v.camera.recentrer()
    v.camera_changee()


def test_deplacement_borne_et_fluide(appli, monkeypatch):
    v = appli.vgare
    v.camera.recentrer()
    v.camera.zoomer(3, v.rect.center)
    v.camera_changee()
    appels = []
    monkeypatch.setattr(v, "camera_changee", lambda: appels.append(1))
    appli.souris = v.rect.center
    for _ in range(200):                              # un long glisser à deux doigts
        _molette(appli, -0.7, 0.9)
    assert appels == []                               # aucune mise en page pendant les événements…
    appli.maj(1 / 60)
    assert appels == [1]                              # … une seule à l'image suivante
    mx, my = (v.camera.z - 1) * v.camera.w / 2, (v.camera.z - 1) * v.camera.h / 2
    assert abs(v.camera.dx) <= mx + 1e-9 and abs(v.camera.dy) <= my + 1e-9   # dans les bornes


@pytest.mark.parametrize("page", ["accueil", "itin"])
def test_deux_doigts_sur_les_cartes(appli, page):
    if page == "accueil":
        appli.accueil()
        vue = appli.carte
    else:
        appli.ouvrir_gare("GARE_EST")
        appli.aller("itin")
        vue = appli.carte_iti
    vue.camera.recentrer()
    vue.camera.zoomer(2, vue.rect.center)
    vue.camera_changee()
    appli.souris = vue.rect.center
    avant = vue.camera.dx
    _molette(appli, 0.5, 0.0)
    assert vue.camera.dx == pytest.approx(avant - .5 * PIXELS_PAR_UNITE)
    appli.maj(1 / 60)
    vue.camera.recentrer()
    vue.camera_changee()
