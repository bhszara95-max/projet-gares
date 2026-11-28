"""Graphe des propriétés (section 4).

G_P = (C, E_P) non orienté : {c1, c2} ∈ E_P  ⇔  c1 ≠ c2 et un même propriétaire possède c1 et c2.
G⃗_P orienté : c1 → c2 si un propriétaire détenant la majorité (> 50 %) de c1 possède une part de c2.
Tous les algorithmes sont codés à la main (networkx n'est utilisé que dans les tests).
"""
from __future__ import annotations

import json
from collections import defaultdict
from itertools import combinations
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

Relation = dict[str, dict[str, float]]  # propriétaire -> {centre: pourcentage}


def charger_relation(chemin: Path | None = None) -> tuple[Relation, dict[str, str]]:
    d = json.loads((chemin or DATA / "proprietaires.json").read_text("utf-8"))
    rel = {p["id"]: {x["centre"]: x["pourcentage"] for x in p["parts"]} for p in d["proprietaires"]}
    return rel, {p["id"]: p["nom"] for p in d["proprietaires"]}


def graphe_proprietes(rel: Relation, centres: list[str]) -> dict[str, set[str]]:
    """Liste d'adjacence de G_P. Chaque portefeuille de taille k ajoute une clique K_k."""
    adj: dict[str, set[str]] = {c: set() for c in centres}
    for parts in rel.values():
        for c1, c2 in combinations(sorted(parts), 2):
            adj[c1].add(c2)
            adj[c2].add(c1)
    return adj


def borne_aretes(rel: Relation) -> int:
    """|E_P| ≤ Σ_p C(k_p, 2) où k_p est la taille du portefeuille de p (les cliques peuvent se chevaucher)."""
    return sum(len(p) * (len(p) - 1) // 2 for p in rel.values())


def nb_aretes(adj: dict[str, set[str]]) -> int:
    return sum(len(v) for v in adj.values()) // 2


def composantes_connexes(adj: dict[str, set[str]]) -> list[set[str]]:
    """Parcours en largeur. O(n + m)."""
    vus, comps = set(), []
    for s in adj:
        if s in vus:
            continue
        comp, pile = {s}, [s]
        vus.add(s)
        while pile:
            u = pile.pop()
            for v in adj[u]:
                if v not in vus:
                    vus.add(v)
                    comp.add(v)
                    pile.append(v)
        comps.append(comp)
    return comps


def est_clique(adj: dict[str, set[str]], sommets: list[str]) -> bool:
    return all(b in adj[a] for a, b in combinations(sommets, 2))


def points_articulation(adj: dict[str, set[str]]) -> set[str]:
    """Algorithme de Tarjan (DFS, valeurs low). O(n + m).
    v est une articulation si (v racine avec ≥ 2 enfants) ou (∃ enfant w : low[w] ≥ num[v])."""
    num, low, res, compteur = {}, {}, set(), [0]

    def dfs(u: str, parent: str | None) -> None:
        compteur[0] += 1
        num[u] = low[u] = compteur[0]
        enfants = 0
        for w in sorted(adj[u]):
            if w not in num:
                enfants += 1
                dfs(w, u)
                low[u] = min(low[u], low[w])
                if parent is not None and low[w] >= num[u]:
                    res.add(u)
            elif w != parent:
                low[u] = min(low[u], num[w])
        if parent is None and enfants >= 2:
            res.add(u)

    for s in sorted(adj):
        if s not in num:
            dfs(s, None)
    return res


def proprietaires_articulation(rel: Relation, centres: list[str]) -> set[str]:
    """Propriétaires dont la disparition augmente le nombre de composantes connexes de G_P."""
    base = len(composantes_connexes(graphe_proprietes(rel, centres)))
    return {p for p in rel
            if len(composantes_connexes(graphe_proprietes({q: r for q, r in rel.items() if q != p}, centres))) > base}


def graphe_controle(rel: Relation, centres: list[str]) -> dict[str, set[str]]:
    """G⃗_P : c1 → c2 si le propriétaire majoritaire de c1 possède aussi une part de c2."""
    succ: dict[str, set[str]] = {c: set() for c in centres}
    for parts in rel.values():
        for c1, pct in parts.items():
            if pct > 50:
                succ[c1] |= {c2 for c2 in parts if c2 != c1}
    return succ


def cfc_tarjan(succ: dict[str, set[str]]) -> list[set[str]]:
    """Composantes fortement connexes (Tarjan). O(n + m)."""
    index, low, pile, sur_pile, res, compteur = {}, {}, [], set(), [], [0]

    def visiter(v: str) -> None:
        index[v] = low[v] = compteur[0]
        compteur[0] += 1
        pile.append(v)
        sur_pile.add(v)
        for w in sorted(succ[v]):
            if w not in index:
                visiter(w)
                low[v] = min(low[v], low[w])
            elif w in sur_pile:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = set()
            while True:
                w = pile.pop()
                sur_pile.discard(w)
                comp.add(w)
                if w == v:
                    break
            res.append(comp)

    for v in sorted(succ):
        if v not in index:
            visiter(v)
    return res


def graphe_reduit(succ: dict[str, set[str]]) -> tuple[list[set[str]], dict[int, set[int]]]:
    """Graphe quotient par les CFC : un sommet par composante, arc i → j s'il existe un arc entre elles."""
    comps = cfc_tarjan(succ)
    ou = {v: i for i, c in enumerate(comps) for v in c}
    red: dict[int, set[int]] = {i: set() for i in range(len(comps))}
    for u, vs in succ.items():
        for v in vs:
            if ou[u] != ou[v]:
                red[ou[u]].add(ou[v])
    return comps, red


def tri_topologique(succ: dict) -> list | None:
    """Algorithme de Kahn. Renvoie un ordre topologique, ou None si le graphe a un cycle. O(n + m)."""
    deg = defaultdict(int)
    for u in succ:
        for v in succ[u]:
            deg[v] += 1
    file = [u for u in succ if deg[u] == 0]
    ordre = []
    while file:
        u = file.pop()
        ordre.append(u)
        for v in succ[u]:
            deg[v] -= 1
            if deg[v] == 0:
                file.append(v)
    return ordre if len(ordre) == len(succ) else None


def sources_puits(succ: dict) -> tuple[set, set]:
    entrants = {v for vs in succ.values() for v in vs}
    sources = {u for u in succ if u not in entrants and succ[u]}
    puits = {u for u in succ if not succ[u] and u in entrants}
    return sources, puits


def analyse(rel: Relation, centres: list[str]) -> dict:
    adj = graphe_proprietes(rel, centres)
    succ = graphe_controle(rel, centres)
    comps, red = graphe_reduit(succ)
    s, p = sources_puits(red)
    return {
        "aretes": sorted(tuple(sorted(e)) for e in {frozenset((a, b)) for a in adj for b in adj[a]}),
        "connexe": len(composantes_connexes(adj)) == 1,
        "composantes": composantes_connexes(adj),
        "nb_aretes": nb_aretes(adj), "borne": borne_aretes(rel),
        "cliques_portefeuilles": {pid: sorted(parts) for pid, parts in rel.items() if len(parts) >= 2},
        "articulations": points_articulation(adj),
        "proprietaires_articulation": proprietaires_articulation(rel, centres),
        "controle": succ, "cfc": comps, "reduit": red,
        "reduit_acyclique": tri_topologique(red) is not None,
        "reduit_sources": [comps[i] for i in s], "reduit_puits": [comps[i] for i in p],
        "isoles": [comps[i] for i in red if not red[i] and all(i not in v for v in red.values())],
    }
