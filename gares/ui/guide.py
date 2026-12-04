"""« Où suis-je ? » : le chemin vers la sortie d'un voyageur qu'on place soi-même sur le plan (épingle).
PUR PYTHON (pas de pygame), testé sans fenêtre (tests/test_guide.py).

Aucun algorithme nouveau : tout vient du cœur (gares/core/chemins.py).
- Sans feu : la sortie la plus proche, `prochains_pas_vers` vers toutes les sorties (critère « court », ou
  « pmr » en fauteuil : seulement des couloirs accessibles, jamais d'escalier ni d'escalator).
- Pendant le feu : le même calcul, mais avec l'état CONNU du voyageur, comme les voyageurs de la simulation
  (`Simulation.statut_connu` : détecté, ou découvert en butant) ; en information locale, seulement sa zone
  et ses voisines (ailleurs tout lui paraît libre) ; après l'alarme, règles d'évacuation (pas d'ascenseur).
- Le chemin est recalculé à chaque pas de la simulation et à chaque zone atteinte. Quand il change, une
  phrase l'explique et s'ajoute à l'historique. Plus aucun chemin : rester sur place et attendre les secours
  (en fauteuil : en attente d'assistance).
- « Suivre » : le voyageur marche le long du chemin à la vitesse de marche du modèle (temps de traversée de
  chaque couloir, en minutes simulées).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .. import conventions as C
from ..core.chemins import prochains_pas_vers
from ..core.graphe import INFINI, Graphe

MARCHE_M_PAR_MIN = 78.0    # m / min (1,3 m/s) si un couloir n'a pas de temps de traversée
MASCULINS = {"quai", "couloir", "hall", "parvis", "accès", "acces", "passage", "parking", "restaurant", "salon",
             "escalier", "souterrain", "niveau", "point", "relais", "kiosque", "café", "bureau", "comptoir"}


def nom_zone(g: Graphe, v: str) -> str:
    """Nom d'une zone pour le voyageur : « Quai 5–6 », le lieu d'une sortie, ou le nom de la zone."""
    n = g.noeuds[v]
    if n.type == "quai":
        voies = n.extra.get("voies", [])
        return f"Quai {C.numero_quai(voies)}" if voies else n.nom
    if n.type == "sortie":
        return C.nom_sortie(n.nom)
    return n.nom


def accord(nom: str, adjectif: str) -> str:
    """« Galerie commerciale enfumée », « Quai 5 enfumé » : accord avec le premier mot du nom."""
    premier = nom.split()[0].lower().strip("'") if nom else ""
    return f"{nom} {adjectif if premier in MASCULINS else adjectif + 'e'}"


def duree_couloir(g: Graphe, u: str, v: str) -> float:
    """Temps de marche (minutes) pour traverser le couloir u – v."""
    a = g.arete(u, v)
    return a.temps_traversee if a.temps_traversee else a.longueur / MARCHE_M_PAR_MIN


@dataclass
class Etape:
    zone: str
    nom: str
    distance: float      # m depuis l'étape précédente
    duree: float         # min depuis l'étape précédente


@dataclass
class Changement:
    instant: str         # « 2 min 10 après le feu », ou vide
    phrase: str


@dataclass
class Guide:
    """Le voyageur de l'épingle : où il est, son chemin, ses changements d'itinéraire."""
    g: Graphe
    depart: str
    fauteuil: bool = False
    zone: str = ""                                  # dernière zone atteinte
    en_route: tuple[str, str, float] | None = None  # (de, vers, fraction parcourue) pendant un couloir
    chemin: list[str] = field(default_factory=list)  # de `origine` à la sortie ; vide : aucun chemin
    suivre: bool = False
    pause: bool = False
    historique: list[Changement] = field(default_factory=list)
    sim: object = None
    connaissance: str = "globale"
    instant: str = ""
    calcule: bool = False                           # un premier chemin a déjà été calculé

    def __post_init__(self) -> None:
        self.zone = self.zone or self.depart

    # -- état --------------------------------------------------------------------------------------
    @property
    def origine(self) -> str:
        """D'où part le chemin affiché : la zone vers laquelle il marche, sinon celle où il est."""
        return self.en_route[1] if self.en_route else self.zone

    @property
    def arrive(self) -> bool:
        return self.en_route is None and self.g.noeuds[self.zone].type == "sortie"

    @property
    def feu(self) -> bool:
        return self.sim is not None and getattr(self.sim, "incendie", None) is not None

    def sortie(self) -> str | None:
        return self.chemin[-1] if self.chemin else None

    # -- état connu du voyageur ------------------------------------------------------------------------
    def _etat(self):
        """(etat_connu, etat_arete) du voyageur ; (None, None) sans feu (l'état du graphe : tout est libre)."""
        if not self.feu:
            return None, None
        sim = self.sim
        if self.connaissance == "locale":
            proches = self.g.voisinage(self.zone) | {self.zone}
            return ((lambda x: sim.statut_connu(x) if x in proches else "libre"),
                    (lambda a: a.statut if (a.source in proches or a.cible in proches) else "libre"))
        return sim.statut_connu, None

    def _connu(self, v: str) -> str:
        etat, _ = self._etat()
        return etat(v) if etat else self.g.noeuds[v].statut

    def _calcul(self, depart: str, ascenseurs: bool = False) -> list[str]:
        """Chemin (liste de zones) de `depart` à la sortie la plus proche selon l'état connu ; [] si aucun.
        Un Dijkstra du cœur (prochains_pas_vers), O((n + m) log n)."""
        etat, etat_a = self._etat()
        critere = "pmr" if self.fauteuil else "court"
        evacuation = self.feu and getattr(self.sim, "evacuation", False) and not ascenseurs
        sorties = [s for s in self.g.sorties() if etat is None or etat(s) != "bloqué"] or self.g.sorties()
        suiv, dist = prochains_pas_vers(self.g, sorties, critere, etat_connu=etat, etat_arete=etat_a,
                                        evacuation=evacuation)
        if dist[depart] == INFINI:
            return []
        chemin, v = [depart], depart
        while v not in sorties:
            v = suiv[v]
            if v is None or v in chemin:
                return []
            chemin.append(v)
        return chemin

    # -- recalcul -------------------------------------------------------------------------------------
    def calculer(self, sim=None, connaissance: str | None = None, instant: str = "") -> str | None:
        """Recalcule le chemin (à chaque pas de la simulation, à chaque zone atteinte, au changement de la
        case « en fauteuil »). Renvoie la phrase qui explique le changement (ajoutée à l'historique), ou None."""
        if sim is not None:
            self.sim = sim
        if connaissance is not None:
            self.connaissance = connaissance
        self.instant = instant
        if self.en_route and self._connu(self.en_route[1]) == "bloqué":   # la zone devant est bloquée : demi-tour
            u, v, f = self.en_route
            self.en_route = (v, u, 1 - f)
        ancien = self.chemin
        nouveau = self._calcul(self.origine)
        if ancien and self.origine in ancien:
            ancien = ancien[ancien.index(self.origine):]
        self.chemin = nouveau
        premier, self.calcule = not self.calcule, True
        if premier or nouveau == ancien or not self.feu:
            return None
        phrase = self._expliquer(ancien, nouveau)
        if phrase and (not self.historique or self.historique[-1].phrase != phrase):
            self.historique.append(Changement(instant, phrase))
        return phrase

    def message_sans_chemin(self) -> str:
        lieu = nom_zone(self.g, self.zone)
        if self.fauteuil:
            return f"Aucune sortie accessible sans ascenseur : restez dans {lieu}, en attente d'assistance"
        return f"Aucune sortie accessible : restez dans {lieu} et attendez les secours"

    def _expliquer(self, ancien: list[str], nouveau: list[str]) -> str | None:
        if not nouveau:
            return self.message_sans_chemin()
        if not ancien:
            return f"Itinéraire retrouvé : sortie par {nom_zone(self.g, nouveau[-1])}"
        raison = None
        for v in ancien[1:]:
            s = self._connu(v)
            if s in ("enfumé", "bloqué") and v not in nouveau:
                raison = accord(nom_zone(self.g, v), "enfumé" if s == "enfumé" else "bloqué")
                break
        if raison is None:
            for u, v in zip(ancien, ancien[1:]):
                a = self.g.arete(u, v)
                if a is not None and a.statut in ("enfumé", "bloqué"):
                    raison = f"couloir {nom_zone(self.g, u)} – {nom_zone(self.g, v)} " + (
                        "enfumé" if a.statut == "enfumé" else "bloqué")
                    break
        neuf = next((v for v in nouveau[1:] if v not in ancien), None)
        suite = f"nouvel itinéraire par {nom_zone(self.g, neuf)}" if neuf else \
            f"sortie par {nom_zone(self.g, nouveau[-1])}"
        return f"Itinéraire modifié : {raison}, {suite}" if raison else f"Itinéraire modifié : {suite}"

    # -- étapes ---------------------------------------------------------------------------------------
    def etapes(self) -> list[Etape]:
        """Les étapes du chemin restant, depuis l'origine : zone, distance et temps de marche depuis la
        précédente (la première étape : la zone de départ, 0 m)."""
        res = []
        for k, v in enumerate(self.chemin):
            if k == 0:
                res.append(Etape(v, nom_zone(self.g, v), 0.0, 0.0))
                continue
            u = self.chemin[k - 1]
            res.append(Etape(v, nom_zone(self.g, v), self.g.arete(u, v).longueur, duree_couloir(self.g, u, v)))
        return res

    def distance(self) -> float:
        reste = 0.0
        if self.en_route:
            u, v, f = self.en_route
            reste = (1 - f) * self.g.arete(u, v).longueur
        return reste + sum(e.distance for e in self.etapes())

    def duree(self) -> float:
        reste = 0.0
        if self.en_route:
            u, v, f = self.en_route
            reste = (1 - f) * duree_couloir(self.g, u, v)
        return reste + sum(e.duree for e in self.etapes())

    # -- marche (« Suivre ») -------------------------------------------------------------------------
    def demarrer(self) -> None:
        """« Suivre » : repart de l'épingle."""
        self.zone, self.en_route, self.suivre, self.pause = self.depart, None, True, False
        self.calculer(instant=self.instant)

    def avancer(self, minutes: float) -> None:
        """Le voyageur marche `minutes` minutes simulées le long de son chemin (vitesse de chaque couloir).
        À chaque zone atteinte, le chemin est recalculé (l'information locale change avec la zone)."""
        if not self.suivre or self.pause:
            return
        for _ in range(64):
            if minutes <= 1e-9 or self.arrive:
                return
            if self.en_route is None:
                if len(self.chemin) < 2 or self.chemin[0] != self.zone:
                    return
                self.en_route = (self.zone, self.chemin[1], 0.0)
            u, v, f = self.en_route
            d = max(1e-6, duree_couloir(self.g, u, v))
            reste = (1 - f) * d
            if minutes < reste:
                self.en_route = (u, v, f + minutes / d)
                return
            minutes -= reste
            self.zone, self.en_route = v, None
            self.calculer(instant=self.instant)
