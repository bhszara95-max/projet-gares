"""Extraction OpenStreetMap (à lancer une fois, avec internet) :  python scripts/extraire_osm.py

Pour chaque gare :
- position réelle de la gare (nœud OSM ``railway=station`` dont le nom correspond) ;
- pour chaque type de source (parking, gare routière, gare RER / métro, quartier), UN seul point :
  celui qui est le plus proche de la gare à vol d'oiseau (projection Lambert-93, EPSG:2154) ;
- distance à pied réelle (plus court chemin sur le réseau piéton OSM) de la source à la gare.
Puis : distances à pied entre gares, tracé de la Seine. (Les arrondissements ne sont pas
téléchargés : la carte garde le contour de gares/data/carte/.)

Résultat dans gares/data/osm/ :
  gares.geojson, sources.geojson, seine.geojson, seine_carte.json, distances.json
Options : --seine-seule  recalcule seine_carte.json depuis seine.geojson, sans internet ;
          --quais        télécharge seulement les quais (railway=platform) -> quais.json ;
          --entrees      entrées des gares (railway=train_station_entrance) -> entrees.json.
L'application ne fait jamais d'appel réseau : elle relit seulement ces fichiers.

Dépendances (uniquement pour ce script) : pip install osmnx geopandas shapely   (osmnx >= 2.0)
Données © contributeurs OpenStreetMap, licence ODbL.
"""
from __future__ import annotations

import json
import sys
import re
import time
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
from shapely.geometry import Point

SORTIE = Path(__file__).resolve().parent.parent / "gares" / "data" / "osm"
RAYON = 500            # m : rayon de recherche des sources autour de la gare
RAYON_QUARTIER = 900   # m : les points « quartier » d'OSM sont plus espacés
LAMBERT = "EPSG:2154"
LONGUEUR_MIN = 50      # m : longueur minimale d'une arête source -> gare
SEUIL_VOL = 150        # m : en dessous, on soupçonne un accès par l'intérieur de la gare…
FACTEUR_DETOUR = 3     # … si la distance à pied dépasse 3 × la distance à vol d'oiseau
COEF_VOL = 1.3         # alors longueur = vol d'oiseau × 1,3 (OSM ne connaît pas l'intérieur des gares)
# Repli « quartier » quand OSM n'a aucun point de quartier : entrée principale de la gare, côté repère
REPERE_ENTREE = {"GARE_MONTPARNASSE": "Place Raoul-Dautry, Paris"}
# Points OSM écartés à la main (décision du groupe) : (gare, type) -> noms refusés
EXCLUS = {("GARE_EST", "gare_RER"): ["Galerie marchande"]}  # -> bouche « Place du 11 novembre 1918 »

# id, mot-clé du nom OSM, position approximative (lat, lon) servant de point de départ
GARES = {
    "GARE_NORD": ("Nord", (48.8809, 2.3553)),
    "GARE_EST": ("Est", (48.8768, 2.3592)),
    "GARE_ST_LAZARE": ("Saint-Lazare", (48.8763, 2.3253)),
    "GARE_LYON": ("Lyon", (48.8443, 2.3743)),
    "GARE_MONTPARNASSE": ("Montparnasse", (48.8412, 2.3209)),
}
SOURCES = {
    "parking": {"amenity": "parking"},
    "gare_routiere": {"amenity": ["taxi", "bus_station"], "highway": "bus_stop"},
    "gare_RER": {"railway": "subway_entrance"},
    "quartier": {"place": ["quarter", "neighbourhood"]},
}

ox.settings.use_cache = True
ox.settings.cache_folder = str(Path.home() / ".cache" / "osmnx_gares")
ox.settings.log_console = False
SERVEURS = ["https://overpass-api.de/api", "https://overpass.private.coffee/api",
            "https://maps.mail.ru/osm/tools/overpass/api"]


def osm(fonction, *args, **kwargs):
    """Appelle une fonction osmnx en réessayant : serveur principal d'abord (le cache osmnx dépend
    de l'adresse du serveur, donc les réponses déjà téléchargées sont relues sans requête), puis miroirs."""
    derniere: Exception | None = None
    for essai in range(2):
        for url in SERVEURS:
            ox.settings.overpass_url = url
            try:
                return fonction(*args, **kwargs)
            except ox._errors.InsufficientResponseError:
                raise
            except Exception as e:  # délai dépassé, serveur saturé (429/504)…
                derniere = e
                print(f"    [réseau] échec sur {url} ({type(e).__name__}), on essaie ailleurs…", flush=True)
        time.sleep(60)
    raise RuntimeError("Aucun serveur Overpass ne répond, relance le script plus tard.") from derniere


def _features(centre: tuple[float, float], tags: dict, dist: int) -> gpd.GeoDataFrame:
    """Objets OSM autour d'un point ; GeoDataFrame vide si rien n'est trouvé."""
    try:
        return osm(ox.features_from_point, centre, tags, dist=dist)
    except ox._errors.InsufficientResponseError:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")


def position_gare(mot: str, approx: tuple[float, float]) -> tuple[float, float, str]:
    """Nœud OSM de la gare SNCF (railway=station, pas une station de métro) dont le nom contient `mot`."""
    f = _features(approx, {"railway": "station"}, 600)
    if not f.empty and "name" in f:
        f = f[f["name"].fillna("").str.contains(mot, case=False)]
        if "station" in f:
            f = f[f["station"].fillna("") != "subway"]
        if "train" in f:
            trains = f[f["train"].fillna("") == "yes"]
            f = trains if not trains.empty else f
        if not f.empty:
            c = f.to_crs(LAMBERT).geometry.centroid
            ref = gpd.GeoSeries([Point(approx[1], approx[0])], crs="EPSG:4326").to_crs(LAMBERT).iloc[0]
            proche = c.distance(ref).idxmin()
            p = c.to_crs("EPSG:4326")
            return p[proche].y, p[proche].x, str(f.loc[proche, "name"])
    lat, lon = osm(ox.geocode, f"Gare {mot}, Paris")
    return lat, lon, f"(géocodage) Gare {mot}"


def longueur_retenue(vol_m: float, marche_m: float | None) -> tuple[int, str]:
    """Longueur (m) gardée pour l'arête source -> gare, et la règle appliquée (décisions du groupe, étape 2).

    - réseau piéton muet, ou source à moins de SEUIL_VOL m avec un détour > FACTEUR_DETOUR × vol d'oiseau :
      le réseau OSM ne connaît pas l'intérieur de la gare, on prend vol d'oiseau × COEF_VOL ;
    - sinon la distance à pied OSM ;
    - dans tous les cas au moins LONGUEUR_MIN m.  O(1).
    """
    if marche_m is None:
        L, regle = vol_m * COEF_VOL, "vol×1,3 (pas de chemin OSM)"
    elif vol_m < SEUIL_VOL and marche_m > FACTEUR_DETOUR * vol_m:
        L, regle = vol_m * COEF_VOL, "vol×1,3 (détour > 3×)"
    else:
        L, regle = marche_m, "à pied OSM"
    if L < LONGUEUR_MIN:
        L, regle = LONGUEUR_MIN, f"minimum {LONGUEUR_MIN} m"
    return round(L), regle


def emprise_gare(lat: float, lon: float):
    """Union (Lambert-93) des bâtiments de gare OSM qui touchent un cercle de 80 m autour de la gare, ou None."""
    f = _features((lat, lon), {"building": "train_station", "railway": "station",
                               "public_transport": "station"}, 400)
    if f.empty:
        return None
    f = f[f.geometry.type.isin(["Polygon", "MultiPolygon"])].to_crs(LAMBERT)
    centre = gpd.GeoSeries([Point(lon, lat)], crs="EPSG:4326").to_crs(LAMBERT).iloc[0].buffer(80)
    f = f[f.intersects(centre)]
    return None if f.empty else f.geometry.union_all()


def entree_principale(gid: str, lat: float, lon: float) -> dict | None:
    """Entrée de la gare OSM la plus proche du repère REPERE_ENTREE[gid] (ex. place Raoul-Dautry), ou None."""
    if gid not in REPERE_ENTREE:
        return None
    f = _features((lat, lon), {"railway": "train_station_entrance", "entrance": "main"}, 500)
    if f.empty:
        return None
    try:
        rlat, rlon = osm(ox.geocode, REPERE_ENTREE[gid])
    except Exception:
        return None
    return _plus_proche(f, rlat, rlon, (lat, lon))


def _plus_proche(f: gpd.GeoDataFrame, lat: float, lon: float, gare: tuple[float, float] | None = None) -> dict:
    """Ligne de `f` la plus proche du point (lat, lon) ; vol d'oiseau mesuré jusqu'à `gare` (défaut : ce point)."""
    ref = gpd.GeoSeries([Point(lon, lat)], crs="EPSG:4326").to_crs(LAMBERT).iloc[0]
    g = ref if gare is None else gpd.GeoSeries([Point(gare[1], gare[0])], crs="EPSG:4326").to_crs(LAMBERT).iloc[0]
    centres = f.to_crs(LAMBERT).geometry.centroid
    i = centres.distance(ref).idxmin()
    pt = gpd.GeoSeries([centres[i]], crs=LAMBERT).to_crs("EPSG:4326").iloc[0]
    ligne = f.loc[i]
    nom = ligne.get("name") if isinstance(ligne.get("name"), str) else ""
    detail = next((f"{k}={ligne[k]}" for k in ("amenity", "highway", "railway", "place", "entrance")
                   if k in ligne and isinstance(ligne[k], str)), "")
    return {"lat": round(pt.y, 6), "lon": round(pt.x, 6), "nom": nom, "tag": detail,
            "osm_id": f"{i[0]}/{i[1]}", "vol_oiseau_m": round(float(centres[i].distance(g)))}


def _texte(f: gpd.GeoDataFrame, col: str) -> gpd.pd.Series:
    return f[col].fillna("").astype(str) if col in f else gpd.pd.Series("", index=f.index)


def source_la_plus_proche(typ: str, lat: float, lon: float, emprise=None, exclus: list[str] = ()) -> dict | None:
    """Le point OSM du type `typ` le plus proche de la gare (lat, lon), après filtres, ou None.

    Filtres : parkings privés exclus ; pour la gare routière, tout parking refusé (amenity=parking,
    clé parking=*, ou « parking » dans le nom, ex. dépose-minute) ; pour le quartier, tout point
    situé dans l'emprise du bâtiment de la gare refusé.
    """
    f = _features((lat, lon), SOURCES[typ], RAYON_QUARTIER if typ == "quartier" else RAYON)
    if f.empty:
        return None
    if typ == "parking":
        f = f[~_texte(f, "access").isin(["private", "no", "customers"])]
    if typ == "gare_routiere":
        f = f[(_texte(f, "amenity") != "parking") & (_texte(f, "parking") == "")
              & ~_texte(f, "name").str.contains("parking", case=False)]
    if exclus:
        f = f[~_texte(f, "name").isin(exclus)]
    if typ == "quartier" and emprise is not None and not f.empty:
        f = f[~f.to_crs(LAMBERT).geometry.centroid.within(emprise)]
    if f.empty:
        return None
    return _plus_proche(f, lat, lon)


def distance_marche(g: nx.MultiDiGraph, a: tuple[float, float], b: tuple[float, float]) -> float | None:
    """Distance à pied (m) entre deux points (lat, lon) sur le réseau piéton `g`, projeté en Lambert-93.

    Dijkstra de networkx sur l'attribut 'length' : O((V + E) log V). Script hors appli, networkx autorisé ici.
    """
    pa, pb = gpd.GeoSeries([Point(a[1], a[0]), Point(b[1], b[0])], crs="EPSG:4326").to_crs(LAMBERT)
    ids = list(g.nodes)
    xy = np.array([(g.nodes[n]["x"], g.nodes[n]["y"]) for n in ids])
    na, nb = (ids[int(np.argmin(np.hypot(xy[:, 0] - p.x, xy[:, 1] - p.y)))] for p in (pa, pb))
    try:
        return round(nx.shortest_path_length(g, na, nb, weight="length"))
    except nx.NetworkXNoPath:
        return None


def seine_pour_carte(seine: gpd.GeoDataFrame, tolerance_m: float = 12, ile_min_m2: float = 10_000) -> dict:
    """Seine au format de gares/data/carte/seine.json (lu par l'appli, sans shapely) :
    {"seine": [[lon, lat], ...] (axe du fleuve, une seule ligne), "iles": [[[lon, lat], ...], ...]}.

    Axe : morceaux OSM recollés (linemerge), plus longue ligne gardée, simplifiée (Douglas-Peucker,
    tolérance `tolerance_m`). Îles : trous de la surface en eau de plus de `ile_min_m2` m².
    """
    from shapely import LineString, Polygon
    from shapely.ops import linemerge

    s = seine.to_crs(LAMBERT)
    lignes = [g for g in s[s["partie"] == "axe"].geometry for g in getattr(g, "geoms", [g])
              if g.geom_type == "LineString"]
    # aux îles le fleuve a deux bras : on relie les morceaux en graphe et on garde le chemin
    # (Dijkstra) qui part de l'extrémité la plus à l'est et va le plus loin, d'est en ouest
    morceaux = list(getattr(linemerge(lignes), "geoms", [linemerge(lignes)]))
    G = nx.Graph()
    for k, m in enumerate(morceaux):
        G.add_edge(m.coords[0], m.coords[-1], weight=m.length, k=k)
    est = max(G.nodes, key=lambda n: n[0])
    dist, chemins = nx.single_source_dijkstra(G, est)
    ouest = max(dist, key=dist.get)
    coords: list = []
    for u, v in zip(chemins[ouest], chemins[ouest][1:]):
        c = list(morceaux[G.edges[u, v]["k"]].coords)
        coords += (c if c[0] == u else c[::-1])[1 if coords else 0:]
    axe = LineString(coords).simplify(tolerance_m)
    iles = []
    for g in s[s["partie"] == "surface"].geometry:
        for poly in getattr(g, "geoms", [g]):
            if poly.geom_type != "Polygon":
                continue
            for trou in poly.interiors:
                ile = Polygon(trou)
                if ile.area >= ile_min_m2:
                    iles.append(ile.simplify(tolerance_m / 2))

    def wgs(geom) -> list[list[float]]:
        coords = gpd.GeoSeries([geom], crs=LAMBERT).to_crs("EPSG:4326").iloc[0]
        coords = coords.exterior.coords if coords.geom_type == "Polygon" else coords.coords
        return [[round(x, 5), round(y, 5)] for x, y in coords]

    return {"source": "© contributeurs OpenStreetMap (ODbL) : waterway=river « La Seine » et water=river, "
                      "découpés sur Paris, simplifiés par scripts/extraire_osm.py",
            "seine": wgs(axe), "iles": [wgs(i) for i in sorted(iles, key=lambda i: -i.area)]}


def _tag(row, *cles) -> str:
    """Première valeur non vide parmi ces colonnes OSM (texte), sinon ''."""
    for c in cles:
        v = row.get(c) if hasattr(row, "get") else None
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _niveau(row) -> float:
    """Niveau OSM (layer / level) : négatif = quai souterrain (RER, métro)."""
    for c in ("level", "layer"):
        v = _tag(row, c).split(";")[0]
        try:
            return float(v)
        except ValueError:
            continue
    return 0.0


TAGS_ACCES = {"highway": ["steps", "footway", "corridor", "elevator", "pedestrian"], "railway": ["buffer_stop"],
              "elevator": True, "conveying": True}
RAYON_TETE = 35        # m : un butoir (railway=buffer_stop) à moins de 35 m d'un quai = tête de ce quai
FUSION_ACCES = 25      # m : deux accès du même type à moins de 25 m l'un de l'autre = un seul accès


def _niveaux(row) -> set[float]:
    """Niveaux OSM d'un objet (« 0;1 » -> {0, 1}) ; layer à défaut ; {0} si rien."""
    for c in ("level", "layer"):
        v = _tag(row, c)
        if v:
            res = set()
            for x in re.split(r"[;,]", v):
                try:
                    res.add(float(x))
                except ValueError:
                    pass
            if res:
                return res
    return {0.0}


def _osm_id(row) -> str:
    return f"{row.name[0]}/{row.name[1]}" if isinstance(row.name, tuple) else str(row.name)


def acces_quai(quai, niveau: float, objets: gpd.GeoDataFrame) -> list[dict]:
    """Accès RÉELS d'un quai d'après OSM (Lambert-93). Rien n'est inventé : chaque accès cite ses objets OSM.

    - tête de quai : butoir (railway=buffer_stop) à moins de RAYON_TETE du quai ;
    - escalier (highway=steps), escalator (steps + conveying), ascenseur (highway=elevator / elevator=yes) ;
    - souterrain : couloir (footway / corridor) qui touche le quai et descend (niveau plus bas, ou tunnel=yes) ;
    - passerelle : couloir qui monte (niveau plus haut, ou bridge=yes) ;
    - passage : couloir au même niveau qui quitte le quai (gardé dans les données, « à vérifier »).
    Les couloirs presque entièrement sur le quai (> 60 % de leur longueur) sont le quai lui-même : ignorés.
    Position : distance (m) le long du quai depuis la tête (0 = tête ; sans tête : depuis une extrémité)."""
    zone = quai.buffer(2)
    axe = quai.minimum_rotated_rectangle
    xs, ys = axe.exterior.coords.xy
    cotes = [((xs[0] + xs[1]) / 2, (ys[0] + ys[1]) / 2), ((xs[1] + xs[2]) / 2, (ys[1] + ys[2]) / 2),
             ((xs[2] + xs[3]) / 2, (ys[2] + ys[3]) / 2), ((xs[3] + xs[0]) / 2, (ys[3] + ys[0]) / 2)]
    # extrémités du quai = milieux des petits côtés
    l01 = np.hypot(xs[1] - xs[0], ys[1] - ys[0])
    l12 = np.hypot(xs[2] - xs[1], ys[2] - ys[1])
    bouts = [Point(cotes[1]), Point(cotes[3])] if l01 >= l12 else [Point(cotes[0]), Point(cotes[2])]
    trouves: list[dict] = []
    tetes = []
    for (_, row), g in zip(objets.iterrows(), objets.geometry):
        rail, hw = _tag(row, "railway"), _tag(row, "highway")
        if rail == "buffer_stop":
            if g.distance(quai) <= RAYON_TETE:
                tetes.append(g)
                trouves.append({"type": "tete", "point": g, "vers_niveau": niveau, "osm": [_osm_id(row)]})
            continue
        ascenseur = hw == "elevator" or _tag(row, "elevator") == "yes"
        if g.geom_type == "Point":
            if ascenseur and g.distance(quai) <= 4:
                trouves.append({"type": "ascenseur", "point": g, "vers_niveau": None, "osm": [_osm_id(row)]})
            continue
        if g.geom_type not in ("LineString", "MultiLineString") or not g.intersects(zone):
            continue
        if g.length > 0 and g.intersection(zone).length / g.length > .6:
            continue  # chemin tracé sur le quai lui-même
        nv = _niveaux(row) - {niveau}
        if ascenseur:
            typ = "ascenseur"
        elif hw == "steps":
            typ = "escalator" if _tag(row, "conveying") else "escalier"
        elif _tag(row, "tunnel") == "yes" or (nv and min(nv) < niveau):
            typ = "souterrain"
        elif _tag(row, "bridge") == "yes" or (nv and max(nv) > niveau):
            typ = "passerelle"
        else:
            typ = "passage"
        vers = (min(nv, key=lambda x: abs(x - niveau)) if nv else niveau)
        pt = g.intersection(zone).representative_point() if not g.intersection(zone).is_empty else g.interpolate(0)
        trouves.append({"type": typ, "point": pt, "vers_niveau": vers, "osm": [_osm_id(row)]})
    # tête = l'extrémité du quai la plus proche des butoirs
    tete = min(bouts, key=lambda b: min((b.distance(t) for t in tetes), default=0)) if tetes else bouts[0]
    longueur = bouts[0].distance(bouts[1]) or 1
    fusion: list[dict] = []
    for a in sorted(trouves, key=lambda a: (a["type"], a["point"].distance(tete))):
        pos = a["point"].distance(tete)
        proche = next((f for f in fusion if f["type"] == a["type"] and abs(f["position_m"] - pos) <= FUSION_ACCES
                       and f["vers_niveau"] == a["vers_niveau"]), None)
        if proche:
            proche["sources"] += [f"OSM {o}" for o in a["osm"] if f"OSM {o}" not in proche["sources"]]
            continue
        fusion.append({"type": a["type"], "position_m": round(pos), "part": round(min(1, pos / longueur), 2),
                       "vers_niveau": a["vers_niveau"], "sources": [f"OSM {o}" for o in a["osm"]]})
    return sorted(fusion, key=lambda f: f["position_m"])


def quais_gare(gid: str, lat: float, lon: float) -> dict:
    """Quais ferroviaires d'une gare (railway=platform / public_transport=platform), en Lambert-93.

    On garde les quais de train (pas métro, tram ni bus) qui touchent l'emprise de la gare (+ 60 m),
    ou à défaut à moins de 350 m. Un quai cartographié à la fois en surface et en trait n'est compté
    qu'une fois (on garde la surface). Pour chacun : référence (voies), longueur, largeur, orientation
    (degrés, 0 = est, sens trigonométrique), centre relatif à la gare (m, x vers l'est, y vers le nord)."""
    f = _features((lat, lon), {"railway": "platform", "public_transport": "platform"}, 500)
    if f.empty:
        return {"nombre": 0, "souterrains": 0, "quais": [], "remarque": "aucun quai dans OSM"}
    f = f[f.geometry.type.isin(["LineString", "Polygon", "MultiPolygon"])]
    for col, val in (("subway", "yes"), ("tram", "yes"), ("bus", "yes"), ("highway", "bus_stop")):
        if col in f.columns:
            f = f[f[col].astype(str) != val]
    if "train" in f.columns and "railway" in f.columns:  # public_transport=platform sans train=yes ni railway
        f = f[(f["train"].astype(str) == "yes") | (f["railway"].astype(str) == "platform")]
    f = f.to_crs(LAMBERT)
    centre = gpd.GeoSeries([Point(lon, lat)], crs="EPSG:4326").to_crs(LAMBERT).iloc[0]
    emprise = emprise_gare(lat, lon)
    zone = emprise.buffer(60) if emprise is not None else centre.buffer(350)
    f = f[f.intersects(zone)]
    surfaces = [g for g in f.geometry if g.geom_type != "LineString"]
    # 1. on écarte les traits qui doublent une surface ; 2. on regroupe les morceaux d'un même quai
    #    (mêmes voies : « 27 » = « Voie 27 », « 25;26 » = « Voie 25 et 26 ») en une seule forme
    groupes: dict = {}
    for (_, row), geom in zip(f.iterrows(), f.geometry):
        if geom.geom_type == "LineString" and any(geom.buffer(3).intersection(s).area > .5 * geom.buffer(3).area
                                                  for s in surfaces):
            continue
        forme = geom.buffer(3) if geom.geom_type == "LineString" else geom
        voies = frozenset(re.findall(r"(?<!\w)(\d+|[A-Z])(?!\w)", _tag(row, "ref", "local_ref", "name")))
        cle = (voies, _niveau(row) < 0) if voies else (row.name, _niveau(row) < 0)
        if cle in groupes:
            groupes[cle] = (groupes[cle][0], groupes[cle][1].union(forme))
        else:
            groupes[cle] = (row, forme)
    objets = _features((lat, lon), TAGS_ACCES, 600).to_crs(LAMBERT)
    quais = []
    for (voies, _), (row, rect) in groupes.items():
        if not isinstance(voies, frozenset) and rect.area < 300:
            continue  # petit morceau sans numéro de voie : fragment (escalier, bout de quai)
        mrr = rect.minimum_rotated_rectangle
        xs, ys = mrr.exterior.coords.xy
        cotes = [((xs[i + 1] - xs[i]), (ys[i + 1] - ys[i])) for i in range(2)]
        l0, l1 = (np.hypot(*c) for c in cotes)
        long_c = cotes[0] if l0 >= l1 else cotes[1]
        angle = float(np.degrees(np.arctan2(long_c[1], long_c[0]))) % 180
        c = rect.centroid
        ref = ";".join(sorted(voies, key=lambda v: (len(v), v))) if isinstance(voies, frozenset) else ""
        niveau = _niveau(row)
        quais.append({"ref": ref, "longueur_m": round(max(l0, l1)),
                      "largeur_m": round(min(l0, l1), 1), "angle": round(angle, 1),
                      "x_m": round(c.x - centre.x), "y_m": round(c.y - centre.y),
                      "niveau": niveau, "souterrain": niveau < 0, "osm_id": _osm_id(row),
                      "acces": acces_quai(rect, niveau, objets)})
    surface = [q for q in quais if not q["souterrain"]]
    # ordre de lecture : perpendiculairement à l'orientation dominante des quais
    if surface:
        ang = np.radians(np.median([q["angle"] for q in surface]))
        surface.sort(key=lambda q: -q["x_m"] * np.sin(ang) + q["y_m"] * np.cos(ang))
    return {"nombre": len(surface), "souterrains": len(quais) - len(surface),
            "quais": surface + [q for q in quais if q["souterrain"]]}


def ecrire_quais() -> None:
    """--quais : télécharge seulement les quais (railway=platform) et écrit gares/data/osm/quais.json.
    Positions des gares lues dans distances.json (sinon positions approximatives de GARES)."""
    try:
        pos = {g: (v["lat"], v["lon"]) for g, v in
               json.loads((SORTIE / "distances.json").read_text("utf-8"))["gares"].items()}
    except (OSError, ValueError, KeyError):
        pos = {g: approx for g, (_, approx) in GARES.items()}
    res = {}
    for gid, (lat, lon) in pos.items():
        print(f"{gid} : quais…", flush=True)
        res[gid] = quais_gare(gid, lat, lon)
        print(f"  {res[gid]['nombre']} quais en surface, {res[gid]['souterrains']} souterrains")
    (SORTIE / "quais.json").write_text(json.dumps(
        {"gares": res, "source": "OpenStreetMap (railway=platform)", "licence": "© contributeurs OpenStreetMap, ODbL",
         "unites": "m ; x vers l'est, y vers le nord, depuis la position de la gare ; angle en degrés"},
        ensure_ascii=False, indent=1), "utf-8")
    print("écrit :", SORTIE / "quais.json")


def entrees_gare(lat: float, lon: float) -> list[dict]:
    """Entrées réelles d'une gare dans OSM : railway=train_station_entrance (nommées ou non), dans l'emprise
    du bâtiment de la gare (+ 25 m). Les portes génériques (entrance=yes de commerces) sont écartées.
    Pour chacune : nom, niveau, position (m, x vers l'est, y vers le nord, depuis la gare), fauteuil, id OSM."""
    f = _features((lat, lon), {"railway": ["train_station_entrance"]}, 450)
    if f.empty:
        return []
    f = f.to_crs(LAMBERT)
    centre = gpd.GeoSeries([Point(lon, lat)], crs="EPSG:4326").to_crs(LAMBERT).iloc[0]
    emprise = emprise_gare(lat, lon)
    res = []
    for (_, row), geom in zip(f.iterrows(), f.geometry):
        if emprise is not None and geom.distance(emprise) > 25:
            continue
        c = geom.centroid
        res.append({"nom": _tag(row, "name", "ref", "description"), "niveau": _tag(row, "level"),
                    "x_m": round(c.x - centre.x), "y_m": round(c.y - centre.y),
                    "fauteuil": _tag(row, "wheelchair"), "osm_id": _osm_id(row)})
    return res


def ecrire_entrees() -> None:
    """--entrees : entrées réelles des gares (train_station_entrance) -> gares/data/osm/entrees.json."""
    pos = {g: (v["lat"], v["lon"]) for g, v in
           json.loads((SORTIE / "distances.json").read_text("utf-8"))["gares"].items()}
    res = {gid: entrees_gare(lat, lon) for gid, (lat, lon) in pos.items()}
    (SORTIE / "entrees.json").write_text(json.dumps(
        {"gares": res, "source": "OpenStreetMap (railway=train_station_entrance)",
         "licence": "© contributeurs OpenStreetMap, ODbL"}, ensure_ascii=False, indent=1), "utf-8")
    for g, l in res.items():
        print(g, len(l), "entrées")


def ecrire_seine_carte() -> None:
    """(Re)génère seine_carte.json à partir de seine.geojson déjà téléchargé : aucun appel réseau."""
    carte = seine_pour_carte(gpd.read_file(SORTIE / "seine.geojson"))
    (SORTIE / "seine_carte.json").write_text(json.dumps(carte, ensure_ascii=False), "utf-8")
    print(f"seine_carte.json : {len(carte['seine'])} points, {len(carte['iles'])} îles")


def main() -> None:
    SORTIE.mkdir(parents=True, exist_ok=True)
    resultats: dict = {"gares": {}, "paires_marche_km": {}}
    pts_gares, pts_sources = [], []

    for gid, (mot, approx) in GARES.items():
        lat, lon, nom = position_gare(mot, approx)
        print(f"\n{gid} : {nom}  ({lat:.5f}, {lon:.5f})")
        g = osm(ox.graph_from_point, (lat, lon), dist=RAYON_QUARTIER + 400, network_type="walk")
        g = ox.project_graph(g, to_crs=LAMBERT)
        resultats["gares"][gid] = {"nom_osm": nom, "lat": round(lat, 6), "lon": round(lon, 6), "sources": {}}
        pts_gares.append({"id": gid, "nom": nom, "geometry": Point(lon, lat)})
        emprise = emprise_gare(lat, lon)
        for typ in SOURCES:
            s = source_la_plus_proche(typ, lat, lon, emprise, EXCLUS.get((gid, typ), []))
            if s is None and typ == "quartier":
                s = entree_principale(gid, lat, lon)
                if s is not None:
                    s["repli"] = f"entrée de la gare côté {REPERE_ENTREE[gid].split(',')[0]}"
            if s is None:
                print(f"  {typ:14s} : rien trouvé -> valeur estimée conservée")
                continue
            s["marche_m"] = distance_marche(g, (s["lat"], s["lon"]), (lat, lon))
            s["longueur_m"], s["regle"] = longueur_retenue(s["vol_oiseau_m"], s["marche_m"])
            resultats["gares"][gid]["sources"][typ] = s
            pts_sources.append({"gare": gid, "type": typ, **{k: v for k, v in s.items() if k not in ("lat", "lon")},
                                "geometry": Point(s["lon"], s["lat"])})
            print(f"  {typ:14s} : {s['nom'] or s['tag']:32s} vol {s['vol_oiseau_m']:4d} m  "
                  f"marche {s['marche_m']} m  -> retenu {s['longueur_m']} m ({s['regle']})"
                  + (f"  [{s['repli']}]" if "repli" in s else ""))

    gpd.GeoDataFrame(pts_gares, crs="EPSG:4326").to_file(SORTIE / "gares.geojson", driver="GeoJSON")
    gpd.GeoDataFrame(pts_sources, crs="EPSG:4326").to_file(SORTIE / "sources.geojson", driver="GeoJSON")

    # distances à pied entre gares : un seul graphe piéton couvrant les 5 gares
    coords = {gid: (v["lat"], v["lon"]) for gid, v in resultats["gares"].items()}
    lats = [c[0] for c in coords.values()]
    lons = [c[1] for c in coords.values()]
    m = 0.006
    print("\nRéseau piéton entre les gares (peut prendre quelques minutes)…")
    gw = osm(ox.graph_from_bbox, (min(lons) - m, min(lats) - m, max(lons) + m, max(lats) + m), network_type="walk")
    gw = ox.project_graph(gw, to_crs=LAMBERT)
    ids = list(coords)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            d = distance_marche(gw, coords[a], coords[b])
            resultats["paires_marche_km"][f"{a}|{b}"] = None if d is None else round(d / 1000, 2)

    # Seine : axe du fleuve + surface en eau, découpés sur Paris
    paris = osm(ox.geocode_to_gdf, "Paris, France")
    axe = osm(ox.features_from_place, "Paris, France", {"waterway": "river"})
    axe = axe[axe["name"].fillna("").str.contains("Seine")]
    axe = axe[axe.geometry.type.isin(["LineString", "MultiLineString"])]
    eau = osm(ox.features_from_place, "Paris, France", {"water": "river"})
    eau = eau[eau.geometry.type.isin(["Polygon", "MultiPolygon"])]
    axe = gpd.clip(axe[["geometry"]], paris).assign(partie="axe")
    eau = gpd.clip(eau[["geometry"]], paris).assign(partie="surface")
    gpd.GeoDataFrame(gpd.pd.concat([axe, eau]), crs="EPSG:4326").to_file(SORTIE / "seine.geojson", driver="GeoJSON")

    ecrire_seine_carte()
    # arrondissements : on garde le contour de gares/data/carte/ (l'appli n'utilise pas celui d'OSM)

    resultats["licence"] = "© contributeurs OpenStreetMap, ODbL"
    (SORTIE / "distances.json").write_text(json.dumps(resultats, indent=2, ensure_ascii=False), "utf-8")
    print("\nPaires (km à pied) :")
    for k, v in resultats["paires_marche_km"].items():
        print(f"  {k:35s} {v}")
    print("\nDonnées OSM écrites dans", SORTIE)


# ---------------------------------------------------------------------------------------------------------
# Fond réaliste (couche visuelle UNIQUEMENT : ne change aucune donnée du graphe)
# ---------------------------------------------------------------------------------------------------------
TOL_CARTE = 8          # m : Douglas-Peucker pour la carte de Paris (rues principales, voies ferrées)
TOL_LOCALE = 3         # m : rues secondaires autour des gares (visibles au zoom)
TOL_PLAN = 1.5         # m : plans de gare (bâtiment, quais, voies, rues)
PARC_MIN_M2 = 15_000   # m² : parcs plus petits ignorés (illisibles sur la carte)
RAYON_RAIL = 2500      # m : voies ferrées qui arrivent dans chaque gare
RAYON_LOCAL = 700      # m : rues secondaires autour de chaque gare
RAYON_PLAN = 450       # m : rues autour du bâtiment, sur le plan de la gare


def _lignes(geoms, tol: float, long_min: float = 0.0) -> list:
    """Lignes simplifiées (Douglas-Peucker, tolérance tol en m), en Lambert-93 ; morceaux trop courts écartés."""
    res = []
    for g in geoms:
        for ligne in getattr(g, "geoms", [g]):
            if ligne.geom_type == "Polygon":
                ligne = ligne.exterior
            if ligne.geom_type not in ("LineString", "LinearRing") or ligne.length < long_min:
                continue
            res.append(ligne.simplify(tol))
    return res


def _polygones(geoms, tol: float, aire_min: float = 0.0) -> list:
    res = []
    for g in geoms:
        for poly in getattr(g, "geoms", [g]):
            if poly.geom_type == "Polygon" and poly.area >= aire_min:
                res.append(poly.exterior.simplify(tol))
    return res


def _en_lonlat(lignes) -> list:
    """Lambert-93 -> [[lon, lat], ...] arrondis à 5 décimales (~1 m)."""
    if not lignes:
        return []
    s = gpd.GeoSeries(lignes, crs=LAMBERT).to_crs("EPSG:4326")
    return [[[round(x, 5), round(y, 5)] for x, y in g.coords] for g in s]


def _en_metres(lignes, centre) -> list:
    """Lambert-93 -> [[x, y], ...] en mètres depuis la gare (x vers l'est, y vers le nord), entiers."""
    return [[[round(x - centre.x), round(y - centre.y)] for x, y in g.coords] for g in lignes]


def ecrire_fond_carte() -> None:
    """--fond-carte : carte de Paris réaliste -> gares/data/osm/carte_fond.json (lon, lat) :
    rues principales (trunk, primary, secondary), rues secondaires autour des gares (pour le zoom),
    voies ferrées (railway=rail, hors voies de service) qui arrivent dans chaque gare, parcs."""
    pos = {g: (v["lat"], v["lon"]) for g, v in
           json.loads((SORTIE / "distances.json").read_text("utf-8"))["gares"].items()}
    print("Rues principales…", flush=True)
    rues = osm(ox.features_from_place, "Paris, France", {"highway": ["motorway", "trunk", "primary", "secondary"]})
    rues = rues[rues.geometry.type.isin(["LineString", "MultiLineString"])].to_crs(LAMBERT)
    print("Parcs…", flush=True)
    parcs = osm(ox.features_from_place, "Paris, France", {"leisure": "park"})
    parcs = parcs[parcs.geometry.type.isin(["Polygon", "MultiPolygon"])].to_crs(LAMBERT)
    locales, rail, vus_l, vus_r = [], [], set(), set()
    for gid, (lat, lon) in pos.items():
        print(f"{gid} : rues locales, voies ferrées…", flush=True)
        f = _features((lat, lon), {"highway": ["tertiary", "residential", "unclassified", "living_street",
                                               "pedestrian"]}, RAYON_LOCAL)
        for (_, row), g in zip(f.iterrows(), f.to_crs(LAMBERT).geometry):
            if row.name not in vus_l and g.geom_type in ("LineString", "MultiLineString"):
                vus_l.add(row.name)
                locales.append(g)
        f = _features((lat, lon), {"railway": "rail"}, RAYON_RAIL)
        if "service" in f.columns:
            f = f[f["service"].isna()]     # voies principales seulement (pas de faisceaux de garage)
        for (_, row), g in zip(f.iterrows(), f.to_crs(LAMBERT).geometry):
            if row.name not in vus_r and g.geom_type in ("LineString", "MultiLineString"):
                vus_r.add(row.name)
                rail.append(g)
    sortie = {"rues": _en_lonlat(_lignes(rues.geometry, TOL_CARTE, 40)),
              "rues_locales": _en_lonlat(_lignes(locales, TOL_LOCALE, 20)),
              "rail": _en_lonlat(_lignes(rail, TOL_CARTE, 40)),
              "parcs": _en_lonlat(_polygones(parcs.geometry, TOL_CARTE, PARC_MIN_M2)),
              "source": "OpenStreetMap (highway, railway=rail, leisure=park)",
              "licence": "© contributeurs OpenStreetMap, ODbL"}
    f = SORTIE / "carte_fond.json"
    f.write_text(json.dumps(sortie, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"carte_fond.json : {f.stat().st_size // 1024} Ko ; " +
          ", ".join(f"{k} {len(v)}" for k, v in sortie.items() if isinstance(v, list)))


def fond_plan(lat: float, lon: float) -> dict:
    """Fond réaliste d'un plan de gare, en mètres depuis la gare : contour du bâtiment, formes réelles des
    quais (railway=platform, de train), voies (railway=rail) près du bâtiment, rues autour."""
    centre = gpd.GeoSeries([Point(lon, lat)], crs="EPSG:4326").to_crs(LAMBERT).iloc[0]
    emprise = emprise_gare(lat, lon)
    zone = emprise.buffer(250) if emprise is not None else centre.buffer(450)
    batiment = _polygones([emprise], TOL_PLAN) if emprise is not None else []
    f = _features((lat, lon), {"railway": "platform", "public_transport": "platform"}, 600)
    quais = []
    if not f.empty:
        f = f[f.geometry.type.isin(["LineString", "Polygon", "MultiPolygon"])]
        for col, val in (("subway", "yes"), ("tram", "yes"), ("bus", "yes"), ("highway", "bus_stop")):
            if col in f.columns:
                f = f[f[col].astype(str) != val]
        f = f.to_crs(LAMBERT)
        f = f[f.intersects(zone)]
        formes = [g.buffer(3) if g.geom_type == "LineString" else g for g in f.geometry]
        quais = _polygones(formes, TOL_PLAN, 40)
    f = _features((lat, lon), {"railway": "rail"}, 900)
    voies = _lignes([g.intersection(zone) for g in f.to_crs(LAMBERT).geometry], TOL_PLAN, 10) if not f.empty else []
    f = _features((lat, lon), {"highway": ["trunk", "primary", "secondary", "tertiary", "residential",
                                           "unclassified", "living_street", "pedestrian"]}, RAYON_PLAN + 100)
    cercle = centre.buffer(RAYON_PLAN)
    rues = _lignes([g.intersection(cercle) for g in f.to_crs(LAMBERT).geometry], TOL_PLAN, 10) if not f.empty else []
    return {"batiment": _en_metres(batiment, centre), "quais": _en_metres(quais, centre),
            "voies": _en_metres(voies, centre), "rues": _en_metres(rues, centre)}


def ecrire_plans() -> None:
    """--plans : fond réaliste de chaque plan de gare -> gares/data/osm/plans_fond.json (mètres)."""
    pos = {g: (v["lat"], v["lon"]) for g, v in
           json.loads((SORTIE / "distances.json").read_text("utf-8"))["gares"].items()}
    f = SORTIE / "plans_fond.json"
    try:   # reprise : les gares déjà extraites sont gardées (le réseau peut couper en route)
        res = json.loads(f.read_text("utf-8"))["gares"]
    except (OSError, ValueError, KeyError):
        res = {}
    for gid, (lat, lon) in pos.items():
        refaire = gid in sys.argv[sys.argv.index("--refaire") + 1:] if "--refaire" in sys.argv else False
        if gid in res and "--tout" not in sys.argv and not refaire:   # --refaire GARE_X : la ré-extraire
            print(gid, "déjà extraite")
            continue
        print(gid, "…", flush=True)
        extrait = fond_plan(lat, lon)
        print("   " + ", ".join(f"{k} {len(v)}" for k, v in extrait.items()))
        try:
            attendus = json.loads((SORTIE / "quais.json").read_text("utf-8"))["gares"][gid]["nombre"]
        except (OSError, ValueError, KeyError):
            attendus = 0
        if attendus and not extrait["quais"]:   # réponse incomplète (réseau) : on ne garde pas ce fond
            print(f"   [réseau] aucun quai reçu alors qu'OSM en compte {attendus} : gare non enregistrée")
            res.pop(gid, None)
            continue
        res[gid] = extrait
        f.write_text(json.dumps({"gares": res, "source": "OpenStreetMap (building=train_station, railway=platform, "
                                 "railway=rail, highway)", "licence": "© contributeurs OpenStreetMap, ODbL"},
                                ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"plans_fond.json : {f.stat().st_size // 1024} Ko")


if __name__ == "__main__":
    import sys
    if "--seine-seule" in sys.argv:   # sans internet : recalcule seulement le tracé pour la carte
        ecrire_seine_carte()
    elif "--quais" in sys.argv:       # avec internet : seulement les quais (railway=platform)
        ecrire_quais()
    elif "--entrees" in sys.argv:     # avec internet : seulement les entrées des gares
        ecrire_entrees()
    elif "--fond-carte" in sys.argv:  # avec internet : fond réaliste de la carte de Paris (couche visuelle)
        ecrire_fond_carte()
    elif "--plans" in sys.argv:       # avec internet : fond réaliste des plans de gare (couche visuelle)
        ecrire_plans()
    else:
        main()
