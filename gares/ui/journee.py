# Barre de temps de la page Itinéraires : l'état de la carte à chaque heure de la journée (6 h – 23 h).
# Une simulation à part tourne heure par heure (quelques pas par image) ; on garde l'état atteint à la fin de
# chaque heure, pour placer la carte à cette heure et savoir quand « le moins encombré » change de chemin.
from __future__ import annotations

import time

from .. import config, opendata
from ..core import chemins
from ..core.flux import ReglesMacro, Simulation
from ..core.graphe import charger_macro

HEURES = list(range(6, 24))
PAS_MISE_EN_ROUTE = 240   # avant 6 h : la carte se remplit
PAS_PAR_HEURE = 100       # assez pour que l'occupation suive le profil de l'heure
BUDGET_IMAGE = .008       # secondes de calcul par image, pour ne pas saccader l'affichage


class Journee:
    def __init__(self, critere: str, affluence: float, jour: str) -> None:
        self.cle = (critere, affluence, jour)
        self.jour = jour
        self.g = charger_macro()
        self.gares = [v for v, n in self.g.noeuds.items() if n.type == "gare"]
        self.sim = Simulation(self.g, dt=config.DT, critere=critere, part_pmr=config.PART_PMR,
                              regles=ReglesMacro(facteur=affluence, facteurs_gare=self._facteurs(HEURES[0])), graine=1)
        self.etats: dict[int, dict] = {}                  # heure -> instantané de la simulation
        self.taux: dict[int, tuple[dict, list]] = {}      # heure -> (taux des nœuds, taux des arêtes)
        self._restant = PAS_MISE_EN_ROUTE + PAS_PAR_HEURE
        self._heure = HEURES[0]
        self._cache: dict = {}

    def _facteurs(self, h: int) -> dict[str, float]:
        return {v: opendata.facteur_horaire(v, h, self.jour) for v in self.gares}

    @property
    def pret(self) -> bool:
        return len(self.etats) == len(HEURES)

    def avancer(self, budget: float = BUDGET_IMAGE) -> None:
        # Quelques pas de simulation, dans la limite du budget de temps.
        fin = time.perf_counter() + budget
        while not self.pret and time.perf_counter() < fin:
            self.sim.pas()
            self._restant -= 1
            if self._restant > 0:
                continue
            self.etats[self._heure] = self.sim.instantane()
            self.taux[self._heure] = ({v: n.taux for v, n in self.g.noeuds.items()}, [a.taux for a in self.g.aretes])
            self._heure += 1
            self._restant = PAS_PAR_HEURE
            if self._heure in HEURES:
                self.sim.regles.facteurs_gare = self._facteurs(self._heure)

    def chemins_fluides(self, g, depart: str | None, arrivee: str | None) -> dict[int, tuple[tuple, bool]]:
        # Pour chaque heure déjà calculée : le chemin « le moins encombré » de depart à arrivee,
        # et s'il diffère du « plus court ».
        if not depart or not arrivee:
            return {}
        cle = (depart, arrivee, len(self.taux), chemins.BETA_MACRO)
        if cle not in self._cache:
            court = chemins.itineraire(g, depart, arrivee, "court")[0]
            index = {id(a): i for i, a in enumerate(g.aretes)}
            res = {}
            for h, (tn, ta) in self.taux.items():
                fluide = chemins.itineraire(g, depart, arrivee, "fluide", beta=chemins.BETA_MACRO,
                                            taux_noeud=tn.__getitem__,
                                            taux_arete=lambda a, ta=ta: ta[index[id(a)]])[0]
                res[h] = (tuple(fluide), fluide != court)
            self._cache = {cle: res}
        return self._cache[cle]
