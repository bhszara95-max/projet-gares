"""Positions réelles des zones de chaque gare, pour dessiner le graphe PAR-DESSUS le fond OpenStreetMap.

Couche visuelle UNIQUEMENT : ce script ne change aucune donnée du graphe (zones, couloirs, longueurs,
capacités). Il lit les graphes internes, quais.json, entrees.json et plans_fond.json, et écrit
gares/data/osm/positions.json :
    {gare: {zone: {"x": m, "y": m, "source": ..., (quais) "angle", "longueur", "largeur"}}}
en mètres depuis la gare (x vers l'est, y vers le nord), comme les autres fichiers OSM.

Règles (de la plus sûre à la moins sûre) :
- quai : le quai OSM de même identifiant (centre, orientation, longueur, largeur) ;
- sortie ajoutée : la moyenne de ses portes OSM (identifiants cités dans sa source) ;
- sortie d'origine : la moyenne des portes OSM que le générateur lui associe (DEJA_MODELE) ;
- hall relié à des têtes de quai : un peu au-delà des têtes de ses quais (estimée) ;
- hall relié aux quais par des accès le long des voies : au milieu de ces accès (estimée) ;
- autre zone (mezzanine, couloir, commerce, WC, sortie sans porte) : près de ses voisines (estimée) ;
- toute position estimée est ramenée à l'intérieur du contour du bâtiment (hypothèse, notée « estimée »).
Usage : python scripts/positions_reelles.py   (sans internet ; à relancer après extraire_osm.py ou
generer_donnees.py). Affiche aussi le tableau « longueur du modèle / distance réelle » des couloirs.
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from gares.core.graphe import charger_gare  # noqa: E402

OSM = RACINE / "gares" / "data" / "osm"
GARES = ["GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"]
AU_DELA_TETE = 22      # m : un hall est posé un peu au-delà des têtes de ses quais
ECART_VOISIN = 28      # m : un commerce, un WC ou une sortie sans porte, autour de sa zone


def _generateur():
    spec = importlib.util.spec_from_file_location("gen", RACINE / "scripts" / "generer_donnees.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    return gen


def dans_polygone(p, poly) -> bool:
    """Point dans un polygone (règle du rayon, O(k))."""
    x, y = p
    dedans = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            dedans = not dedans
    return dedans


def ramener_dedans(p, polys, centre) -> tuple[float, float]:
    """Ramène un point estimé à l'intérieur du bâtiment (vers son centre), s'il en est sorti."""
    if not polys or any(dans_polygone(p, poly) for poly in polys):
        return p
    for k in range(1, 21):
        t = k / 20
        q = (p[0] + (centre[0] - p[0]) * t, p[1] + (centre[1] - p[1]) * t)
        if any(dans_polygone(q, poly) for poly in polys):
            return q
    return p


def positions_gare(gid: str, quais_osm: dict, entrees: list, fond: dict, deja: dict) -> dict:
    g = charger_gare(gid)
    par_id = {q["osm_id"]: q for q in quais_osm}
    portes = {e["osm_id"]: e for e in entrees}
    polys = [[tuple(p) for p in poly] for poly in fond.get("batiment", [])]
    pts = [p for poly in polys for p in poly]
    centre = (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)) if pts else (0.0, 0.0)
    res: dict = {}
    # 1. quais : leur quai OSM
    for v, n in g.noeuds.items():
        if n.type == "quai":
            q = par_id.get(str(n.extra.get("source", "")).replace("OSM ", "", 1))
            if q:
                res[v] = {"x": q["x_m"], "y": q["y_m"], "angle": q["angle"], "longueur": q["longueur_m"],
                          "largeur": q["largeur_m"], "source": f"OSM {q['osm_id']}"}
    # 2. sorties ajoutées : leurs portes OSM ; sorties d'origine : portes associées par le générateur
    for v, n in g.noeuds.items():
        if n.type != "sortie":
            continue
        ids = [s_[4:] for s_ in str(n.extra.get("source", "")).split("; ") if s_.startswith("OSM ")]
        trouvees = [portes[i] for i in ids if i in portes]
        if not trouvees:
            suffixe = v.split("_", 1)[1]
            noms = [nom for nom, cible in deja.items() if nom and cible.split()[0] == suffixe]
            trouvees = [e for e in entrees if e["nom"] in noms]
        if trouvees:
            res[v] = {"x": sum(e["x_m"] for e in trouvees) / len(trouvees),
                      "y": sum(e["y_m"] for e in trouvees) / len(trouvees),
                      "source": "OSM " + ", ".join(e["osm_id"] for e in trouvees[:3]) +
                                (" …" if len(trouvees) > 3 else "")}

    def bouts(v):
        q = res[v]
        a = math.radians(q["angle"])
        dx, dy = math.cos(a) * q["longueur"] / 2, math.sin(a) * q["longueur"] / 2
        return (q["x"] + dx, q["y"] + dy), (q["x"] - dx, q["y"] - dy)
    # 3. halls reliés à des têtes de quai : au-delà des têtes (l'extrémité du quai la plus proche des sorties
    #    du hall, ou à défaut du centre de la gare)
    for v, n in g.noeuds.items():
        if n.type != "carrefour" or v in res:
            continue
        tetes = []
        sorties = [res[w] for w in g.voisinage(v) if w in res and g.noeuds[w].type == "sortie"]
        repere = ((sum(s_["x"] for s_ in sorties) / len(sorties), sum(s_["y"] for s_ in sorties) / len(sorties))
                  if sorties else centre)
        for a in g.aretes:
            q = a.source if a.cible == v else a.cible if a.source == v else None
            if q in res and g.noeuds[q].type == "quai" and any(x.get("type") == "tete" for x in a.extra.get("acces", [])):
                b1, b2 = bouts(q)
                tetes.append(min((b1, b2), key=lambda b: math.dist(b, repere)))
        if tetes:
            tx, ty = sum(x for x, _ in tetes) / len(tetes), sum(y for _, y in tetes) / len(tetes)
            d = math.dist((tx, ty), repere) or 1
            p = (tx + (repere[0] - tx) / d * AU_DELA_TETE, ty + (repere[1] - ty) / d * AU_DELA_TETE)
            res[v] = {"x": p[0], "y": p[1], "source": "estimée (au-delà des têtes de ses quais)"}
    # 3 bis. halls et mezzanines reliés aux quais par des accès le long des voies (passerelles, escaliers) : au
    #        milieu de ces points d'accès réels (ex. le hall Pasteur de Montparnasse, en travers des voies)
    for v, n in g.noeuds.items():
        if n.type != "carrefour" or v in res:
            continue
        points = []
        for a in g.aretes:
            q = a.source if a.cible == v else a.cible if a.source == v else None
            if q in res and g.noeuds[q].type == "quai" and a.extra.get("acces"):
                points.append(point_acces(g, res, q, a))
        if len(points) >= 2:
            res[v] = {"x": sum(x for x, _ in points) / len(points), "y": sum(y for _, y in points) / len(points),
                      "source": "estimée (au milieu de ses accès sur les quais)"}
    # 4. le reste : près de ses voisines (plusieurs passes), dans le bâtiment
    for passe in range(6):
        for k, (v, n) in enumerate(g.noeuds.items()):
            if v in res:
                continue
            voisins = [res[w] for w in g.voisinage(v) if w in res]
            if not voisins:
                continue
            mx, my = sum(p["x"] for p in voisins) / len(voisins), sum(p["y"] for p in voisins) / len(voisins)
            if len(voisins) == 1 or n.type in ("magasin", "sanitaire", "sortie"):
                ang = (k * 2.39996 + passe) % (2 * math.pi)   # angle d'or : voisins répartis, déterministe
                mx, my = mx + ECART_VOISIN * math.cos(ang), my + ECART_VOISIN * math.sin(ang)
            res[v] = {"x": mx, "y": my, "source": "estimée (près de ses zones voisines)"}
    for v, p in res.items():
        if p["source"].startswith("estimée"):
            p["x"], p["y"] = ramener_dedans((p["x"], p["y"]), polys, centre)
        p["x"], p["y"] = round(p["x"], 1), round(p["y"], 1)
    return res


def point_acces(g, pos: dict, quai: str, arete) -> tuple[float, float]:
    """Point réel où un couloir touche un quai : la tête (l'extrémité la plus proche de la zone où mène son
    accès de tête) puis, le long du quai, la position de ses accès (0 = tête, comme sur le dessin)."""
    q = pos[quai]
    a = math.radians(q["angle"])
    dx, dy = math.cos(a) * q["longueur"] / 2, math.sin(a) * q["longueur"] / 2
    b1, b2 = (q["x"] + dx, q["y"] + dy), (q["x"] - dx, q["y"] - dy)
    tetes = [x.cible if x.source == quai else x.source for x in g.aretes if quai in (x.source, x.cible)
             and any(t.get("type") == "tete" for t in x.extra.get("acces", []))]
    tete = (min((b1, b2), key=lambda b: math.dist(b, (pos[tetes[0]]["x"], pos[tetes[0]]["y"]))) if tetes else b1)
    queue = b2 if tete == b1 else b1
    acces = arete.extra.get("acces") or []
    part = sum(x.get("part", .5) for x in acces) / len(acces) if acces else .5
    return tete[0] + (queue[0] - tete[0]) * part, tete[1] + (queue[1] - tete[1]) * part


def comparer(gid: str, pos: dict) -> list:
    """Longueur de chaque couloir dans le modèle et distance entre ses deux bouts réels (sur un quai : son
    point d'accès). « fiable » : les deux bouts viennent d'OSM (aucune position estimée)."""
    g = charger_gare(gid)
    lignes = []
    for a in g.aretes:
        if a.source in pos and a.cible in pos:
            bouts = []
            for v in (a.source, a.cible):
                if g.noeuds[v].type == "quai" and "angle" in pos[v]:
                    bouts.append(point_acces(g, pos, v, a))
                else:
                    bouts.append((pos[v]["x"], pos[v]["y"]))
            reel = math.dist(*bouts)
            fiable = not (pos[a.source]["source"].startswith("estimée") or pos[a.cible]["source"].startswith("estimée"))
            lignes.append((g.noeuds[a.source].nom, g.noeuds[a.cible].nom, a.longueur, reel, fiable))
    return lignes


def tableau(res: dict) -> None:
    print("\n| Gare | Couloirs | très différents (× 2 ou ÷ 2) | dont entre deux positions OSM | rapport médian réel / modèle |")
    print("|---|---|---|---|---|")
    details = []
    for gid in GARES:
        c = comparer(gid, res[gid])
        ecarts = [x for x in c if x[2] and (x[3] / x[2] > 2 or x[3] / x[2] < .5) and x[3] > 30]
        rapports = sorted(x[3] / x[2] for x in c if x[2])
        print(f"| {gid[5:]} | {len(c)} | {len(ecarts)} | {sum(1 for x in ecarts if x[4])} | "
              f"× {rapports[len(rapports) // 2]:.1f} |")
        details += [(gid, *x) for x in ecarts if x[4]]
    print("\nTrès différents entre deux positions OSM (les plus sûrs) :")
    print("| Gare | Couloir | Modèle | Réel | Rapport |")
    print("|---|---|---|---|---|")
    for gid, a, b, lm, lr, _ in details:
        print(f"| {gid[5:]} | {a} ↔ {b} | {lm:.0f} m | {lr:.0f} m | × {lr / lm:.1f} |")


def main() -> None:
    gen = _generateur()
    quais = json.loads((OSM / "quais.json").read_text("utf-8"))["gares"]
    entrees = json.loads((OSM / "entrees.json").read_text("utf-8"))["gares"]
    fonds = json.loads((OSM / "plans_fond.json").read_text("utf-8"))["gares"]
    res = {gid: positions_gare(gid, quais[gid]["quais"], entrees.get(gid, []), fonds.get(gid, {}),
                               gen.DEJA_MODELE.get(gid, {})) for gid in GARES}
    (OSM / "positions.json").write_text(json.dumps(
        {"gares": res, "source": "quais et portes OpenStreetMap ; halls et autres zones : positions estimées",
         "licence": "© contributeurs OpenStreetMap, ODbL"}, ensure_ascii=False, separators=(",", ":")), "utf-8")
    for gid in GARES:
        n_osm = sum(1 for p in res[gid].values() if p["source"].startswith("OSM"))
        print(f"{gid}: {len(res[gid])} zones placées ({n_osm} d'après OSM, {len(res[gid]) - n_osm} estimées)")
    if "--comparer" in sys.argv:
        tableau(res)

if __name__ == "__main__":
    main()
