"""Tests des données ouvertes (SNCF, IDFM, OSM quais) : extraction hors ligne, chargement et repli.  pytest"""
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

from gares import opendata
from gares.core.flux import ReglesMacro, Simulation
from gares.core.graphe import charger_macro

RACINE = Path(__file__).resolve().parent.parent


def _module(nom: str):
    spec = importlib.util.spec_from_file_location(nom, RACINE / "scripts" / f"{nom}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ext = _module("extraire_opendata")
gen = _module("generer_donnees")
POS = {"GARE_NORD": (2.3550, 48.8804), "GARE_EST": (2.3590, 48.8768), "GARE_ST_LAZARE": (2.3253, 48.8763),
       "GARE_LYON": (2.3735, 48.8443), "GARE_MONTPARNASSE": (2.3209, 48.8412)}
VOYAGEURS = {"Paris Gare du Nord": 263_160_032, "Paris Est": 40_000_000, "Paris Saint-Lazare": 100_000_000,
             "Paris Gare de Lyon": 150_000_000, "Paris Montparnasse": 70_000_000}


# --- repli : sans aucun fichier ---------------------------------------------------------------
def test_repli_sans_donnees(tmp_path):
    assert opendata.charger("frequentation.json", tmp_path) is None
    assert opendata.poids_gares(tmp_path) is None
    assert opendata.profil("GARE_NORD", dossier=tmp_path) is None
    assert opendata.facteur_horaire("GARE_NORD", 8, dossier=tmp_path) == 1.0   # comportement d'origine
    assert opendata.lignes(tmp_path) == [] and opendata.trace("RER D", "GARE_NORD", "GARE_LYON", tmp_path) is None
    assert opendata.accessibilite("GARE_NORD", tmp_path) is None
    assert opendata.quais("GARE_NORD", tmp_path) is None
    assert all(not s["present"] for s in opendata.sources(tmp_path)[:4])


def test_fichier_illisible_donne_repli(tmp_path):
    (tmp_path / "profils_horaires.json").write_text("{pas du json", "utf-8")
    assert opendata.facteur_horaire("GARE_NORD", 8, dossier=tmp_path) == 1.0


def test_extraction_sans_fichiers_saute_tout(tmp_path):
    bilan = ext.main(tmp_path / "vide", tmp_path / "sortie")
    assert all("sautée" in v or "extraire_osm" in v for v in bilan.values())
    assert not (tmp_path / "sortie").exists()


def test_generateur_repli_identique():
    vide = gen.charger_opendata(Path("/dossier/inexistant"))
    assert vide == {"frequentation": None, "lignes": []}
    assert gen.liaisons_inter_gares([]) == list(gen.INTER_GARES)
    caps = {gid: 1000 for gid, *_ in gen.GARES}
    a, b = gen.construire_macro(caps), gen.construire_macro(caps, opendata=vide)
    assert a == b


# --- a) fréquentation ------------------------------------------------------------------------
def _csv(chemin: Path, entetes: list[str], lignes: list[list], sep=";"):
    chemin.write_text("\n".join([sep.join(entetes)] + [sep.join(str(x) for x in l) for l in lignes]), "utf-8-sig")
    return chemin


def test_frequentation(tmp_path):
    f = _csv(tmp_path / "frequentation-gares.csv",
             ["Nom de la gare", "Code UIC", "Total Voyageurs 2024", "Total Voyageurs 2025",
              "Total Voyageurs + Non voyageurs 2025"],
             [[n, "87", 1, v, v * 2] for n, v in VOYAGEURS.items()] + [["Haussmann Saint-Lazare", "87", 1, 5, 9]])
    d = ext.frequentation(f)
    assert d["colonne"] == "total voyageurs 2025" and d["manquantes"] == []
    assert d["gares"]["GARE_NORD"]["voyageurs_an"] == 263_160_032       # voyageurs seuls, année la plus récente
    assert d["gares"]["GARE_ST_LAZARE"]["voyageurs_an"] == 100_000_000   # Haussmann Saint-Lazare non additionnée
    ext.ecrire("frequentation.json", d, tmp_path)
    p = opendata.poids_gares(tmp_path)
    assert abs(sum(p.values()) - 1) < 1e-9 and max(p, key=p.get) == "GARE_NORD"


def test_calibrage_garde_le_total_et_les_proportions():
    flux = {"A": {"x": 10, "y": 30}, "B": {"x": 60}}
    k = gen.calibrer_flux(flux, {"A": 3, "B": 1})
    nouveaux = {g: sum(v.values()) * k[g] for g, v in flux.items()}
    assert abs(sum(nouveaux.values()) - 100) < 1e-9 and abs(nouveaux["A"] / nouveaux["B"] - 3) < 1e-9


# --- b) profils horaires -------------------------------------------------------------------------
def test_profils_horaires(tmp_path):
    lignes = []
    for h in range(24):
        p = 10.0 if h == 8 else (5.0 if h == 18 else 1.0)
        lignes.append([100, "GARE DU NORD", "JOHV", f"{h}H-{h + 1}H", str(p).replace(".", ",")])
        lignes.append([810, "GARE DU NORD", "JOHV", f"{h}H-{h + 1}H", str(p / 2).replace(".", ",")])  # 2e réseau
    lignes.append([100, "GARE DU NORD", "JOHV", "ND", "3"])  # tranche non définie : ignorée
    f = _csv(tmp_path / "validations-reseau-ferre-profils-horaires-par-jour-type-2eme-trimestre.csv",
             ["CODE_STIF_TRNS", "LIBELLE_ARRET", "CAT_JOUR", "TRNC_HORR_60", "pourcentage_validations"], lignes)
    d = ext.profils_horaires(f)
    p = d["gares"]["GARE_NORD"]["JOHV"]
    assert len(p) == 24 and p[8] == 1.0 and p[18] == 0.5 and p[3] == 0.1
    ext.ecrire("profils_horaires.json", d, tmp_path)
    moy = sum(p[h] for h in range(6, 24)) / 18
    assert opendata.facteur_horaire("GARE_NORD", 8, dossier=tmp_path) == pytest.approx(1 / moy)
    assert opendata.facteur_horaire("GARE_EST", 8, dossier=tmp_path) == 1.0   # gare absente : repli


def test_regles_macro_facteur_par_gare():
    """Le facteur propre à une gare multiplie seulement les entrées de ses sources (profil horaire)."""
    def entrees(facteurs):
        g = charger_macro()
        sim = Simulation(g, dt=1.0, regles=ReglesMacro(facteur=1.0, facteurs_gare=facteurs), graine=1)
        sim.regles.avant_mouvement(sim)
        return {v: sum(sim.pop[v].values()) for v, n in g.noeuds.items() if n.type == "source"}, g
    base, g = entrees(None)
    double, _ = entrees({"GARE_NORD": 2.0})
    for v, n in g.noeuds.items():
        if n.type == "source":
            attendu = 2.0 if n.extra["gare"] == "GARE_NORD" else 1.0
            assert double[v] == pytest.approx(base[v] * attendu)


# --- c) lignes GTFS ------------------------------------------------------------------------------------
def _gtfs(chemin: Path, avec_shapes=True) -> Path:
    def table(entetes, lignes):
        return "\n".join([",".join(entetes)] + [",".join(str(x) for x in l) for l in lignes])
    nord, lyon, est, mont = POS["GARE_NORD"], POS["GARE_LYON"], POS["GARE_EST"], POS["GARE_MONTPARNASSE"]
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr("routes.txt", table(["route_id", "route_short_name", "route_type", "route_color"],
                                       [["IDFM:D", "D", 2, "00643C"], ["IDFM:5", "5", 1, "FF7E2E"],
                                       ["IDFM:4", "4", 1, "A0006E"],
                                        ["IDFM:BUS", "91", 3, "000000"], ["IDFM:P", "P", 2, "000000"]]))
        z.writestr("stops.txt", table(["stop_id", "stop_name", "stop_lat", "stop_lon"],
                                      [["S1", "Gare du Nord", nord[1], nord[0]], ["S1b", "Gare du Nord", nord[1], nord[0]],
                                       ["S2", "Châtelet", 48.8585, 2.3470], ["S3", "Gare de Lyon", lyon[1], lyon[0]],
                                       ["S4", "Gare de l'Est", est[1], est[0]],
                                       ["S5", "Montparnasse Bienvenüe", mont[1], mont[0]]]))
        z.writestr("trips.txt", table(["route_id", "trip_id", "shape_id"],
                                      [["IDFM:D", "T1", "SH1"], ["IDFM:D", "T2", "SH1"], ["IDFM:5", "T3", ""],
                                       ["IDFM:BUS", "T4", ""], ["IDFM:4", "T5", ""]]))
        z.writestr("stop_times.txt", table(["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"], [
            ["T1", "08:00:00", "08:01:00", "S1", 1], ["T1", "08:02:00", "08:03:00", "S1b", 2],
            ["T1", "08:07:00", "08:07:30", "S2", 3], ["T1", "08:12:00", "08:12:00", "S3", 4],
            ["T2", "09:00:00", "09:00:00", "S3", 1], ["T2", "09:13:00", "09:13:00", "S1", 2],
            ["T3", "10:00:00", "10:00:00", "S1", 1], ["T3", "10:02:00", "10:02:00", "S4", 2],
            ["T4", "11:00:00", "11:00:00", "S1", 1], ["T4", "11:30:00", "11:30:00", "S3", 2],
            ["T5", "12:00:00", "12:00:00", "S1", 1], ["T5", "12:01:00", "12:01:30", "S4", 2],
            ["T5", "12:17:00", "12:17:00", "S5", 3]]))
        if avec_shapes:
            pts = [nord, (2.350, 48.870), (2.3470, 48.8585), (2.360, 48.850), lyon]
            z.writestr("shapes.txt", table(["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"],
                                           [["SH1", y, x, k] for k, (x, y) in enumerate(pts)]))
    return chemin


def test_lignes_gtfs(tmp_path):
    d = ext.lignes_gtfs(_gtfs(tmp_path / "IDFM-gtfs.zip"), positions=POS)
    par = {(l["ligne"], tuple(l["gares"])): l for l in d["liaisons"]}
    assert set(par) == {("RER D", ("GARE_LYON", "GARE_NORD")), ("Métro 5", ("GARE_EST", "GARE_NORD")),
                        ("Métro 4", ("GARE_EST", "GARE_NORD")), ("Métro 4", ("GARE_EST", "GARE_MONTPARNASSE")),
                        ("Métro 4", ("GARE_MONTPARNASSE", "GARE_NORD"))}  # ni bus ni Transilien
    # toute paire de gares d'une même course est une liaison directe
    m4 = par[("Métro 4", ("GARE_MONTPARNASSE", "GARE_NORD"))]
    assert m4["minutes"] == 17.0 and m4["via"] == ["GARE_EST"]
    assert par[("Métro 4", ("GARE_EST", "GARE_MONTPARNASSE"))]["minutes"] == 15.5   # départ de l'Est à 12 h 01 min 30
    d_ = par[("RER D", ("GARE_LYON", "GARE_NORD"))]
    assert d_["minutes"] == 11.0        # médiane de 9 (départ du 2e quai de Nord, 8 h 03) et 13 min
    assert d_["couleur"] == "#00643C" and len(d_["trace"]) >= 2 and d_["km"] > 3
    ext.ecrire("lignes.json", d, tmp_path)
    t = opendata.trace("RER D", "GARE_NORD", "GARE_LYON", tmp_path)
    assert t[0] == pytest.approx(POS["GARE_NORD"], abs=1e-4)
    assert opendata.trace("RER D", "GARE_LYON", "GARE_NORD", tmp_path)[0] == pytest.approx(POS["GARE_LYON"], abs=1e-4)
    # le générateur remplace les liaisons métro / RER du modèle par celles du GTFS
    inter = gen.liaisons_inter_gares(opendata.lignes(tmp_path))
    lignes = {x[7] for x in inter}
    assert {"RER D", "Métro 5", "Bus 91", "rue d'Alsace"} <= lignes and "Métro 13" not in lignes
    # une liaison qui passe par une autre de nos gares (Métro 4 Nord → Montparnasse via l'Est) est un doublon
    m4 = {frozenset(x[:2]) for x in inter if x[7] == "Métro 4"}
    assert frozenset(("GARE_NORD", "GARE_MONTPARNASSE")) not in m4
    assert {frozenset(("GARE_EST", "GARE_NORD")), frozenset(("GARE_EST", "GARE_MONTPARNASSE"))} <= m4


def test_trace_depuis_geojson(tmp_path):
    gj = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"route_short_name": "D", "route_type": "Rail", "networkname": "RER"},
         "geometry": {"type": "MultiLineString", "coordinates": [[list(POS["GARE_NORD"]), [2.36, 48.86]],
                                                                 [[2.36, 48.86], list(POS["GARE_LYON"])]]}},
        {"type": "Feature", "properties": {"route_short_name": "D", "route_type": "Bus", "networkname": "RER"},
         "geometry": {"type": "LineString", "coordinates": [[0, 0], [1, 1]]}}]}
    f = tmp_path / "traces-des-lignes.geojson"
    f.write_text(json.dumps(gj), "utf-8")
    poly = ext.traces_depuis_geojson(f)
    assert list(poly) == ["RER D"] and len(poly["RER D"]) == 2   # le bus de substitution est écarté
    tr = ext.chemin_sur_lignes(poly["RER D"], POS["GARE_NORD"], POS["GARE_LYON"])
    assert len(tr) == 3   # les deux morceaux sont raccordés
    d = ext.lignes_gtfs(_gtfs(tmp_path / "g.zip", avec_shapes=False), f, positions=POS)
    assert d["trace_source"].startswith("IDFM") and any(l["trace"] for l in d["liaisons"] if l["ligne"] == "RER D")


def test_douglas_peucker():
    ligne = [(2.30 + i * 1e-4, 48.85 + (1e-6 if i % 2 else 0)) for i in range(50)]  # quasi droite (~0,1 m)
    assert ext.douglas_peucker(ligne, 15) == [ligne[0], ligne[-1]]


# --- d) accessibilité --------------------------------------------------------------------------------
def test_accessibilite(tmp_path):
    ref = _csv(tmp_path / "gares-de-voyageurs.csv", ["Nom", "Trigramme", "ID"],
               [["Paris Montparnasse", "PMP", "id-mont"], ["Paris Gare du Nord", "PNO", "id-nord"]])
    eq = _csv(tmp_path / "etat-fonctionnement-elevatique-gare.csv",
              ["gareid", "id", "libelle", "localisationdescriptive", "etat_de_fonctionnement"],
              [["id-mont", "e1", "Ascenseur - Hall 1 - panoramique 1", "Hall 1", "OK"],
               ["id-mont", "e2", "Esc mec - AB6 - niveau rue", "AB6", "KO"],
               ["id-autre", "e3", "ascenseur - Quai E", "", "OK"]])
    idfm = _csv(tmp_path / "accessibilite-en-gare.csv", ["stop_point_id", "accessibility_level_name", "stop_name"],
                [["x", "train accessible sur réservation", "Gare Montparnasse"]])
    d = ext.accessibilite(eq, ref, idfm)
    m = d["gares"]["GARE_MONTPARNASSE"]
    assert (m["statut"], m["ascenseurs"], m["escaliers_mecaniques"]) == ("donnees", 1, 1)
    assert m["niveau_idfm"].startswith("train accessible")
    assert d["gares"]["GARE_NORD"]["statut"] == "manquant" and "GARE_NORD" in d["manquantes"]
    ext.ecrire("accessibilite.json", d, tmp_path)
    assert opendata.accessibilite("GARE_MONTPARNASSE", tmp_path)["ascenseurs"] == 1
    assert opendata.accessibilite("GARE_NORD", tmp_path) is None   # manquant : le modèle est gardé


@pytest.mark.parametrize("libelle, attendu", [("ascenseur - Quai E - Paris", "ascenseur"),
                                              ("ESC.MEC E748 PO6", "escalier_mecanique"),
                                              ("Esc mec - AB6", "escalier_mecanique"), ("Portique", None)])
def test_type_equipement(libelle, attendu):
    assert ext.type_equipement(libelle) == attendu


# --- e) quais (OSM) ------------------------------------------------------------------------------------
def test_quais_osm_reels():
    """Si gares/data/osm/quais.json existe : chaque gare a un nombre plausible de quais en surface."""
    if not (RACINE / "gares" / "data" / "osm" / "quais.json").exists():
        pytest.skip("pas de quais.json (python scripts/extraire_osm.py --quais)")
    for gid in POS:
        q = opendata.quais(gid)
        assert q and 5 <= q["nombre"] <= 40
        assert all(x["longueur_m"] > 50 for x in q["quais"] if not x["souterrain"])
