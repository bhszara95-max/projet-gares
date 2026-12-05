"""Interface (sans fenêtre) : pages et navigation, onglets d'itinéraire, lisibilité du plan, bilan.  pytest"""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

from gares import conventions as C  # noqa: E402
from gares.ui import app as A  # noqa: E402

GARES = ["GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"]


@pytest.fixture(scope="module")
def appli():
    pygame.init()
    return A.App(pygame.display.set_mode((1600, A.H)))


def test_une_seule_page_itineraires():
    assert A.ORDRE == ["gare", "g_flux", "f_sim", "itin"]
    assert [c for c, _, _ in A.ONGLETS_ITINERAIRE] == ["court", "fluide", "pmr"]


def _libelles(appli):
    return [w.libelle for w in appli.widgets if hasattr(w, "libelle") and w.est_visible()]


def test_moins_de_boutons(appli):
    """Ni Précédent / Suivant, ni − / +, ni Sources / Nuit en haut (petits liens en bas du menu), ni onglets."""
    appli.ouvrir_gare("GARE_EST")
    for page in ("gare", "g_flux", "f_sim", "itin"):
        appli.aller(page)
        lib = _libelles(appli)
        for absent in ("Suivant →", "← Précédent", "−", "+", "Sources", "Nuit", "Jour", "Lecture", "Pause"):
            assert absent not in lib, (page, absent)
        assert not any(type(w).__name__ == "Segments" and len(w.options) == 3 and w.options[0][0] == "court"
                       for w in appli.widgets)
    appli.dessiner()
    assert len(appli.liens_discrets) == 2


def test_recentrer_seulement_apres_un_zoom(appli):
    appli.ouvrir_gare("GARE_EST")
    appli.aller("g_flux")
    v = appli.vgare
    v.camera.recentrer()
    v.camera_changee()
    assert "Recentrer" not in _libelles(appli)
    v.camera.zoomer(2, v.rect.center)
    assert "Recentrer" in _libelles(appli)
    appli.recentrer()
    assert "Recentrer" not in _libelles(appli)


def test_indication_des_gestes_jusqu_au_premier_geste(appli):
    appli.accueil()
    c = appli.carte
    c.gestes.deja_bouge = False
    c.camera.recentrer()
    appli.souris = c.rect.center
    appli.evenement(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=1, precise_x=0.0, precise_y=1.0, flipped=False))
    assert c.gestes.deja_bouge             # premier zoom : l'indication ne revient plus
    appli.recentrer()


def test_lecture_pause_dans_la_barre_de_temps(appli):
    appli.ouvrir_gare("GARE_EST")
    appli.aller("g_flux")
    appli.dessiner()
    avant = appli.lecture
    p = appli.bouton_temps.center
    appli.evenement(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=p))
    assert appli.lecture != avant
    appli.evenement(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=p))
    appli._basculer_lecture()


def test_en_partant_de_apres_le_choix_d_une_gare(appli):
    appli.ouvrir_gare("GARE_EST")
    appli.aller("itin")
    assert "Parking" not in _libelles(appli) and not appli.depart_choisi
    appli._choisir_depart("GARE_NORD")
    assert appli.depart_choisi and any(l in _libelles(appli) for l in ("Parking", "parking"))
    appli.dessiner()
    for r, crit in appli.lignes_comparaison:   # les lignes de l'encadré se cliquent
        appli.evenement(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=r.center))
        assert appli.crit_iti == crit
        appli.dessiner()


def test_les_onglets_choisissent_le_trace_et_les_etapes(appli):
    appli.ouvrir_gare("GARE_ST_LAZARE")
    appli.aller("itin")
    for crit in ("pmr", "fluide", "court"):
        appli._choisir_onglet(crit)
        assert appli.carte_iti.criteres_affiches == [crit]
        blocs = appli.blocs_reponse("itin")
        assert blocs and blocs[0] == ("titre", "Départ")
    appli._choisir_onglet("pmr")
    appli.dessiner()
    # l'encadré compare toujours les trois critères ; cliquer une ligne choisit son onglet
    assert [c for _, c in appli.lignes_comparaison] == ["court", "fluide", "pmr"]
    r, crit = appli.lignes_comparaison[1]
    appli.evenement(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=r.center))
    assert appli.crit_iti == "fluide"


@pytest.mark.parametrize("gid", GARES)
def test_numeros_de_voies_sans_chevauchement(appli, gid):
    appli.ouvrir_gare(gid)
    v = appli.vgare
    h = A.R.taille_texte("0", 12, A.style.CHIFFRES_GRAS)[1]
    rects = []
    for d in v.voies.values():
        if not d["visible"] or d["mode"] == "biais":
            continue
        w = A.R.taille_texte(d["lab"], 12, A.style.CHIFFRES_GRAS)[0] + 10
        r = pygame.Rect(0, 0, w, h + 2)
        setattr(r, "midbottom" if d["sens"] > 0 else "midtop", (d["x"], d["y"]))
        rects.append(r)
    for i, a in enumerate(rects):
        assert a.collidelist(rects[i + 1:]) == -1
    assert v.voies   # chaque quai a son numéro


@pytest.mark.parametrize("gid", GARES)
def test_noms_des_commerces_non_barres(appli, gid):
    appli.ouvrir_gare(gid)
    v = appli.vgare
    segments = [(u, w) for t in v.trace.values() for u, w in zip(t, t[1:])]
    for _, (_, _, lr, _, visible) in v.noms_commerces.items():
        if visible:   # un nom sans place libre n'est écrit qu'au survol
            assert not any(lr.clipline(a, b) for a, b in segments)


def test_nom_sous_le_picto_de_sortie():
    assert C.nom_sortie("Sortie rue de Maubeuge") == "Rue de Maubeuge"
    assert C.nom_sortie("Sortie parking") == "Parking"
    assert C.nom_sortie("Sorties 1 et 8 (niveau +1, dalle routière)") == "Sorties 1 et 8 (niveau +1, dalle routière)"
    assert C.nom_sortie("Accès métro / RER") == "Accès métro / RER"


def test_chiffres_du_bilan_coherents(appli):
    appli.ouvrir_gare("GARE_NORD")
    appli.aller("f_sim")
    appli.lancer_scenario("quai")
    sim = appli.scenario_page.sim
    while sim.compteurs.t_fin_evacuation is None:
        appli.scenario_page.avancer()
    chiffres = dict(appli.chiffres_bilan(sim))
    assert set(chiffres) == {"évacués", "bloqués", "en attente d'assistance"}
    assert sum(chiffres.values()) == round(sim.compteurs.presents_alarme)
    appli.dessiner()   # le bilan (plan estompé, zones bloquées mises en avant) se dessine sans erreur


@pytest.mark.parametrize("gid", GARES)
def test_numeros_de_voies_ne_recouvrent_aucune_zone(appli, gid):
    """Saint-Lazare : le WC ne passe plus sous « 16–17 ». Aucun numéro visible ne recouvre une zone."""
    appli.ouvrir_gare(gid)
    v = appli.vgare
    h = A.R.taille_texte("0", 12, A.style.CHIFFRES_GRAS)[1]
    zones = [r for f, r in v.formes.values() if f not in ("quai", "quai_iso")]   # un quai : sa bande, pas son cadre
    for d in v.voies.values():
        if d["visible"] and d["mode"] != "biais":
            r = pygame.Rect(0, 0, A.R.taille_texte(d["lab"], 12, A.style.CHIFFRES_GRAS)[0] + 10, h + 2)
            setattr(r, "midbottom" if d["sens"] > 0 else "midtop", (d["x"], d["y"]))
            assert r.collidelist(zones) == -1, (gid, d["lab"])


def test_quai_sans_numero():
    assert C.numero_quai([]) == "sans n°" and C.numero_quai(["5", "6"]) == "5–6"


# --- plein écran dans le navigateur : demandé par le modèle de page, de façon synchrone -------------------
def test_modele_web_plein_ecran_synchrone():
    """Le modèle pygbag demande le plein écran dans le gestionnaire du geste (pas depuis Python, trop tard),
    et le site est construit avec ce modèle."""
    from pathlib import Path
    racine = Path(__file__).resolve().parent.parent
    modele = (racine / "web" / "modele_pygbag.tmpl").read_text("utf-8")
    assert "requestFullscreen()" in modele and "webkitRequestFullscreen" in modele
    assert "window.garesModele = true" in modele and "window.garesBouton" in modele
    assert "premier" not in modele   # aucun plein écran automatique : seulement le bouton ou F
    # l'appli occupe toute la fenêtre dès l'ouverture : canevas 100vw × 100vh, géré par nous, sans défilement
    assert "user_canvas_managed : 1" in modele and "gui_divider : 1" in modele
    assert "width: 100vw !important; height: 100vh !important;" in modele and "overflow: hidden" in modele
    for ev in ("mousedown", "touchend", "keydown"):
        assert f'"{ev}"' in modele
    assert "--template web/modele_pygbag.tmpl" in (racine / ".github" / "workflows" / "web.yml").read_text("utf-8")


def test_modele_web_ecran_de_chargement():
    """Le chargement est toujours visible : un écran HTML (avant Python), au-dessus du canevas, texte clair sur
    fond sombre, barre de progression, « Cliquez pour démarrer » si pygbag attend un clic, erreur + Recharger ;
    il s'efface quand l'appli publie garesPret (première image)."""
    from pathlib import Path
    racine = Path(__file__).resolve().parent.parent
    modele = (racine / "web" / "modele_pygbag.tmpl").read_text("utf-8")
    corps = modele.split("<body>", 1)[1]
    assert corps.lstrip().startswith("<!--") and corps.index('id="garesChargement"') < corps.index('id="canvas"')
    for texte in ("Chargement…", "Cliquez pour démarrer", "Le site n'a pas pu démarrer", "Recharger la page",
                  'id="gcBarre"', "window.garesPret", "window.garesErreur", "window.garesEtape"):
        assert texte in modele, texte
    assert "z-index: 2147483000" in modele                       # au-dessus du canevas et de tout pygbag
    assert "background: #050B16; color: #E8F0FA;" in modele      # clair sur fond sombre (thème nuit)
    assert '<script src="{{cookiecutter.cdn}}/browserfs.min.js">' not in modele   # 404 sur le CDN
    assert "{#" not in modele.split("# --></script>", 1)[1]      # rien que le moteur de modèles prendrait pour un commentaire
    src = (racine / "gares" / "ui" / "app.py").read_text("utf-8")
    assert 'signaler_chargement("garesPret", True)' in src and 'signaler_chargement("garesErreur"' in src


def test_cadre_bouton_plein_ecran(appli):
    """Le cadre du bouton « Plein écran », en fractions de la fenêtre, tombe bien sur le bouton."""
    appli.accueil()
    x0, y0, x1, y1 = appli.cadre_bouton_plein_ecran()
    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
    fw, fh = appli.fenetre.get_size()
    b = next(w for w in appli.widgets if getattr(w, "libelle", None) == "Plein écran")
    assert b.rect.collidepoint(int((x0 + x1) / 2 * fw), int((y0 + y1) / 2 * fh))
    assert not appli.modele_web   # hors navigateur : le PC garde son plein écran pygame
    assert not appli.plein_ecran_auto   # navigateur : pas de plein écran automatique au premier clic


# --- bouton « ? » : aide de chaque page ----------------------------------------------------------------
@pytest.mark.parametrize("page", ["accueil", "gare", "g_flux", "f_sim", "itin"])
def test_aide_de_chaque_page(appli, page):
    """Chaque page a son aide : gestes, couleurs et symboles, ce qu'on peut cliquer ; elle se dessine."""
    if page == "accueil":
        appli.accueil()
    else:
        appli.ouvrir_gare("GARE_NORD")
        appli.aller(page)
    assert "?" in _libelles(appli)
    a = appli.contenu_aide()
    assert a["gestes"] and a["couleurs"] and a["clics"]
    appli._basculer_aide()
    appli.dessiner()
    appli._basculer_aide()


def test_aide_se_ferme_d_un_clic(appli):
    appli.accueil()
    appli._basculer_aide()
    assert appli.aide_ouverte
    page = appli.page
    appli.evenement(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=tuple(map(int, appli.carte.pos["GARE_NORD"]))))
    assert not appli.aide_ouverte and appli.page == page   # le clic ferme l'aide, il n'ouvre pas la gare
    appli.evenement(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SLASH, unicode="?", mod=0))
    assert appli.aide_ouverte
    appli.evenement(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="", mod=0))
    assert not appli.aide_ouverte
