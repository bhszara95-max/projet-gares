"""Légende cliquable : cliquer un élément fait clignoter ce qu'il désigne (zones, gares, accès, itinéraire).  pytest"""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

from gares import style  # noqa: E402
from gares.ui import app as A  # noqa: E402


@pytest.fixture()
def appli():
    pygame.init()
    a = A.App(pygame.display.set_mode((1600, A.H)))
    a.departs.clear()
    return a


def _dessin(app):
    app.transition = None
    app.dessiner()


def _clic_legende(app, sym):
    _dessin(app)
    r = next(r for r, s in app.items_legende if s == sym)
    app.evenement(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=r.center))


def test_accueil_les_gares_de_la_classe(appli):
    """Accueil : « moins de 40 % » fait clignoter les gares de cette classe, sans ouvrir de gare."""
    _dessin(appli)
    sym = next(s for _, s in appli.items_legende if isinstance(s, tuple))
    attendu = sum(1 for n in appli.macro.g.noeuds.values() if n.type == "gare" and appli._classe(n.taux) == appli._classe(sym[1]))
    _clic_legende(appli, sym)
    assert appli.page == "accueil"
    if attendu:
        assert appli.clignote["sym"] == sym and len(appli.cibles_legende(sym)) == attendu
    else:
        assert appli.clignote is None and appli.notif


def test_flux_acces_et_occupation(appli):
    appli.ouvrir_gare("GARE_NORD")
    appli.aller("g_flux")
    _clic_legende(appli, "acces")
    pts = appli.cibles_legende("acces")
    assert appli.clignote and len(pts) > 10                       # les points d'accès réels des quais
    assert all(appli.vgare.rect.colliderect(r) for r in pts)
    # les classes d'occupation réunies = toutes les zones (hors sorties)
    total = sum(len(appli.cibles_legende(s)) for _, s in appli.items_legende if isinstance(s, tuple))
    assert total == sum(1 for n in appli.scenario_page.g.noeuds.values() if n.type != "sortie")


def test_incendie_rien_avant_le_feu_puis_les_zones(appli):
    appli.ouvrir_gare("GARE_LYON")
    appli.aller("f_sim")
    appli.lancer_scenario("hall")
    _dessin(appli)
    _clic_legende(appli, "bloque")
    assert appli.clignote is None and appli.notif                 # pas encore de zone bloquée : un message
    _clic_legende(appli, "feu")
    assert appli.clignote["sym"] == "feu"
    assert len(appli.cibles_legende("feu")) == len(appli.scenario_page.sim.incendie.foyers)
    for _ in range(40):
        appli.scenario_page.avancer()
    bloquees = [v for v, n in appli.scenario_page.g.noeuds.items() if n.statut == "bloqué"]
    assert len(appli.cibles_legende("bloque")) == len(bloquees) > 0


def test_itineraire_le_trait(appli):
    appli.ouvrir_gare("GARE_NORD")
    appli.aller("itin")
    appli._choisir_depart("GARE_LYON")
    _dessin(appli)
    sym = next(s for _, s in appli.items_legende if str(s).startswith("iti_"))
    _clic_legende(appli, sym)
    (genre, pts), = appli.cibles_legende(sym)
    assert genre == "ligne" and len(pts) > 1
    assert len(appli.cibles_legende("depart")) > 0


def test_reclic_arrete_et_fin_toute_seule(appli):
    appli.ouvrir_gare("GARE_NORD")
    appli.aller("g_flux")
    _clic_legende(appli, "acces")
    _clic_legende(appli, "acces")
    assert appli.clignote is None                                 # re-clic : on arrête
    _clic_legende(appli, "acces")
    for _ in range(int(style.D_CLIGNOTE * 60) + 5):
        appli.maj(1 / 60)
    assert appli.clignote is None                                 # 3 battements puis plus rien


def test_texte_de_la_legende_pas_cliquable(appli):
    _dessin(appli)
    assert all(s != "texte" for _, s in appli.items_legende)
