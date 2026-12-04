"""Liens directs : l'adresse suit la page, et une adresse mène à sa page.  pytest"""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

from gares.ui import app as A  # noqa: E402
from gares.ui import liens as L  # noqa: E402


@pytest.mark.parametrize("page, gare, attendu", [
    ("accueil", None, ""), ("gare", "GARE_NORD", "#nord"), ("g_flux", "GARE_NORD", "#nord/flux"),
    ("f_sim", "GARE_ST_LAZARE", "#saint-lazare/incendie"), ("itin", "GARE_LYON", "#lyon/itineraires"),
    ("gare", "GARE_MONTPARNASSE", "#montparnasse"), ("g_flux", "GARE_EST", "#est/flux")])
def test_aller_retour(page, gare, attendu):
    assert L.adresse(page, gare) == attendu
    assert L.lire(attendu) == (page, gare)


@pytest.mark.parametrize("tape, attendu", [
    ("#St-Lazare/Incendie", ("f_sim", "GARE_ST_LAZARE")), ("#saint_lazare/itinéraires", ("itin", "GARE_ST_LAZARE")),
    ("#NORD/", ("gare", "GARE_NORD")), ("#lyon/page-inconnue", ("gare", "GARE_LYON")), ("#", ("accueil", None)),
    ("", ("accueil", None)), ("#mesure", None), ("#gestes", None)])
def test_lecture_tolerante(tape, attendu):
    assert L.lire(tape) == attendu


def test_pas_de_pygame():
    import ast
    import inspect
    arbre = ast.parse(inspect.getsource(L))
    modules = {n.names[0].name for n in ast.walk(arbre) if isinstance(n, ast.Import)}
    modules |= {n.module for n in ast.walk(arbre) if isinstance(n, ast.ImportFrom) and n.module}
    assert not any("pygame" in m for m in modules)


def test_l_appli_suit_l_adresse():
    pygame.init()
    app = A.App(pygame.display.set_mode((1600, A.H)))
    assert app.adresse() == ""
    assert app.aller_adresse("#saint-lazare/incendie")
    assert (app.page, app.gare_active) == ("f_sim", "GARE_ST_LAZARE") and app.adresse() == "#saint-lazare/incendie"
    assert app.aller_adresse("#nord/flux") and (app.page, app.gare_active) == ("g_flux", "GARE_NORD")
    assert app.aller_adresse("#nord/itineraires") and app.page == "itin"
    assert not app.aller_adresse("#mesure") and app.page == "itin"     # diagnostic : on ne bouge pas
    assert app.aller_adresse("") and app.page == "accueil" and app.adresse() == ""
    app.ouvrir_gare("GARE_LYON")
    assert app.adresse() == "#lyon"
