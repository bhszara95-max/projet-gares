# Itinéraires optimaux (section 1, question 2) et chemins d'évacuation (section 3).
from __future__ import annotations

import heapq
from typing import Callable

from .graphe import INFINI, Arete, Graphe

BETA = 4.0          # pénalité d'encombrement dans les gares (graphes micro)
BETA_MACRO = 20.0   # pénalité d'encombrement sur la carte (itinéraires entre gares)
PENALITE_ENFUME = 3.0
PENALITE_ASCENSEUR = 8.0  # une personne valide préfère l'escalier : l'ascenseur reste aux PMR
CRITERES = ("court", "fluide", "pmr")
DEBIT_ESCALIER = 55        # voyageurs / (m · min) dans un escalier
LARGEUR_ACCES_ASCENSEUR = 1.0   # largeur comptée pour un accès ascenseur dans un couloir de quai


def _types_acces(a: Arete) -> list[str]:
    return [acc.get("type") for acc in a.extra.get("acces", [])]


def capacite_evacuation(a: Arete) -> float:
    # Capacité d'un couloir pendant une évacuation incendie (voyageurs / min).
    if a.type_passage == "ascenseur":
        return 0.0
    largeur_asc = LARGEUR_ACCES_ASCENSEUR * _types_acces(a).count("ascenseur")
    cap = a.capacite_max
    if a.largeur:
        utile = max(0.0, a.largeur - largeur_asc)
        if a.type_passage == "escalator":
            cap = min(cap, DEBIT_ESCALIER * utile)
        elif largeur_asc:
            cap = cap * utile / a.largeur
    return cap


def pmr_evacuation(a: Arete) -> bool:
    # Praticable en fauteuil pendant une évacuation : accessible, et pas grâce à un ascenseur seulement.
    if not a.pmr or a.type_passage == "ascenseur":
        return False
    types = _types_acces(a)
    return not types or "tete" in types or "ascenseur" not in types


def cout(critere: str, g: Graphe, a: Arete, v: str, poids: str = "longueur",
         statut_noeud: Callable[[str], str] | None = None, statut_arete: Callable[[Arete], str] | None = None,
         evacuation: bool = False, taux_noeud: Callable[[str], float] | None = None,
         taux_arete: Callable[[Arete], float] | None = None, beta: float = BETA) -> float:
    # Coût de traversée de l'arête a pour arriver en v.
    n = g.noeuds[v]
    sn = statut_noeud(v) if statut_noeud else n.statut
    sa = statut_arete(a) if statut_arete else a.statut
    if sa == "bloqué" or sn == "bloqué":
        return INFINI
    if evacuation and capacite_evacuation(a) <= 0:
        return INFINI
    base = a.temps_traversee if poids == "temps" and a.temps_traversee else a.longueur
    if critere == "pmr" and not (pmr_evacuation(a) if evacuation else a.pmr):
        return INFINI
    if critere != "pmr" and a.type_passage == "ascenseur":
        base *= PENALITE_ASCENSEUR
    if critere == "fluide":
        ta = taux_arete(a) if taux_arete else a.taux
        tn = taux_noeud(v) if taux_noeud else n.taux
        base *= 1 + beta * ta ** 2 + beta * tn ** 2
    if sa == "enfumé" or sn == "enfumé":
        base *= PENALITE_ENFUME
    return base


def dijkstra(g: Graphe, depart: str | list[str], w: Callable[[Arete, str, str], float],
             inverse: bool = False) -> tuple[dict[str, float], dict[str, str | None]]:
    # Distances et prédécesseurs depuis `depart` (un nœud ou une liste de nœuds).
    departs = [depart] if isinstance(depart, str) else list(depart)
    dist = {v: INFINI for v in g.noeuds}
    pred: dict[str, str | None] = {v: None for v in g.noeuds}
    tas = []
    for s in departs:
        dist[s] = 0.0
        heapq.heappush(tas, (0.0, s))
    adj = _transpose(g) if inverse else {v: g.voisins(v) for v in g.noeuds}
    while tas:
        d, u = heapq.heappop(tas)
        if d > dist[u]:
            continue  # entrée périmée du tas
        for v, a in adj[u]:
            c = w(a, v, u) if inverse else w(a, u, v)
            if c == INFINI:
                continue
            nd = d + c
            if nd < dist[v]:
                dist[v], pred[v] = nd, u
                heapq.heappush(tas, (nd, v))
    return dist, pred


def _transpose(g: Graphe) -> dict[str, list[tuple[str, Arete]]]:
    t: dict[str, list[tuple[str, Arete]]] = {v: [] for v in g.noeuds}
    for u in g.noeuds:
        for v, a in g.voisins(u):
            t[v].append((u, a))
    return t


def reconstruire(pred: dict[str, str | None], cible: str) -> list[str]:
    chemin, v = [], cible
    while v is not None:
        chemin.append(v)
        v = pred[v]
    return chemin[::-1]


def itineraire(g: Graphe, depart: str, arrivee: str, critere: str = "court",
               poids: str = "longueur", beta: float = BETA,
               taux_noeud: Callable[[str], float] | None = None,
               taux_arete: Callable[[Arete], float] | None = None) -> tuple[list[str], float]:
    # Itinéraire optimal selon un critère. Renvoie (chemin, coût) ; chemin vide si impossible.
    # taux_noeud / taux_arete : une occupation autre que l'actuelle (barre de temps de la page Itinéraires).
    if critere not in CRITERES:
        raise ValueError(f"critère inconnu : {critere}")
    dist, pred = dijkstra(g, depart, lambda a, u, v: cout(critere, g, a, v, poids, beta=beta,
                                                         taux_noeud=taux_noeud, taux_arete=taux_arete))
    if dist[arrivee] == INFINI:
        return [], INFINI
    return reconstruire(pred, arrivee), dist[arrivee]


def longueur_chemin(g: Graphe, chemin: list[str]) -> float:
    return sum(g.arete(u, v).longueur for u, v in zip(chemin, chemin[1:]))


TOLERANCE_DETOUR = 0.5   # évacuation : un couloir est pris s'il ne rallonge pas l'itinéraire de plus de 50 %


def _poids(g: Graphe, critere: str, etat_connu, etat_arete, evacuation: bool, taux_noeud, taux_arete):
    def w(a: Arete, u: str, v: str) -> float:
        if etat_connu is not None and etat_connu(u) == "bloqué":
            return INFINI
        return cout(critere, g, a, v, statut_noeud=etat_connu, statut_arete=etat_arete, evacuation=evacuation,
                    taux_noeud=taux_noeud, taux_arete=taux_arete)
    return w


def prochains_pas_vers(g: Graphe, cibles: list[str], critere: str = "court",
                       etat_connu: Callable[[str], str] | None = None,
                       etat_arete: Callable[[Arete], str] | None = None, evacuation: bool = False,
                       taux_noeud: Callable[[str], float] | None = None,
                       taux_arete: Callable[[Arete], float] | None = None) -> tuple[dict[str, str | None], dict[str, float]]:
    # Pour chaque nœud, le voisin suivant sur le meilleur chemin vers l'une des `cibles`.
    w = _poids(g, critere, etat_connu, etat_arete, evacuation, taux_noeud, taux_arete)
    dist, pred = dijkstra(g, cibles, w, inverse=True)
    # en inverse, pred[v] est le nœud suivant sur le chemin v -> cible
    return pred, dist


def repartition_vers(g: Graphe, cibles: list[str], critere: str = "court",
                     etat_connu: Callable[[str], str] | None = None,
                     etat_arete: Callable[[Arete], str] | None = None, evacuation: bool = False,
                     taux_noeud: Callable[[str], float] | None = None,
                     taux_arete: Callable[[Arete], float] | None = None,
                     tolerance: float = TOLERANCE_DETOUR,
                     seulement: list[str] | None = None) -> dict[str, list[tuple[str, float]]]:
    # Pour chaque nœud u, les couloirs à prendre vers les `cibles` et la part des voyageurs sur chacun.
    w = _poids(g, critere, etat_connu, etat_arete, evacuation, taux_noeud, taux_arete)
    dist, pred = dijkstra(g, cibles, w, inverse=True)
    res: dict[str, list[tuple[str, float]]] = {}
    for u in (seulement if seulement is not None else g.noeuds):
        if pred[u] is None or dist[u] == INFINI:
            res[u] = []
            continue
        cands = []
        for v, a in g.voisins(u):
            if dist[v] >= dist[u]:
                continue
            c = w(a, u, v)
            if c == INFINI or (v != pred[u] and c + dist[v] > (1 + tolerance) * dist[u] + 1e-9):
                continue
            cap = capacite_evacuation(a) if evacuation else a.capacite_max
            cands.append((v, max(cap, 1e-9)))
        tot = sum(c for _, c in cands)
        res[u] = [(v, c / tot) for v, c in cands]
    return res
