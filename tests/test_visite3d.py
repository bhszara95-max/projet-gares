"""Visite 3D : la géométrie (pur Python) se construit et se vérifie SANS fenêtre ni Ursina.  pytest"""
import hashlib
import math
import subprocess
import sys
from pathlib import Path

import pytest

from gares import conventions as C
from gares.core.graphe import DATA, charger_gare
from gares.visite3d import geometrie as G

GID = "GARE_EST"


@pytest.fixture(scope="module")
def scene():
    return G.construire(GID)


def test_module_pur_sans_pygame_ni_ursina():
    """Le module de géométrie n'importe ni pygame ni Ursina (ni Panda3D) : testable sans fenêtre."""
    code = ("import sys; from gares.visite3d import geometrie as G; G.construire('GARE_EST'); "
            "print(any(m.split('.')[0] in ('pygame', 'ursina', 'panda3d') for m in sys.modules))")
    sortie = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                            cwd=Path(__file__).resolve().parent.parent)
    assert sortie.stdout.strip() == "False", sortie.stderr


def test_aucune_donnee_du_graphe_modifiee():
    f = DATA / f"{GID.lower()}_interne.json"
    avant = hashlib.sha256(f.read_bytes()).hexdigest()
    g = charger_gare(GID)
    etat = [(v, n.capacite_max, n.x, n.y) for v, n in g.noeuds.items()] + [(a.source, a.cible, a.longueur) for a in g.aretes]
    G.construire(GID, g)
    assert etat == [(v, n.capacite_max, n.x, n.y) for v, n in g.noeuds.items()] + \
        [(a.source, a.cible, a.longueur) for a in g.aretes]
    assert hashlib.sha256(f.read_bytes()).hexdigest() == avant


def test_un_sol_par_niveau_et_chaque_zone(scene):
    g = charger_gare(GID)
    assert set(scene.niveaux) == {0.0, -1.0}
    assert set(scene.zones) == set(g.noeuds)
    for v in g.noeuds:   # chaque zone a un sol marchable à sa hauteur de niveau
        assert any(p.marchable and p.zone == v for p in scene.prismes), v


def test_quais_reels_en_relief(scene):
    """Les 13 quais de l'Est à leur longueur OSM, au-dessus de la fosse des voies (ballast, rails)."""
    from gares import fond as F
    P = F.positions(GID)
    g = charger_gare(GID)
    quais = [v for v, n in g.noeuds.items() if n.type == "quai"]
    assert len(quais) == 13
    for v in quais:
        morceaux = [p for p in scene.prismes if p.zone == v and p.genre == "quai"]
        assert morceaux
        if P:
            haut = [s for p in morceaux for s in p.dessus()]
            etendue = max(math.dist((a[0], a[2]), (b[0], b[2])) for a in haut for b in haut)
            assert etendue == pytest.approx(math.hypot(P[v]["longueur"], min(P[v]["largeur"], G.LARGEUR_QUAI_MAX)),
                                            rel=.02)
    ballast = [p for p in scene.prismes if p.genre == "ballast"]
    assert ballast and max(s[1] for p in ballast for s in p.sommets) < 0   # la fosse est sous les quais
    assert sum(p.genre == "rail" for p in scene.prismes) == 4 * 13


def test_escaliers_praticables(scene):
    """Chaque arête qui change de niveau à pied a sa rampe : pente au plus PENTE_MAX, haut au niveau du haut,
    bas au niveau du bas ; on peut y marcher (trémie ouverte au-dessus, couloir au pied)."""
    g = charger_gare(GID)
    a_pied = [i for i, a in enumerate(g.aretes) if a.type_passage in G.PASSAGES_A_PIED
              and scene.zones[a.source][1] != scene.zones[a.cible][1]]
    assert {i for i, _, _ in scene.rampes} == set(a_pied)
    for i, h, b in scene.rampes:
        a = g.aretes[i]
        ys = sorted((scene.zones[a.source][1], scene.zones[a.cible][1]))
        assert (b[1], h[1]) == pytest.approx(tuple(ys))
        pente = math.atan2(h[1] - b[1], math.dist((h[0], h[2]), (b[0], b[2])))
        assert pente <= G.PENTE_MAX + 1e-6
        for t in (.1, .5, .9):   # le long de la rampe, le sol est la rampe (aucun sol au-dessus à portée)
            x, z, y = h[0] + (b[0] - h[0]) * t, h[2] + (b[2] - h[2]) * t, h[1] + (b[1] - h[1]) * t
            assert scene.hauteur_sol(x, z, y + G.MARCHE_MAX) == pytest.approx(y, abs=.02)
        # au pied : on continue sur le niveau du bas
        L = math.dist((h[0], h[2]), (b[0], b[2]))
        x, z = b[0] + (b[0] - h[0]) / L * .8, b[2] + (b[2] - h[2]) / L * .8
        assert scene.hauteur_sol(x, z, b[1] + G.MARCHE_MAX) == pytest.approx(b[1], abs=.05)


def test_ascenseurs_en_decor(scene):
    g = charger_gare(GID)
    assert scene.ascenseurs == [i for i, a in enumerate(g.aretes) if a.type_passage == "ascenseur"]
    assert all(p.solide for p in scene.prismes if p.genre == "ascenseur")


def test_sorties_avec_panneau_du_nom(scene):
    g = charger_gare(GID)
    noms = {pn.texte for pn in scene.panneaux if pn.genre == "sortie"}
    assert noms == {C.nom_sortie(n.nom) for n in g.noeuds.values() if n.type == "sortie"}
    for v, n in g.noeuds.items():
        if n.type == "sortie":   # une porte (montants solides) à chaque sortie
            assert sum(p.genre == "porte" and p.zone == v and p.solide for p in scene.prismes) == 2


def test_teleportation_sur_un_vrai_sol(scene):
    """Un point par hall (et couloir) et par quai, chacun sur un sol à sa hauteur (jamais dans une trémie)."""
    g = charger_gare(GID)
    n_attendu = sum(n.type in ("carrefour", "quai") for n in g.noeuds.values())
    assert len(scene.teleports) == n_attendu
    for nom, (x, y, z), cap in scene.teleports:
        assert scene.hauteur_sol(x, z, y + .01) == pytest.approx(y, abs=1e-3), nom
    assert scene.depart[0] == scene.teleports[0][1]
    assert any(nom.startswith("Quai ") for nom, _, _ in scene.teleports)


def test_bord_du_sol_on_ne_tombe_pas(scene):
    """Au bord d'un quai, la fosse des voies est plus bas que MARCHE_MAX : le visiteur s'arrête (pas de chute)."""
    g = charger_gare(GID)
    v = next(v for v, n in g.noeuds.items() if n.type == "quai")
    p = next(p for p in scene.prismes if p.zone == v and p.genre == "quai")
    c0, c1, c2 = p.dessus()[0], p.dessus()[1], p.dessus()[2]   # c1 -> c2 : un long côté du quai
    y0 = c1[1]
    ux, uz = c1[0] - c0[0], c1[2] - c0[2]                          # vers l'extérieur, en travers du quai
    n = math.hypot(ux, uz)
    mx, mz = (c1[0] + c2[0]) / 2, (c1[2] + c2[2]) / 2
    x, z = mx + ux / n * 3, mz + uz / n * 3                        # 3 m au-delà du bord : la fosse
    sol = scene.hauteur_sol(x, z, y0 + G.MARCHE_MAX)
    assert sol is None or sol < y0 - G.MARCHE_MAX


def test_minicarte(scene):
    x0, z0, x1, z1 = scene.emprise()
    for x, z in ((x0, z0), (x1, z1), ((x0 + x1) / 2, (z0 + z1) / 2)):
        u, v = G.vers_minicarte(scene, x, z)
        assert 0 <= u <= 1 and 0 <= v <= 1
    assert G.vers_minicarte(scene, (x0 + x1) / 2, (z0 + z1) / 2) == pytest.approx((.5, .5))


@pytest.mark.parametrize("gid", ["GARE_NORD", "GARE_LYON", "GARE_ST_LAZARE", "GARE_MONTPARNASSE"])
def test_les_autres_gares_se_construisent(gid):
    sc = G.construire(gid)
    assert sc.teleports and sc.rampes and sc.prismes


def test_repli_sans_positions_osm(monkeypatch):
    from gares import fond as F
    monkeypatch.setattr(F, "positions", lambda gid: None)
    sc = G.construire(GID)
    assert sc.teleports and len([p for p in sc.prismes if p.genre == "quai"]) >= 13


def test_pas_dans_la_version_web(tmp_path):
    """La version web (pygbag) n'embarque pas la visite 3D : Ursina n'existe pas dans le navigateur."""
    import importlib.util
    racine = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("preparer_web", racine / "scripts" / "preparer_web.py")
    pw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pw)
    pw._copier_paquet(racine / "gares", tmp_path / "gares")
    assert (tmp_path / "gares" / "ui" / "app.py").exists()
    assert not (tmp_path / "gares" / "visite3d").exists()
    assert not any("ursina" in f.read_text("utf-8") for f in (tmp_path / "gares").rglob("*.py"))


def test_commande_sans_ursina(monkeypatch):
    """Sans Ursina : un message clair, aucune erreur obscure (dépendance optionnelle)."""
    from gares.visite3d import __main__ as M
    monkeypatch.setitem(sys.modules, "ursina", None)
    with pytest.raises(SystemExit) as e:
        M.main(["est"])
    assert "pip install ursina" in str(e.value)
    assert M.gare("saint-lazare") == "GARE_ST_LAZARE" and M.gare("GARE_EST") == "GARE_EST"


# -- ambiance (J2) : décor seulement, testé sans fenêtre -------------------------------------------------------
GARES = ["GARE_EST", "GARE_NORD", "GARE_LYON", "GARE_ST_LAZARE", "GARE_MONTPARNASSE"]


@pytest.fixture(scope="module")
def scenes():
    return {gid: G.construire(gid) for gid in GARES}


def _centre(p):
    return tuple(sum(s[k] for s in p.sommets) / 8 for k in range(3))


def test_palette_3d_une_couleur_un_sens(scenes):
    """Toute couleur vient de style.VISITE3D ; le vert ne sert qu'aux sorties, le violet qu'aux ascenseurs ;
    jamais le rouge ni l'ambre de l'occupation et du feu dans le décor."""
    from gares import style
    P3 = style.VISITE3D
    for c in (style.SIGNALETIQUE.haut, style.SIGNALETIQUE.moyen, style.NUIT.haut, style.NUIT.moyen):
        assert c not in P3.values()
    for sc in scenes.values():
        for p in sc.prismes:
            assert p.couleur in P3, p.couleur
            if p.couleur == "sortie":
                assert p.genre == "porte"
            if p.couleur == "ascenseur":
                assert p.genre == "ascenseur"
        for pn in sc.panneaux:
            assert pn.fond in P3
            assert (pn.fond == "sortie") == (pn.genre in ("sortie", "direction"))


@pytest.mark.parametrize("gid", GARES)
def test_aucun_sol_au_dessus_d_un_escalier(scenes, gid):
    """Le long de chaque escalier, aucun sol marchable entre les pieds et la tête du visiteur (5 gares)."""
    sc = scenes[gid]
    for i, h, b in sc.rampes:
        for t in (.1, .3, .5, .7, .9):
            x, z, y = h[0] + (b[0] - h[0]) * t, h[2] + (b[2] - h[2]) * t, h[1] + (b[1] - h[1]) * t
            for p in sc.prismes:
                if p.marchable and p.arete != i:
                    hh = p.hauteur_en(x, z)
                    assert hh is None or not (y + .05 < hh < y + 2.2), (gid, i, p.genre, p.zone)


@pytest.mark.parametrize("gid", GARES)
def test_marches_et_liseres(scenes, gid):
    """Chaque escalier : des marches de HAUTEUR_MARCHE environ, un liseré jaune par marche ; la rampe où l'on
    marche n'est pas dessinée."""
    sc = scenes[gid]
    for i, h, b in sc.rampes:
        n = max(2, round(abs(h[1] - b[1]) / G.HAUTEUR_MARCHE))
        assert sum(p.genre == "marche" and p.arete == i for p in sc.prismes) == n
        assert sum(p.genre == "lisere" and p.arete == i for p in sc.prismes) == n
        assert not any(p.genre == "escalier" and p.arete == i and p.visible for p in sc.prismes)


@pytest.mark.parametrize("gid", GARES)
def test_murs_du_batiment(scenes, gid):
    """Murs d'après le contour OSM du bâtiment : jamais posés sur un sol du niveau des quais (ouverts aux
    sorties, couloirs et quais), jamais solides."""
    sc = scenes[gid]
    assert sc.contour_osm and sc.contour
    zq = max({y for y, g_, _ in sc.empreintes if g_ == "quai"}, key=lambda y: sum(
        1 for y2, g2, _ in sc.empreintes if g2 == "quai" and y2 == y))
    murs = [p for p in sc.prismes if p.genre == "mur"]
    assert murs and not any(p.solide for p in murs)
    for p in murs:
        x, _, z = _centre(p)
        h = sc.hauteur_sol(x, z, zq + .6)
        assert h is None or h < zq - .6


@pytest.mark.parametrize("gid", GARES)
def test_verriere_dans_le_contour(scenes, gid):
    """Arches et vitrage au-dessus du niveau des quais, à l'intérieur du contour du bâtiment."""
    sc = scenes[gid]
    arches = [p for p in sc.prismes if p.genre == "arche"]
    assert arches and sc.vitrage
    for p in arches[::7]:
        x, _, z = _centre(p)
        assert any(xa - 2 <= x <= xb + 2 for xa, xb in G._intervalles(sc.contour, z)) or \
            any(xa - 2 <= x <= xb + 2 for dz in (-G.PAS_ARCHE / 2, G.PAS_ARCHE / 2)
                for xa, xb in G._intervalles(sc.contour, z + dz))


@pytest.mark.parametrize("gid", GARES)
def test_piliers_et_bancs_jamais_dans_une_tremie(scenes, gid):
    """Un pilier ou un banc solide est posé sur un sol plein (jamais au-dessus d'un escalier) et ne gêne aucun
    point de téléportation."""
    sc = scenes[gid]
    for p in sc.prismes:
        if p.solide and p.genre in ("pilier", "banc"):
            x, _, z = _centre(p)
            y = min(s[1] for s in p.sommets) if p.genre == "banc" else None
            if y is not None:
                assert sc.hauteur_sol(x, z, y + .05) == pytest.approx(y, abs=.05)
            assert all(math.dist((x, z), (q[0], q[2])) >= 2.9 for _, q, _ in sc.teleports)


@pytest.mark.parametrize("gid", GARES)
def test_trains_generiques_dans_la_fosse(scenes, gid):
    """Les trains sont posés sur les voies (dans la fosse, à côté des quais), jamais sur un sol."""
    sc = scenes[gid]
    trains = [p for p in sc.prismes if p.genre == "train"]
    assert trains
    for p in trains[::4]:   # aucun sol à la hauteur du train (un quai d'un autre niveau au-dessus : permis)
        x, _, z = _centre(p)
        bas, haut = min(s[1] for s in p.sommets), max(s[1] for s in p.sommets)
        s = sc.sol_sous(x, z, haut)
        assert s is None or s[0] <= bas + .05


@pytest.mark.parametrize("gid", GARES)
def test_signaletique_et_tableau(scenes, gid):
    """Un numéro de voies suspendu par quai, un tableau des départs (nos numéros de voies, aucune marque)."""
    sc = scenes[gid]
    g = charger_gare(gid)
    voies = [pn for pn in sc.panneaux if pn.genre == "voie"]
    assert len(voies) == sum(n.type == "quai" for n in g.noeuds.values())
    assert all(pn.suspendu and pn.cap is not None for pn in voies)
    tableaux = [pn for pn in sc.panneaux if pn.genre == "tableau"]
    assert len(tableaux) == 1 and tableaux[0].texte.startswith("Départs")
