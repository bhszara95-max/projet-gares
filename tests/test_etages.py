"""Vue en étages (2,5D) : niveaux des zones, plateaux, rotation, clics.  pytest"""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

from gares.core.graphe import charger_gare  # noqa: E402
from gares.ui import app as A  # noqa: E402
from gares.ui import etages as E  # noqa: E402


def test_niveaux_de_la_gare_de_l_est():
    g = charger_gare("GARE_EST")
    niv = E.niveaux(g, "GARE_EST")
    assert set(niv) == set(g.noeuds)                     # chaque zone a un niveau
    assert all(niv[v][0] == 0 for v, n in g.noeuds.items() if n.type == "quai")   # quais OSM au niveau 0
    assert niv["EST_C1"][0] == -1 and niv["EST_H1"][0] == niv["EST_H2"][0] == 0
    assert niv["EST_E4"][0] == -1                         # l'accès métro est sur le plateau du couloir métro
    assert not any(sup for _, sup in niv.values())        # aucun niveau supposé à l'Est
    assert {z for z, _ in niv.values()} == set(E.PLATEAUX["GARE_EST"])   # un nom lisible par plateau


@pytest.mark.parametrize("gid", ["GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"])
def test_chaque_gare_a_ses_niveaux(gid):
    g = charger_gare(gid)
    niv = E.niveaux(g, gid)
    assert set(niv) == set(g.noeuds)
    assert {z for z, _ in niv.values()} == set(E.PLATEAUX[gid])   # un nom lisible pour chaque plateau
    assert all(niv[v][0] == float(n.extra["niveau"]) for v, n in g.noeuds.items() if n.type == "quai")


def test_niveaux_supposes_et_reunis():
    lyon = E.niveaux(charger_gare("GARE_LYON"), "GARE_LYON")
    assert lyon["LYON_E3"] == (-1.0, True) and lyon["LYON_M1"][0] == 2.0       # parking supposé ; restaurant « étage »
    assert E.niveaux(charger_gare("GARE_MONTPARNASSE"), "GARE_MONTPARNASSE")["MONT_C2"] == (-1.0, True)
    assert E.numero_plateau(-1.5) == "niveaux -1 et -2"                         # Nord et Lyon : un seul plateau


def test_gare_sans_niveaux_pas_de_vue_etages():
    for gid in ("GARE_NORD", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"):
        if gid not in E.gares_en_etages():
            assert E.niveaux(charger_gare(gid), gid) is None


def test_sorties_ajoutees_niveau_de_la_porte():
    g = charger_gare("GARE_EST")
    for n in g.noeuds.values():
        if n.extra.get("sortie_reelle"):
            assert n.extra.get("niveau_porte") == 0.0     # portes OSM de l'Est : toutes au niveau 0


@pytest.fixture(scope="module")
def appli():
    pygame.init()
    a = A.App(pygame.display.set_mode((1600, A.H)))
    a.ouvrir_gare("GARE_EST")
    a.aller("g_flux")
    a._regler_etages(True)
    return a


def test_bascule_plan_etages(appli):
    v = appli.vgare
    assert v.etages and v.plateaux and v.poly_quai
    libelles = [getattr(w, "libelle", None) for w in appli.widgets]
    assert "◀" not in libelles and "▶" not in libelles   # orientation fixe : pas de bouton de rotation
    appli._regler_etages(False)
    assert v.mode == "plan" and not v.plateaux
    appli._regler_etages(True)


def test_deux_modes_seulement_et_orientation_fixe(appli):
    """Plans de gare : « Plan » (par défaut) et « Étages » ; plus de mode « Réel ». Orientation fixe par gare."""
    v = appli.vgare
    for gid in E.NIVEAUX_ZONES:
        appli.ouvrir_gare(gid)
        assert v.modes() == ["plan", "etages"]
        assert v.rotation == E.ROTATION[gid]
    appli._regler_mode("reel")                           # n'existe plus : ignoré
    assert v.mode in ("plan", "etages")
    appli.ouvrir_gare("GARE_EST")
    appli.aller("g_flux")
    appli._regler_etages(True)


def _cliquer(appli, pos):
    for t in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        appli.evenement(pygame.event.Event(t, button=1, pos=pos))


@pytest.mark.parametrize("rotation", [0, 1, 2, 3])
@pytest.mark.parametrize("z", [1, 3])
def test_clic_sur_une_zone_en_vue_etages(appli, rotation, z):
    v = appli.vgare
    v.rotation = rotation
    v.camera.recentrer()
    v.camera.zoomer(z, v.rect.center)
    v.camera_changee()
    for cible in ("EST_H2", "EST_C1"):
        pos = tuple(map(round, v.pos[cible]))
        if not v.rect.collidepoint(pos):
            continue
        appli.selection = None
        appli.souris = pos
        _cliquer(appli, pos)
        assert appli.selection == cible
    v.rotation = 0
    v.camera.recentrer()
    v.camera_changee()


@pytest.mark.parametrize("rotation", [0, 1, 2, 3])
def test_plateaux_empiles_sans_se_recouvrir(appli, rotation):
    v = appli.vgare
    v.rotation = rotation
    v.camera_changee()
    (z0, bas), (z1, haut) = v.plateaux                   # du plus bas au plus haut
    assert z0 < z1
    assert max(y for _, y in haut) <= min(y for _, y in bas) + 1   # le plateau du dessus est au-dessus
    v.rotation = 0
    v.camera_changee()


def test_ascenseurs_hachures_en_evacuation(appli, monkeypatch):
    appli.aller("f_sim")
    appli.lancer_scenario("hall")
    sc = appli.scenario_page
    while not sc.sim.evacuation:
        sc.avancer()
    appels = []
    monkeypatch.setattr(A.R, "hachures", lambda *a, **k: appels.append(a))
    appli.dessiner()
    assert appels   # au moins les ascenseurs (pas utilisés pendant une évacuation)


# --- étiquettes, faisceaux, pastilles (corrections du 03/12/2026) -------------------------------------------
@pytest.mark.parametrize("gid", ["GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"])
@pytest.mark.parametrize("rotation", [0, 1, 2, 3])
def test_etiquettes_sans_chevauchement_en_vue_etages(appli, gid, rotation):
    """Même règle que pour les numéros de voies : aucune étiquette visible n'en touche une autre, ni une zone
    (sauf la sienne), ni ne sort du plan utile (légende et boutons exclus)."""
    appli.ouvrir_gare(gid)
    appli._regler_etages(True)
    v = appli.vgare
    v.rotation = rotation
    v.camera.recentrer()
    v.camera_changee()
    etiq = v.etiquettes
    assert etiq
    for i, (_, a, _) in enumerate(etiq):
        assert v.zone_utile().contains(a)
        for _, b, _ in etiq[i + 1:]:
            assert not a.colliderect(b)
    for genre, r, zone in etiq:
        for w, (forme, rr) in v.formes.items():
            if forme != "quai_iso" and w != zone:
                assert not r.colliderect(rr), (genre, zone, w)
    v.rotation = 0
    appli.ouvrir_gare("GARE_EST")


def test_faisceau_des_acces_des_quais(appli):
    appli.ouvrir_gare("GARE_EST")
    appli._regler_etages(True)
    v = appli.vgare
    v.camera.recentrer()
    v.camera_changee()
    f = max(v.faisceaux, key=lambda f: f["n"])
    assert f["n"] >= 12 and f["noms"] == ("quais", "EST_C1")
    for i in f["aretes"]:                                 # particules et flèches suivent le faisceau
        assert set(map(tuple, v.trace[i])) == {f["haut"], f["bas"]}
    k = v.faisceaux.index(f)
    a = v.sc.g.aretes[f["aretes"][0]]
    assert v.etat_faisceau(k)[1] is False
    a.statut = "bloqué"                                    # une liaison bloquée : tout le faisceau est hachuré
    assert v.etat_faisceau(k)[1] is True
    a.statut = "libre"
    v.camera.zoomer(3, v.rect.center)                      # au zoom : les liaisons séparées
    v.camera_changee()
    assert v.faisceaux == []
    v.camera.recentrer()
    v.camera_changee()


def test_plus_fort_reste():
    from gares import conventions as C
    assert C.arrondir_plus_fort_reste({"a": 1.4, "b": 1.4, "c": 1.2}) == {"a": 2, "b": 1, "c": 1}   # somme 4
    vals = {"h": 253.6, "b": 7.3, "r": 10.6, "x": .4}
    r = C.arrondir_plus_fort_reste(vals)
    assert sum(r.values()) == round(sum(vals.values())) and r["h"] == 254 and r["x"] == 0


@pytest.mark.parametrize("etages", [False, True])
def test_pastilles_du_bilan(appli, etages):
    """Somme des pastilles = nombre de bloqués du bilan ; pastilles sans chevauchement."""
    appli.ouvrir_gare("GARE_MONTPARNASSE")
    appli.aller("f_sim")
    appli._regler_etages(etages)
    appli.lancer_scenario("hall")
    sc = appli.scenario_page
    while sc.sim.compteurs.t_fin_evacuation is None:
        sc.avancer()
    v = appli.vgare
    pastilles = v.pastilles_bilan()
    bloques = dict(appli.chiffres_bilan(sc.sim))["bloqués"]
    assert bloques > 0 and sum(n for _, n, _, _, _ in pastilles) == bloques
    rects = [b for _, _, _, b, _ in pastilles]
    for i, a in enumerate(rects):
        assert all(not a.colliderect(b) for b in rects[i + 1:])
    appli._regler_etages(False)
    appli.ouvrir_gare("GARE_EST")
