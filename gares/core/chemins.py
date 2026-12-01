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

Évacuation incendie (`evacuation=True`), règles réelles :
- les ascenseurs ne sont pas utilisés : un ascenseur est retiré, et la part d'ascenseurs d'un couloir de
  quai mixte est retirée de sa capacité (`capacite_evacuation`) ;
- un escalator compte comme un escalier de même largeur (DEBIT_ESCALIER par mètre) ;
- un couloir n'est praticable en fauteuil que s'il l'est sans ascenseur (`pmr_evacuation`).
"""
from __future__ import annotations

import heapq
from typing import Callable

from .graphe import INFINI, Arete, Graphe

BETA = 4.0
PENALITE_ENFUME = 3.0
PENALITE_ASCENSEUR = 8.0  # une personne valide préfère l'escalier : l'ascenseur reste aux PMR
CRITERES = ("court", "fluide", "pmr")
DEBIT_ESCALIER = 55        # voyageurs / (m · min) dans un escalier (même valeur que scripts/generer_donnees.py)
LARGEUR_ACCES_ASCENSEUR = 1.0   # largeur comptée pour un accès ascenseur dans un couloir de quai (PASSAGE_ACCES)


def _types_acces(a: Arete) -> list[str]:
    return [acc.get("type") for acc in a.extra.get("acces", [])]


def capacite_evacuation(a: Arete) -> float:
    """Capacité d'un couloir pendant une évacuation incendie (voyageurs / min).
    Ascenseur : 0 (pas utilisé). Escalator : capacité d'un escalier de même largeur. Couloir de quai qui
    regroupe plusieurs accès : on retire la largeur de ses ascenseurs. Jamais plus que capacite_max. O(accès)."""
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
    """Praticable en fauteuil pendant une évacuation : accessible, et pas grâce à un ascenseur seulement
    (un couloir de quai n'est accessible sans ascenseur que s'il a un accès de plain-pied, « tete »)."""
    if not a.pmr or a.type_passage == "ascenseur":
        return False
    types = _types_acces(a)
    return not types or "tete" in types or "ascenseur" not in types


def cout(critere: str, g: Graphe, a: Arete, v: str, poids: str = "longueur",
         statut_noeud: Callable[[str], str] | None = None, statut_arete: Callable[[Arete], str] | None = None,
         evacuation: bool = False, taux_noeud: Callable[[str], float] | None = None,
         taux_arete: Callable[[Arete], float] | None = None) -> float:
    """Coût de traversée de l'arête a pour arriver en v.

    `statut_noeud(x)` / `statut_arete(a)` : l'état CONNU de celui qui calcule (information locale ou globale).
    Par défaut, l'état enregistré dans le graphe. Le coût n'utilise jamais rien d'autre que ces deux états.
    `taux_noeud` / `taux_arete` : l'encombrement connu (critère « fluide »), par défaut celui du graphe.
    `evacuation` : règles d'une évacuation incendie (pas d'ascenseur, voir l'en-tête)."""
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
        base *= 1 + BETA * ta ** 2 + BETA * tn ** 2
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
    """Pour chaque nœud, le voisin suivant sur le meilleur chemin vers l'une des `cibles`.

    Un seul Dijkstra sur le graphe transposé (multi-source depuis les cibles) : O((n+m) log n).
    `etat_connu(v)` / `etat_arete(a)` : connaissance partielle de l'état du graphe. Quand ils sont donnés,
    le coût n'utilise QUE ces états connus (jamais l'état réel des zones et des couloirs).
    """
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
    """Pour chaque nœud u, les couloirs à prendre vers les `cibles` et la part des voyageurs sur chacun.

    Couloirs retenus : ceux qui rapprochent d'une cible (dist(v) < dist(u), donc jamais de boucle) sans grand
    détour (w(u, v) + dist(v) ≤ (1 + tolerance) · dist(u)). Part de chacun : au prorata de sa capacité
    (capacité d'évacuation en évacuation). Le meilleur couloir est toujours retenu. Liste vide : aucun
    chemin connu. Sert à l'évacuation : les voyageurs d'une zone se répartissent entre les sorties dans un
    même pas, au lieu de basculer tous ensemble d'une sortie à l'autre.
    Coût : un Dijkstra O((n+m) log n), puis O(m) pour les parts."""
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
