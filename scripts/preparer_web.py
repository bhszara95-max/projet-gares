"""Prépare le dossier de la version web (pygbag) : build/site/."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
SITE = RACINE / "build" / "site"

# fichiers de gares/data/osm/ réellement lus par l'application
OSM_LUS = {"seine_carte.json", "quais.json", "distances.json",   # distances : écran « Sources »
           "carte_fond.json"}   # fond réaliste de la carte de Paris (couche visuelle)
# fichiers du paquet inutiles à l'application
INUTILES = {"validation.py"}


def _copier_paquet(src: Path, dst: Path) -> None:
    for f in src.rglob("*"):
        rel = f.relative_to(src)
        if f.is_dir() or "__pycache__" in rel.parts or f.suffix == ".pyc":
            continue
        if rel.parts[0] in INUTILES:
            continue
        if rel.parts[:2] == ("data", "osm") and f.name not in OSM_LUS:
            continue
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst / rel)


def preparer() -> Path:
    if SITE.exists():
        shutil.rmtree(SITE)
    SITE.mkdir(parents=True)
    shutil.copy2(RACINE / "main.py", SITE / "main.py")
    _copier_paquet(RACINE / "gares", SITE / "gares")
    shutil.copytree(RACINE / "assets", SITE / "assets")
    precalculer_departs(SITE / "gares" / "data" / "etats_depart.pickle")
    return SITE


def precalculer_departs(fichier: Path) -> None:
    """États de départ des 5 gares à l'heure par défaut."""
    from gares.ui import scenario as S
    S.ecrire_departs(S.departs_par_defaut(), fichier)


if __name__ == "__main__":
    site = preparer()
    n = sum(1 for f in site.rglob("*") if f.is_file())
    taille = sum(f.stat().st_size for f in site.rglob("*") if f.is_file()) / 1e6
    print(f"{site}  ({n} fichiers, {taille:.1f} Mo)")
