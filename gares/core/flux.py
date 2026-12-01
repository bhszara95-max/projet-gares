"""Simulation du flux de personnes en temps discret (sections 1 et 2.5).

Modèle minimal imposé, appliqué à chaque pas Δt (en minutes) :
- une arête e transporte au plus c_e · Δt personnes (tous sens confondus) ;
- un nœud v accepte au plus c_v − o_v(t) nouvelles personnes.
Ces deux bornes garantissent les invariants o_v(t) ≤ c_v et φ_e(t) ≤ c_e · Δt à chaque pas.

Population : les occupants sont des quantités (réelles) regroupées par (destination, pmr).
La destination est un id de nœud, ou SORTIE (n'importe quelle sortie).
À chaque pas :
 1. tables de routage : prochain nœud vers chaque destination (Dijkstra sur le graphe transposé) ;
 2. demandes : chaque groupe veut avancer d'une arête vers sa destination ;
 3. limitation par arête : facteur s_e = min(1, c_e·Δt / demande_e) ;
 4. limitation par nœud d'arrivée : facteur s_v = min(1, (c_v − o_v(t)) / entrées_v) ;
 5. transfert simultané, puis règles de comportement (arrivées, départs, injections).
Extensions (désactivables, `echanges=False, deux_passes=False` pour le modèle minimal strict) :
 - échanges à contre-sens sur une même arête (évitent l'interblocage de deux nœuds pleins) ;
 - seconde passe : la place libérée par les personnes sorties d'un nœud pendant le pas peut être
   réutilisée par les demandes non satisfaites. L'invariant o_v ≤ c_v reste vrai car la place libre
   est recalculée à partir de l'occupation réelle.
La répartition proportionnelle est équitable entre groupes et ne dépend pas de l'ordre de parcours.
Temps de traversée (extension) : une personne qui s'engage sur une arête e arrive au bout de
⌈temps_traversee(e) / Δt⌉ pas. Pendant ce temps, sa place est RÉSERVÉE dans le nœud d'arrivée, ce qui
préserve o_v ≤ c_v à l'arrivée. Si le nœud d'arrivée est devenu infranchissable entre-temps, ces personnes
sont comptées comme piégées dans le couloir (réponse à la question du sujet sur les personnes engagées
dans une arête qui se bloque).
Évacuation incendie (règles réelles, voir chemins.py) :
 - routage au coût « moins encombré » (comme les itinéraires, avec l'état connu) : les voyageurs se
   répartissent entre les sorties au lieu d'aller tous à la plus proche ; en fauteuil, critère « pmr » ;
 - pas d'ascenseur : capacité des couloirs = `capacite_evacuation` ;
 - un voyageur en fauteuil qui ne peut sortir qu'en ascenseur reste sur place, « en attente
   d'assistance » (`attente_assistance`), compté à part des bloqués.
"""
from __future__ import annotations

import copy
import random
from collections import defaultdict
from dataclasses import dataclass

from .chemins import capacite_evacuation, prochains_pas_vers, repartition_vers
from .fumee import Incendie
from .graphe import INFINI, Graphe

SORTIE = "SORTIE"
Cle = tuple[str, bool]  # (destination, pmr)


@dataclass
class Compteurs:
    sortis: float = 0.0       # sortis du système par une sortie
    partis_train: float = 0.0
    entres: float = 0.0
    evacues: float = 0.0      # sortis depuis le déclenchement de l'alarme
    presents_alarme: float | None = None  # personnes dans la gare au moment de l'alarme (base du bilan)
    t_alarme: int | None = None
    t_fin_evacuation: int | None = None


class Simulation:
    def __init__(self, g: Graphe, dt: float = 1 / 6, critere: str = "court", connaissance: str = "globale",
                 part_pmr: float = 0.02, graine: int = 1, regles: "Regles | None" = None,
                 echanges: bool = True, deux_passes: bool = True) -> None:
        self.g, self.dt, self.critere, self.connaissance = g, dt, critere, connaissance
        self.echanges, self.deux_passes = echanges, deux_passes
        self.part_pmr = part_pmr
        self.rng = random.Random(graine)
        self.t = 0
        self.pop: dict[str, dict[Cle, float]] = {v: defaultdict(float) for v in g.noeuds}
        self.compteurs = Compteurs()
        self.incendie: Incendie | None = None
        self.decouverts: set[str] = set()   # zones bloquées découvertes en butant dessus (état connu)
        self.evacuation = False
        self.regles = regles or Regles()
        self.bloques: dict[str, float] = {}  # personnes sans chemin possible (par nœud)
        self.attente_assistance: dict[str, float] = {}  # en fauteuil, sans sortie possible sans ascenseur
        self.transit: list[list] = []       # [pas d'arrivée, nœud d'arrivée, clé, quantité]
        self.reserve: dict[str, float] = defaultdict(float)
        self.pieges_couloir: dict[str, float] = defaultdict(float)
        self.tables: dict = {}
        for v, n in g.noeuds.items():
            # occupants initiaux : déjà arrivés sur un quai / dans un magasin ; ailleurs, ils sont de passage
            if n.occupation and n.type != "sortie":
                dest = v if n.type in ("quai", "magasin", "sanitaire", "gare") else SORTIE
                self.pop[v][(dest, False)] += n.occupation * (1 - part_pmr)
                self.pop[v][(dest, True)] += n.occupation * part_pmr
        self._maj_occupation()

    # -- outils --------------------------------------------------------------
    def occupation(self, v: str) -> float:
        return sum(self.pop[v].values())

    def total(self) -> float:
        """Personnes dans le système : nœuds (hors sources) + en route sur les arêtes + piégées."""
        return (sum(self.occupation(v) for v in self.g.noeuds if self.g.noeuds[v].type != "source")
                + sum(x[3] for x in self.transit) + sum(self.pieges_couloir.values()))

    def duree(self, a) -> int:
        """Nombre de pas pour traverser l'arête a."""
        return max(1, round(a.temps_traversee / self.dt)) if a.temps_traversee else 1

    def place_libre(self, v: str) -> float:
        n = self.g.noeuds[v]
        return INFINI if n.capacite_max == INFINI else max(0.0, n.capacite_max - self.occupation(v) - self.reserve[v])

    def injecter(self, v: str, destination: str, n: float) -> float:
        """Ajoute jusqu'à n personnes en v (bornées par la place libre). Renvoie le nombre injecté."""
        n = min(n, self.place_libre(v))
        if n <= 0:
            return 0.0
        self.pop[v][(destination, False)] += n * (1 - self.part_pmr)
        self.pop[v][(destination, True)] += n * self.part_pmr
        self.compteurs.entres += n
        return n

    def declencher_evacuation(self) -> None:
        """Tout le monde se dirige vers une sortie."""
        self.evacuation = True
        if self.compteurs.t_alarme is None:
            self.compteurs.t_alarme = self.t
            # plus personne n'entre ensuite : évacués + encore dedans (bloqués compris) = ce nombre
            self.compteurs.presents_alarme = self.total()
        for v in self.g.noeuds:
            nouveau: dict[Cle, float] = defaultdict(float)
            for (_, pmr), q in self.pop[v].items():
                nouveau[(SORTIE, pmr)] += q
            self.pop[v] = nouveau
        for item in self.transit:  # ceux qui sont en route changent aussi de destination
            item[2] = (SORTIE, item[2][1])

    # -- routage : uniquement l'état CONNU ---------------------------------------
    def statut_connu(self, x: str) -> str:
        """État connu d'une zone : celui que les détecteurs ont signalé (statut), ou « bloqué » si des
        voyageurs l'ont découverte en essayant d'y entrer. Jamais le niveau de fumée réel."""
        if x in self.decouverts:
            return "bloqué"
        return self.g.noeuds[x].statut

    def _cibles(self, dest: str, connu=None) -> list[str]:
        """Sorties visées : celles qui ne sont pas CONNUES comme bloquées (selon `connu`, état connu
        de celui qui choisit). Si toutes le sont, toutes (on tente quand même)."""
        if dest == SORTIE:
            connu = connu or self.statut_connu
            sorties = [s for s in self.g.sorties() if connu(s) != "bloqué"]
            return sorties or self.g.sorties()
        return [dest]

    def _infranchissable(self, v: str) -> bool:
        return self.incendie is not None and self.incendie.infranchissable(v)

    def _tables(self, cles: set[Cle], ascenseurs: bool = False) -> dict[Cle, dict[str, list[tuple[str, float]]]]:
        """Couloirs à prendre depuis chaque zone vers sa destination, avec la part des voyageurs sur chacun,
        d'après l'état CONNU seulement.

        - information globale : l'état connu (détecté ou découvert) de toutes les zones et couloirs ;
        - information locale : chaque zone ne connaît que son propre état et celui de ses voisines
          directes (et des couloirs qui la touchent) ; ailleurs, tout lui paraît libre et vide.
        Le coût des couloirs, l'encombrement ET le choix de la sortie visée utilisent cet état connu.
        Hors évacuation : un seul couloir, le meilleur (part 1). En évacuation : critère « fluide » (« pmr »
        en fauteuil), pas d'ascenseur (sauf si `ascenseurs`, qui sert seulement à savoir si un voyageur en
        fauteuil attend une assistance), et répartition entre les couloirs sans grand détour, au prorata de
        leur capacité (`repartition_vers`).
        Coût : globale O(K (n+m) log n) ; locale O(K n (n+m) log n) (un Dijkstra par zone)."""
        tables = {}
        locale = self.connaissance == "locale" and self.incendie is not None
        evac = self.evacuation and not ascenseurs

        def calcul(cibles, critere, seulement=None, **etat):
            if self.evacuation:
                return repartition_vers(self.g, cibles, critere, evacuation=evac, seulement=seulement, **etat)
            suiv, _ = prochains_pas_vers(self.g, cibles, critere, evacuation=evac, **etat)
            return {u: ([(suiv[u], 1.0)] if suiv[u] is not None else []) for u in (seulement or self.g.noeuds)}

        for dest, pmr in cles:
            critere = "pmr" if pmr else ("fluide" if self.evacuation else self.critere)
            if locale:
                table = {}
                for u in self.g.noeuds:
                    proches = self.g.voisinage(u) | {u}
                    etat = (lambda x, p=proches: self.statut_connu(x) if x in p else "libre")
                    etat_a = (lambda a, p=proches: a.statut if (a.source in p or a.cible in p) else "libre")
                    t_n = (lambda x, p=proches: self.g.noeuds[x].taux if x in p else 0.0)
                    t_a = (lambda a, p=proches: a.taux if (a.source in p or a.cible in p) else 0.0)
                    table[u] = calcul(self._cibles(dest, etat), critere, [u], etat_connu=etat, etat_arete=etat_a,
                                      taux_noeud=t_n, taux_arete=t_a)[u]
                tables[(dest, pmr)] = table
            else:
                tables[(dest, pmr)] = calcul(self._cibles(dest), critere, etat_connu=self.statut_connu)
        return tables

    # -- un pas de simulation --------------------------------------------------
    def pas(self) -> None:
        # la fumée cesse d'évoluer quand l'évacuation est terminée : le scénario est fini, son bilan est figé
        if self.incendie is not None and self.compteurs.t_fin_evacuation is None:
            self.incendie.pas()
            if self.incendie.alarme and not self.evacuation:
                self.declencher_evacuation()
        self._arrivees()
        self.regles.avant_mouvement(self)

        cles = {k for v in self.g.noeuds for k, q in self.pop[v].items() if q > 1e-9}
        tables = self._tables(cles)
        # gardé pour l'affichage (chemins d'évacuation) : le couloir principal de chaque zone
        self.tables = {k: {u: (max(r, key=lambda t: t[1])[0] if r else None) for u, r in t.items()}
                       for k, t in tables.items()}
        # 2. demandes
        demandes: dict[tuple[str, str], dict[Cle, float]] = defaultdict(lambda: defaultdict(float))
        self.bloques = {}
        self.attente_assistance = {}
        assistance = None   # tables avec ascenseurs, calculées seulement si un voyageur en fauteuil en a besoin
        for u in self.g.noeuds:
            if self._infranchissable(u):
                if self.occupation(u) > 1e-9:
                    self.bloques[u] = self.occupation(u)  # piégés dans un nœud infranchissable
                continue
            for k, q in self.pop[u].items():
                if q <= 1e-9 or self._arrive(u, k[0]):
                    continue
                choix = tables[k].get(u) or []
                for v, _ in choix:   # contrainte physique : on bute sur une zone infranchissable, on la découvre
                    if self._infranchissable(v):
                        self.decouverts.add(v)
                libres = [(v, part) for v, part in choix if not self._infranchissable(v)]
                if not libres and self.evacuation and k[1]:
                    # en fauteuil, sans sortie possible sans ascenseur : attend une assistance s'il en existait une
                    # avec ascenseur ; sinon il est bloqué comme les autres
                    if assistance is None:
                        assistance = self._tables({c for c in cles if c[1]}, ascenseurs=True)
                    if assistance[k].get(u):
                        self.attente_assistance[u] = self.attente_assistance.get(u, 0.0) + q
                        continue
                if not libres:
                    self.bloques[u] = self.bloques.get(u, 0.0) + q
                    continue
                tot = sum(part for _, part in libres)
                for v, part in libres:
                    demandes[(u, v)][k] += q * part / tot
        for a in self.g.aretes:
            a.flux = 0.0
            a.extra["flux_av"] = a.extra["flux_ar"] = 0.0
        # capacité réelle de chaque couloir pendant ce pas : sans ascenseur en évacuation, divisée par 2 s'il est
        # enfumé. Le taux d'encombrement (critère « fluide ») se mesure sur cette capacité réelle.
        cap_pas = {id(a): (capacite_evacuation(a) if self.evacuation else a.capacite_max) * self.dt
                   * (self.incendie.facteur_capacite(a.source, a.cible) if self.incendie else 1.0)
                   for a in self.g.aretes}
        cap_restante = dict(cap_pas)
        # 3 bis. échanges à contre-sens (extension) : sur une arête, m personnes vont de u vers v pendant que
        # m autres vont de v vers u. L'occupation des deux nœuds ne change pas, donc aucune place libre n'est
        # nécessaire : cela évite l'interblocage de deux nœuds pleins qui veulent échanger leurs occupants.
        if self.echanges:
            for (u, v) in list(demandes):
                if (v, u) not in demandes or u > v:
                    continue
                a = self.g.arete(u, v)
                d_uv, d_vu = sum(demandes[(u, v)].values()), sum(demandes[(v, u)].values())
                m = min(d_uv, d_vu, cap_restante[id(a)] / 2)
                if m <= 1e-9:
                    continue
                for (x, y), tot in (((u, v), d_uv), ((v, u), d_vu)):
                    for k in demandes[(x, y)]:
                        q = demandes[(x, y)][k] * m / tot
                        self._deplacer(x, y, k, q, a)
                        demandes[(x, y)][k] -= q
                cap_restante[id(a)] -= 2 * m
        # 3-5. une ou deux passes (la 2e réutilise la place libérée par les sortants de la 1re)
        for _ in range(2 if self.deux_passes else 1):
            self._passe(demandes, cap_restante)
        for a in self.g.aretes:
            a.extra["taux"] = a.flux / cap_pas[id(a)] if cap_pas[id(a)] else 0.0
        self._sorties()
        self.regles.apres_mouvement(self)
        self._nettoyer()
        self._maj_occupation()
        self.t += 1
        if self.evacuation and self.compteurs.t_fin_evacuation is None:
            restants = (self.total() - sum(self.bloques.values()) - sum(self.pieges_couloir.values())
                        - sum(self.attente_assistance.values()))
            if restants < 0.5:
                self.compteurs.t_fin_evacuation = self.t

    def _arrivees(self) -> None:
        restants = []
        for item in self.transit:
            t_arr, v, k, q = item
            if t_arr > self.t:
                restants.append(item)
                continue
            self.reserve[v] -= q
            if self._infranchissable(v):
                self.pieges_couloir[v] += q
            else:
                if self.evacuation:
                    k = (SORTIE, k[1])
                self.pop[v][k] += q
        self.transit = restants

    def _deplacer(self, u: str, v: str, k: Cle, q: float, a) -> None:
        self.pop[u][k] -= q
        n = self.duree(a)
        if n <= 1:
            self.pop[v][k] += q
        else:
            self.transit.append([self.t + n, v, k, q])
            self.reserve[v] += q
        a.flux += q
        sens = "flux_av" if u == a.source else "flux_ar"  # pour l'affichage : flux dans chaque sens
        a.extra[sens] = a.extra.get(sens, 0.0) + q

    def _passe(self, demandes, cap_restante) -> None:
        """Étapes 3 à 5 du modèle minimal, sur les demandes restantes (modifiées en place)."""
        par_arete: dict[int, float] = defaultdict(float)
        for (u, v), d in demandes.items():
            par_arete[id(self.g.arete(u, v))] += sum(d.values())
        s_e = {}
        for (u, v) in demandes:  # 3. capacité de l'arête, partagée entre les deux sens
            a, tot = self.g.arete(u, v), par_arete[id(self.g.arete(u, v))]
            s_e[(u, v)] = min(1.0, cap_restante[id(a)] / tot) if tot > 1e-12 else 0.0
        entrees: dict[str, float] = defaultdict(float)
        for (u, v), d in demandes.items():  # 4. au plus c_v − o_v(t) entrants
            entrees[v] += sum(d.values()) * s_e[(u, v)]
        s_v = {}
        for v, x in entrees.items():
            libre = self.place_libre(v)
            s_v[v] = 0.0 if x <= 1e-12 else (1.0 if libre == INFINI else min(1.0, libre / x))
        transferts = []
        for (u, v), d in demandes.items():  # 5. transfert simultané
            f = s_e[(u, v)] * s_v.get(v, 0.0)
            if f > 0:
                transferts += [(u, v, k, q * f) for k, q in d.items() if q > 0]
        for u, v, k, q in transferts:
            a = self.g.arete(u, v)
            self._deplacer(u, v, k, q, a)
            demandes[(u, v)][k] -= q
            cap_restante[id(a)] -= q

    def _arrive(self, u: str, dest: str) -> bool:
        return (dest == SORTIE and self.g.noeuds[u].type == "sortie") or dest == u

    def _sorties(self) -> None:
        for s in self.g.sorties():
            for k in list(self.pop[s]):
                if k[0] == SORTIE:
                    q = self.pop[s].pop(k)
                    self.compteurs.sortis += q
                    if self.evacuation:
                        self.compteurs.evacues += q

    def _nettoyer(self) -> None:
        for v in self.g.noeuds:
            for k in [k for k, q in self.pop[v].items() if abs(q) < 1e-9]:
                del self.pop[v][k]

    def _maj_occupation(self) -> None:
        for v, n in self.g.noeuds.items():
            n.occupation = self.occupation(v)

    # -- historique (timeline) -------------------------------------------------
    def instantane(self) -> dict:
        return {"t": self.t, "pop": {v: dict(p) for v, p in self.pop.items()},
                "fumee": {v: n.niveau_fumee for v, n in self.g.noeuds.items()},
                "statuts_n": {v: n.statut for v, n in self.g.noeuds.items()},
                "statuts_a": [a.statut for a in self.g.aretes],
                "flux_a": [(a.flux, a.extra.get("taux", 0.0)) for a in self.g.aretes],
                "compteurs": copy.copy(self.compteurs), "evacuation": self.evacuation,
                "incendie": None if self.incendie is None else
                (set(self.incendie.foyers), self.incendie.t, dict(self.incendie.franchi_theta1),
                 set(self.incendie.detectes)),
                "regles": self.regles.etat(), "rng": self.rng.getstate(),
                "transit": [list(x) for x in self.transit], "reserve": dict(self.reserve),
                "pieges_couloir": dict(self.pieges_couloir), "bloques": dict(self.bloques),
                "attente_assistance": dict(self.attente_assistance),
                "decouverts": set(self.decouverts)}

    def restaurer(self, s: dict) -> None:
        self.t = s["t"]
        self.pop = {v: defaultdict(float, p) for v, p in s["pop"].items()}
        for v, n in self.g.noeuds.items():
            n.niveau_fumee, n.statut = s["fumee"][v], s["statuts_n"][v]
        for a, st, (fl, tx) in zip(self.g.aretes, s["statuts_a"], s["flux_a"]):
            a.statut, a.flux, a.extra["taux"] = st, fl, tx
        self.compteurs = copy.copy(s["compteurs"])
        self.evacuation = s["evacuation"]
        if s["incendie"] is not None and self.incendie is not None:
            self.incendie.foyers, self.incendie.t, self.incendie.franchi_theta1, self.incendie.detectes = (
                set(s["incendie"][0]), s["incendie"][1], dict(s["incendie"][2]), set(s["incendie"][3]))
        self.regles.restaurer(s["regles"])
        self.transit = [list(x) for x in s["transit"]]
        self.reserve = defaultdict(float, s["reserve"])
        self.pieges_couloir = defaultdict(float, s["pieges_couloir"])
        self.bloques = dict(s["bloques"])
        self.attente_assistance = dict(s.get("attente_assistance", {}))
        self.decouverts = set(s.get("decouverts", ()))
        self.rng.setstate(s["rng"])
        self._maj_occupation()


# ---------------------------------------------------------------------------
# Règles de comportement
# ---------------------------------------------------------------------------
class Regles:
    """Comportement par défaut : aucune arrivée, aucun départ (utile pour les tests)."""
    def avant_mouvement(self, sim: Simulation) -> None: ...
    def apres_mouvement(self, sim: Simulation) -> None: ...
    def etat(self) -> dict: return {}
    def restaurer(self, e: dict) -> None: ...


class ReglesGare(Regles):
    """Vie normale d'une gare.

    - Les voyageurs entrent par les sorties reliées aux sources (débit = flux_generation de la source).
    - Destination : un quai (82 %), un magasin (14 %) ou des sanitaires (4 %), pondérée par la place libre.
    - Sur un quai, ils montent dans un train : fraction Δt / attente_quai par pas.
    - Dans un magasin ou aux sanitaires, ils repartent (Δt / attente_magasin) vers un quai (70 %) ou une sortie.
    - Toutes les `periode_train` minutes, un train arrive à chaque quai (décalés) et débarque des voyageurs.
    - Attente dans le hall (si `hall` est donné) : une part `part_hall` des voyageurs qui vont vers un quai
      entre d'abord dans le hall et y attend que sa voie s'affiche (en moyenne `attente_hall` minutes :
      fraction Δt / attente_hall libérée par pas), puis part vers un quai tiré au sort.
    Pendant une évacuation, plus personne n'entre et les trains ne débarquent plus.
    """

    def __init__(self, flux_entrees: dict[str, float], facteur: float = 0.7, attente_quai: float = 3.0,
                 attente_magasin: float = 2.0, periode_train: float = 4.0, part_train: float = 0.12,
                 hall: str | None = None, part_hall: float = 0.0, attente_hall: float = 1.0) -> None:
        self.flux_entrees, self.facteur = flux_entrees, facteur
        self.hall, self.part_hall, self.attente_hall = hall, (part_hall if hall else 0.0), attente_hall
        self.attente_quai, self.attente_magasin = attente_quai, attente_magasin
        self.periode_train, self.part_train = periode_train, part_train

    def _destinations(self, sim: Simulation) -> list[tuple[str, float]]:
        n = sim.g.noeuds
        quais = [v for v in n if n[v].type == "quai"]
        mags = [v for v in n if n[v].type == "magasin"]
        sans = [v for v in n if n[v].type == "sanitaire"]
        res = []
        for groupe, part in ((quais, .82), (mags, .14), (sans, .04)):
            # poids = capacité × place encore libre : les voyageurs évitent les lieux déjà pleins
            poids = {v: n[v].capacite_max * max(0.02, 1 - n[v].taux) ** 2 for v in groupe}
            tot = sum(poids.values())
            res += [(v, part * poids[v] / tot) for v in groupe] if tot else []
        return res

    def _tirer(self, sim: Simulation, choix: list[tuple[str, float]]) -> str:
        r, acc = sim.rng.random() * sum(p for _, p in choix), 0.0
        for v, p in choix:
            acc += p
            if r <= acc:
                return v
        return choix[-1][0]

    def avant_mouvement(self, sim: Simulation) -> None:
        if sim.evacuation:
            return
        dests = self._destinations(sim)
        for sortie, debit in self.flux_entrees.items():
            n = debit * self.facteur * sim.dt
            for v, p in dests:
                if self.part_hall and sim.g.noeuds[v].type == "quai":   # une part attend d'abord dans le hall
                    sim.injecter(sortie, self.hall, n * p * self.part_hall)
                    p *= 1 - self.part_hall
                sim.injecter(sortie, v, n * p)
        # trains : arrivée périodique, décalée selon le quai
        quais = [v for v in sim.g.noeuds if sim.g.noeuds[v].type == "quai"]
        periode = max(1, round(self.periode_train / sim.dt))
        for i, q in enumerate(quais):
            if (sim.t + i * periode // max(1, len(quais))) % periode == 0:
                sim.injecter(q, SORTIE, sim.g.noeuds[q].capacite_max * self.part_train * self.facteur)

    def apres_mouvement(self, sim: Simulation) -> None:
        if sim.evacuation:
            return
        for v, noeud in sim.g.noeuds.items():
            arrives = [(k, q) for k, q in sim.pop[v].items() if k[0] == v]
            for (dest, pmr), q in arrives:
                if v == self.hall:   # leur voie s'affiche : ils partent vers un quai
                    part = min(1.0, sim.dt / self.attente_hall) * q
                    sim.pop[v][(dest, pmr)] -= part
                    quais = [(x, p) for x, p in self._destinations(sim) if sim.g.noeuds[x].type == "quai"]
                    if quais:
                        sim.pop[v][(self._tirer(sim, quais), pmr)] += part
                    else:
                        sim.pop[v][(SORTIE, pmr)] += part
                elif noeud.type == "quai":
                    part = min(1.0, sim.dt / self.attente_quai)
                    sim.pop[v][(dest, pmr)] -= q * part
                    sim.compteurs.partis_train += q * part
                elif noeud.type in ("magasin", "sanitaire"):
                    part = min(1.0, sim.dt / self.attente_magasin) * q
                    sim.pop[v][(dest, pmr)] -= part
                    quais = [x for x in sim.g.noeuds if sim.g.noeuds[x].type == "quai"]
                    nouvelle = self._tirer(sim, [(x, 1.0) for x in quais]) if quais and sim.rng.random() < .7 else SORTIE
                    sim.pop[v][(nouvelle, pmr)] += part


class ReglesMacro(Regles):
    """Macro-graphe : chaque source génère flux_generation pers/min, 80 % vers sa gare, 20 % vers les autres.
    Une gare absorbe ses voyageurs : chaque pas, Δt / attente_gare d'entre eux partent en train.

    `facteurs_gare` (facultatif) : multiplicateur propre à chaque gare (profil horaire réel), appliqué
    aux sources de cette gare en plus du facteur global. Absent → 1 pour toutes (comportement d'origine).
    Complexité d'un pas : O(S · G) (S sources, G gares)."""

    def __init__(self, facteur: float = 1.0, part_locale: float = .8, attente_gare: float = 8.0,
                 facteurs_gare: dict[str, float] | None = None) -> None:
        self.facteur, self.part_locale, self.attente_gare = facteur, part_locale, attente_gare
        self.facteurs_gare = facteurs_gare or {}

    def avant_mouvement(self, sim: Simulation) -> None:
        gares = [v for v, n in sim.g.noeuds.items() if n.type == "gare"]
        for v, n in sim.g.noeuds.items():
            if n.type != "source":
                continue
            locale = n.extra["gare"]
            q = n.extra["flux_generation"] * self.facteur * self.facteurs_gare.get(locale, 1.0) * sim.dt
            sim.injecter(v, locale, q * self.part_locale)
            autres = [x for x in gares if x != locale]
            for x in autres:
                sim.injecter(v, x, q * (1 - self.part_locale) / len(autres))

    def apres_mouvement(self, sim: Simulation) -> None:
        for v, n in sim.g.noeuds.items():
            if n.type != "gare":
                continue
            part = min(1.0, sim.dt / self.attente_gare)
            for k in [k for k in sim.pop[v] if k[0] == v]:
                q = sim.pop[v][k] * part
                sim.pop[v][k] -= q
                sim.compteurs.partis_train += q


def flux_entrees_gare(macro: Graphe, gare_id: str, g: Graphe) -> dict[str, float]:
    """Débit d'entrée (pers/min) de chaque sortie de la gare, d'après les sources du macro-graphe."""
    res = {}
    for v, n in g.noeuds.items():
        src = n.extra.get("connecte_a")
        if n.type == "sortie" and src in macro.noeuds and macro.noeuds[src].type == "source":
            res[v] = macro.noeuds[src].extra["flux_generation"]
    return res
