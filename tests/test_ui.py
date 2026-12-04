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


def test_precedent_suivant(appli):
    appli.ouvrir_gare("GARE_EST")
    appli.aller("f_sim")
    libelles = [w.libelle for w in appli.widgets if hasattr(w, "libelle")]
    assert "Suivant →" in libelles
    appli.aller("itin")
    libelles = [w.libelle for w in appli.widgets if hasattr(w, "libelle")]
    assert "← Précédent" in libelles and "Suivant →" not in libelles   # dernière page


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
