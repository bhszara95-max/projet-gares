"""Rendu réaliste OpenStreetMap : couche visuelle seulement (aucune donnée du graphe ne change).  pytest"""
import json
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

from gares import fond as F  # noqa: E402
from gares.core.graphe import charger_gare  # noqa: E402
from gares.ui import app as A  # noqa: E402

OSM = Path(__file__).resolve().parent.parent / "gares" / "data" / "osm"
GARES = ["GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"]
avec_positions = pytest.mark.skipif(F.positions("GARE_NORD") is None, reason="pas de positions.json")
avec_plans = pytest.mark.skipif(F.plan("GARE_NORD") is None, reason="pas de plans_fond.json")


@avec_positions
@pytest.mark.parametrize("gid", GARES)
def test_chaque_zone_a_une_position_sourcee(gid):
    g, pos = charger_gare(gid), F.positions(gid)
    assert set(pos) == set(g.noeuds)
    for v, n in g.noeuds.items():
        src = pos[v]["source"]
        assert src.startswith(("OSM", "estimée"))
        if n.type == "quai":
            assert src.startswith("OSM ") and {"angle", "longueur", "largeur"} <= set(pos[v])
        if n.type == "sortie" and n.extra.get("sortie_reelle") and "OSM " in n.extra.get("source", ""):
            assert src.startswith("OSM")        # une sortie ajoutée avec des portes OSM est à ses portes


@pytest.fixture(scope="module")
def appli():
    pygame.init()
    return A.App(pygame.display.set_mode((1600, A.H)))


@avec_positions
@avec_plans
def test_plan_reel_quais_et_portes_a_leur_place(appli):
    appli.ouvrir_gare("GARE_NORD")
    v = appli.vgare
    assert v.reel and not v.etages
    pos = F.positions("GARE_NORD")
    for w, n in v.sc.g.noeuds.items():
        p = pos[w]
        attendu = v.ecran_reel(p["x"], p["y"])
        if n.type == "quai":     # le quai dessiné est centré sur le quai réel
            poly = v.poly_quai[w]
            c = (sum(x for x, _ in poly) / 4, sum(y for _, y in poly) / 4)
            assert c == pytest.approx(attendu, abs=1.5)
        elif p["source"].startswith("OSM"):   # une sortie à sa porte réelle : jamais déplacée
            assert v.pos[w] == pytest.approx(attendu, abs=.5)


@avec_positions
@avec_plans
def test_plan_reel_etiquettes_sans_chevauchement(appli):
    appli.ouvrir_gare("GARE_NORD")
    v = appli.vgare
    etiq = v.etiquettes
    for i, (_, a, _) in enumerate(etiq):
        for _, b, _ in etiq[i + 1:]:
            assert not a.colliderect(b)
    for genre, r, zone in etiq:
        for w, (forme, rr) in v.formes.items():
            if forme != "quai_iso" and w != zone:
                assert not r.colliderect(rr), (genre, zone, w)


def test_repli_sans_fichier(appli, monkeypatch):
    """Sans positions.json (ou sans fond de la gare) : le plan schématique, comme avant."""
    monkeypatch.setattr(F, "positions", lambda gid: None)
    appli.ouvrir_gare("GARE_EST")
    appli.ouvrir_gare("GARE_LYON")
    assert not appli.vgare.reel and appli.vgare.voies
    monkeypatch.setattr(F, "carte", lambda: None)
    appli.accueil()
    appli.carte.camera_changee()
    appli.dessiner()


def test_le_graphe_ne_contient_aucune_position_reelle():
    """Couche visuelle seulement : les JSON du graphe n'ont ni positions OSM ni fond."""
    for gid in GARES:
        d = json.loads((OSM.parent / f"{gid.lower()}_interne.json").read_text("utf-8"))
        assert not any("x_m" in n or "position_reelle" in n for n in d["noeuds"])
