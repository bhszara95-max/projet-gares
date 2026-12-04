"""Fond réaliste OpenStreetMap (carte de Paris) : couche visuelle seulement (aucune donnée du graphe ne
change).  pytest"""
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


def test_plans_de_gare_sans_fond_osm(appli):
    """Le fond OSM reste seulement sur la carte de Paris : les plans de gare n'ont que « Plan » et « Étages »."""
    appli.ouvrir_gare("GARE_LYON")
    assert appli.vgare.modes() == ["plan", "etages"] and appli.vgare.voies
    assert not hasattr(appli.vgare, "ecran_reel")


def test_repli_sans_fichier(appli, monkeypatch):
    """Sans carte_fond.json : la carte de Paris schématique, comme avant."""
    monkeypatch.setattr(F, "carte", lambda: None)
    appli.accueil()
    appli.carte.camera_changee()
    appli.dessiner()


def test_le_graphe_ne_contient_aucune_position_reelle():
    """Couche visuelle seulement : les JSON du graphe n'ont ni positions OSM ni fond."""
    for gid in GARES:
        d = json.loads((OSM.parent / f"{gid.lower()}_interne.json").read_text("utf-8"))
        assert not any("x_m" in n or "position_reelle" in n for n in d["noeuds"])
