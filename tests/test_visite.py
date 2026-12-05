"""Mini-visite guidée : 3 bulles à la première visite, passables, jamais revues ensuite.  pytest"""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

from gares.ui import app as A  # noqa: E402
from gares.ui import visite as V  # noqa: E402


def test_trois_bulles_et_passer():
    v = V.Visite()
    assert not v.active
    v.commencer()
    assert v.courante()[0] == "gare" and len(V.ETAPES) == 3
    assert v.suivante() and v.suivante()
    assert v.courante()[0] == "aide"
    assert not v.suivante() and not v.active        # après la dernière : fermée
    v.commencer()
    v.passer()
    assert not v.active


def test_deja_vue_memorisee(tmp_path):
    f = tmp_path / "gares" / "visite_vue"
    assert not V.deja_vue(f)
    V.marquer_vue(f)
    assert V.deja_vue(f)


def test_textes_respectent_le_glossaire():
    for _, titre, texte in V.ETAPES:
        for mot in ("personnes", "chemin", "capteur"):
            assert mot not in (titre + texte).lower()


@pytest.fixture()
def appli(monkeypatch):
    pygame.init()
    vues = []
    monkeypatch.setattr(V, "marquer_vue", lambda *a: vues.append(1))
    a = A.App(pygame.display.set_mode((1600, A.H)))
    a.vues_marquees = vues
    return a


def _clic(app, pos):
    app.evenement(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))


def test_pas_de_visite_hors_de_l_appli(appli):
    """Tests, captures, mesure : l'appli ne lance jamais la visite d'elle-même (seulement principal)."""
    assert not appli.visite.active


def test_clic_ailleurs_passe_a_la_suivante_sans_ouvrir_de_gare(appli):
    appli.visite.commencer()
    appli.dessiner()
    gare = appli.carte.pos["GARE_NORD"]
    _clic(appli, (round(gare[0]), round(gare[1])))
    assert appli.visite.etape == 1 and appli.page == "accueil"   # le clic ne fait rien d'autre
    for k in range(2):
        appli.dessiner()
        _clic(appli, (5, 500))
    assert not appli.visite.active and appli.vues_marquees == [1]


def test_bouton_passer_et_echap(appli):
    appli.visite.commencer()
    appli.dessiner()
    _clic(appli, appli._visite_passer.center)
    assert not appli.visite.active and appli.vues_marquees == [1]
    appli.visite.commencer()
    appli.evenement(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="", mod=0))
    assert not appli.visite.active


def test_chaque_bulle_se_dessine(appli):
    appli.visite.commencer()
    for _ in V.ETAPES:
        appli.dessiner()
        assert appli._visite_suivant.colliderect(appli.ecran.get_rect())
        appli.visite.suivante()
