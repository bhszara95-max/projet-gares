"""Liens directs : l'adresse du site suit la page (#saint-lazare/incendie, #nord/flux, #lyon/itineraires…).
Ouvrir un tel lien mène directement à la page ; Précédent / Suivant du navigateur fonctionnent.
PUR PYTHON (pas de pygame), testé sans fenêtre (tests/test_liens.py).

    accueil              ""                    (pas de #)
    vue de la gare       "#saint-lazare"
    Flux                 "#saint-lazare/flux"
    Incendie             "#saint-lazare/incendie"
    Itinéraires          "#saint-lazare/itineraires"
"""
from __future__ import annotations

import unicodedata

GARES = {"GARE_NORD": "nord", "GARE_EST": "est", "GARE_ST_LAZARE": "saint-lazare", "GARE_LYON": "lyon",
         "GARE_MONTPARNASSE": "montparnasse"}
PAGES = {"gare": "", "g_flux": "flux", "f_sim": "incendie", "itin": "itineraires"}
# autres écritures acceptées à la lecture (adresse tapée à la main)
SYNONYMES = {"st-lazare": "saint-lazare", "saint-lazare": "saint-lazare", "lazare": "saint-lazare",
             "gare-du-nord": "nord", "gare-de-l-est": "est", "gare-de-lyon": "lyon",
             "itineraire": "itineraires", "evacuation": "incendie", "feu": "incendie", "plan": ""}
_PAR_SLUG = {v: k for k, v in GARES.items()}
_PAGE_PAR_SLUG = {v: k for k, v in PAGES.items()}


def adresse(page: str, gare: str | None) -> str:
    """Fragment d'adresse de la page (« » pour l'accueil)."""
    if page == "accueil" or gare not in GARES:
        return ""
    suite = PAGES.get(page, "")
    return f"#{GARES[gare]}" + (f"/{suite}" if suite else "")


def _normaliser(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()
    s = "-".join(s.replace("_", " ").replace("'", " ").split())
    return SYNONYMES.get(s, s)


def lire(fragment: str) -> tuple[str, str | None] | None:
    """(page, gare) d'un fragment d'adresse ; ("accueil", None) pour une adresse vide ; None si l'adresse
    ne désigne aucune page (par exemple les diagnostics #mesure ou #gestes : on ne bouge pas)."""
    s = (fragment or "").strip().lstrip("#").strip("/")
    if s in ("", "accueil", "paris"):
        return "accueil", None
    morceaux = [_normaliser(m) for m in s.split("/") if m.strip()]
    gare = _PAR_SLUG.get(morceaux[0]) if morceaux else None
    if gare is None:
        return None
    page = _PAGE_PAR_SLUG.get(morceaux[1] if len(morceaux) > 1 else "")
    return (page or "gare"), gare
