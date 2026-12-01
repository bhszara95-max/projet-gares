"""Une simulation + son historique (pour la timeline qu'on peut rembobiner)."""
from __future__ import annotations

import random

from .. import config
from ..core.flux import ReglesGare, ReglesMacro, Simulation, flux_entrees_gare
from ..core.fumee import Incendie, ParametresIncendie
from ..core.graphe import Graphe, charger_gare, charger_macro


class Scenario:
    def __init__(self, fabrique) -> None:
        self.fabrique = fabrique
        self.reinitialiser()

    def reinitialiser(self) -> None:
        self.g, self.sim = self.fabrique()
        self.historique = [self.sim.instantane()]
        self.series = [self.sim.total()]       # occupation totale (sparkline)
        self.evenements: list[tuple[int, str]] = []  # (pas, libellé) affichés sur la timeline
        self.index = 0

    @property
    def au_present(self) -> bool:
        return self.index == len(self.historique) - 1

    def avancer(self) -> None:
        if not self.au_present:  # on repart d'un instant passé : on oublie le futur
            del self.historique[self.index + 1:]
            del self.series[self.index + 1:]
            self.evenements = [e for e in self.evenements if e[0] <= self.index]
        alarme_avant = self.sim.evacuation
        self.sim.pas()
        if self.sim.evacuation and not alarme_avant:
            self.evenements.append((self.sim.t, "alarme"))
        self.historique.append(self.sim.instantane())
        self.series.append(self.sim.total())
        if len(self.historique) > config.HISTORIQUE_MAX:
            self.historique.pop(0)
            self.series.pop(0)
        self.index = len(self.historique) - 1

    def aller_a(self, i: int) -> None:
        i = max(0, min(len(self.historique) - 1, i))
        if i != self.index:
            self.index = i
            self.sim.restaurer(self.historique[i])

    def allumer(self, v: str, p: ParametresIncendie) -> None:
        if not self.au_present:
            self.aller_a(len(self.historique) - 1)
        if self.sim.incendie is None:
            self.sim.incendie = Incendie(self.g, p)
        self.sim.incendie.allumer(v)
        self.evenements.append((self.sim.t, "feu"))
        self.historique[-1] = self.sim.instantane()


def scenario_macro(etat) -> Scenario:
    def fab():
        g = charger_macro()
        return g, Simulation(g, dt=config.DT, critere=etat.critere, part_pmr=config.PART_PMR,
                             regles=ReglesMacro(facteur=etat.affluence, facteurs_gare=etat.facteurs_horaires()), graine=random.randint(0, 9999))
    return Scenario(fab)


def scenario_gare(etat, gare_id: str, macro: Graphe) -> Scenario:
    def fab():
        g = charger_gare(gare_id)
        if not getattr(etat, "detecteurs", True):   # scénario « sans détecteurs » : aucune zone équipée
            for n in g.noeuds.values():
                n.capteur_fumee = False
        regles = ReglesGare(flux_entrees_gare(macro, gare_id, g), facteur=etat.facteur_gare(gare_id),
                            hall=config.HALL_PRINCIPAL.get(gare_id), part_hall=config.PART_ATTENTE_HALL,
                            attente_hall=config.DUREE_ATTENTE_HALL)
        sim = Simulation(g, dt=config.DT, critere=etat.critere, connaissance=etat.connaissance,
                         part_pmr=config.PART_PMR, regles=regles, graine=random.randint(0, 9999))
        return g, sim
    return Scenario(fab)
