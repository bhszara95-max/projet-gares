"""Extraction des données ouvertes SNCF / IDFM (hors ligne) :  python scripts/extraire_opendata.py

Sur le modèle de extraire_osm.py, mais SANS INTERNET : le script lit des fichiers téléchargés
à la main dans data_brut/ (dossier ignoré par git) et écrit de petits JSON dans gares/data/opendata/ :

  a) frequentation.json     fréquentation annuelle des 5 gares         <- SNCF « Fréquentation en gares »
  b) profils_horaires.json  coefficients 0–1 par heure et jour type     <- IDFM « Validations réseau ferré :
                                                                            profils horaires par jour type »
  c) lignes.json            lignes RER / métro qui relient nos gares :  <- IDFM GTFS (+ tracés IDFM si présents)
                            tracé simplifié, temps de trajet
  d) accessibilite.json     ascenseurs, escaliers mécaniques par gare   <- SNCF élévatique + gares de voyageurs,
                                                                            IDFM « Accessibilité en gare »,
                                                                            NeTEx accessibilité (facultatif)
(e) les quais viennent d'OSM :  python scripts/extraire_osm.py --quais  -> gares/data/osm/quais.json)

Chaque partie est indépendante : si son fichier source manque, elle est sautée (message) et l'appli
garde ses données actuelles (repli). Noms de fichiers : voir FICHIERS (motifs glob, insensibles à la
casse) et la liste « Données ouvertes » du README. Ensuite : python scripts/generer_donnees.py.

Aucune dépendance hors bibliothèque standard. Licences (fiches officielles) : ODbL pour les jeux SNCF
(https://data.sncf.com/pages/licence), Licence Ouverte 2.0 pour les profils horaires et l'accessibilité IDFM,
Licence Mobilités (IDFM) pour le GTFS IDFM, ODbL pour OSM et les tracés IDFM.
"""
from __future__ import annotations

import csv
import heapq
import io
import json
import math
import re
import statistics
import sys
import unicodedata
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
BRUT = RACINE / "data_brut"
SORTIE = RACINE / "gares" / "data" / "opendata"
MACRO = RACINE / "gares" / "data" / "gares_paris.json"

# motifs des fichiers attendus dans data_brut/ (le plus récent est pris si plusieurs correspondent)
FICHIERS = {
    "frequentation": ["frequentation-gares*.csv", "frequentation*gare*.csv"],
    "profils": ["validations-reseau-ferre-profils-horaires*.csv", "*profil*horaire*fer*.csv", "*profils*horaires*.csv"],
    "gtfs": ["IDFM-gtfs*.zip", "*gtfs*.zip"],
    "traces": ["traces-des-lignes*.geojson", "*traces*lignes*.geojson"],
    "elevatique": ["etat-fonctionnement-elevatique-gare*.csv", "*elevatique*.csv"],
    "gares_voyageurs": ["gares-de-voyageurs*.csv"],
    "accessibilite_idfm": ["accessibilite-en-gare*.csv"],
    "netex": ["*accessibilite*gares*.xml", "*NeTEx*accessibilite*.xml"],
}

# nos 5 gares : noms exacts (normalisés) dans les jeux SNCF et IDFM. On ne prend QUE ces noms
# (ex. « Haussmann Saint-Lazare », gare RER E distincte, n'est pas additionnée à Saint-Lazare).
GARES = {
    "GARE_NORD": {"sncf": ["paris gare du nord", "paris nord"], "idfm": ["gare du nord"]},
    "GARE_EST": {"sncf": ["paris est", "paris gare de l'est"], "idfm": ["gare de l'est"]},
    "GARE_ST_LAZARE": {"sncf": ["paris saint-lazare", "paris st-lazare"], "idfm": ["saint-lazare", "gare saint-lazare"]},
    "GARE_LYON": {"sncf": ["paris gare de lyon", "paris lyon"], "idfm": ["gare de lyon"]},
    "GARE_MONTPARNASSE": {"sncf": ["paris montparnasse", "paris montparnasse 1 et 2"],
                          "idfm": ["montparnasse", "gare montparnasse", "montparnasse bienvenue"]},
}
JOURS = ["JOHV", "SAHV", "JOVS", "SAVS", "DIJFP"]  # nomenclature IDFM des jours types
RAYON_ARRETS = 350        # m : un arrêt GTFS métro / RER à moins de 350 m appartient à la gare la plus proche
RAYON_ZONE = 300          # m : … et toute sa zone de correspondance (parent_station) si l'arrêt est à moins de 300 m
TOLERANCE_TRACE = 15      # m : simplification Douglas-Peucker des tracés
MODES_GTFS = {"1": "Métro", "2": "RER"}  # route_type GTFS retenus ; « 2 » = train : on garde les lignes A–E


# --- lecture ------------------------------------------------------------------------------------
def normaliser(s: str) -> str:
    """Minuscules, sans accents, apostrophes et espaces uniformisés (pour comparer des noms)."""
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s.replace("’", "'").replace("`", "'")).strip()


def trouver(cle: str, dossier: Path = BRUT) -> Path | None:
    """Fichier de data_brut/ correspondant à FICHIERS[cle] (le plus récent), ou None."""
    if not dossier.exists():
        return None
    candidats = []
    for motif in FICHIERS[cle]:
        rx = re.compile(re.escape(motif).replace(r"\*", ".*") + "$", re.I)
        candidats += [f for f in dossier.iterdir() if f.is_file() and rx.match(f.name)]
    return max(candidats, key=lambda f: f.stat().st_mtime) if candidats else None


def lire_csv(source) -> list[dict]:
    """Lignes d'un CSV (chemin ou flux texte) en dictionnaires aux clés en minuscules.
    Séparateur deviné (; , ou tabulation), encodage utf-8 (avec ou sans BOM) puis latin-1."""
    if isinstance(source, Path):
        brut = source.read_bytes()
        try:
            texte = brut.decode("utf-8-sig")
        except UnicodeDecodeError:
            texte = brut.decode("latin-1")
    else:
        texte = source.read()
    premiere = texte.split("\n", 1)[0]
    sep = max(";,\t", key=premiere.count)
    lecteur = csv.DictReader(io.StringIO(texte), delimiter=sep)
    return [{(k or "").strip().lower(): (v or "").strip() for k, v in ligne.items()} for ligne in lecteur]


def colonne(lignes: list[dict], *candidats: str, motif: str | None = None) -> str | None:
    """Nom de colonne présent parmi des candidats (minuscules), ou le premier qui correspond à `motif`."""
    if not lignes:
        return None
    cles = list(lignes[0].keys())
    simple = lambda c: re.sub(r"[\s_]+", "_", normaliser(c))  # noqa: E731 — « Nom de l'équipement » = nom_de_l'equipement
    par_simple = {simple(c): c for c in cles}
    for c in candidats:
        if simple(c) in par_simple:
            return par_simple[simple(c)]
    if motif:
        rx = re.compile(motif)
        trouves = [c for c in cles if rx.search(c)]
        return sorted(trouves)[-1] if trouves else None
    return None


def nombre(s: str) -> float | None:
    """'1 234,5' -> 1234.5 ; '' -> None."""
    s = (s or "").replace(" ", "").replace("\xa0", "").replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def gare_de(nom: str, source: str) -> str | None:
    """Identifiant de notre gare pour un nom SNCF (source="sncf") ou IDFM (source="idfm"), sinon None."""
    n = normaliser(nom)
    for gid, noms in GARES.items():
        if n in noms[source]:
            return gid
    return None


def ecrire(nom: str, contenu: dict, dossier: Path = SORTIE) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    contenu = {**contenu, "genere_le": date.today().isoformat()}
    chemin = dossier / nom
    chemin.write_text(json.dumps(contenu, ensure_ascii=False, indent=1), "utf-8")
    return chemin


# --- a) fréquentation ----------------------------------------------------------------------------
def frequentation(chemin: Path) -> dict:
    """{"gares": {gid: {"voyageurs_an": n, "annee": a, "nom_sncf": ...}}, ...}

    Colonne retenue : « total_voyageurs_<année> » la plus récente (voyageurs seuls, sans les
    non-voyageurs qui traversent la gare sans prendre de train). O(n) lignes."""
    lignes = lire_csv(chemin)
    col_nom = colonne(lignes, "nom_gare", "nom de la gare", "nom")
    cols = [c for c in (lignes[0] if lignes else {}) if re.fullmatch(r"total[ _]voyageurs[ _](\d{4})", c)]
    if not col_nom or not cols:
        raise ValueError(f"colonnes inattendues dans {chemin.name} : {list(lignes[0]) if lignes else []}")
    col = max(cols, key=lambda c: int(c[-4:]))
    res = {}
    for l in lignes:
        gid = gare_de(l[col_nom], "sncf")
        v = nombre(l.get(col, ""))
        if gid and v:
            res[gid] = {"voyageurs_an": round(v), "annee": int(col[-4:]), "nom_sncf": l[col_nom]}
    return {"gares": res, "manquantes": sorted(set(GARES) - set(res)), "colonne": col,
            "source": "SNCF Gares & Connexions — Fréquentation en gares", "fichier": chemin.name,
            "licence": "ODbL (https://data.sncf.com/pages/licence)"}


# --- b) profils horaires ----------------------------------------------------------------------------
def heure_de(tranche: str) -> int | None:
    """'13H-14H' -> 13 ; '0H-1H' -> 0 ; 'ND' -> None."""
    m = re.match(r"\s*(\d{1,2})\s*h", tranche or "", re.I)
    return int(m.group(1)) % 24 if m else None


def profils_horaires(chemin: Path) -> dict:
    """{"gares": {gid: {jour: [24 coefficients 0–1]}}, ...}

    Une gare a plusieurs lignes (une par réseau : SNCF, RATP…) : on fait la moyenne des pourcentages
    par heure, puis on divise par le maximum de la journée (1 = heure la plus chargée). O(n)."""
    lignes = lire_csv(chemin)
    c_nom = colonne(lignes, "libelle_arret", "nom_arret", "libelle")
    c_jour = colonne(lignes, "cat_jour", "categorie_jour")
    c_h = colonne(lignes, "trnc_horr_60", "tranche_horaire")
    c_p = colonne(lignes, "pourcentage_validations", "pourc_validations", motif=r"pourc")
    if not all((c_nom, c_jour, c_h, c_p)):
        raise ValueError(f"colonnes inattendues dans {chemin.name} : {list(lignes[0]) if lignes else []}")
    acc: dict = defaultdict(lambda: defaultdict(list))  # (gid, jour) -> heure -> [pourcentages]
    noms: dict = defaultdict(set)
    for l in lignes:
        gid, h, p = gare_de(l[c_nom], "idfm"), heure_de(l[c_h]), nombre(l[c_p])
        if gid and h is not None and p is not None and l[c_jour] in JOURS:
            acc[(gid, l[c_jour])][h].append(p)
            noms[gid].add(l[c_nom])
    res: dict = defaultdict(dict)
    for (gid, jour), par_h in acc.items():
        brut = [statistics.mean(par_h[h]) if par_h.get(h) else 0.0 for h in range(24)]
        m = max(brut) or 1.0
        res[gid][jour] = [round(x / m, 4) for x in brut]
    return {"gares": dict(res), "noms_idfm": {g: sorted(n) for g, n in noms.items()},
            "manquantes": sorted(set(GARES) - set(res)), "jours": JOURS,
            "definition": "coefficient = part des validations de l'heure / part de l'heure la plus chargée (0–1)",
            "source": "Île-de-France Mobilités — Validations sur le réseau ferré : profils horaires par jour type",
            "fichier": chemin.name, "licence": "Licence Ouverte 2.0 (Etalab)"}


# --- c) lignes (GTFS) ------------------------------------------------------------------------------
def distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distance (m) entre deux points (lon, lat), approximation équirectangulaire (suffisante à Paris)."""
    k = math.cos(math.radians((a[1] + b[1]) / 2))
    return math.hypot((a[0] - b[0]) * k, a[1] - b[1]) * 111_320


def douglas_peucker(pts: list[tuple[float, float]], tol_m: float) -> list[tuple[float, float]]:
    """Simplification de Douglas-Peucker (itérative), tolérance en mètres. O(n²) au pire, O(n log n) typique."""
    if len(pts) < 3:
        return list(pts)
    garde = [False] * len(pts)
    garde[0] = garde[-1] = True
    pile = [(0, len(pts) - 1)]
    k = math.cos(math.radians(pts[0][1])) * 111_320
    while pile:
        i, j = pile.pop()
        (x1, y1), (x2, y2) = pts[i], pts[j]
        dx, dy = (x2 - x1) * k, (y2 - y1) * 111_320
        L = math.hypot(dx, dy) or 1e-9
        dmax, imax = 0.0, -1
        for m in range(i + 1, j):
            px, py = (pts[m][0] - x1) * k, (pts[m][1] - y1) * 111_320
            d = abs(dx * py - dy * px) / L
            if d > dmax:
                dmax, imax = d, m
        if dmax > tol_m:
            garde[imax] = True
            pile += [(i, imax), (imax, j)]
    return [p for p, g in zip(pts, garde) if g]


def chemin_sur_lignes(morceaux: list[list[tuple[float, float]]], a: tuple[float, float],
                      b: tuple[float, float]) -> list[tuple[float, float]] | None:
    """Plus court chemin (Dijkstra, codé à la main) sur le réseau formé par des polylignes, entre les
    sommets les plus proches de a et de b. Gère les lignes à branches (RER). O(E log V)."""
    adj: dict = defaultdict(list)
    cle = lambda p: (round(p[0], 5), round(p[1], 5))  # noqa: E731 — fusionne les points communs (~1 m)
    for m in morceaux:
        for p, q in zip(m, m[1:]):
            u, v = cle(p), cle(q)
            if u != v:
                d = distance_m(u, v)
                adj[u].append((v, d))
                adj[v].append((u, d))
    if not adj:
        return None
    sa = min(adj, key=lambda p: distance_m(p, a))
    sb = min(adj, key=lambda p: distance_m(p, b))
    if distance_m(sa, a) > RAYON_ARRETS or distance_m(sb, b) > RAYON_ARRETS:
        return None
    dist, prec, tas = {sa: 0.0}, {}, [(0.0, sa)]
    while tas:
        d, u = heapq.heappop(tas)
        if u == sb:
            break
        if d > dist[u]:
            continue
        for v, w in adj[u]:
            if d + w < dist.get(v, math.inf):
                dist[v], prec[v] = d + w, u
                heapq.heappush(tas, (d + w, v))
    if sb not in dist:
        return None
    res, u = [sb], sb
    while u != sa:
        u = prec[u]
        res.append(u)
    return res[::-1]


def longueur_m(pts: list[tuple[float, float]]) -> float:
    """Longueur (m) d'une polyligne (lon, lat)."""
    return sum(distance_m(p, q) for p, q in zip(pts, pts[1:]))


def portion(forme: list[tuple[float, float]], a: tuple[float, float], b: tuple[float, float],
            tol_m: float = 300) -> list[tuple[float, float]] | None:
    """Morceau d'une polyligne entre ses sommets les plus proches de a et de b (orienté de a vers b),
    ou None si a ou b est à plus de tol_m de la forme. O(n)."""
    if len(forme) < 2:
        return None
    ia = min(range(len(forme)), key=lambda i: distance_m(forme[i], a))
    ib = min(range(len(forme)), key=lambda i: distance_m(forme[i], b))
    if ia == ib or distance_m(forme[ia], a) > tol_m or distance_m(forme[ib], b) > tol_m:
        return None
    return forme[ia:ib + 1] if ia < ib else forme[ib:ia + 1][::-1]


def sans_boucles(pts: list[tuple[float, float]], seuil_m: float = 40) -> list[tuple[float, float]]:
    """Retire les allers-retours d'un tracé : si le tracé repasse à moins de seuil_m d'un point déjà
    parcouru, tout ce qui est entre les deux est supprimé (défaut de certaines formes GTFS). O(n²)."""
    res: list[tuple[float, float]] = []
    for p in pts:
        j = next((k for k in range(len(res) - 2) if distance_m(res[k], p) < seuil_m), None)
        if j is not None:
            del res[j + 1:]
            res[j] = p
        else:
            res.append(p)
    return res


def _positions_gares() -> dict[str, tuple[float, float]]:
    macro = json.loads(MACRO.read_text("utf-8"))
    return {g["id"]: (g["lon"], g["lat"]) for g in macro["gares"]}


def nom_ligne(route: dict) -> tuple[str, str] | None:
    """(« RER D » / « Métro 4 », mode) pour une route GTFS retenue, sinon None (bus, tram, Transilien…)."""
    mode = MODES_GTFS.get(route.get("route_type", ""))
    court = route.get("route_short_name", "").strip()
    if mode == "RER" and not re.fullmatch(r"[A-E]", court):
        return None
    if mode == "Métro" and not re.fullmatch(r"\d{1,2}(bis)?", court, re.I):
        return None
    return (f"{mode} {court}", mode) if mode else None


def _lire_zip(z: zipfile.ZipFile, nom: str) -> list[dict]:
    with z.open(nom) as f:
        return lire_csv(io.TextIOWrapper(f, "utf-8-sig"))


def _minutes(hms: str) -> float | None:
    try:
        h, m, s = (int(x) for x in hms.split(":"))
        return h * 60 + m + s / 60
    except (ValueError, AttributeError):
        return None


def lignes_gtfs(chemin_zip: Path, traces_geojson: Path | None = None,
                positions: dict[str, tuple[float, float]] | None = None) -> dict:
    """{"liaisons": [{ligne, mode, couleur, gares: [A, B], minutes, km, trace}], ...}

    1. routes.txt : métro et RER (A–E) seulement.
    2. stops.txt : arrêts à moins de RAYON_ARRETS de l'une de nos gares (rattachés à la plus proche).
    3. stop_times.txt (lu en flux) : pour chaque course, suite des gares desservies ; TOUTE paire de
       gares de la même course = une liaison directe (sans correspondance, éventuellement « via » une
       autre de nos gares) ; temps = médiane (arrivée en B − départ de A) sur toutes les courses.
    4. tracé : shapes.txt s'il existe, sinon le GeoJSON « Tracés des lignes » ; portion entre A et B
       (Dijkstra sur les polylignes), simplifiée (Douglas-Peucker, TOLERANCE_TRACE).
    O(taille de stop_times) en temps, mémoire limitée aux arrêts de nos gares."""
    positions = positions or _positions_gares()
    with zipfile.ZipFile(chemin_zip) as z:
        noms = set(z.namelist())
        routes = {r["route_id"]: r for r in _lire_zip(z, "routes.txt") if nom_ligne(r)}
        arrets, coords, parents = {}, {}, {}
        tous = _lire_zip(z, "stops.txt")
        for s in tous:
            p = (nombre(s.get("stop_lon", "")), nombre(s.get("stop_lat", "")))
            if None in p:
                continue
            coords[s["stop_id"]], parents[s["stop_id"]] = p, s.get("parent_station", "")
            gid, d = min(((g, distance_m(p, q)) for g, q in positions.items()), key=lambda x: x[1])
            if d <= RAYON_ARRETS:
                arrets[s["stop_id"]] = (gid, d)
        # zone de correspondance (parent_station) : tous les arrêts d'une zone dont un arrêt est proche d'une
        # gare lui appartiennent (ex. Métro 4 « Montparnasse Bienvenüe », à 570 m du centre de la gare)
        zones: dict = {}
        for sid, (gid, d) in arrets.items():
            par = parents.get(sid)
            if par and d <= RAYON_ZONE and (par not in zones or d < zones[par][1]):
                zones[par] = (gid, d)
        arrets = {sid: g for sid, (g, _) in arrets.items()}
        for sid, par in parents.items():
            if sid not in arrets and par in zones:
                arrets[sid] = zones[par][0]
        courses = {t["trip_id"]: (t["route_id"], t.get("shape_id", "")) for t in _lire_zip(z, "trips.txt")
                   if t["route_id"] in routes}
        passages: dict = defaultdict(list)  # trip -> [(sequence, gare, arrivée, départ, arrêt)]
        with z.open("stop_times.txt") as f:
            for st in csv.DictReader(io.TextIOWrapper(f, "utf-8-sig")):
                gid = arrets.get(st["stop_id"])
                if gid and st["trip_id"] in courses:
                    passages[st["trip_id"]].append((int(st["stop_sequence"]), gid, _minutes(st["arrival_time"]),
                                                    _minutes(st["departure_time"]), st["stop_id"]))
        temps: dict = defaultdict(list)       # (route, A, B) -> [minutes]
        exemples: dict = defaultdict(list)    # (route, A, B) -> [(shape, arrêt côté A, arrêt côté B)]
        via: dict = {}                        # (route, A, B) -> nos gares desservies entre A et B
        for trip, pas in passages.items():
            rid, shape = courses[trip]
            pas.sort()
            # une gare peut avoir plusieurs arrêts consécutifs (quais) : on garde [gare, 1re arrivée,
            # dernier départ, 1er arrêt, dernier arrêt]
            suite: list = []
            for _, gid, arr, dep, sid in pas:
                if suite and suite[-1][0] == gid:
                    suite[-1][2], suite[-1][4] = dep, sid
                else:
                    suite.append([gid, arr, dep, sid, sid])
            # TOUTES les paires de gares desservies par la même course = liaison directe, sans correspondance
            # (ex. Métro 4 Nord -> Montparnasse, en passant par l'Est). Temps : départ de A -> arrivée en B.
            for i in range(len(suite)):
                for j in range(i + 1, len(suite)):
                    (ga, _, dep_a, _, sa), (gb, arr_b, _, sb, _) = suite[i], suite[j]
                    if ga == gb or dep_a is None or arr_b is None or arr_b <= dep_a:
                        continue
                    cle = (rid, *sorted((ga, gb)))
                    temps[cle].append(arr_b - dep_a)
                    via.setdefault(cle, [x[0] for x in suite[i + 1:j]])
                    if shape and len(exemples[cle]) < 8:
                        exemples[cle].append((shape, *((sa, sb) if ga < gb else (sb, sa))))
        formes: dict = {}                     # shape_id -> polyligne [(lon, lat)]
        if "shapes.txt" in noms:
            voulues = {e[0] for ex in exemples.values() for e in ex}
            pts: dict = defaultdict(list)
            for r in _lire_zip(z, "shapes.txt"):
                if r["shape_id"] in voulues:
                    pts[r["shape_id"]].append((int(r["shape_pt_sequence"]), nombre(r["shape_pt_lon"]),
                                               nombre(r["shape_pt_lat"])))
            formes = {sid: [(x, y) for _, x, y in sorted(v)] for sid, v in pts.items()}
    source_trace = "GTFS shapes.txt" if formes else None
    polylignes: dict = {}
    if not formes and traces_geojson:
        polylignes, source_trace = traces_depuis_geojson(traces_geojson), "IDFM Tracés des lignes (GeoJSON)"
    par_ligne: dict = defaultdict(list)
    ex_ligne: dict = defaultdict(list)
    via_ligne: dict = {}
    for (rid, a, b), t in temps.items():
        nom, mode = nom_ligne(routes[rid])
        cle = (nom, mode, routes[rid].get("route_color", ""), a, b)
        par_ligne[cle] += t
        ex_ligne[cle] += exemples[(rid, a, b)]
        via_ligne.setdefault(cle, via.get((rid, a, b), []))
    liaisons = []
    for cle, t in sorted(par_ligne.items()):
        nom, mode, coul, a, b = cle
        tr = None
        if formes:   # portion de la forme GTFS entre les arrêts réellement desservis (la plus courte des courses)
            for shape, sa, sb in ex_ligne[cle]:
                seg = portion(formes.get(shape, []), coords[sa], coords[sb])
                seg = sans_boucles(seg) if seg else None
                if seg and (tr is None or longueur_m(seg) < longueur_m(tr)):
                    tr = seg
        if tr is None:
            tr = chemin_sur_lignes(polylignes.get(nom, []), positions[a], positions[b])
        tr = douglas_peucker(sans_boucles(tr), TOLERANCE_TRACE) if tr else None
        km = longueur_m(tr) / 1000 if tr else distance_m(positions[a], positions[b]) / 1000
        liaisons.append({"ligne": nom, "mode": mode, "couleur": f"#{coul}" if coul else None, "gares": [a, b],
                         "via": via_ligne.get(cle, []),
                         "minutes": round(statistics.median(t), 1), "courses": len(t), "km": round(km, 2),
                         "trace": [[round(x, 6), round(y, 6)] for x, y in tr] if tr else []})
    return {"liaisons": liaisons, "rayon_arrets_m": RAYON_ARRETS, "trace_source": source_trace,
            "source": "Île-de-France Mobilités — GTFS (offre horaires TC)", "fichier": chemin_zip.name,
            "licence": "Licence Mobilités (IDFM)"}


def traces_depuis_geojson(chemin: Path) -> dict[str, list[list[tuple[float, float]]]]:
    """Polylignes par nom de ligne (« RER D », « Métro 4 ») depuis l'export GeoJSON des tracés IDFM."""
    d = json.loads(chemin.read_text("utf-8"))
    res: dict = defaultdict(list)
    for f in d.get("features", []):
        pr = {k.lower(): v for k, v in (f.get("properties") or {}).items()}
        geom = f.get("geometry") or {}
        reseau = normaliser(str(pr.get("networkname", "")))
        court = str(pr.get("route_short_name", "")).strip()
        rtype = normaliser(str(pr.get("route_type", "")))
        if rtype in ("rail", "2") and reseau == "rer" and re.fullmatch(r"[A-E]", court):
            nom = f"RER {court}"
        elif rtype in ("subway", "metro", "1") and re.fullmatch(r"\d{1,2}(bis)?", court, re.I):
            nom = f"Métro {court}"
        else:
            continue
        lignes = geom.get("coordinates", [])
        if geom.get("type") == "LineString":
            lignes = [lignes]
        for l in lignes:
            res[nom].append([(float(p[0]), float(p[1])) for p in l])
    return dict(res)


# --- d) accessibilité ------------------------------------------------------------------------------
def type_equipement(libelle: str) -> str | None:
    """'Ascenseur - Hall 1…' -> ascenseur ; 'ESC.MEC E748' / 'Esc mec…' -> escalier_mecanique ; trottoir roulant."""
    n = normaliser(libelle)
    if n.startswith("ascenseur") or "ascenseur" in n:
        return "ascenseur"
    if re.search(r"esc\.?\s*mec|escalier meca", n):
        return "escalier_mecanique"
    if "trottoir" in n or "tapis" in n:
        return "trottoir_roulant"
    return None


def accessibilite(elevatique: Path | None, gares_voy: Path | None, idfm: Path | None,
                  netex: Path | None = None) -> dict:
    """{"gares": {gid: {"statut": "donnees"|"manquant", "ascenseurs": n, "escaliers_mecaniques": n, ...}}}

    SNCF : les équipements (élévatique) sont rattachés aux gares par Id_Gare, et Id_Gare aux noms
    par le référentiel « Gares de voyageurs ». IDFM : niveau d'accessibilité de la gare (texte).
    NeTEx (facultatif) : nombre d'ascenseurs / escaliers mécaniques par lieu d'arrêt nommé.
    Une gare sans aucun équipement trouvé reste « manquant » : l'appli garde son modèle."""
    res = {g: {"statut": "manquant", "ascenseurs": 0, "escaliers_mecaniques": 0, "trottoirs_roulants": 0,
               "equipements": []} for g in GARES}
    fichiers = []
    if elevatique and gares_voy:
        ref = lire_csv(gares_voy)
        c_id, c_nom = colonne(ref, "id", "id_gare"), colonne(ref, "nom", "nom_gare")
        ids = {r[c_id]: gare_de(r[c_nom], "sncf") for r in ref if c_id and c_nom}
        ids = {k: v for k, v in ids.items() if v}
        eq = lire_csv(elevatique)
        c_g, c_lib = colonne(eq, "gareid", "id_gare"), colonne(eq, "libelle", "nom de l'equipement")
        c_loc, c_etat = colonne(eq, "localisationdescriptive", "localisation"), colonne(eq, "etat_de_fonctionnement")
        for e in eq:
            gid, typ = ids.get(e.get(c_g, "")), type_equipement(e.get(c_lib, ""))
            if gid and typ:
                r = res[gid]
                r[{"ascenseur": "ascenseurs", "escalier_mecanique": "escaliers_mecaniques",
                   "trottoir_roulant": "trottoirs_roulants"}[typ]] += 1
                r["equipements"].append({"type": typ, "libelle": e.get(c_lib, ""),
                                         "localisation": e.get(c_loc, "") if c_loc else "",
                                         "etat": e.get(c_etat, "") if c_etat else ""})
                r["statut"] = "donnees"
        fichiers += [elevatique.name, gares_voy.name]
    if idfm:
        for r in lire_csv(idfm):
            gid = gare_de(r.get("stop_name", ""), "idfm")
            if gid:
                res[gid]["niveau_idfm"] = r.get("accessibility_level_name", "")
                if r.get("commentaire"):
                    res[gid]["commentaire_idfm"] = r["commentaire"]
        fichiers.append(idfm.name)
    if netex:
        for gid, compte in compter_netex(netex).items():
            res[gid]["netex"] = compte
            if res[gid]["statut"] == "manquant" and (compte.get("ascenseurs") or compte.get("escaliers_mecaniques")):
                res[gid].update(ascenseurs=compte.get("ascenseurs", 0),
                                escaliers_mecaniques=compte.get("escaliers_mecaniques", 0), statut="donnees")
        fichiers.append(netex.name)
    for g in res.values():
        if g["statut"] == "manquant":
            g["remarque"] = "aucune donnée d'équipement : le modèle actuel est conservé"
    return {"gares": res, "manquantes": sorted(g for g, v in res.items() if v["statut"] == "manquant"),
            "source": "SNCF Gares & Connexions (élévatique, gares de voyageurs, NeTEx) ; IDFM (accessibilité en gare)",
            "fichiers": fichiers, "licence": "ODbL (SNCF, https://data.sncf.com/pages/licence), Licence Ouverte 2.0 (IDFM)"}


def compter_netex(chemin: Path) -> dict[str, dict[str, int]]:
    """Compte LiftEquipment / EscalatorEquipment / TravelatorEquipment par StopPlace (NeTEx), pour nos
    gares (nom SNCF). Lecture en flux (iterparse) : O(taille du fichier), mémoire constante."""
    import xml.etree.ElementTree as ET
    res: dict = defaultdict(lambda: defaultdict(int))
    pile: list[str | None] = []
    local = lambda t: t.rsplit("}", 1)[-1]  # noqa: E731
    noms = {"LiftEquipment": "ascenseurs", "EscalatorEquipment": "escaliers_mecaniques",
            "TravelatorEquipment": "trottoirs_roulants"}
    for ev, el in ET.iterparse(chemin, events=("start", "end")):
        tag = local(el.tag)
        if ev == "start" and tag == "StopPlace":
            pile.append(None)
        elif ev == "end":
            if tag == "Name" and pile and pile[-1] is None and el.text:
                pile[-1] = gare_de(el.text, "sncf") or ""
            elif tag in noms and pile and pile[-1]:
                res[pile[-1]][noms[tag]] += 1
            elif tag == "StopPlace" and pile:
                pile.pop()
                el.clear()
    return {g: dict(c) for g, c in res.items()}


# --- programme -------------------------------------------------------------------------------------
def main(dossier: Path = BRUT, sortie: Path = SORTIE) -> dict[str, str]:
    """Lance chaque extraction dont le fichier source est présent ; renvoie un bilan {partie: message}."""
    bilan = {}

    def partie(nom, fichier_json, fabrique, *cles):
        chemins = [trouver(c, dossier) for c in cles]
        if chemins[0] is None:
            bilan[nom] = f"sautée : aucun fichier {FICHIERS[cles[0]][0]} dans {dossier.name}/"
            return
        try:
            contenu = fabrique(*chemins)
        except (ValueError, KeyError, zipfile.BadZipFile, OSError) as e:
            bilan[nom] = f"ERREUR ({type(e).__name__}) : {e}"
            return
        ecrire(fichier_json, contenu, sortie)
        manq = contenu.get("manquantes")
        bilan[nom] = f"{fichier_json} écrit" + (f" — gares sans données : {', '.join(manq)}" if manq else "")

    partie("a) fréquentation", "frequentation.json", frequentation, "frequentation")
    partie("b) profils horaires", "profils_horaires.json", profils_horaires, "profils")
    partie("c) lignes", "lignes.json", lambda z, t: lignes_gtfs(z, t), "gtfs", "traces")
    if any(trouver(c, dossier) for c in ("elevatique", "accessibilite_idfm", "netex")):
        try:
            ecrire("accessibilite.json", accessibilite(trouver("elevatique", dossier), trouver("gares_voyageurs", dossier),
                                                      trouver("accessibilite_idfm", dossier), trouver("netex", dossier)),
                   sortie)
            bilan["d) accessibilité"] = "accessibilite.json écrit"
        except (ValueError, KeyError, OSError) as e:
            bilan["d) accessibilité"] = f"ERREUR ({type(e).__name__}) : {e}"
    else:
        bilan["d) accessibilité"] = f"sautée : aucun fichier d'accessibilité dans {dossier.name}/"
    bilan["e) quais"] = "voir : python scripts/extraire_osm.py --quais"
    return bilan


if __name__ == "__main__":
    if not BRUT.exists():
        print(f"Crée le dossier {BRUT} et mets-y les fichiers téléchargés (liste dans le README).")
        sys.exit(1)
    for k, v in main().items():
        print(f"{k:22s} {v}")
    print("\nEnsuite : python scripts/generer_donnees.py  (puis valider.py, visualiser.py)")
