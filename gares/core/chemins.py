"""Itinéraires optimaux (section 1, question 2) et chemins d'évacuation (section 3).

Algorithme : Dijkstra avec tas binaire.
Complexité : O((n + m) log n) pour n nœuds et m arêtes — chaque arête est relâchée au plus
une fois par sens, chaque relâchement coûte au plus un `heappush` en O(log n).
Les coûts sont toujours positifs ou nuls (condition nécessaire à Dijkstra).

Trois critères (fonction de coût w(e) d'une arête e = (u, v)) :
- « court »  : w(e) = longueur(e)
- « fluide » : w(e) = longueur(e) · (1 + β·τ_e² + β·τ_v²)  — pénalise les arêtes et les nœuds
               chargés ; quadratique pour être presque neutre à faible charge (τ = 0,3 → +36 % avec β=4)
               et très dissuasive près de la saturation (τ = 1 → ×9).
- « pmr »    : w(e) = longueur(e) si e est praticable en fauteuil, +∞ sinon (arête retirée).
Pour les critères « court » et « fluide » (personnes valides), un ascenseur coûte PENALITE_ASCENSEUR
fois sa longueur : on le prend seulement s'il n'y a pas d'autre passage raisonnable.
Dans tous les cas, une arête ou un nœud « bloqué » est retiré ; « enfumé » multiplie le coût
par PENALITE_ENFUME.
"""
from __future__ import annotations

import heapq
from typing import Callable

from .graphe import INFINI, Arete, Graphe

BETA = 4.0
PENALITE_ENFUME = 3.0
PENALITE_ASCENSEUR = 8.0  # une personne valide préfère l'escalier : l'ascenseur reste aux PMR
CRITERES = ("court", "fluide", "pmr")


def cout(critere: str, g: Graphe, a: Arete, v: str, poids: str = "longueur",
         statut_noeud: Callable[[str], str] | None = None, statut_arete: Callable[[Arete], str] | None = None) -> float:
    """Coût de traversée de l'arête a pour arriver en v.

    `statut_noeud(x)` / `statut_arete(a)` : l'état CONNU de celui qui calcule (information locale ou globale).
    Par défaut, l'état enregistré dans le graphe. Le coût n'utilise jamais rien d'autre que ces deux états."""
    n = g.noeuds[v]
    sn = statut_noeud(v) if statut_noeud else n.statut
    sa = statut_arete(a) if statut_arete else a.statut
    if sa == "bloqué" or sn == "bloqué":
        return INFINI
    base = a.temps_traversee if poids == "temps" and a.temps_traversee else a.longueur
    if critere == "pmr" and not a.pmr:
        return INFINI
    if critere != "pmr" and a.type_passage == "ascenseur":
        base *= PENALITE_ASCENSEUR
    if critere == "fluide":
        base *= 1 + BETA * a.taux ** 2 + BETA * n.taux ** 2
    if sa == "enfumé" or sn == "enfumé":
        base *= PENALITE_ENFUME
    return base


def dijkstra(g: Graphe, depart: str | list[str], w: Callable[[Arete, str, str], float],
             inverse: bool = False) -> tuple[dict[str, float], dict[str, str | None]]:
    """Distances et prédécesseurs depuis `depart` (un nœud ou une liste de nœuds).

    Avec `inverse=True`, calcule les distances VERS `depart` (graphe transposé) : utile pour
    obtenir en un seul passage la sortie la plus proche de chaque nœud.
    w(a, u, v) = coût pour aller de u à v par l'arête a.
    """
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
               poids: str = "longueur") -> tuple[list[str], float]:
    """Itinéraire optimal selon un critère. Renvoie (chemin, coût) ; chemin vide si impossible."""
    if critere not in CRITERES:
        raise ValueError(f"critère inconnu : {critere}")
    dist, pred = dijkstra(g, depart, lambda a, u, v: cout(critere, g, a, v, poids))
    if dist[arrivee] == INFINI:
        return [], INFINI
    return reconstruire(pred, arrivee), dist[arrivee]


def longueur_chemin(g: Graphe, chemin: list[str]) -> float:
    return sum(g.arete(u, v).longueur for u, v in zip(chemin, chemin[1:]))


def prochains_pas_vers(g: Graphe, cibles: list[str], critere: str = "court",
                       etat_connu: Callable[[str], str] | None = None,
                       etat_arete: Callable[[Arete], str] | None = None) -> tuple[dict[str, str | None], dict[str, float]]:
    """Pour chaque nœud, le voisin suivant sur le meilleur chemin vers l'une des `cibles`.

    Un seul Dijkstra sur le graphe transposé (multi-source depuis les cibles) : O((n+m) log n).
    `etat_connu(v)` / `etat_arete(a)` : connaissance partielle de l'état du graphe. Quand ils sont donnés,
    le coût n'utilise QUE ces états connus (jamais l'état réel des zones et des couloirs).
    """
    def w(a: Arete, u: str, v: str) -> float:
        if etat_connu is not None and etat_connu(u) == "bloqué":
            return INFINI
        return cout(critere, g, a, v, statut_noeud=etat_connu, statut_arete=etat_arete)

    dist, pred = dijkstra(g, cibles, w, inverse=True)
    # en inverse, pred[v] est le nœud suivant sur le chemin v -> cible
    return pred, dist
