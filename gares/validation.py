"""Chargement et validation des fichiers JSON du projet (rendu intermédiaire)."""
from __future__ import annotations

import json
from collections import deque
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"

TYPES_NOEUD = {"magasin", "sanitaire", "carrefour", "sortie", "quai"}  # "quai" = extension justifiée
STATUTS_NOEUD = {"libre", "enfumé", "bloqué", "sortie"}
STATUTS_ARETE = {"libre", "enfumé", "bloqué"}
CLES_NOEUD = {"id", "type", "capacite_max", "occupation", "capteur_fumee", "niveau_fumee", "statut"}
CLES_ARETE = {"source", "cible", "capacite_max", "longueur", "statut", "sens", "pmr"}
TYPES_SOURCE = {"parking", "quartier", "gare_RER", "gare_routiere"}


def charger(nom: str) -> dict:
    return json.loads((DATA / nom).read_text("utf-8"))


def charger_macro() -> dict:
    return charger("gares_paris.json")


def charger_internes() -> dict[str, dict]:
    macro = charger_macro()
    return {g["id"]: charger(g["fichier_graphe_interne"]) for g in macro["gares"]}


def adjacence(graphe: dict, pmr_seulement: bool = False) -> dict[str, list[str]]:
    """Liste d'adjacence orientée (respecte le champ `sens`)."""
    adj = {n["id"]: [] for n in graphe["noeuds"]}
    for a in graphe["aretes"]:
        if pmr_seulement and not a["pmr"]:
            continue
        adj[a["source"]].append(a["cible"])
        if a["sens"] == "bidirectionnel":
            adj[a["cible"]].append(a["source"])
    return adj


def atteignables(adj: dict[str, list[str]], depart: set[str]) -> set[str]:
    vus, file = set(depart), deque(depart)
    while file:
        u = file.popleft()
        for v in adj[u]:
            if v not in vus:
                vus.add(v)
                file.append(v)
    return vus


def peut_sortir(graphe: dict, pmr_seulement: bool = False) -> dict[str, bool]:
    """Pour chaque nœud : existe-t-il un chemin vers une sortie ? (BFS sur le graphe inversé)."""
    inverse: dict[str, list[str]] = {n["id"]: [] for n in graphe["noeuds"]}
    for u, voisins in adjacence(graphe, pmr_seulement).items():
        for v in voisins:
            inverse[v].append(u)
    sorties = {n["id"] for n in graphe["noeuds"] if n["type"] == "sortie"}
    ok = atteignables(inverse, sorties)
    return {n["id"]: n["id"] in ok for n in graphe["noeuds"]}


def erreurs_graphe_interne(g: dict) -> list[str]:
    err = []
    ids = [n["id"] for n in g["noeuds"]]
    if len(ids) != len(set(ids)):
        err.append("IDs de nœuds en double")
    for n in g["noeuds"]:
        if missing := CLES_NOEUD - n.keys():
            err.append(f"{n.get('id')} : clés manquantes {missing}")
        if n["type"] not in TYPES_NOEUD:
            err.append(f"{n['id']} : type inconnu {n['type']}")
        if n["statut"] not in STATUTS_NOEUD:
            err.append(f"{n['id']} : statut inconnu {n['statut']}")
        if not 0 <= n["occupation"] <= n["capacite_max"]:
            err.append(f"{n['id']} : occupation hors [0, capacite_max]")
        if not 0 <= n["niveau_fumee"] <= 100:
            err.append(f"{n['id']} : niveau_fumee hors [0, 100]")
        if (n["type"] == "sortie") != (n["statut"] == "sortie"):
            err.append(f"{n['id']} : type et statut 'sortie' incohérents")
    paires = set()
    for a in g["aretes"]:
        if missing := CLES_ARETE - a.keys():
            err.append(f"{a['source']}-{a['cible']} : clés manquantes {missing}")
        for extr in (a["source"], a["cible"]):
            if extr not in ids:
                err.append(f"arête vers un nœud inexistant : {extr}")
        if a["statut"] not in STATUTS_ARETE:
            err.append(f"{a['source']}-{a['cible']} : statut inconnu")
        if a["sens"] not in {"bidirectionnel", "unique"}:
            err.append(f"{a['source']}-{a['cible']} : sens inconnu")
        if a["capacite_max"] <= 0 or a["longueur"] <= 0:
            err.append(f"{a['source']}-{a['cible']} : capacité ou longueur non positive")
        paire = frozenset((a["source"], a["cible"]))
        if paire in paires:
            err.append(f"arête en double : {a['source']}-{a['cible']}")
        paires.add(paire)
    if not err:
        bloques = [v for v, ok in peut_sortir(g).items() if not ok]
        if bloques:
            err.append(f"nœuds sans chemin vers une sortie : {bloques}")
    return err


def erreurs_macro(macro: dict, internes: dict[str, dict]) -> list[str]:
    err = []
    sources = {s["id"]: s for s in macro["noeuds_sources"]}
    gares = {g["id"]: g for g in macro["gares"]}
    ids = list(sources) + list(gares)
    if len(ids) != len(set(ids)):
        err.append("IDs en double dans le macro-graphe")
    for s in sources.values():
        if s["type"] not in TYPES_SOURCE:
            err.append(f"{s['id']} : type de source inconnu")
        if not isinstance(s["flux_generation"], (int, float)) or s["flux_generation"] <= 0:
            err.append(f"{s['id']} : flux_generation invalide")
        if s["gare"] not in gares:
            err.append(f"{s['id']} : gare de rattachement inconnue")
    for gid in gares:
        types = {s["type"] for s in sources.values() if s["gare"] == gid}
        if types != TYPES_SOURCE:
            err.append(f"{gid} : sources manquantes {TYPES_SOURCE - types}")
    for c in macro["connexions"]:
        for extr in (c["source"], c["cible"]):
            if extr not in ids:
                err.append(f"connexion vers un nœud inexistant : {extr}")
        for cle in ("capacite_max", "longueur", "accessibilite_pmr"):
            if cle not in c:
                err.append(f"{c['source']}-{c['cible']} : '{cle}' manquant")
    # cohérence macro <-> interne : chaque source a une sortie qui y mène
    for gid, g in internes.items():
        cibles = {n.get("connecte_a") for n in g["noeuds"] if n["type"] == "sortie"}
        for s in sources.values():
            if s["gare"] == gid and s["id"] not in cibles:
                err.append(f"{gid} : aucune sortie reliée à {s['id']}")
        for c in cibles - {None}:
            if c not in ids:
                err.append(f"{gid} : sortie reliée à un ID inconnu {c}")
    # connexité (non orientée) du macro-graphe
    adj = {i: [] for i in ids}
    for c in macro["connexions"]:
        if c["source"] in adj and c["cible"] in adj:
            adj[c["source"]].append(c["cible"])
            adj[c["cible"]].append(c["source"])
    if ids and atteignables(adj, {ids[0]}) != set(ids):
        err.append("le macro-graphe n'est pas connexe")
    return err


def erreurs_proprietaires(prop: dict, gares: set[str]) -> list[str]:
    err, total = [], {g: 0 for g in gares}
    for p in prop["proprietaires"]:
        for part in p["parts"]:
            if part["centre"] not in gares:
                err.append(f"{p['id']} : centre inconnu {part['centre']}")
            else:
                total[part["centre"]] += part["pourcentage"]
    err += [f"{g} : parts totales = {t} % (≠ 100 %)" for g, t in total.items() if t != 100]
    return err
