"""Visite 3D : nos données (graphe, niveaux, quais et portes OSM) -> géométrie 3D simple. PUR PYTHON.

Aucun import de pygame ni d'Ursina : la géométrie se construit et se teste sans fenêtre (tests/test_visite3d.py).
La couche Ursina (rendu.py) ne fait qu'afficher ce que ce module produit. Aucune donnée du graphe n'est
modifiée : c'est une autre façon de dessiner les mêmes zones et les mêmes couloirs.

Repère 3D (celui d'Ursina) : x à droite, y vers le haut, z vers l'avant, en mètres. Le plan OSM (x est, y nord)
est tourné pour que les quais principaux aillent vers +z, têtes de quai du côté des z faibles (on entre par les
halls et l'on regarde les quais devant soi).

Ce qui est construit (des pavés : 8 sommets, une couleur = un jeton de style.SIGNALETIQUE) :
- un SOL par zone (halls, commerces, WC, sorties), à la hauteur de son niveau (niveau × H_NIVEAU) ;
- chaque QUAI à sa place réelle OSM (centre, orientation, longueur ; largeur au plus LARGEUR_QUAI_MAX), en
  relief au-dessus de la fosse des voies (ballast, rails) ;
- un COULOIR (bande) pour chaque arête entre deux zones d'un même niveau ;
- une RAMPE (escalier, escalator, rampe) pour chaque arête qui change de niveau : elle part d'une trémie
  (ouverture) découpée dans le sol du haut, à la position réelle de l'accès sur le quai, pente au plus
  PENTE_MAX, puis une bande rejoint la zone du bas ;
- une colonne pour chaque ascenseur (décor : on ne le prend pas à pied) ;
- des PANNEAUX : nom de chaque sortie (au-dessus de sa porte), nom des halls ;
- les points de TÉLÉPORTATION (halls, quais) et le contour de chaque sol pour la mini-carte.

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
    genre: str                # « sortie », « zone », « voie »
    taille: float = 1.0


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
    depart: tuple[Point, float] = ((0.0, 0.0, 0.0), 0.0)

    def sol_sous(self, x: float, z: float, y_max: float) -> tuple[float, Prisme] | None:
        """Le sol sous (x, z) le plus haut qui ne dépasse pas y_max (marche comprise) : (hauteur, pavé), None
        s'il n'y en a pas. O(p) pour p pavés marchables."""
        res = None
        for p in self.prismes:
            if not p.marchable:
                continue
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


def rampe(p0: tuple[float, float], y0: float, p1: tuple[float, float], y1: float, largeur: float, **kw) -> Prisme:
    """Rampe (escalier) de p0 (hauteur y0) à p1 (hauteur y1), dessus incliné, épaisseur EPAISSEUR."""
    dx, dz = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dz) or 1.0
    nx, nz = dz / L * largeur / 2, -dx / L * largeur / 2
    haut = [(p0[0] - nx, y0, p0[1] - nz), (p0[0] + nx, y0, p0[1] + nz),
            (p1[0] + nx, y1, p1[1] + nz), (p1[0] - nx, y1, p1[1] - nz)]
    bas = [(x, y - EPAISSEUR, z) for x, y, z in haut]
    return Prisme(bas + haut, **kw)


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
        dalles[v] = Dalle(v, (T[0] + Q[0]) / 2, (T[1] + Q[1]) / 2, y_de[v], L, larg, cap, "quai", "panneau",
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
        dalles[v] = Dalle(v, x, z, y_de[v], lz, lx, 0.0, genre, "fond_2" if n.type == "carrefour" else "batiment")
    _ecarter(dalles, z_de, fixes)
    for v, d in dalles.items():
        pos[v] = (d.cx, d.cz)
        sc.zones[v] = (d.cx, d.y, d.cz)

    # 3. couloirs : même niveau -> bande ; autre niveau -> rampe depuis une trémie du sol du haut ; ascenseur
    bandes = []
    a_couper: list = []   # (zone du haut, hauteur, coins) de chaque rampe
    paliers: list[Dalle] = []
    for i, a in enumerate(g.aretes):
        A, B = a.source, a.cible
        if a.type_passage == "ascenseur":
            haut = A if y_de[A] >= y_de[B] else B
            bx, bz = dalles[haut].bord_vers(*pos[B if haut == A else A])
            h = abs(y_de[A] - y_de[B]) + 3.0
            sc.prismes.append(pave(bx, bz, max(y_de[A], y_de[B]) + 3.0, 2.2, 2.2, 0.0, h, genre="ascenseur",
                                   couleur="texte_doux", solide=True, arete=i))
            sc.ascenseurs.append(i)
            continue
        if a.type_passage not in PASSAGES_A_PIED:
            continue
        larg = max(3.0, min(10.0, float(a.largeur or 3.0)))
        if abs(y_de[A] - y_de[B]) < 1e-6:
            pa, pb = _ancre(dalles[A], a, pos[B]), _ancre(dalles[B], a, pos[A])
            if math.dist(pa, pb) > .5:
                bandes.append((pa, pb, y_de[A], larg, i))
            continue
        U, Lz = (A, B) if y_de[A] > y_de[B] else (B, A)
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
            p0 = d.bord_vers(*pos[Lz])
            ux, uz = pos[Lz][0] - p0[0], pos[Lz][1] - p0[1]
            n_ = math.hypot(ux, uz) or 1.0
            p1 = (p0[0] + ux / n_ * lr, p0[1] + uz / n_ * lr)
        sc.prismes.append(rampe(p0, y_de[U], p1, y_de[Lz], w, genre="escalier", couleur="voie_ferree",
                                marchable=True, arete=i))
        sc.rampes.append((i, (p0[0], y_de[U], p0[1]), (p1[0], y_de[Lz], p1[1])))
        a_couper.append((U, y_de[U], [(x, z) for x, _, z in sc.prismes[-1].dessus()]))
        cap_r = math.atan2(p1[0] - p0[0], p1[1] - p0[1])   # palier au pied : on peut tourner vers la zone du bas
        paliers.append(Dalle(f"#{i}", p1[0] + math.sin(cap_r) * w / 2, p1[1] + math.cos(cap_r) * w / 2,
                             y_de[Lz] - .03, w, w + 1, cap_r, "couloir", "rue"))
        fin = _ancre(dalles[Lz], a, p1)
        if math.dist(p1, fin) > .5:
            bandes.append((p1, fin, y_de[Lz], w, i))
    couloirs = []
    for p0, p1, y, larg, i in bandes:   # un peu sous les sols : aucun scintillement là où ils se recouvrent
        cap = math.atan2(p1[0] - p0[0], p1[1] - p0[1])
        couloirs.append(Dalle(f"#{i}", (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2, y - .03,
                              math.dist(p0, p1) + larg * .5, larg, cap, "couloir", "rue"))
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

    # 4. voies : fosse (ballast) sous les quais de chaque niveau, deux rails le long de chaque quai
    for z in {z_de[v] for v in bouts}:
        qs = [dalles[v] for v in bouts if z_de[v] == z]
        pts = [p for d in qs for p in d.empreinte()]
        x0, x1 = min(p[0] for p in pts) - 7, max(p[0] for p in pts) + 7
        z0, z1 = min(p[1] for p in pts), max(p[1] for p in pts) + 8
        y = z * H_NIVEAU - FOSSE
        sc.prismes.append(pave((x0 + x1) / 2, (z0 + z1) / 2, y, z1 - z0, x1 - x0, 0.0, .3, genre="ballast",
                               couleur="voie_ferree"))
        for d in qs:
            for cote in (-1, 1):
                for r in (-.75, .75):
                    v_ = cote * (d.largeur / 2 + 2.6) + r
                    cx, cz = d.point(0.0, v_)
                    sc.prismes.append(pave(cx, cz, y + .18, d.longueur + 10, .12, d.cap, .18, genre="rail",
                                           couleur="couloir"))

    # 5. décor : commerces et WC (volumes), portes des sorties (montants + linteau), panneaux
    for v, n in g.noeuds.items():
        d = dalles[v]
        if n.type == "magasin":
            sc.prismes.append(pave(d.cx, d.cz, d.y + 3.2, 6.0, 6.0, 0.0, 3.2, genre="commerce", couleur="texte_doux",
                                   solide=True, zone=v))
            sc.panneaux.append(Panneau(n.nom, (d.cx, d.y + 4.2, d.cz), "zone", .8))
        elif n.type == "sanitaire":
            sc.prismes.append(pave(d.cx, d.cz, d.y + 2.8, 4.0, 4.0, 0.0, 2.8, genre="wc", couleur="texte_doux",
                                   solide=True, zone=v))
            sc.panneaux.append(Panneau("WC", (d.cx, d.y + 3.6, d.cz), "zone", .8))
        elif n.type == "sortie":
            voisin = next((w for w in g.voisinage(v)), None)
            cap = math.atan2(d.cx - pos[voisin][0], d.cz - pos[voisin][1]) if voisin else 0.0   # vers l'extérieur
            for s in (-1, 1):
                px, pz = d.cx + math.cos(cap) * s * 2.2, d.cz - math.sin(cap) * s * 2.2
                sc.prismes.append(pave(px, pz, d.y + 3.4, .35, .35, cap, 3.4, genre="porte", couleur="couloir",
                                       solide=True, zone=v))
            sc.prismes.append(pave(d.cx, d.cz, d.y + 3.8, .35, 4.8, cap, .4, genre="porte", couleur="couloir", zone=v))
            sc.panneaux.append(Panneau(C.nom_sortie(n.nom), (d.cx, d.y + 4.6, d.cz), "sortie", 1.0))
        elif n.type == "carrefour":   # au bord du hall, côté quais : lisible en arrivant, pas au-dessus de soi
            sc.panneaux.append(Panneau(n.nom, (d.cx, d.y + 4.5, d.cz + d.longueur / 2), "zone", .7))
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
        if d.genre == "quai":
            px, pz = d.point(-d.longueur / 2 + 1.5)
            sc.panneaux.append(Panneau(C.numero_quai(n.extra.get("voies", [])), (px, d.y + 3.0, pz), "voie", 1.0))
    sc.depart = (sc.teleports[0][1], sc.teleports[0][2]) if sc.teleports else (((0.0, 0.0, 0.0)), 0.0)
    return sc



def _ancre(d: Dalle, a, vers: tuple[float, float]) -> tuple[float, float]:
    """Où un couloir touche le sol d : sur un quai, à son accès réel (part le long du quai) ; ailleurs, au bord
    du sol en direction de l'autre bout."""
    if d.genre == "quai":
        acces = a.extra.get("acces") or []
        part = sum(x.get("part", .5) for x in acces) / len(acces) if acces else 0.0
        return d.point(-d.longueur / 2 + part * d.longueur)
    return d.bord_vers(*vers)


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
