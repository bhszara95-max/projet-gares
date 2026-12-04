"""python -m gares.visite3d [gare] [--mesure SECONDES] [--capture FICHIER.png] [--vue N | --vue escalier]

gare : est (par défaut), nord, lyon, saint-lazare, montparnasse (ou GARE_EST…).
--mesure N : le visiteur marche seul N secondes, puis affiche le nombre d'images par seconde (et --capture).
Ursina est une dépendance OPTIONNELLE : pip install ursina.
"""
from __future__ import annotations

import sys

NOMS = {"est": "GARE_EST", "nord": "GARE_NORD", "lyon": "GARE_LYON", "saint-lazare": "GARE_ST_LAZARE",
        "st-lazare": "GARE_ST_LAZARE", "lazare": "GARE_ST_LAZARE", "montparnasse": "GARE_MONTPARNASSE"}


def gare(arg: str) -> str:
    a = arg.strip().lower()
    if a.upper().startswith("GARE_"):
        return a.upper()
    if a in NOMS:
        return NOMS[a]
    raise SystemExit(f"Gare inconnue : {arg}. Choix : {', '.join(sorted(set(NOMS)))}.")


def main(argv: list[str]) -> None:
    gid, mesure, capture, vue = "GARE_EST", 0.0, None, None
    k = 0
    while k < len(argv):
        if argv[k] == "--mesure":
            mesure, k = float(argv[k + 1]), k + 2
        elif argv[k] == "--vue":
            vue = argv[k + 1]
            vue, k = (int(vue) if vue.lstrip('-').isdigit() else vue), k + 2
        elif argv[k] == "--capture":
            capture, k = argv[k + 1], k + 2
        else:
            gid, k = gare(argv[k]), k + 1
    try:
        import ursina  # noqa: F401
    except ImportError:
        raise SystemExit("La visite 3D a besoin d'Ursina (optionnel) : pip install ursina")
    from .rendu import lancer
    lancer(gid, mesure, capture, vue)


if __name__ == "__main__":
    main(sys.argv[1:])
