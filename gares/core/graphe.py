"""Structure de graphe commune au macro-graphe (sources / gares) et aux graphes internes.

Représentation : liste d'adjacence. Chaque arête non orientée (« bidirectionnel ») est
parcourable dans les deux sens ; une arête « unique » seulement de source vers cible.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
# clés d'une arête interne lues dans des attributs ; les autres vont dans Arete.extra
CLES_ARETE = {"source", "cible", "capacite_max", "longueur", "statut", "sens", "pmr", "largeur", "type_passage",
              "temps_traversee"}
INFINI = math.inf


@dataclass
class Noeud:
    id: str
    type: str                     # magasin | sanitaire | carrefour | sortie | quai | source | gare
    capacite_max: float
    occupation: float = 0.0
    capteur_fumee: bool = True
    niveau_fumee: float = 0.0
    statut: str = "libre"         # libre | enfumé | bloqué | sortie
    nom: str = ""
    x: float = 0.0
    y: float = 0.0
    extra: dict = field(default_factory=dict)

    @property
    def taux(self) -> float:
        """Taux d'occupation τ_v = o_v / c_v (0 pour une capacité infinie)."""
        if self.capacite_max in (0, INFINI):
            return 0.0
        return self.occupation / self.capacite_max


@dataclass
class Arete:
    source: str
    cible: str
    capacite_max: float           # personnes / min
    longueur: float
    statut: str = "libre"         # libre | enfumé | bloqué
    sens: str = "bidirectionnel"  # bidirectionnel | unique
    pmr: bool = True
    largeur: float | None = None
    type_passage: str = "couloir"
    temps_traversee: float = 0.0  # en minutes (converti au chargement)
    flux: float = 0.0             # φ_e(t) : personnes ayant traversé pendant le dernier pas
    extra: dict = field(default_factory=dict)

    @property
    def taux(self) -> float:
        """Taux d'occupation τ_e = φ_e / (c_e · Δt), calculé par la simulation (voir flux.py)."""
        return self.extra.get("taux", 0.0)

    def autre(self, v: str) -> str:
        return self.cible if v == self.source else self.source


class Graphe:
    def __init__(self, noeuds: list[Noeud], aretes: list[Arete], nom: str = "") -> None:
        self.nom = nom
        self.noeuds: dict[str, Noeud] = {n.id: n for n in noeuds}
        self.aretes: list[Arete] = aretes
        self._adj: dict[str, list[tuple[str, Arete]]] = {v: [] for v in self.noeuds}
        for a in aretes:
            self._adj[a.source].append((a.cible, a))
            if a.sens == "bidirectionnel":
                self._adj[a.cible].append((a.source, a))

    # -- accès -------------------------------------------------------------
    def voisins(self, v: str) -> list[tuple[str, Arete]]:
        """Successeurs de v (respecte le sens des arêtes)."""
        return self._adj[v]

    def arete(self, u: str, v: str) -> Arete | None:
        for w, a in self._adj[u]:
            if w == v:
                return a
        return None

    def sorties(self) -> list[str]:
        return [v for v, n in self.noeuds.items() if n.type == "sortie"]

    def voisinage(self, v: str) -> set[str]:
        """Voisins non orientés (pour la diffusion de fumée)."""
        res = set()
        for a in self.aretes:
            if a.source == v:
                res.add(a.cible)
            elif a.cible == v:
                res.add(a.source)
        return res

    # -- (dé)sérialisation ---------------------------------------------------
    @classmethod
    def depuis_json_interne(cls, d: dict) -> "Graphe":
        """Graphe interne d'une gare, au format imposé (section 2.3)."""
        cles = {"id", "type", "capacite_max", "occupation", "capteur_fumee", "niveau_fumee", "statut", "nom", "x", "y"}
        noeuds = [Noeud(id=n["id"], type=n["type"], capacite_max=n["capacite_max"], occupation=n["occupation"],
                        capteur_fumee=n["capteur_fumee"], niveau_fumee=n["niveau_fumee"], statut=n["statut"],
                        nom=n.get("nom", n["id"]), x=n.get("x", 0), y=n.get("y", 0),
                        extra={k: v for k, v in n.items() if k not in cles})
                  for n in d["noeuds"]]
        aretes = [Arete(source=a["source"], cible=a["cible"], capacite_max=a["capacite_max"], longueur=a["longueur"],
                        statut=a["statut"], sens=a["sens"], pmr=a["pmr"], largeur=a.get("largeur"),
                        type_passage=a.get("type_passage", "couloir"),
                        temps_traversee=a.get("temps_traversee", 0.0) / 60,  # JSON en s -> min
                        # champs en plus (accès réels d'un quai, sources) : gardés pour l'affichage
                        extra={k: v for k, v in a.items() if k not in CLES_ARETE})
                  for a in d["aretes"]]
        return cls(noeuds, aretes, nom=d.get("gare", ""))

    def vers_json_interne(self) -> dict:
        """Sérialisation au format imposé (liste d'adjacence JSON, section 2.3)."""
        return {
            "noeuds": [{"id": n.id, "type": n.type, "capacite_max": n.capacite_max, "occupation": round(n.occupation),
                        "capteur_fumee": n.capteur_fumee, "niveau_fumee": round(n.niveau_fumee, 1),
                        "statut": n.statut} for n in self.noeuds.values()],
            "aretes": [{"source": a.source, "cible": a.cible, "capacite_max": a.capacite_max, "longueur": a.longueur,
                        "statut": a.statut, "sens": a.sens, "pmr": a.pmr} for a in self.aretes],
        }

    @classmethod
    def depuis_json_macro(cls, d: dict) -> "Graphe":
        """Macro-graphe : sources (capacité infinie) + gares (macro-nœuds) + connexions."""
        noeuds = [Noeud(id=s["id"], type="source", capacite_max=INFINI, nom=s["description"],
                        x=s["lon"], y=s["lat"],
                        extra={"type_source": s["type"], "gare": s["gare"], "flux_generation": s["flux_generation"]})
                  for s in d["noeuds_sources"]]
        noeuds += [Noeud(id=g["id"], type="gare", capacite_max=g["capacite_max"], nom=g["nom"], x=g["lon"], y=g["lat"],
                         extra={"fichier": g["fichier_graphe_interne"]})
                   for g in d["gares"]]
        aretes = [Arete(source=c["source"], cible=c["cible"], capacite_max=c["capacite_max"], longueur=c["longueur"],
                        statut=c.get("statut", "libre"), sens=c.get("sens", "bidirectionnel"),
                        pmr=c["accessibilite_pmr"], type_passage=c["type_transport"],
                        temps_traversee=c.get("temps_traversee", 0.0), extra={"ligne": c.get("ligne", "")})
                  for c in d["connexions"]]
        return cls(noeuds, aretes, nom=d.get("zone", ""))


def charger_macro() -> Graphe:
    return Graphe.depuis_json_macro(json.loads((DATA / "gares_paris.json").read_text("utf-8")))


def charger_gare(gare_id: str) -> Graphe:
    return Graphe.depuis_json_interne(json.loads((DATA / f"{gare_id.lower()}_interne.json").read_text("utf-8")))


def ids_gares() -> list[str]:
    d = json.loads((DATA / "gares_paris.json").read_text("utf-8"))
    return [g["id"] for g in d["gares"]]
