"""Visite 3D : nos données (graphe, niveaux, quais et portes OSM) -> géométrie 3D simple. PUR PYTHON.

Aucun import de pygame ni d'Ursina : la géométrie se construit et se teste sans fenêtre (tests/test_visite3d.py).
La couche Ursina (rendu.py) ne fait qu'afficher ce que ce module produit. Aucune donnée du graphe n'est
modifiée : c'est une autre façon de dessiner les mêmes zones et les mêmes couloirs.

Repère 3D (celui d'Ursina) : x à droite, y vers le haut, z vers l'avant, en mètres. Le plan OSM (x est, y nord)
est tourné pour que les quais principaux aillent vers +z, têtes de quai du côté des z faibles (on entre par les
halls et l'on regarde les quais devant soi).

Ce qui est construit (des pavés : 8 sommets, une couleur = une clé de style.VISITE3D, la palette 3D) :
- un SOL par zone (halls, commerces, WC, sorties), à la hauteur de son niveau (niveau × H_NIVEAU) ;
- chaque QUAI à sa place réelle OSM (centre, orientation, longueur ; largeur au plus LARGEUR_QUAI_MAX), en
  relief au-dessus de la fosse des voies (ballast, rails) ;
- un COULOIR (bande) pour chaque arête entre deux zones d'un même niveau ;
- une RAMPE (escalier, escalator, rampe) pour chaque arête qui change de niveau : elle part d'une trémie
  (ouverture) découpée dans le sol du haut, à la position réelle de l'accès sur le quai, pente au plus
  PENTE_MAX, puis une bande rejoint la zone du bas ;
- une colonne pour chaque ascenseur (décor : on ne le prend pas à pied) ;
- des PANNEAUX : nom de chaque sortie (au-dessus de sa porte), nom des halls ;
- les points de TÉLÉPORTATION (halls, quais) et le contour de chaque sol pour la mini-carte ;
- l'AMBIANCE (décor seulement, jamais une donnée) : bande d'éveil le long des quais, traverses, quelques trains
  garés (génériques, sans logo), marches avec liseré, murs du bâtiment d'après son contour OSM (ouverts là où
  un sol le traverse : sorties, couloirs, quais), verrière (arches régulières, piliers sur l'axe des quais,
  vitrage), panneaux suspendus (voies, sorties), bancs, un tableau des départs dans le hall principal.

Hypothèses (affichage seulement) : halls, mezzanines, commerces et WC n'ont pas de position OSM ; ils sont
estimés (positions.json), et ceux du niveau des quais qui tomberaient sur un quai vont devant les têtes de quai.
Sans positions.json : coordonnées du plan schématique (repli).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .. import conventions as C
from .. import fond as F
from ..core.graphe import Graphe, charger_gare
from ..ui import etages as E

H_NIVEAU = 6.0            # m entre deux niveaux
LARGEUR_QUAI_MAX = 9.0    # m (OSM réunit parfois deux quais voisins)
EPAISSEUR = 0.4           # m, épaisseur des sols
FOSSE = 1.1               # m, profondeur de la fosse des voies sous le quai
PENTE_MAX = math.radians(32)   # pente des escaliers et rampes
LARGEUR_ESCALIER = 3.0    # m
MARCHE_MAX = 0.6          # m : on ne descend pas plus d'un coup (au-delà : bord du sol, on s'arrête)
PASSAGES_A_PIED = {"couloir", "escalier", "escalator", "rampe", "tapis_roulant"}
HAUTEUR_MARCHE = 0.18     # m, marches dessinées (on marche sur la rampe invisible qui passe par leurs nez)
DECALAGE_VOIE = 1.8       # m, du bord du quai à l'axe de la voie
ECART_RAIL = 0.72         # m, demi-écartement des rails
PAS_TRAVERSE = 2.2        # m (stylisé)
LONGUEUR_VOITURE = 24.0   # m, une voiture de train
H_MUR = 14.0              # m, murs du bâtiment
PAS_ARCHE = 12.0          # m entre deux arches de la verrière
H_PILIER = 9.0            # m, naissance des arches
PORTEE_MIN = 28.0         # m, écart minimal entre deux piliers (sur l'axe des quais)
SEGMENTS_ARCHE = 10
CASE = 8.0                # m, cases de l'index des sols


Point = tuple[float, float, float]


@dataclass
class Prisme:
    """Pavé à 8 sommets : 0-3 le dessous, 4-7 le dessus (même ordre). Marchable : on peut marcher sur son
    dessus ; solide : on ne le traverse pas (commerces, portes, ascenseurs)."""
    sommets: list[Point]
    genre: str
    couleur: str              # jeton de couleur du thème (style.SIGNALETIQUE)
    marchable: bool = False
    solide: bool = False
    zone: str | None = None
    arete: int | None = None
    visible: bool = True      # False : sert à marcher (rampe sous les marches), pas dessiné

    def dessus(self) -> list[Point]:
        return self.sommets[4:]

    def hauteur_en(self, x: float, z: float) -> float | None:
        """Hauteur du dessus au point (x, z), None si le point n'est pas au-dessus du pavé. O(1)."""
        q = [(p[0], p[2]) for p in self.dessus()]
        signe = 0
        for (ax, az), (bx, bz) in zip(q, q[1:] + q[:1]):
            c = (bx - ax) * (z - az) - (bz - az) * (x - ax)
            if abs(c) < 1e-9:
                continue
            s = 1 if c > 0 else -1
            if signe and s != signe:
                return None
            signe = s
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = self.dessus()[:3]
        ux, uy, uz = x1 - x0, y1 - y0, z1 - z0
        vx, vy, vz = x2 - x0, y2 - y0, z2 - z0
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        if abs(ny) < 1e-9:
            return None
        return y0 - (nx * (x - x0) + nz * (z - z0)) / ny


@dataclass
class Panneau:
    texte: str
    position: Point
    genre: str                # « sortie », « zone », « voie », « direction », « tableau »
    taille: float = 1.0
    fond: str = "signal"      # clé de style.VISITE3D
    cap: float | None = None  # None : tourné vers le visiteur ; sinon la face lisible regarde (sin cap, cos cap)
    suspendu: bool = False    # deux tiges au-dessus du panneau


@dataclass
class Scene3D:
    gare: str
    prismes: list[Prisme] = field(default_factory=list)
    panneaux: list[Panneau] = field(default_factory=list)
    teleports: list[tuple[str, Point, float]] = field(default_factory=list)   # (nom, position, cap en degrés)
    niveaux: dict[float, float] = field(default_factory=dict)                # niveau -> hauteur y (m)
    empreintes: list[tuple[float, str, list[tuple[float, float]]]] = field(default_factory=list)  # (y, genre, poly)
    rampes: list[tuple[int, Point, Point]] = field(default_factory=list)     # (arête, haut, bas)
    ascenseurs: list[int] = field(default_factory=list)
    zones: dict[str, Point] = field(default_factory=dict)                   # centre de chaque zone (sol)
    vitrage: list[list[Point]] = field(default_factory=list)                # quadrilatères vitrés (verrière)
    contour: list[list[tuple[float, float]]] = field(default_factory=list)  # bâtiment (x, z), OSM ou repli
    contour_osm: bool = False
    depart: tuple[Point, float] = ((0.0, 0.0, 0.0), 0.0)

    def _cases(self) -> dict:
        """Index des pavés marchables par cases de CASE m, complété avec les pavés ajoutés depuis. O(nouveaux)."""
        if not hasattr(self, "_index"):
            self._index = [0, {}]
        n, cases = self._index
        for p in self.prismes[n:]:
            if not p.marchable:
                continue
            xs, zs = [s[0] for s in p.sommets], [s[2] for s in p.sommets]
            for i in range(int(math.floor(min(xs) / CASE)), int(math.floor(max(xs) / CASE)) + 1):
                for j in range(int(math.floor(min(zs) / CASE)), int(math.floor(max(zs) / CASE)) + 1):
                    cases.setdefault((i, j), []).append(p)
        self._index[0] = len(self.prismes)
        return cases

    def sol_sous(self, x: float, z: float, y_max: float) -> tuple[float, Prisme] | None:
        """Le sol sous (x, z) le plus haut qui ne dépasse pas y_max (marche comprise) : (hauteur, pavé), None
        s'il n'y en a pas. O(k), k pavés marchables dans la case de (x, z) (index par cases)."""
        res = None
        for p in self._cases().get((int(math.floor(x / CASE)), int(math.floor(z / CASE))), ()):
            h = p.hauteur_en(x, z)
            if h is not None and h <= y_max + 1e-6 and (res is None or h > res[0]):
                res = (h, p)
        return res

    def hauteur_sol(self, x: float, z: float, y_max: float) -> float | None:
        s = self.sol_sous(x, z, y_max)
        return None if s is None else s[0]

    def emprise(self) -> tuple[float, float, float, float]:
        xs = [x for _, _, poly in self.empreintes for x, _ in poly]
        zs = [z for _, _, poly in self.empreintes for _, z in poly]
        return min(xs), min(zs), max(xs), max(zs)


# -- géométrie de base ------------------------------------------------------------------------------------
def pave(cx: float, cz: float, y_haut: float, longueur: float, largeur: float, cap: float, epaisseur: float,
         **kw) -> Prisme:
    """Pavé horizontal : centre (cx, cz), dessus à y_haut, longueur selon l'axe `cap` (radians, 0 = +z)."""
    ez = (math.sin(cap), math.cos(cap))
    ex = (math.cos(cap), -math.sin(cap))
    coins = []
    for su, sv in ((-1, -1), (-1, 1), (1, 1), (1, -1)):
        coins.append((cx + ez[0] * su * longueur / 2 + ex[0] * sv * largeur / 2,
                      cz + ez[1] * su * longueur / 2 + ex[1] * sv * largeur / 2))
    bas = [(x, y_haut - epaisseur, z) for x, z in coins]
    haut = [(x, y_haut, z) for x, z in coins]
    return Prisme(bas + haut, **kw)


def rampe(p0: tuple[float, float], y0: float, p1: tuple[float, float], y1: float, largeur: float,
          epaisseur: float = EPAISSEUR, **kw) -> Prisme:
    """Rampe (escalier) de p0 (hauteur y0) à p1 (hauteur y1), dessus incliné."""
    dx, dz = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dz) or 1.0
    nx, nz = dz / L * largeur / 2, -dx / L * largeur / 2
    haut = [(p0[0] - nx, y0, p0[1] - nz), (p0[0] + nx, y0, p0[1] + nz),
            (p1[0] + nx, y1, p1[1] + nz), (p1[0] - nx, y1, p1[1] - nz)]
    bas = [(x, y - epaisseur, z) for x, y, z in haut]
    return Prisme(bas + haut, **kw)


def poutre(a: Point, b: Point, larg: float, haut: float, **kw) -> Prisme:
    """Poutre de section larg × haut entre deux points 3D (arches, tiges, longerons). O(1)."""
    d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    n = (d[2], 0.0, -d[0])                          # horizontale, perpendiculaire à d
    ln = math.hypot(n[0], n[2])
    n = (1.0, 0.0, 0.0) if ln < 1e-9 else (n[0] / ln, 0.0, n[2] / ln)
    u = (n[1] * d[2] - n[2] * d[1], n[2] * d[0] - n[0] * d[2], n[0] * d[1] - n[1] * d[0])
    lu = math.sqrt(sum(c * c for c in u)) or 1.0
    u = tuple(c / lu for c in u)
    if u[1] < 0:
        u = tuple(-c for c in u)

    def pt(o, sn, su):
        return tuple(o[k] + n[k] * sn * larg / 2 + u[k] * su * haut / 2 for k in range(3))
    bas = [pt(a, -1, -1), pt(a, 1, -1), pt(b, 1, -1), pt(b, -1, -1)]
    dessus = [pt(a, -1, 1), pt(a, 1, 1), pt(b, 1, 1), pt(b, -1, 1)]
    return Prisme(bas + dessus, **kw)


def sol_niveau(z: float) -> str:
    """Clé de couleur du sol d'un niveau (une teinte par niveau, comme les plateaux de la vue Étages)."""
    return f"sol{max(-4, min(1, int(round(z))))}"


@dataclass
class Dalle:
    """Sol rectangulaire d'une zone (ou d'un quai), avec ses trémies. u : le long de l'axe `cap` (longueur),
    v : en travers (largeur)."""
    zone: str
    cx: float
    cz: float
    y: float
    longueur: float
    largeur: float
    cap: float
    genre: str
    couleur: str
    epaisseur: float = EPAISSEUR
    tremies: list[tuple[float, float, float, float]] = field(default_factory=list)   # (u0, u1, v0, v1)

    def point(self, u: float, v: float = 0.0) -> tuple[float, float]:
        return (self.cx + math.sin(self.cap) * u + math.cos(self.cap) * v,
                self.cz + math.cos(self.cap) * u - math.sin(self.cap) * v)

    def local(self, x: float, z: float) -> tuple[float, float]:
        dx, dz = x - self.cx, z - self.cz
        return (dx * math.sin(self.cap) + dz * math.cos(self.cap), dx * math.cos(self.cap) - dz * math.sin(self.cap))

    def contient(self, x: float, z: float, marge: float = 0.0) -> bool:
        u, v = self.local(x, z)
        return abs(u) <= self.longueur / 2 + marge and abs(v) <= self.largeur / 2 + marge

    def bord_vers(self, x: float, z: float) -> tuple[float, float]:
        """Le point du bord de la dalle sur la demi-droite centre -> (x, z) (le centre si (x, z) est dedans)."""
        u, v = self.local(x, z)
        if abs(u) <= self.longueur / 2 and abs(v) <= self.largeur / 2:
            return (x, z)
        t = min(self.longueur / 2 / abs(u) if abs(u) > 1e-9 else math.inf,
                self.largeur / 2 / abs(v) if abs(v) > 1e-9 else math.inf)
        return self.point(u * t, v * t)

    def ajouter_tremie(self, u0: float, u1: float, larg: float) -> bool:
        u0, u1 = min(u0, u1), max(u0, u1)
        if any(u0 < b + 1 and u1 > a - 1 for a, b, _, _ in self.tremies):
            return False          # deux trémies se chevauchent : la seconde rampe n'est pas ajoutée
        self.tremies.append((u0, u1, -larg / 2, larg / 2))
        return True

    def couper(self, coins: list[tuple[float, float]]) -> None:
        """Trémie d'une rampe venue d'ailleurs (sols qui se recouvrent, quais OSM réunis) : le rectangle
        englobant de ses coins, dans le repère de la dalle, réuni à une trémie qu'il chevauche."""
        loc = [self.local(x, z) for x, z in coins]
        u0, u1 = min(u for u, _ in loc), max(u for u, _ in loc)
        v0, v1 = min(v for _, v in loc), max(v for _, v in loc)
        L2, W2 = self.longueur / 2, self.largeur / 2
        if u1 < -L2 or u0 > L2 or v1 < -W2 or v0 > W2:
            return
        for k, (a, b, c, d) in enumerate(self.tremies):
            if u0 < b and u1 > a:
                self.tremies[k] = (min(a, u0), max(b, u1), min(c, v0), max(d, v1))
                return
        self.tremies.append((u0, u1, max(v0, -W2), min(v1, W2)))

    def morceaux(self) -> list[Prisme]:
        """La dalle découpée autour de ses trémies : bandes pleines entre les trémies, bandes latérales le long
        de chaque trémie. O(t log t)."""
        kw = dict(genre=self.genre, couleur=self.couleur, marchable=True, zone=self.zone)
        res = []
        L2, W2 = self.longueur / 2, self.largeur / 2

        def bloc(u0, u1, v0, v1):
            if u1 - u0 > .05 and v1 - v0 > .05:
                cx, cz = self.point((u0 + u1) / 2, (v0 + v1) / 2)
                res.append(pave(cx, cz, self.y, u1 - u0, v1 - v0, self.cap, self.epaisseur, **kw))
        u = -L2
        for a, b, v0, v1 in sorted(self.tremies):
            a, b = max(a, -L2), min(b, L2)
            bloc(u, a, -W2, W2)
            bloc(a, b, -W2, v0)
            bloc(a, b, v1, W2)
            u = b
        bloc(u, L2, -W2, W2)
        return res

    def empreinte(self) -> list[tuple[float, float]]:
        return [self.point(su * self.longueur / 2, sv * self.largeur / 2)
                for su, sv in ((-1, -1), (-1, 1), (1, 1), (1, -1))]


# -- construction de la scène --------------------------------------------------------------------------------
def _positions(g: Graphe, gid: str) -> tuple[dict, set[str]]:
    """Positions (m) de chaque zone : positions.json (quais et portes OSM, le reste estimé) ; sinon le plan
    schématique (repli). Renvoie aussi les zones placées d'après OSM (jamais déplacées)."""
    P = F.positions(gid)
    if P and all(v in P for v in g.noeuds):
        fixes = {v for v, p in P.items() if str(p.get("source", "")).startswith("OSM")}
        return P, fixes
    res = {}
    for v, n in g.noeuds.items():
        p = {"x": n.x, "y": n.y}
        if n.type == "quai" and "plan" in n.extra:
            p.update(angle=90.0 if n.extra["plan"]["sens"] < 0 else -90.0, longueur=n.extra["plan"]["longueur"],
                     largeur=6.0)
        res[v] = p
    return res, set()


def _taille_zone(n) -> tuple[float, float]:
    """(longueur selon z, largeur selon x) du sol d'une zone, en m."""
    if n.type == "carrefour":
        aire = max(150.0, n.capacite_max * 1.6)
        larg = min(70.0, max(14.0, math.sqrt(aire * 1.6)))
        return min(60.0, max(12.0, aire / larg)), larg
    if n.type == "sortie":
        return 8.0, 8.0
    return 10.0, 10.0


def construire(gid: str, g: Graphe | None = None) -> Scene3D:
    """La scène 3D d'une gare. O(n + m + t log t). N'écrit rien, ne modifie pas le graphe."""
    g = g or charger_gare(gid)
    niv = E.niveaux(g, gid) or {v: (float(n.extra.get("niveau", 0) or 0), False) for v, n in g.noeuds.items()}
    P, fixes = _positions(g, gid)
    sc = Scene3D(gare=gid)
    z_de = {v: niv[v][0] for v in g.noeuds}
    y_de = {v: z * H_NIVEAU for v, z in z_de.items()}
    sc.niveaux = {z: z * H_NIVEAU for z in sorted(set(z_de.values()))}

    # 1. quais : bouts réels (tête = le bout le plus proche de la zone où mène un accès de tête)
    bouts = {}
    for v, n in g.noeuds.items():
        q = P[v]
        if n.type != "quai" or "angle" not in q:
            continue
        a = math.radians(q["angle"])
        dx, dy = math.cos(a) * q["longueur"] / 2, math.sin(a) * q["longueur"] / 2
        b1, b2 = (q["x"] + dx, q["y"] + dy), (q["x"] - dx, q["y"] - dy)
        tetes = [a_.cible if a_.source == v else a_.source for a_ in g.aretes if v in (a_.source, a_.cible)
                 and any(x.get("type") == "tete" for x in a_.extra.get("acces", []))]
        tete = min((b1, b2), key=lambda b: math.dist(b, (P[tetes[0]]["x"], P[tetes[0]]["y"]))) if tetes else b1
        bouts[v] = (tete, b2 if tete == b1 else b1, min(float(q.get("largeur", 6.0)), LARGEUR_QUAI_MAX))
    compte: dict = {}
    for v in bouts:
        compte[z_de[v]] = compte.get(z_de[v], 0) + 1
    zq = max(compte, key=lambda z: (compte[z], z)) if compte else 0.0
    principaux = [v for v in bouts if z_de[v] == zq]
    mx = sum((q_[0] - t[0]) / (math.dist(t, q_) or 1) for t, q_, _ in (bouts[v] for v in principaux))
    my = sum((q_[1] - t[1]) / (math.dist(t, q_) or 1) for t, q_, _ in (bouts[v] for v in principaux))
    theta = math.pi / 2 - math.atan2(my, mx) if principaux else 0.0
    ct, st = math.cos(theta), math.sin(theta)

    def tourner(x, y):   # plan (est, nord) -> 3D (x, z) : les quais vers +z
        return (x * ct - y * st, x * st + y * ct)

    pos = {v: tourner(P[v]["x"], P[v]["y"]) for v in g.noeuds}
    dalles: dict[str, Dalle] = {}
    for v, (t, q_, larg) in bouts.items():
        T, Q = tourner(*t), tourner(*q_)
        L = math.dist(T, Q)
        cap = math.atan2(Q[0] - T[0], Q[1] - T[1])
        dalles[v] = Dalle(v, (T[0] + Q[0]) / 2, (T[1] + Q[1]) / 2, y_de[v], L, larg, cap, "quai", "beton",
                          epaisseur=FOSSE)
        pos[v] = ((T[0] + Q[0]) / 2, (T[1] + Q[1]) / 2)

    # 2. les autres zones : un sol ; au niveau des quais, rien sur un quai (les halls devant les têtes)
    tetes = [dalles[v].point(-dalles[v].longueur / 2) for v in principaux]
    z_tetes = min((z for _, z in tetes), default=0.0)
    x_min = min((x for x, _ in tetes), default=-50.0)
    x_max = max((x for x, _ in tetes), default=50.0)
    for v, n in g.noeuds.items():
        if v in dalles:
            continue
        lz, lx = _taille_zone(n)
        x, z = pos[v]
        if v not in fixes and z_de[v] == zq and principaux:
            sur_quai = any(d.contient(x, z, max(lx, lz) / 2) for k, d in dalles.items() if z_de[k] == zq)
            if n.type == "carrefour":
                x, z = min(max(x, x_min), x_max), z_tetes - lz / 2 - 6
            elif sur_quai:
                z = z_tetes - 6 - lz / 2 - 12
        genre = {"carrefour": "hall", "magasin": "commerce", "sanitaire": "wc", "sortie": "sortie"}.get(n.type, "zone")
        dalles[v] = Dalle(v, x, z, y_de[v], lz, lx, 0.0, genre, sol_niveau(z_de[v]))
    _ecarter(dalles, z_de, fixes)
    for v, d in dalles.items():
        pos[v] = (d.cx, d.cz)
        sc.zones[v] = (d.cx, d.y, d.cz)

    # 3. couloirs : même niveau -> bande ; autre niveau -> rampe depuis une trémie du sol du haut ; ascenseur
    bandes = []
    a_couper: list = []   # (zone du haut, hauteur, coins) de chaque rampe
    paliers: list[Dalle] = []
    departs: dict[str, list] = {}   # départs de rampe hors trémie, par zone : deux escaliers côte à côte
    for i, a in enumerate(g.aretes):
        A, B = a.source, a.cible
        if a.type_passage == "ascenseur":
            haut = A if y_de[A] >= y_de[B] else B
            bx, bz = dalles[haut].bord_vers(*pos[B if haut == A else A])
            h = abs(y_de[A] - y_de[B]) + 3.0
            sc.prismes.append(pave(bx, bz, max(y_de[A], y_de[B]) + 3.0, 2.2, 2.2, 0.0, h, genre="ascenseur",
                                   couleur="ascenseur", solide=True, arete=i))
            sc.ascenseurs.append(i)
            continue
        if a.type_passage not in PASSAGES_A_PIED:
            continue
        larg = max(3.0, min(10.0, float(a.largeur or 3.0)))
        if abs(y_de[A] - y_de[B]) < 1e-6:
            pa, pb = _ancre(dalles[A], a, pos[B]), _ancre(dalles[B], a, pos[A])
            # sur un quai, le quai est le sol : le couloir s'arrête là où il y entre (jamais le long du quai)
            if dalles[B].genre == "quai":
                pb = _entree(dalles[B], pa, pb)
            if dalles[A].genre == "quai":
                pa = _entree(dalles[A], pb, pa)
            if math.dist(pa, pb) > .5:
                bandes.append((pa, pb, y_de[A], larg, i))
            continue
        U, Lz = (A, B) if y_de[A] > y_de[B] else (B, A)
        propre = False
        du = y_de[U] - y_de[Lz]
        lr = du / math.tan(PENTE_MAX)
        w = min(LARGEUR_ESCALIER, max(1.5, dalles[U].largeur - 2))
        d = dalles[U]
        acces = [x for x in a.extra.get("acces", []) if x.get("type") not in ("tete", "ascenseur")]
        if d.genre == "quai" and acces and d.longueur > lr + 4:
            u0 = -d.longueur / 2 + acces[0].get("part", .5) * d.longueur
            vers = 1 if u0 + lr <= d.longueur / 2 - 1 else -1
            u0 = max(-d.longueur / 2 + 1, min(d.longueur / 2 - 1 - lr, u0)) if vers > 0 else \
                min(d.longueur / 2 - 1, max(-d.longueur / 2 + 1 + lr, u0))
            if not d.ajouter_tremie(u0, u0 + vers * lr, w):
                continue
            p0, p1 = d.point(u0), d.point(u0 + vers * lr)
        elif d.genre != "quai" and d.longueur > lr + 2 and d.largeur > w + 1:
            # trémie dans le sol du haut, dans l'axe qui mène vers la zone du bas
            ub, _ = d.local(*pos[Lz])
            vers = 1 if ub >= 0 else -1
            # la trémie part du centre si elle y tient, sinon elle recule pour rester dans le sol
            u0 = min(0.0, d.longueur / 2 - 1 - lr) if vers > 0 else max(0.0, -d.longueur / 2 + 1 + lr)
            if not d.ajouter_tremie(u0, u0 + vers * lr, w):
                continue
            p0, p1 = d.point(u0), d.point(u0 + vers * lr)
        else:   # petit sol (sortie, commerce) : la rampe part de son bord, à l'extérieur
            propre = True
            p0 = d.bord_vers(*pos[Lz])
            ux, uz = pos[Lz][0] - p0[0], pos[Lz][1] - p0[1]
            n_ = math.hypot(ux, uz) or 1.0
            p1 = (p0[0] + ux / n_ * lr, p0[1] + uz / n_ * lr)
            for _ in range(8):   # un escalier déjà parti d'ici : celui-ci part à côté (jamais l'un sur l'autre)
                if all(math.dist(p0, q) >= w + 1 for q in departs.get(U, [])):
                    break
                ox, oz = uz / n_ * (w + 1), -ux / n_ * (w + 1)
                p0, p1 = (p0[0] + ox, p0[1] + oz), (p1[0] + ox, p1[1] + oz)
            departs.setdefault(U, []).append(p0)
        r = rampe(p0, y_de[U], p1, y_de[Lz], w, genre="escalier", couleur="escalier", marchable=True, arete=i,
                  visible=False)
        sc.prismes.append(r)
        sc.prismes += _marches(p0, y_de[U], p1, y_de[Lz], w, i, a.type_passage == "escalator")
        sc.rampes.append((i, (p0[0], y_de[U], p0[1]), (p1[0], y_de[Lz], p1[1])))
        # le sol du haut s'ouvre au-dessus de la rampe (le sien aussi si la rampe part de son bord)
        a_couper.append((None if propre else U, y_de[U], [(x, z) for x, _, z in r.dessus()]))
        cap_r = math.atan2(p1[0] - p0[0], p1[1] - p0[1])   # palier au pied : on peut tourner vers la zone du bas
        paliers.append(Dalle(f"#{i}", p1[0] + math.sin(cap_r) * w / 2, p1[1] + math.cos(cap_r) * w / 2,
                             y_de[Lz] - .03, w, w + 1, cap_r, "couloir", sol_niveau(z_de[Lz])))
        fin = _ancre(dalles[Lz], a, p1)
        if dalles[Lz].genre == "quai":
            fin = _entree(dalles[Lz], p1, fin)
        if math.dist(p1, fin) > .5:
            bandes.append((p1, fin, y_de[Lz], w, i))
    couloirs = []
    for p0, p1, y, larg, i in bandes:   # un peu sous les sols : aucun scintillement là où ils se recouvrent
        cap = math.atan2(p1[0] - p0[0], p1[1] - p0[1])
        couloirs.append(Dalle(f"#{i}", (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2, y - .03,
                              math.dist(p0, p1) + larg * .5, larg, cap, "couloir", sol_niveau(y / H_NIVEAU)))
    couloirs += paliers
    # tout sol du niveau du haut posé sur une rampe (le sien, un quai voisin, un couloir) s'ouvre au-dessus
    for U, y, coins in a_couper:
        for k, d in list(dalles.items()) + [(c.zone, c) for c in couloirs]:
            if k != U and abs(d.y - y) < .05:
                d.couper(coins)
    for d in list(dalles.values()) + couloirs:
        morceaux = d.morceaux()
        if d.genre == "couloir":
            for m in morceaux:
                m.zone, m.arete = None, int(d.zone[1:])
        sc.prismes += morceaux
        sc.empreintes.append((d.y if d.genre != "couloir" else d.y + .03, d.genre, d.empreinte()))

    # 4. voies : fosse (ballast) sous les quais de chaque niveau ; pour chaque quai, une voie de chaque côté
    #    (deux rails sur des traverses) ; quelques trains garés (décor générique)
    fosses = []
    for z in {z_de[v] for v in bouts}:
        qs = [dalles[v] for v in bouts if z_de[v] == z]
        pts = [p for d in qs for p in d.empreinte()]
        x0, x1 = min(p[0] for p in pts) - 7, max(p[0] for p in pts) + 7
        z0, z1 = min(p[1] for p in pts), max(p[1] for p in pts) + 8
        y = z * H_NIVEAU - FOSSE
        fosses.append((x0, x1, z0, z1, y))
        sc.prismes.append(pave((x0 + x1) / 2, (z0 + z1) / 2, y, z1 - z0, x1 - x0, 0.0, .3, genre="ballast",
                               couleur="ballast"))
        for d in qs:
            for cote in (-1, 1):
                sc.prismes += _voie(d, cote, y)
    occupees: list = []   # points des trains déjà garés
    for k, v in enumerate(sorted(principaux, key=lambda q: dalles[q].cx)):
        if k % 3 == 2:   # deux quais sur trois : un train garé, sur une voie libre (aucun sol, aucun train)
            continue
        d, y = dalles[v], z_de[v] * H_NIVEAU - FOSSE
        for cote in (1, -1):
            vc = cote * (d.largeur / 2 + DECALAGE_VOIE)
            pts = [d.point(u, vc + e) for u in range(int(-d.longueur / 2 + 10), int(d.longueur / 2 - 4), 6)
                   for e in (-1.5, 0.0, 1.5)]
            libre = not any(_sol_a(sc, x, z, y + FOSSE + 2.0, 2.3) for x, z in pts)   # aucun sol près du quai
            if libre and all(math.dist(p, q) > 3 for p in pts[1::3] for q in occupees):
                sc.prismes += _train(d, y, sum(map(ord, v)) % 5 + 1, cote)
                occupees += pts[1::3]
                break
    for d in dalles.values():
        if d.genre == "quai":
            sc.prismes += _bandes_eveil(d)

    # 5. décor : commerces et WC (volumes), portes des sorties (montants + linteau), panneaux
    n_commerce = 0
    for v, n in g.noeuds.items():
        d = dalles[v]
        if n.type == "magasin":   # vitrine de couleur vive, et son nom sur une enseigne de la même couleur
            n_commerce += 1
            vit = f"vitrine_{(n_commerce - 1) % 6 + 1}"
            sc.prismes.append(pave(d.cx, d.cz, d.y + 3.2, 6.0, 6.0, 0.0, 3.2, genre="commerce", couleur=vit,
                                   solide=True, zone=v))
            sc.prismes.append(pave(d.cx, d.cz, d.y + 3.5, 6.3, 6.3, 0.0, .3, genre="commerce", couleur="poteau",
                                   zone=v))
            sc.panneaux.append(Panneau(n.nom, (d.cx, d.y + 4.4, d.cz), "zone", .8, fond=vit))
        elif n.type == "sanitaire":
            sc.prismes.append(pave(d.cx, d.cz, d.y + 2.8, 4.0, 4.0, 0.0, 2.8, genre="wc", couleur="wc",
                                   solide=True, zone=v))
            sc.panneaux.append(Panneau("WC", (d.cx, d.y + 3.6, d.cz), "zone", .8))
        elif n.type == "sortie":
            voisin = next((w for w in g.voisinage(v)), None)
            cap = math.atan2(d.cx - pos[voisin][0], d.cz - pos[voisin][1]) if voisin else 0.0   # vers l'extérieur
            for s in (-1, 1):
                px, pz = d.cx + math.cos(cap) * s * 2.2, d.cz - math.sin(cap) * s * 2.2
                sc.prismes.append(pave(px, pz, d.y + 3.4, .35, .35, cap, 3.4, genre="porte", couleur="sortie",
                                       solide=True, zone=v))
            sc.prismes.append(pave(d.cx, d.cz, d.y + 3.8, .35, 4.8, cap, .4, genre="porte", couleur="sortie", zone=v))
            # panneau vert (vert = sortie), lisible depuis l'intérieur ; texte blanc
            sc.panneaux.append(Panneau(C.nom_sortie(n.nom), (d.cx, d.y + 4.6, d.cz), "sortie", 1.0, fond="sortie",
                                       cap=math.degrees(cap) + 180))
            if voisin is not None and dalles[voisin].genre in ("hall", "zone", "couloir"):
                # direction : panneau suspendu au bord de la zone voisine, du côté de la sortie
                dv = dalles[voisin]
                bx, bz = dv.bord_vers(d.cx, d.cz)
                cx_, cz_ = dv.cx - bx, dv.cz - bz
                ln = math.hypot(cx_, cz_)
                if ln > 4 and math.dist((bx, bz), (d.cx, d.cz)) > 15:
                    bx, bz = bx + cx_ / ln * 2.5, bz + cz_ / ln * 2.5
                    sc.panneaux.append(Panneau(C.nom_sortie(n.nom), (bx, dv.y + 4.2, bz), "direction", .8,
                                               fond="sortie", cap=math.degrees(math.atan2(cx_, cz_)), suspendu=True))
        elif n.type == "carrefour":   # au bord du hall, côté quais : lisible en arrivant, pas au-dessus de soi
            sc.panneaux.append(Panneau(n.nom, (d.cx, d.y + 5.2, d.cz + d.longueur / 2), "zone", .7))
    # téléportation : chaque hall (et mezzanine, couloir…) puis chaque quai, sur un point où il y a vraiment
    # un sol (pas dans une trémie), tourné vers les quais (halls) ou le long du quai (quais)
    for v, d in sorted(dalles.items(), key=lambda kv: (kv[1].genre != "hall", -kv[1].y, kv[0])):
        if d.genre not in ("hall", "quai"):
            continue
        n = g.noeuds[v]
        nom = n.nom if d.genre == "hall" else f"Quai {C.numero_quai(n.extra.get('voies', []))}"
        essais = ([(-d.longueur / 2 + 4, 0.0), (-d.longueur / 2 + 8, 0.0), (0.0, 0.0)] if d.genre == "quai"
                  else [(-d.longueur / 3, 0.0), (0.0, d.largeur / 3), (0.0, -d.largeur / 3), (0.0, 0.0)])
        for u, w in essais:
            x, z = d.point(u, w)
            h = sc.hauteur_sol(x, z, d.y + .01)
            if h is not None and abs(h - d.y) < 1e-3:
                sc.teleports.append((nom, (x, d.y, z), math.degrees(d.cap) if d.genre == "quai" else 0.0))
                break
        if d.genre == "quai":   # numéro des voies : panneau suspendu en tête, lisible depuis les halls
            px, pz = d.point(-d.longueur / 2 + 2.0)
            sc.panneaux.append(Panneau(C.numero_quai(n.extra.get("voies", [])), (px, d.y + 3.6, pz), "voie", 1.0,
                                       cap=math.degrees(d.cap) + 180, suspendu=True))
    sc.depart = (sc.teleports[0][1], sc.teleports[0][2]) if sc.teleports else (((0.0, 0.0, 0.0)), 0.0)

    # 6. ambiance : bâtiment (murs, verrière), bancs, tableau des départs ; sous le niveau le plus bas, un fond
    #    sombre (on ne voit jamais le vide sous les souterrains)
    if min(sc.niveaux) < zq:
        x0, z0, x1, z1 = sc.emprise()
        yb = sc.niveaux[min(sc.niveaux)] - EPAISSEUR - .05
        sc.prismes.append(pave((x0 + x1) / 2, (z0 + z1) / 2, yb, z1 - z0 + 60, x1 - x0 + 60, 0.0, .2,
                               genre="fond", couleur="ballast"))
    y_q = zq * H_NIVEAU
    sc.contour, sc.contour_osm = _contour(gid, tourner, [dalles[v] for v in dalles if z_de[v] == zq])
    _murs(sc, y_q, fosses)
    _verriere(sc, y_q, [dalles[v] for v in principaux])
    halls = [v for v in dalles if dalles[v].genre == "hall" and z_de[v] == zq] or         [v for v in dalles if dalles[v].genre == "hall"]   # aucun hall au niveau des quais : le plus grand
    if halls:
        _tableau(sc, dalles[max(halls, key=lambda v: g.noeuds[v].capacite_max)], g, principaux)
    _bancs(sc, [dalles[v] for v in principaux] + [d for d in dalles.values() if d.genre == "hall"])
    return sc


# -- ambiance (décor) -----------------------------------------------------------------------------------------
def _marches(p0, y0: float, p1, y1: float, w: float, i: int, escalator: bool) -> list[Prisme]:
    """Les marches d'un escalier (gris foncé, liseré jaune au nez de chaque marche) ; un escalator a en plus
    ses deux rampes latérales. La rampe invisible passe par le milieu des marches. O(marches)."""
    n = max(2, round(abs(y0 - y1) / HAUTEUR_MARCHE))
    L = math.dist(p0, p1)
    cap = math.atan2(p1[0] - p0[0], p1[1] - p0[1])
    run, rise = L / n, (y0 - y1) / n
    res = []
    for k in range(n):
        top = y0 - (k + .5) * rise
        cx = p0[0] + (p1[0] - p0[0]) * (k + .5) / n
        cz = p0[1] + (p1[1] - p0[1]) * (k + .5) / n
        res.append(pave(cx, cz, top, run, w, cap, rise + .35, genre="marche", couleur="escalier", arete=i))
        f = (k + 1 - .035 / run) / n   # nez de la marche : le bord avant, du côté où l'on descend
        nx, nz = p0[0] + (p1[0] - p0[0]) * f, p0[1] + (p1[1] - p0[1]) * f
        res.append(pave(nx, nz, top + .012, .06, w + .02, cap, .06, genre="lisere", couleur="lisere", arete=i))
    if escalator:
        dx, dz = (p1[0] - p0[0]) / L, (p1[1] - p0[1]) / L
        for s in (-1, 1):
            o = (dz * s * (w / 2 + .1), -dx * s * (w / 2 + .1))
            res.append(rampe((p0[0] + o[0], p0[1] + o[1]), y0 + 1.0, (p1[0] + o[0], p1[1] + o[1]), y1 + 1.0, .15,
                             epaisseur=1.0, genre="rampe_escalator", couleur="poteau", arete=i))
    return res


def _voie(d: Dalle, cote: int, y: float) -> list[Prisme]:
    """Une voie le long du quai d : deux rails (gris métal) sur des traverses (brunes). O(longueur)."""
    vc = cote * (d.largeur / 2 + DECALAGE_VOIE)
    res = []
    n = int((d.longueur + 10) / PAS_TRAVERSE)
    for k in range(n + 1):
        cx, cz = d.point(-d.longueur / 2 - 5 + k * PAS_TRAVERSE, vc)
        res.append(pave(cx, cz, y + .12, .26, 2.4, d.cap, .12, genre="traverse", couleur="traverse"))
    for r in (-ECART_RAIL, ECART_RAIL):
        cx, cz = d.point(0.0, vc + r)
        res.append(pave(cx, cz, y + .3, d.longueur + 10, .1, d.cap, .18, genre="rail", couleur="rail"))
    return res


def _train(d: Dalle, y: float, couleur: int, cote: int = 1) -> list[Prisme]:
    """Un train garé le long du quai d (voie du côté `cote`) : voitures simples et GÉNÉRIQUES (aucun logo),
    caisse colorée, bandeau de vitres, toit gris, bas de caisse sombre. O(voitures)."""
    vc = cote * (d.largeur / 2 + DECALAGE_VOIE)
    yr = y + .3
    res = []
    u = -d.longueur / 2 + 10
    while u + LONGUEUR_VOITURE <= d.longueur / 2 - 4:
        cx, cz = d.point(u + LONGUEUR_VOITURE / 2, vc)
        kw = dict(genre="train")
        res.append(pave(cx, cz, yr + .9, LONGUEUR_VOITURE - 2, 2.6, d.cap, .85, couleur="poteau", **kw))
        res.append(pave(cx, cz, yr + 4.0, LONGUEUR_VOITURE, 2.95, d.cap, 3.1, couleur=f"train_{couleur}", **kw))
        res.append(pave(cx, cz, yr + 3.0, LONGUEUR_VOITURE - 1.4, 3.0, d.cap, .9, couleur="vitre_train", **kw))
        res.append(pave(cx, cz, yr + 4.3, LONGUEUR_VOITURE - .6, 2.5, d.cap, .3, couleur="toit_train", **kw))
        u += LONGUEUR_VOITURE + .8
    return res


def _bandes_eveil(d: Dalle) -> list[Prisme]:
    """Bande d'éveil (blanc / jaune pâle) le long des deux bords du quai, interrompue par les trémies."""
    res = []
    for s in (-1, 1):
        v = s * (d.largeur / 2 - .6)
        coupes = sorted((a, b) for a, b, v0, v1 in d.tremies if v0 - .3 < v < v1 + .3)
        u = -d.longueur / 2 + .3
        for a, b in coupes + [(d.longueur / 2 - .3, d.longueur / 2)]:
            if a - u > .5:
                cx, cz = d.point((u + a) / 2, v)
                res.append(pave(cx, cz, d.y + .012, a - u, .5, d.cap, .02, genre="eveil", couleur="eveil",
                                zone=d.zone))
            u = max(u, b)
    return res


def _contour(gid: str, tourner, sols: list[Dalle]) -> tuple[list[list[tuple[float, float]]], bool]:
    """Contour du bâtiment (x, z) : OSM (plans_fond.json, building=train_station) ; sinon (repli) le
    rectangle qui englobe les sols du niveau des quais, plus 6 m."""
    plan = F.plan(gid)
    if plan and plan.get("batiment"):
        return [[tourner(x, y) for x, y in poly] for poly in plan["batiment"] if len(poly) >= 3], True
    pts = [p for d in sols for p in d.empreinte()] or [(-50.0, -50.0), (50.0, 50.0)]
    x0, x1 = min(p[0] for p in pts) - 6, max(p[0] for p in pts) + 6
    z0, z1 = min(p[1] for p in pts) - 6, max(p[1] for p in pts) + 6
    return [[(x0, z0), (x1, z0), (x1, z1), (x0, z1)]], False


def _intervalles(contour, z: float) -> list[tuple[float, float]]:
    """Les intervalles de x à l'intérieur du contour sur la droite z (balayage, règle pair-impair)."""
    xs = []
    for poly in contour:
        for (ax, az), (bx, bz) in zip(poly, poly[1:] + poly[:1]):
            if (az <= z < bz) or (bz <= z < az):
                xs.append(ax + (z - az) / (bz - az) * (bx - ax))
    xs.sort()
    return [(xs[k], xs[k + 1]) for k in range(0, len(xs) - 1, 2) if xs[k + 1] - xs[k] > 1]


def _sol_a(sc: Scene3D, x: float, z: float, y: float, tol: float = .6) -> bool:
    h = sc.hauteur_sol(x, z, y + tol)
    return h is not None and h > y - tol


def _dedans(poly: list[tuple[float, float]], x: float, z: float) -> bool:
    """(x, z) dans le polygone (règle pair-impair). O(k)."""
    res = False
    for (ax, az), (bx, bz) in zip(poly, poly[1:] + poly[:1]):
        if (az > z) != (bz > z) and x < ax + (z - az) / (bz - az) * (bx - ax):
            res = not res
    return res


def _murs(sc: Scene3D, y_q: float, fosses: list) -> None:
    """Murs du bâtiment (pierre crème) le long de son contour, OUVERTS partout où un sol marchable du niveau
    des quais les traverse (sorties, couloirs, quais) et au-dessus des voies qui sortent de la gare.
    Décor : jamais solides (un mur n'est jamais sur un sol). O(longueur du contour · p)."""
    y0 = min(y_q - FOSSE - .3, min(sc.niveaux.values()) - EPAISSEUR)
    sols = [poly for y, _, poly in sc.empreintes if abs(y - y_q) < .5]
    for poly in sc.contour:
        for (ax, az), (bx, bz) in zip(poly, poly[1:] + poly[:1]):
            L = math.hypot(bx - ax, bz - az)
            if L < .5:
                continue
            ux, uz = (bx - ax) / L, (bz - az) / L
            travers = abs(ux) > abs(uz)       # mur en travers des voies (le bout de la gare)
            n = max(1, int(L / .5))
            ouvert = []
            for k in range(n + 1):
                t = k / n
                x, z = ax + (bx - ax) * t, az + (bz - az) * t
                o = any(_sol_a(sc, x + uz * e, z - ux * e, y_q) or any(_dedans(q, x + uz * e, z - ux * e) for q in sols)
                        for e in (-.9, 0.0, .9))
                if not o and travers:
                    o = any(f[0] <= x <= f[1] and f[2] <= z <= f[3] and abs(f[4] - (y_q - FOSSE)) < .1 for f in fosses)
                ouvert.append(o)
            k = 0
            while k <= n:
                if ouvert[k]:
                    k += 1
                    continue
                j = k
                while j + 1 <= n and not ouvert[j + 1]:
                    j += 1
                t0, t1 = k / n, j / n
                if (t1 - t0) * L > .4:
                    cx, cz = ax + (bx - ax) * (t0 + t1) / 2, az + (bz - az) * (t0 + t1) / 2
                    sc.prismes.append(pave(cx, cz, y_q + H_MUR, (t1 - t0) * L + .4, .8, math.atan2(ux, uz),
                                           H_MUR + y_q - y0, genre="mur", couleur="pierre"))
                    sc.prismes.append(pave(cx, cz, y_q + H_MUR + .6, (t1 - t0) * L + .4, 1.2, math.atan2(ux, uz),
                                           .6, genre="mur", couleur="pierre"))   # corniche
                k = j + 1


def _verriere(sc: Scene3D, y_q: float, quais: list[Dalle]) -> None:
    """Grande halle : tous les PAS_ARCHE m, une arche métallique par nef sur la largeur du bâtiment (piliers sur
    l'axe des quais, au moins PORTEE_MIN m entre deux) ; vitrage entre les arches ; longerons au faîte et à la
    naissance des arches. Un pilier n'est posé que sur un sol plein (jamais dans une trémie). O(arches · p)."""
    if not sc.contour:
        return
    zs = [z for poly in sc.contour for _, z in poly]
    tps = [p for _, p, _ in sc.teleports]
    z = min(zs) + PAS_ARCHE / 2
    while z < max(zs):
        for xa, xb in _intervalles(sc.contour, z):
            if xb - xa < 12:
                continue
            axes = []
            for d in quais:
                if abs(math.cos(d.cap)) < .5:
                    continue
                u = (z - d.cz) / math.cos(d.cap)
                if abs(u) < d.longueur / 2 - 3:
                    axes.append(d.cx + math.sin(d.cap) * u)
            bornes = [xa + .6]
            for x in sorted(axes):
                if x - bornes[-1] >= PORTEE_MIN and xb - .6 - x >= PORTEE_MIN * .7:
                    bornes.append(x)
            bornes.append(xb - .6)
            for k, x in enumerate(bornes):   # piliers
                bord = k in (0, len(bornes) - 1)
                plein = all(_sol_a(sc, x + 1.3 * math.cos(t), z + 1.3 * math.sin(t), y_q, .05)
                            for t in (0, 1.57, 3.14, 4.71)) and _sol_a(sc, x, z, y_q, .05)
                if not bord and not plein:
                    continue
                if any(math.dist((x, z), (p[0], p[2])) < 3 for p in tps):
                    continue
                sc.prismes.append(pave(x, z, y_q + H_PILIER, .7, .7, 0.0, H_PILIER + FOSSE + .3, genre="pilier",
                                       couleur="metal", solide=plein))
            for x0, x1 in zip(bornes, bornes[1:]):   # une arche par nef
                S = x1 - x0
                R = min(.3 * S, 13.0)
                prof = [(x0 + S * j / SEGMENTS_ARCHE, y_q + H_PILIER + R * math.sin(math.pi * j / SEGMENTS_ARCHE))
                        for j in range(SEGMENTS_ARCHE + 1)]
                for (xa_, ya_), (xb_, yb_) in zip(prof, prof[1:]):
                    sc.prismes.append(poutre((xa_, ya_, z), (xb_, yb_, z), .45, .6, genre="arche", couleur="metal"))
                    h = .35
                    sc.vitrage.append([(xa_, ya_ + h, z - PAS_ARCHE / 2), (xb_, yb_ + h, z - PAS_ARCHE / 2),
                                       (xb_, yb_ + h, z + PAS_ARCHE / 2), (xa_, ya_ + h, z + PAS_ARCHE / 2)])
                for xl, yl in (prof[0], prof[len(prof) // 2], prof[-1]):   # longerons
                    sc.prismes.append(poutre((xl, yl, z - PAS_ARCHE / 2), (xl, yl, z + PAS_ARCHE / 2), .3, .4,
                                             genre="arche", couleur="metal"))
        z += PAS_ARCHE


def _place_libre(sc: Scene3D, d: Dalle, u: float, v: float, demi_u: float, demi_v: float, marge: float = 1.5) -> bool:
    """Un objet de demi-taille (demi_u, demi_v) tient en (u, v) de la dalle d : sol plein tout autour (marge),
    loin des points de téléportation et des volumes solides."""
    for su in (-1, 0, 1):
        for sv in (-1, 0, 1):
            x, z = d.point(u + su * (demi_u + marge), v + sv * (demi_v + marge))
            if not _sol_a(sc, x, z, d.y, .05):
                return False
    x, z = d.point(u, v)
    if any(math.dist((x, z), (p[0], p[2])) < 4 for _, p, _ in sc.teleports):
        return False
    for p in sc.prismes:
        if p.solide and math.dist((x, z), (sum(s[0] for s in p.sommets) / 8, sum(s[2] for s in p.sommets) / 8)) < 4:
            return False
    return True


def _bancs(sc: Scene3D, dalles: list[Dalle]) -> None:
    """Quelques bancs : au milieu des quais (tous les 40 m, jamais devant une trémie), et dans les halls."""
    for d in dalles:
        if d.largeur < 5.5:
            continue
        if d.genre == "quai":
            places = [(u, 0.0) for u in [-d.longueur / 2 + 22 + 40 * k for k in range(int(d.longueur / 40))]
                      if u < d.longueur / 2 - 10]
        else:
            places = [(su * d.longueur / 4, sv * d.largeur / 4) for su in (-1, 1) for sv in (-1, 1)]
        for u, v in places:
            if not _place_libre(sc, d, u, v, 1.1, .4):
                continue
            x, z = d.point(u, v)
            sc.prismes.append(pave(x, z, d.y + .45, 2.0, .5, d.cap, .45, genre="banc", couleur="poteau", solide=True))
            sc.prismes.append(pave(x, z, d.y + .5, 2.1, .55, d.cap, .06, genre="banc", couleur="banc"))
            bx, bz = d.point(u, v + .22)
            sc.prismes.append(pave(bx, bz, d.y + 1.0, 2.1, .08, d.cap, .45, genre="banc", couleur="banc"))


def _tableau(sc: Scene3D, d: Dalle, g: Graphe, quais: list[str]) -> None:
    """Un tableau des départs dans le hall principal, côté quais, tourné vers l'entrée. Contenu générique : des
    heures et nos numéros de voies (aucune destination, aucune marque)."""
    for v in (d.largeur / 4, -d.largeur / 4, 0.0):
        u = d.longueur / 2 - 5
        if not _place_libre(sc, d, u, v, .5, 3.5, .5):
            continue
        if any(math.dist(d.point(u, v), (p[0], p[2])) < 12 for _, p, _ in sc.teleports):
            continue
        x, z = d.point(u, v)
        for s in (-1, 1):
            px, pz = d.point(u, v + s * 3.0)
            sc.prismes.append(pave(px, pz, d.y + 3.4, .25, .25, 0.0, 3.4, genre="tableau", couleur="poteau",
                                   solide=True))
        sc.prismes.append(pave(x, z, d.y + 6.2, .35, 7.4, d.cap, 2.9, genre="tableau", couleur="tableau"))
        voies = [C.numero_quai(g.noeuds[q].extra.get("voies", [])) for q in quais[:6]]
        lignes = ["Départs"] + [f"{C.heure(14 + (5 + 12 * k) / 60)}     Voie {n}" for k, n in enumerate(voies)]
        sc.panneaux.append(Panneau("\n".join(lignes), (x, d.y + 4.75, z - .2), "tableau", .55, fond="tableau",
                                   cap=180.0))
        return



def _ancre(d: Dalle, a, vers: tuple[float, float]) -> tuple[float, float]:
    """Où un couloir touche le sol d : sur un quai, à son accès réel (part le long du quai) ; ailleurs, au bord
    du sol en direction de l'autre bout."""
    if d.genre == "quai":
        acces = a.extra.get("acces") or []
        part = sum(x.get("part", .5) for x in acces) / len(acces) if acces else 0.0
        return d.point(-d.longueur / 2 + part * d.longueur)
    return d.bord_vers(*vers)


def _entree(d: Dalle, p: tuple[float, float], q: tuple[float, float]) -> tuple[float, float]:
    """Le premier point du segment p -> q qui est sur la dalle d (q s'il n'y entre pas ; p s'il y est déjà).
    Découpage de Liang-Barsky dans le repère de la dalle. O(1)."""
    (u0, v0), (u1, v1) = d.local(*p), d.local(*q)
    t0, t1 = 0.0, 1.0
    for a, b, lim in ((u0, u1 - u0, d.longueur / 2), (v0, v1 - v0, d.largeur / 2)):
        for sens in (-1, 1):   # sens * (a + t b) <= lim
            num, den = lim - sens * a, sens * b
            if abs(den) < 1e-12:
                if num < 0:
                    return q
            elif den > 0:
                t1 = min(t1, num / den)
            else:
                t0 = max(t0, num / den)
    if t0 > t1:
        return q
    return (p[0] + (q[0] - p[0]) * t0, p[1] + (q[1] - p[1]) * t0)


def _ecarter(dalles: dict[str, Dalle], z_de: dict, fixes: set[str]) -> None:
    """Deux sols d'un même niveau qui se recouvrent sont écartés (le plus petit bouge, jamais un quai ni une
    porte OSM). Affichage seulement. Quelques passes, O(p · k²)."""
    vs = [v for v, d in dalles.items() if d.genre != "quai"]
    for _ in range(8):
        bouge = False
        for i, a in enumerate(vs):
            for b in vs[i + 1:]:
                da, db = dalles[a], dalles[b]
                if z_de[a] != z_de[b]:
                    continue
                ox = (da.largeur + db.largeur) / 2 + 1 - abs(da.cx - db.cx)
                oz = (da.longueur + db.longueur) / 2 + 1 - abs(da.cz - db.cz)
                if ox <= 0 or oz <= 0 or (a in fixes and b in fixes):
                    continue
                m, f = (a, b) if (a not in fixes and (b in fixes or da.largeur * da.longueur <= db.largeur * db.longueur)) \
                    else (b, a)
                dm, df = dalles[m], dalles[f]
                if ox <= oz:
                    dm.cx += ox if dm.cx >= df.cx else -ox
                else:
                    dm.cz += oz if dm.cz >= df.cz else -oz
                bouge = True
        if not bouge:
            break


def vers_minicarte(sc: Scene3D, x: float, z: float) -> tuple[float, float]:
    """(x, z) -> coordonnées de la mini-carte dans [0, 1]² (même échelle en x et en z, +z vers le haut)."""
    x0, z0, x1, z1 = sc.emprise()
    c = max(x1 - x0, z1 - z0) or 1.0
    return (.5 + (x - (x0 + x1) / 2) / c, .5 + (z - (z0 + z1) / 2) / c)
