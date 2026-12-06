"""Fond réaliste OpenStreetMap (couche visuelle UNIQUEMENT, sans pygame)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

OSM = Path(__file__).resolve().parent / "data" / "osm"


@lru_cache(maxsize=None)
def _lire(nom: str) -> dict | None:
    try:
        return json.loads((OSM / nom).read_text("utf-8"))
    except (OSError, ValueError):
        return None


def carte() -> dict | None:
    """Carte de Paris : {"rues", "rues_locales", "rail", "parcs"} en [lon, lat], ou None."""
    return _lire("carte_fond.json")


def plan(gid: str) -> dict | None:
    """Plan d'une gare : {"batiment", "quais", "voies", "rues"} en mètres depuis la gare, ou None."""
    d = _lire("plans_fond.json")
    return None if d is None else d.get("gares", {}).get(gid)


def positions(gid: str) -> dict | None:
    """Position réelle (m) de chaque zone d'une gare, ou None si le fichier manque."""
    d = _lire("positions.json")
    return None if d is None else d.get("gares", {}).get(gid)


def oublier() -> None:
    """Pour les tests : relire les fichiers."""
    _lire.cache_clear()
