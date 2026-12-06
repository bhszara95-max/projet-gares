"""Simulation d'incendie (section 3) : propagation de la fumée, détection, statuts."""
from __future__ import annotations

from dataclasses import dataclass, field

from .graphe import Graphe


@dataclass
class ParametresIncendie:
    alpha: float = 0.06       # coefficient de diffusion α ∈ (0, 1)
    theta1: float = 30.0      # seuil « enfumé »
    theta2: float = 75.0      # seuil « bloqué »
    delta: int = 6            # retard de détection (pas) sans capteur
    source: float = 12.0      # terme source s_v par pas pour un nœud en feu


@dataclass
class Incendie:
    g: Graphe
    p: ParametresIncendie = field(default_factory=ParametresIncendie)
    foyers: set[str] = field(default_factory=set)
    t: int = 0
    franchi_theta1: dict[str, int] = field(default_factory=dict)  # pas où f a dépassé θ1
    detectes: set[str] = field(default_factory=set)

    def allumer(self, v: str) -> None:
        self.foyers.add(v)

    @property
    def alarme(self) -> bool:
        return bool(self.detectes)

    def pas(self) -> None:
        g, p = self.g, self.p
        f = {v: n.niveau_fumee for v, n in g.noeuds.items()}
        voisins = {v: g.voisinage(v) for v in g.noeuds}
        for v, n in g.noeuds.items():
            apport = sum(max(f[u] - f[v], 0.0) for u in voisins[v])
            s = p.source if v in self.foyers else 0.0
            n.niveau_fumee = min(100.0, f[v] + p.alpha * apport + s)
        self.t += 1
        self._detection()
        self._statuts()

    def _detection(self) -> None:
        for v, n in self.g.noeuds.items():
            if n.niveau_fumee >= self.p.theta1 and v not in self.franchi_theta1:
                self.franchi_theta1[v] = self.t
            if v in self.franchi_theta1 and v not in self.detectes:
                retard = 0 if n.capteur_fumee else self.p.delta
                if self.t - self.franchi_theta1[v] >= retard:
                    self.detectes.add(v)

    def _statuts(self) -> None:
        for v, n in self.g.noeuds.items():
            if n.type == "sortie" and v not in self.detectes:
                n.statut = "sortie"
            elif v in self.detectes:
                n.statut = "bloqué" if n.niveau_fumee >= self.p.theta2 else "enfumé"
        rang = {"libre": 0, "sortie": 0, "enfumé": 1, "bloqué": 2}
        for a in self.g.aretes:
            pire = max(self.g.noeuds[a.source].statut, self.g.noeuds[a.cible].statut, key=rang.__getitem__)
            a.statut = "libre" if rang[pire] == 0 else pire

    # -- état physique -------------------------------------------------------
    def infranchissable(self, v: str) -> bool:
        return self.g.noeuds[v].niveau_fumee >= self.p.theta2

    def facteur_capacite(self, u: str, v: str) -> float:
        """Une arête physiquement enfumée voit sa capacité divisée par 2 (visibilité, ralentissement)."""
        moy = (self.g.noeuds[u].niveau_fumee + self.g.noeuds[v].niveau_fumee) / 2
        return 0.5 if moy >= self.p.theta1 else 1.0
