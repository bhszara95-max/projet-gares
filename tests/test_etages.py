"""Vue en étages (2,5D) : niveaux des zones, plateaux, rotation, clics.  pytest"""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

from gares.core.graphe import charger_gare  # noqa: E402
from gares.ui import app as A  # noqa: E402
from gares.ui import etages as E  # noqa: E402


def test_niveaux_de_la_gare_de_l_est():
    g = charger_gare("GARE_EST")
    niv = E.niveaux(g, "GARE_EST")
    assert set(niv) == set(g.noeuds)                     # chaque zone a un niveau
    assert all(niv[v][0] == 0 for v, n in g.noeuds.items() if n.type == "quai")   # quais OSM au niveau 0
    assert niv["EST_C1"][0] == -1 and niv["EST_H1"][0] == niv["EST_H2"][0] == 0
    assert niv["EST_E4"][0] == -1                         # l'accès métro est sur le plateau du couloir métro
    assert not any(sup for _, sup in niv.values())        # aucun niveau supposé à l'Est
    assert {z for z, _ in niv.values()} == set(E.PLATEAUX["GARE_EST"])   # un nom lisible par plateau


def test_gare_sans_niveaux_pas_de_vue_etages():
    for gid in ("GARE_NORD", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"):
        if gid not in E.gares_en_etages():
            assert E.niveaux(charger_gare(gid), gid) is None


def test_sorties_ajoutees_niveau_de_la_porte():
    g = charger_gare("GARE_EST")
    for n in g.noeuds.values():
        if n.extra.get("sortie_reelle"):
            assert n.extra.get("niveau_porte") == 0.0     # portes OSM de l'Est : toutes au niveau 0


@pytest.fixture(scope="module")
def appli():
    pygame.init()
    a = A.App(pygame.display.set_mode((1600, A.H)))
    a.ouvrir_gare("GARE_EST")
    a.aller("g_flux")
    a._regler_etages(True)
    return a


def test_bascule_plan_etages(appli):
    v = appli.vgare
    assert v.etages and v.plateaux and v.poly_quai
    libelles = [getattr(w, "libelle", None) for w in appli.widgets]
    assert "◀" in libelles and "▶" in libelles           # rotation seulement en vue Étages
    appli._regler_etages(False)
    assert not v.plateaux and "◀" not in [getattr(w, "libelle", None) for w in appli.widgets]
    appli._regler_etages(True)


def _cliquer(appli, pos):
    for t in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        appli.evenement(pygame.event.Event(t, button=1, pos=pos))


@pytest.mark.parametrize("rotation", [0, 1, 2, 3])
@pytest.mark.parametrize("z", [1, 3])
def test_clic_sur_une_zone_en_vue_etages(appli, rotation, z):
    v = appli.vgare
    v.rotation = rotation
    v.camera.recentrer()
    v.camera.zoomer(z, v.rect.center)
    v.camera_changee()
    for cible in ("EST_H2", "EST_C1"):
        pos = tuple(map(round, v.pos[cible]))
        if not v.rect.collidepoint(pos):
            continue
        appli.selection = None
        appli.souris = pos
        _cliquer(appli, pos)
        assert appli.selection == cible
    v.rotation = 0
    v.camera.recentrer()
    v.camera_changee()


@pytest.mark.parametrize("rotation", [0, 1, 2, 3])
def test_plateaux_empiles_sans_se_recouvrir(appli, rotation):
    v = appli.vgare
    v.rotation = rotation
    v.camera_changee()
    (z0, bas), (z1, haut) = v.plateaux                   # du plus bas au plus haut
    assert z0 < z1
    assert max(y for _, y in haut) <= min(y for _, y in bas) + 1   # le plateau du dessus est au-dessus
    v.rotation = 0
    v.camera_changee()


def test_ascenseurs_hachures_en_evacuation(appli, monkeypatch):
    appli.aller("f_sim")
    appli.lancer_scenario("hall")
    sc = appli.scenario_page
    while not sc.sim.evacuation:
        sc.avancer()
    appels = []
    monkeypatch.setattr(A.R, "hachures", lambda *a, **k: appels.append(a))
    appli.dessiner()
    assert appels   # au moins les ascenseurs (pas utilisés pendant une évacuation)
