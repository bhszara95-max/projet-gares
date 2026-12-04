"""Une simulation + son historique (pour la timeline qu'on peut rembobiner).

État de départ d'une gare : avant d'afficher une gare, sa simulation tourne MISE_EN_ROUTE pas (10 min
simulées) pour que la gare soit déjà en service. Ce calcul (le plus long d'un changement de page) est fait
UNE fois par gare et par réglage, puis réutilisé (Flux, Incendie, Recommencer, scénarios) : l'instantané
de la simulation est simplement restauré (aucun algorithme ne change : c'est le même état). Les états de
départ à l'heure par défaut sont aussi précalculés à la construction du site (scripts/preparer_web.py) et,
sur PC, gardés dans un cache (~/.cache/gares_paris/). Une empreinte des données, de la configuration et du
cœur rend un état périmé inutilisable : il est alors recalculé.
"""
from __future__ import annotations

import hashlib
import pickle
import random
from functools import lru_cache
from pathlib import Path

from .. import config, opendata
from ..core.flux import ReglesGare, ReglesMacro, Simulation, flux_entrees_gare
from ..core.fumee import Incendie, ParametresIncendie
from ..core.graphe import Graphe, charger_gare, charger_macro


class Scenario:
    def __init__(self, fabrique, depart: dict | None = None) -> None:
        self.fabrique = fabrique
        self.reinitialiser(depart)

    def reinitialiser(self, depart: dict | None = None) -> None:
        """Repart de zéro, ou de l'état de départ `depart` (instantané de la simulation mise en route)."""
        self.g, self.sim = self.fabrique()
        if depart is not None:
            self.sim.restaurer(depart)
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


def scenario_gare(etat, gare_id: str, macro: Graphe, depart: dict | None = None) -> Scenario:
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
    return Scenario(fab, depart)


# --- états de départ (mise en route) --------------------------------------------------------------------
MISE_EN_ROUTE = 60          # pas de mise en route avant d'afficher une gare (60 × 10 s = 10 min simulées)
PAQUET = Path(__file__).resolve().parent.parent
FICHIER_DEPARTS = PAQUET / "data" / "etats_depart.pickle"   # écrit par scripts/preparer_web.py (site seulement)
CACHE_PC = Path.home() / ".cache" / "gares_paris" / "etats_depart.pickle"


def facteur_gare(gid: str, heure: float, jour: str, affluence: float) -> float:
    """Multiplicateur des entrées d'une gare : affluence × profil horaire réel (1 sans données)."""
    return affluence * opendata.facteur_horaire(gid, int(heure) % 24, jour)


@lru_cache(maxsize=1)
def empreinte() -> str:
    """Empreinte de tout ce dont dépend un état de départ : cœur, configuration, scénario, données.
    Fins de ligne normalisées (le site est construit sous Linux, le PC est sous Windows). O(taille)."""
    h = hashlib.sha1()
    fichiers = sorted((PAQUET / "core").glob("*.py")) + [PAQUET / "config.py", PAQUET / "opendata.py",
                                                          PAQUET / "ui" / "scenario.py", PAQUET / "data" / "gares_paris.json"]
    fichiers += sorted((PAQUET / "data").glob("*_interne.json")) + sorted((PAQUET / "data" / "opendata").glob("*.json"))
    for f in fichiers:
        h.update(f.relative_to(PAQUET).as_posix().encode())
        try:
            h.update(f.read_bytes().replace(b"\r\n", b"\n"))
        except OSError:
            h.update(b"absent")
    return h.hexdigest()


def cle_depart(gid: str, facteur: float, critere: str, connaissance: str) -> tuple:
    return (gid, round(facteur, 9), critere, connaissance, empreinte())


def mettre_en_route(sc: Scenario, pas: int = MISE_EN_ROUTE) -> dict:
    """Fait tourner `pas` pas de simulation et renvoie l'état atteint (instantané)."""
    for _ in range(pas):
        sc.avancer()
    return sc.sim.instantane()


def lire_departs(*fichiers: Path) -> dict:
    """États de départ enregistrés {clé: instantané} (fichier absent ou illisible : rien)."""
    res: dict = {}
    for f in fichiers:
        try:
            d = pickle.loads(f.read_bytes())
        except Exception:
            continue
        if isinstance(d, dict):
            res.update({k: v for k, v in d.items() if isinstance(k, tuple) and k[-1:] == (empreinte(),)})
    return res


def ecrire_departs(departs: dict, fichier: Path) -> None:
    try:
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_bytes(pickle.dumps(departs, protocol=4))
    except OSError:
        pass


class _Etat:
    """Réglages par défaut de l'appli (pour précalculer les états de départ sans l'interface)."""
    critere, connaissance, detecteurs = config.CRITERE_DEFAUT, "globale", True

    def facteur_gare(self, gid: str) -> float:
        return facteur_gare(gid, config.HEURE_DEFAUT, config.JOUR_DEFAUT, config.AFFLUENCE)


def departs_par_defaut() -> dict:
    """Les états de départ des 5 gares aux réglages par défaut (scripts/preparer_web.py)."""
    etat, macro = _Etat(), charger_macro()
    res = {}
    for gid, n in macro.noeuds.items():
        if n.type == "gare":
            res[cle_depart(gid, etat.facteur_gare(gid), etat.critere, etat.connaissance)] =                 mettre_en_route(scenario_gare(etat, gid, macro))
    return res
