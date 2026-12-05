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


# --- fluidité des gestes (zoom, déplacement) : python -m gares --mesure-zoom, ou « #mesure-zoom » ---------
def scenarios_gestes(app) -> list[tuple[str, object, object]]:
    """(nom, mise en place, vue) : les écrans où l'on mesure un zoom puis un déplacement."""
    def ouvrir(gid, page, mode="plan", lecture=False):
        def f():
            if app.page == "accueil" or app.gare_active != gid:
                app.ouvrir_gare(gid, app.carte.pos[gid])
            if page != app.page:
                app.aller(page)
            app._regler_mode(mode)
            app.vgare.camera.recentrer()
            app.vgare.camera_changee()
            app.lecture = lecture
        return f

    def accueil():
        app.accueil()
        app.carte.camera.recentrer()
        app.carte.camera_changee()
    return [
        ("carte de Paris", accueil, lambda: app.carte),
        ("plan (Saint-Lazare)", ouvrir("GARE_ST_LAZARE", "gare"), lambda: app.vgare),
        ("Étages (Nord)", ouvrir("GARE_NORD", "gare", "etages"), lambda: app.vgare),
        ("Flux en marche (Saint-Lazare)", ouvrir("GARE_ST_LAZARE", "g_flux", "plan", True), lambda: app.vgare),
        ("Incendie en cours (Lyon, Étages)", lambda: (ouvrir("GARE_LYON", "f_sim", "etages", True)(),
                                                     app.lancer_scenario("hall"), setattr(app, "lecture", True)),
         lambda: app.vgare),
    ]


def robot_gestes(app, resultats: list, images: int = 30):
    """Générateur (une étape par image) : pour chaque écran, `images` images de pincement (zoom) puis
    `images` images de cliquer-glisser ; temps de calcul de chaque image, et de l'image qui suit le geste."""
    import pygame
    for _ in range(30):
        yield
    for nom, installer, vue_de in scenarios_gestes(app):
        installer()
        n = 0
        while (app.transition or not app.page_prete()) and n < 2000:
            yield
            n += 1
        for _ in range(20):                       # la page s'installe (premiers pas, mise en page)
            yield
        vue = vue_de()
        c = vue.rect.center
        app.souris = c
        temps_zoom, temps_glisser = [], []
        for k in range(images):                   # pincement : écarter les doigts, 3 % par image
            g = vue.gestes
            g.t_geste = time.monotonic()
            g._changer(vue.camera.zoomer(1.03, c))
            yield
            temps_zoom.append(app.duree_image)
        x, y = c
        app.evenement(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(x, y)))
        for k in range(images):                   # cliquer-glisser : 6 px par image
            x += 6
            y += 3
            app.evenement(pygame.event.Event(pygame.MOUSEMOTION, pos=(x, y), rel=(6, 3), buttons=(1, 0, 0)))
            yield
            temps_glisser.append(app.duree_image)
        app.evenement(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(x, y)))
        fin = []
        for _ in range(30):                       # après le geste : redessin complet
            yield
            fin.append(app.duree_image)
        tous = sorted(temps_zoom + temps_glisser)
        moy = sum(tous) / len(tous)
        resultats.append({"ecran": nom, "moyenne_ms": round(1000 * moy, 1),
                          "p95_ms": round(1000 * tous[int(.95 * (len(tous) - 1))], 1),
                          "pire_ms": round(1000 * tous[-1], 1),
                          "zoom_ms": round(1000 * sum(temps_zoom) / len(temps_zoom), 1),
                          "glisser_ms": round(1000 * sum(temps_glisser) / len(temps_glisser), 1),
                          "images_s": round(min(60.0, 1 / max(moy, 1e-6)), 1),
                          "fin_geste_ms": round(1000 * max(fin), 1)})
        app.lecture = False


def tableau_gestes(resultats: list, titre: str) -> str:
    lignes = [f"\n{titre}",
              f"{'écran':34s} {'moyenne':>8s} {'95 %':>8s} {'pire':>8s} {'zoom':>7s} {'glisser':>8s} {'images/s':>9s} {'fin du geste':>13s}"]
    for r in resultats:
        lignes.append(f"{r['ecran']:34s} {r['moyenne_ms']:6.1f} ms {r['p95_ms']:5.1f} ms {r['pire_ms']:5.1f} ms "
                      f"{r['zoom_ms']:5.1f} ms {r['glisser_ms']:5.1f} ms {r['images_s']:8.1f} {r['fin_geste_ms']:9.1f} ms")
    return "\n".join(lignes)
