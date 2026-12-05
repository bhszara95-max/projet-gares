"""Mini-visite guidée : 3 bulles sur la carte de Paris, à la toute première visite seulement.
« Passer » (ou Échap) la ferme ; un clic ailleurs (ou Entrée, Espace, →) passe à la bulle suivante.
Une fois vue ou passée, elle ne revient plus : mémoire du navigateur (localStorage) sur le site, petit
fichier dans ~/.cache/gares_paris/ sur PC. Jamais dans les tests, les captures ni la mesure (elle n'est
lancée que par principal()).
PUR PYTHON (pas de pygame), testé sans fenêtre (tests/test_visite.py).
"""
from __future__ import annotations

import sys
from pathlib import Path

WEB = sys.platform == "emscripten"
CLE_NAVIGATEUR = "gares_visite_vue"
FICHIER_PC = Path.home() / ".cache" / "gares_paris" / "visite_vue"

# (cible, titre, texte) ; cible = ce que la bulle montre sur l'accueil (calculé par l'appli)
ETAPES: list[tuple[str, str, str]] = [
    ("gare", "Les 5 grandes gares de Paris",
     "Cliquez une gare (sur la carte ou dans la liste) pour ouvrir son plan : Flux, Incendie, Itinéraires."),
    ("carte", "Zoomer, se déplacer",
     "Pincez ou utilisez la molette pour zoomer ; glissez pour vous déplacer. « Recentrer » ramène la vue."),
    ("aide", "Une question ?",
     "Le bouton « ? » explique chaque page : gestes, couleurs, ce qu'on peut cliquer."),
]


class Visite:
    """Où en est la visite : étape courante (None = fermée)."""

    def __init__(self) -> None:
        self.etape: int | None = None

    @property
    def active(self) -> bool:
        return self.etape is not None

    def commencer(self) -> None:
        self.etape = 0

    def suivante(self) -> bool:
        """Passe à la bulle suivante ; renvoie False (et ferme) après la dernière."""
        if self.etape is None:
            return False
        self.etape += 1
        if self.etape >= len(ETAPES):
            self.etape = None
            return False
        return True

    def passer(self) -> None:
        self.etape = None

    def courante(self) -> tuple[str, str, str] | None:
        return ETAPES[self.etape] if self.etape is not None else None


def deja_vue(fichier: Path = FICHIER_PC) -> bool:
    """La visite a-t-elle déjà été vue (ou passée) sur cet ordinateur / ce navigateur ?"""
    if WEB:
        try:
            v = __import__("platform").window.localStorage.getItem(CLE_NAVIGATEUR)
            return v is not None and str(v) not in ("", "None", "null", "undefined")
        except Exception:
            return True       # mémoire du navigateur inaccessible : on ne l'impose pas à chaque visite
    return fichier.exists()


def marquer_vue(fichier: Path = FICHIER_PC) -> None:
    if WEB:
        try:
            __import__("platform").window.localStorage.setItem(CLE_NAVIGATEUR, "1")
        except Exception:
            pass
        return
    try:
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_text("1", encoding="utf-8")
    except OSError:
        pass
