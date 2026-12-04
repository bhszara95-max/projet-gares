"""Vue Étages : choisit, pour chaque gare, l'orientation fixe la plus lisible (pas de bouton de rotation).

Critère : le moins d'étiquettes cachées (numéros de voies, noms des sorties et des commerces, « N accès »,
« niveau supposé » qui n'ont pas trouvé de place) ; à égalité, les plateaux les plus grands (échelle).
Affiche le tableau des 4 quarts de tour et la valeur à recopier dans `ROTATION` (gares/ui/etages.py).

    python scripts/orientation_etages.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from gares.ui import app as A  # noqa: E402
from gares.ui import etages as E  # noqa: E402


def caches(v) -> int:
    """Nombre d'étiquettes de la vue Étages qui n'ont pas trouvé de place à × 1."""
    return (sum(not d["visible"] for d in v.voies.values())
            + sum(not vis for _, _, vis in v.noms_sorties.values())
            + sum(not t[-1] for t in v.noms_commerces.values())
            + sum(r is None for _, r in v.etiq_faisceaux.values())
            + sum(not vis for _, vis in v.mentions_supposees.values()))


def mesurer(app, gid: str) -> list[tuple[int, int, float]]:
    """(rotation, étiquettes cachées, échelle) pour les 4 quarts de tour. O(4 · mise en page)."""
    app.ouvrir_gare(gid)
    app.aller("g_flux")
    app._regler_mode("etages")
    v = app.vgare
    res = []
    for r in range(4):
        v.rotation = r
        v.camera.recentrer()
        v.camera_changee()
        res.append((r, caches(v), round(v.ech, 3)))
    return res


def meilleure(mesures: list[tuple[int, int, float]]) -> int:
    return min(mesures, key=lambda m: (m[1], -m[2], m[0]))[0]


def main() -> None:
    pygame.init()
    app = A.App(pygame.display.set_mode((1600, A.H)))
    choix = {}
    for gid in E.NIVEAUX_ZONES:
        m = mesurer(app, gid)
        choix[gid] = meilleure(m)
        print(gid, "  ".join(f"r{r}: {c} cachées, échelle {e}" for r, c, e in m), "->", choix[gid])
    print("ROTATION =", choix)


if __name__ == "__main__":
    main()
