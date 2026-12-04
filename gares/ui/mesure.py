"""Mesure du temps de chaque changement de page, en natif (python -m gares --mesure) et dans le navigateur
(adresse terminée par #mesure). Outil de diagnostic : rien ne change pour l'utilisateur sans ce mode.

Un « robot » (générateur appelé au début de chaque image par App.frame) enchaîne les changements de page.
Pour chacun, on additionne le temps de CALCUL de l'appli (action + images suivantes, sans l'attente de
l'image suivante) :
- « visible » : l'action et la première image dessinée après elle (la page apparaît) ;
- « complète » : jusqu'à ce que la page soit prête (plus rien à préparer en arrière-plan) ;
- « pire image » : la plus longue des 30 images suivantes (saccade).
Le temps est aussi réparti par poste (simulation, lecture des JSON, mise en page, étiquettes, vue Étages,
fond de carte, itinéraires, dessin…), en temps exclusif : chaque instant compte pour le poste le plus intérieur.
"""
from __future__ import annotations

import functools
import json
import time
from pathlib import Path

POSTES: dict[str, float] = {}
_pile: list[list] = []          # [poste, début, temps des postes intérieurs]


def _envelopper(fn, poste: str):
    @functools.wraps(fn)
    def f(*a, **k):
        t0 = time.perf_counter()
        _pile.append([poste, t0, 0.0])
        try:
            return fn(*a, **k)
        finally:
            _, debut, interieur = _pile.pop()
            total = time.perf_counter() - debut
            POSTES[poste] = POSTES.get(poste, 0.0) + total - interieur
            if _pile:
                _pile[-1][2] += total
    f._mesure = True
    return f


def instrumenter() -> None:
    """Enveloppe les fonctions coûteuses (une seule fois) pour répartir le temps par poste."""
    from . import app as A, etages, fond_cache, scenario, vue_carte, vue_gare
    from .. import fond, opendata
    from ..core import flux, graphe
    cibles = [
        (Path, "read_text", "lecture des JSON"), (json, "loads", "lecture des JSON"),
        (flux.Simulation, "pas", "simulation (pas de temps)"),
        (flux.Simulation, "instantane", "simulation (pas de temps)"),
        (flux.Simulation, "restaurer", "simulation (pas de temps)"),
        (graphe.Graphe, "depuis_json_interne", "création des graphes"),
        (graphe.Graphe, "depuis_json_macro", "création des graphes"),
        (flux.Simulation, "__init__", "création des graphes"),
        (vue_gare.VueGare, "_mise_en_page", "mise en page du plan"),
        (vue_gare.VueGare, "_placer_voies", "étiquettes (voies, commerces)"),
        (vue_gare.VueGare, "_placer_noms_commerces", "étiquettes (voies, commerces)"),
        (vue_gare.VueGare, "_mise_en_page_etages", "vue Étages (mise en page)"),
        (vue_gare.VueGare, "_etiquettes_etages", "vue Étages (étiquettes)"),
        (vue_gare.VueGare, "dessiner", "dessin du plan"),
        (vue_carte.VueCarte, "preparer", "carte : mise en page"),
        (vue_carte.VueCarte, "_fond", "carte : fond (OSM)"),
        (fond_cache.FondCache, "dessiner", "carte : fond (OSM)"),
        (vue_carte.VueCarte, "calculer_itineraires", "itinéraires (Dijkstra)"),
        (vue_carte.VueCarte, "dessiner", "dessin de la carte"),
        (A.App, "construire", "construire (contrôles)"),
        (A.App, "dessiner", "dessin (reste)"),
        (A.App, "maj", "mise à jour (reste)"),
    ]
    del etages, scenario, fond, opendata
    for obj, nom, poste in cibles:
        fn = getattr(obj, nom)
        if not getattr(fn, "_mesure", False):
            setattr(obj, nom, _envelopper(fn, poste))


def etapes(app) -> list[tuple[str, object]]:
    """Les changements de page mesurés, dans l'ordre (mêmes en natif et dans le navigateur)."""
    def ouvrir(gid):
        return lambda: app.ouvrir_gare(gid, app.carte.pos[gid])
    return [
        ("accueil → Saint-Lazare", ouvrir("GARE_ST_LAZARE")),
        ("gare → Flux", lambda: app.aller("g_flux")),
        ("Flux → Incendie", lambda: app.aller("f_sim")),
        ("Incendie → Itinéraires", lambda: app.aller("itin")),
        ("Itinéraires → vue de la gare", lambda: app.aller("gare")),
        ("changer de gare → Nord", lambda: app._changer_gare("GARE_NORD")),
        ("Nord : Plan → Étages", lambda: app._regler_mode("etages")),
        ("Nord Étages → Flux", lambda: app.aller("g_flux")),
        ("→ accueil", app.accueil),
        ("accueil → Lyon", ouvrir("GARE_LYON")),
        ("Lyon → Incendie + scénario hall", lambda: (app.aller("f_sim"), app.lancer_scenario("hall"))),
        ("accueil → Saint-Lazare (2e fois)", lambda: (app.accueil(), ouvrir("GARE_ST_LAZARE")())),
    ]


def robot(app, resultats: list):
    """Générateur : une étape par appel de App.frame. Remplit `resultats` puis s'arrête."""
    for _ in range(30):                     # l'accueil s'installe
        yield
    for nom, action in etapes(app):
        POSTES.clear()
        t0 = time.perf_counter()
        action()
        t_action = time.perf_counter() - t0
        yield                                # la page est dessinée pendant cette image
        visible = t_action + app.duree_image
        complete, n = visible, 0
        while not app.page_prete() and n < 2000:
            yield
            complete += app.duree_image
            n += 1
        postes = dict(POSTES)
        pire, postes_pire = 0.0, {}
        for _ in range(30):
            POSTES.clear()
            yield
            if app.duree_image > pire:
                pire, postes_pire = app.duree_image, dict(POSTES)
        resultats.append({"etape": nom, "visible_ms": round(1000 * visible), "complete_ms": round(1000 * complete),
                          "pire_image_ms": round(1000 * pire),
                          "postes_ms": {k: round(1000 * v) for k, v in sorted(postes.items(), key=lambda x: -x[1])
                                        if v >= .002},
                          "pire_postes_ms": {k: round(1000 * v) for k, v in sorted(postes_pire.items(), key=lambda x: -x[1])
                                             if v >= .005}})


def tableau(resultats: list, titre: str) -> str:
    lignes = [f"\n{titre}", f"{'changement de page':34s} {'visible':>8s} {'complète':>9s} {'pire image':>11s}   postes principaux"]
    for r in resultats:
        p = ", ".join(f"{k} {v}" for k, v in list(r["postes_ms"].items())[:4])
        lignes.append(f"{r['etape']:34s} {r['visible_ms']:6d} ms {r['complete_ms']:6d} ms {r['pire_image_ms']:8d} ms   {p}")
        if r.get("pire_postes_ms"):
            lignes.append(f"{'':34s} pire image : " + ", ".join(f"{k} {v}" for k, v in list(r["pire_postes_ms"].items())[:4]))
    return "\n".join(lignes)
