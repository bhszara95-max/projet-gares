"""Vue « Gare » : plan signalétique d'une gare (quais réels en bandes, halls, couloirs), flux, fumée, évacuation."""
from __future__ import annotations

import math
import random

import pygame

from .. import conventions as C
from .. import style
from ..core.flux import SORTIE
from . import rendu as R
from . import etages as E
from .camera import Camera, Gestes
from .fond_cache import ImageGeste
from .particules import Particules

PERSONNES_PAR_POINT = 6  # 1 particule ≈ 6 personnes (deux fois moins de particules qu'avant)


LARGEUR_NOM = 26  # caractères par ligne pour les noms de sorties (au-delà : retour à la ligne)
T_VOIE = 12       # taille des numéros de voies
T_COMMERCE = 10   # taille des noms de commerces
BANDE_LEGENDE, BANDE_BOUTONS = 38, 54   # vue Étages : bandes réservées à la légende et aux boutons
APLATI = .38         # vue Étages : facteur vertical de la perspective (0,5 = isométrie exacte)
ZOOM_DETAIL = 2.5   # vue Étages : à partir de ce zoom, les faisceaux s'ouvrent en liaisons séparées
MARGE_PLAQUE = 6  # marge intérieure des plaques des noms de commerces
MARGE_COLLECTEUR = 48   # écart entre les têtes de quais et le collecteur des couloirs (place des numéros)
MODES = ("plan", "etages")   # plans de gare : « Plan » (le schéma, par défaut) ou « Étages » (2,5D)


def couper(s: str, n: int) -> list[str]:
    """Découpe un texte en lignes d'au plus ~n caractères, aux espaces (aucun mot coupé, rien de perdu)."""
    lignes: list[str] = []
    for mot in s.split():
        if lignes and len(lignes[-1]) + 1 + len(mot) <= n:
            lignes[-1] += " " + mot
        else:
            lignes.append(mot)
    return lignes or [""]


class VueGare:
    """Une page = une idée : selon la page, le plan montre l'occupation (Flux) ou reste neutre
    (vue de la gare, Incendie : seuls le feu, la fumée, les blocages et l'évacuation ressortent)."""
    def __init__(self, app) -> None:
        self.app = app
        self.particules = Particules()
        self.t = 0.0
        self.survol: str | int | None = None
        self.braises: list[list[float]] = []
        self.gare_id: str | None = None
        self.camera = Camera()      # zoom + décalage (molette, glisser, double-clic, boutons)
        self.gestes = Gestes(self)
        self.image_geste = ImageGeste()   # pendant un geste : l'image du plan, seulement déplacée
        self.version = 0                  # change à chaque mise en page (clé des caches de dessin)
        self.cache_dessous: tuple | None = None   # (clé, image, anneaux) : fond + couloirs (+ plateaux en Étages)
        self.cache_fumee: tuple | None = None     # (clé, couche) : la fumée
        self.rendus_dessous = 0                   # nombre de rendus complets du dessous (tests, mesures)
        self._en_couche = False
        self._anneaux: list = []
        self.mode = "plan"          # « Plan » (le schéma, par défaut) ou « Étages » (2,5D)
        self.rotation = 0           # vue Étages : quart de tour (0 à 3)
        self.niveaux: dict | None = None
        self.plateaux: list = []
        self.poly_quai: dict = {}

    @property
    def etages(self) -> bool:
        return self.mode == "etages"

    def modes(self) -> list[str]:
        """Modes possibles pour cette gare : « Étages » seulement si ses niveaux sont connus."""
        return ["plan"] + (["etages"] if self.niveaux is not None else [])

    @property
    def sc(self):
        return self.app.scenario_page

    @property
    def neutre(self) -> bool:
        """Pas de couleurs d'occupation : vue de la gare et page Incendie (et tant que la gare se met en route)."""
        return self.app.page != "g_flux" or self.app.en_preparation()

    def couleur(self, taux: float):
        """Couleur d'occupation (page Flux) ou gris neutre (autres pages)."""
        th = self.app.theme
        if self.neutre:
            return R.melange(th.fond, th.texte, .42 if th.sombre else .5)
        return self.app.couleur_taux(taux)

    def preparer(self, rect: pygame.Rect, gare_id: str) -> None:
        if gare_id != self.gare_id:   # autre gare : vue d'ensemble ; même gare (autre page) : on garde le zoom
            self.camera.recentrer()
        self.rect, self.gare_id = rect, gare_id
        self.niveaux = E.niveaux(self.sc.g, gare_id)
        self.rotation = E.ROTATION.get(gare_id, 0)   # vue Étages : orientation fixe, la plus lisible
        if self.mode not in self.modes():
            self.mode = "plan"
        self.camera.cadrer(rect.x, rect.y, rect.w, rect.h)
        self.survol = None  # le survol d'une autre gare n'a plus de sens (évite un KeyError)
        self._mise_en_page()
        self.particules.vider()
        self.braises.clear()
        self.pos_cle = (rect.topleft, rect.size)

    def camera_changee(self) -> None:
        """Zoom ou déplacement : positions recalculées, tailles des textes et des zones inchangées."""
        self._mise_en_page()

    def _mise_en_page(self) -> None:
        """Positions écran de tout le plan, à travers la caméra. O(n + m) + placement des libellés."""
        self.version += 1
        if self.etages:
            self._mise_en_page_etages()
            return
        self.plateaux, self.poly_quai, self.faisceaux, self.dans_faisceau = [], {}, [], {}
        self.etiquettes, self.noms_sorties, self.mentions_supposees = [], {}, {}
        rect = self.rect
        g = self.sc.g
        xs = [n.x for n in g.noeuds.values()]
        # le cadrage tient compte de la longueur des bandes de quais, pas seulement de leur centre
        ys = [n.y + d * n.extra["plan"]["longueur"] / 2 for n in g.noeuds.values() if "plan" in n.extra for d in (-1, 1)]
        ys += [n.y for n in g.noeuds.values()]
        zone = rect.inflate(-190, -130).move(0, 6)
        ech = min(zone.w / ((max(xs) - min(xs)) or 1), zone.h / ((max(ys) - min(ys)) or 1))
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        cam = self.camera
        self.pos = {v: cam.vers_ecran((zone.centerx + (n.x - cx) * ech, zone.centery - (n.y - cy) * ech))
                    for v, n in g.noeuds.items()}
        self.ech = ech * cam.z
        # largeur des bandes de quais : selon l'écart entre quais voisins
        xq = sorted(self.pos[v][0] for v, n in g.noeuds.items() if n.type == "quai")
        pas = min((b - a for a, b in zip(xq, xq[1:]) if b - a > 1), default=40)
        self.larg_quai = max(6, min(16, pas * .62))
        self.formes = {v: self._forme(v, n) for v, n in g.noeuds.items()}
        # point d'accroche de chaque couloir sur chacune de ses deux zones
        self.ancres: dict[tuple[int, str], tuple[float, float]] = {}
        self.ancre_paire: dict[tuple[str, str], tuple[tuple[float, float], tuple[float, float]]] = {}
        for i, a in enumerate(g.aretes):
            for v in (a.source, a.cible):
                self.ancres[(i, v)] = self._ancre(v, g.noeuds[v], a)
        # couloirs des quais : du point d'accès, le long de la bande, jusqu'à un collecteur horizontal
        # au pied (ou au sommet) des bandes, puis vers la zone : lisible, sans éventail
        bandes = {v: self._bande(v, n) for v, n in g.noeuds.items() if n.type == "quai" and "plan" in n.extra}
        surf_ = [r for v, (r, _, _) in bandes.items() if g.noeuds[v].extra.get("niveau", 0) >= 0]
        sous_ = [r for v, (r, _, _) in bandes.items() if g.noeuds[v].extra.get("niveau", 0) < 0]
        y_bas = max((r.bottom for r in surf_), default=0) + MARGE_COLLECTEUR   # au-delà des numéros de voies
        y_haut = min((r.top for r in surf_), default=0) - MARGE_COLLECTEUR
        y_sous = min((r.top for r in sous_), default=0) - 10
        self.trace: dict[int, list[tuple[float, float]]] = {}
        for i, a in enumerate(g.aretes):
            pa, pb = self.ancres[(i, a.source)], self.ancres[(i, a.cible)]
            q, z = (a.source, a.cible) if a.source in bandes else (a.cible, a.source)
            if q in bandes:
                r = bandes[q][0]
                p_q, p_z = self.ancres[(i, q)], self.ancres[(i, z)]
                if g.noeuds[q].extra.get("niveau", 0) < 0:
                    bus = y_sous
                else:
                    bus = y_bas if p_z[1] > r.centery else y_haut
                chemin = [p_q, (p_q[0], bus), (p_z[0], bus), p_z]
                self.trace[i] = chemin if q == a.source else chemin[::-1]
            else:
                self.trace[i] = [pa, pb]
            self.ancre_paire[(a.source, a.cible)] = (self.trace[i][0], self.trace[i][-1])
            self.ancre_paire[(a.cible, a.source)] = (self.trace[i][-1], self.trace[i][0])
        self.index_paire = {}
        for i, a in enumerate(g.aretes):
            self.index_paire[(a.source, a.cible)] = (i, 0)
            self.index_paire[(a.cible, a.source)] = (i, 1)
        self.voies = self._placer_voies(bandes)
        self.noms_commerces = self._placer_noms_commerces()
        self._sens_sorties()

    def _sens_sorties(self) -> None:
        """Sens de la flèche de chaque sortie : de sa zone vers la sortie (on sort par là)."""
        g = self.sc.g
        self.sens_sortie = {}
        for v, n in g.noeuds.items():
            if n.type == "sortie":
                voisin = next((self.ancre_paire[(v, w)][1] for w in g.voisinage(v) if (v, w) in self.ancre_paire), None)
                x, y = self.pos[v]
                self.sens_sortie[v] = math.atan2(y - voisin[1], x - voisin[0]) if voisin else 0.0
        self._cache_textes: dict = {}

    # -- vue Étages (2,5D) ---------------------------------------------------------------------
    def _mise_en_page_etages(self) -> None:
        """Chaque niveau est un plateau en perspective isométrique, empilé avec un écart vertical. Les zones
        gardent leur position du plan (x, y) sur le plateau de leur niveau ; les couloirs qui changent de
        niveau (escaliers, escalators, ascenseurs) deviennent des liaisons verticales. Rotation par quarts de
        tour. Les textes et les pictos gardent leur taille. O(n + m)."""
        g, rect, cam = self.sc.g, self.rect, self.camera
        niv = self.niveaux
        zs = sorted({z for z, _ in niv.values()})
        rang = {z: k for k, z in enumerate(zs)}
        monde = {v: (n.x, -n.y) for v, n in g.noeuds.items()}      # plan : y vers le bas
        xq = sorted(n.x for n in g.noeuds.values() if n.type == "quai")
        larg = max(3.0, .55 * min((b - a for a, b in zip(xq, xq[1:]) if b - a > .5), default=8))
        bouts = {}   # quai -> (tête, queue) en coordonnées du plan
        for v, n in g.noeuds.items():
            if n.type == "quai" and "plan" in n.extra:
                L, sens = n.extra["plan"]["longueur"], n.extra["plan"]["sens"]
                x, y = monde[v]
                tete = (x, y - L / 2) if sens > 0 else (x, y + L / 2)
                queue = (x, y + L / 2) if sens > 0 else (x, y - L / 2)
                bouts[v] = (tete, queue)
        tous = list(monde.values()) + [p for t in bouts.values() for p in t]
        mx = (min(p[0] for p in tous) + max(p[0] for p in tous)) / 2
        my = (min(p[1] for p in tous) + max(p[1] for p in tous)) / 2
        c30, s30 = math.cos(math.radians(30)), APLATI   # perspective un peu plus plongeante que l'isométrie

        def tourner(p):
            x, y = p[0] - mx, p[1] - my
            for _ in range(self.rotation % 4):
                x, y = -y, x
            return x, y

        def iso0(p):   # coordonnées isométriques à l'échelle 1, sans l'élévation du niveau
            x, y = tourner(p)
            return ((x - y) * c30, (x + y) * s30)
        # emprise de chaque plateau (zones du niveau + bandes de quais), avec une marge
        emprise: dict = {}
        for v, (z, _) in niv.items():
            for x, y in (list(bouts[v]) if v in bouts else [monde[v]]):
                e = emprise.setdefault(z, [x, y, x, y])
                e[0], e[1], e[2], e[3] = min(e[0], x), min(e[1], y), max(e[2], x), max(e[3], y)
        marge = 18
        larg_max = max(e[2] - e[0] for e in emprise.values())
        prof_max = max(e[3] - e[1] for e in emprise.values())
        for e in emprise.values():   # un niveau de deux zones reste un vrai plateau, avec la place de son nom
            for i0, i1, mini in ((0, 2, .3 * larg_max), (1, 3, .3 * prof_max)):
                if e[i1] - e[i0] < mini:
                    c = (e[i0] + e[i1]) / 2
                    e[i0], e[i1] = c - mini / 2, c + mini / 2
        coins = {z: [(e[0] - marge, e[1] - marge), (e[2] + marge, e[1] - marge), (e[2] + marge, e[3] + marge),
                     (e[0] - marge, e[3] + marge)] for z, e in emprise.items()}
        # élévation de chaque niveau : juste assez pour qu'il passe au-dessus de chaque niveau inférieur qu'il
        # recouvrirait (mêmes abscisses écran), et au moins un petit écart pour lire l'empilement. Les niveaux
        # déjà séparés sur le plan restent donc proches : la pile reste compacte. O(p²).
        poly0 = {z: [iso0(c) for c in coins[z]] for z in zs}
        u_de = {z: (min(u for u, _ in poly0[z]), max(u for u, _ in poly0[z])) for z in zs}
        bas = {z: max(w for _, w in poly0[z]) for z in zs}
        haut = {z: min(w for _, w in poly0[z]) for z in zs}
        prof_tot = max(bas.values()) - min(haut.values())
        ecart_min, jeu = .12 * prof_tot, .03 * prof_tot
        elev = {zs[0]: 0.0}
        for k in range(1, len(zs)):
            z = zs[k]
            e = elev[zs[k - 1]] + ecart_min
            for j in range(k):
                zj = zs[j]
                if u_de[z][0] < u_de[zj][1] and u_de[zj][0] < u_de[z][1]:   # ils se superposeraient à l'écran
                    e = max(e, elev[zj] + bas[z] - haut[zj] + jeu)
            elev[z] = e
        pts_iso = [(u, w - elev[z]) for z in zs for u, w in poly0[z]]
        u0, u1 = min(p[0] for p in pts_iso), max(p[0] for p in pts_iso)
        v0, v1 = min(p[1] for p in pts_iso), max(p[1] for p in pts_iso)
        zone = self.zone_utile().inflate(-150, -24)
        ech = min(zone.w / ((u1 - u0) or 1), zone.h / ((v1 - v0) or 1))
        uc, vc = (u0 + u1) / 2, (v0 + v1) / 2

        def ecran(p, z):
            u, w = iso0(p)
            return cam.vers_ecran((zone.centerx + (u - uc) * ech, zone.centery + (w - elev[z] - vc) * ech))
        self.ech = ech * cam.z
        self.plateaux = [(z, [ecran(p, z) for p in coins[z]]) for z in zs]
        self.pos = {v: ecran(monde[v], niv[v][0]) for v in g.noeuds}
        # quais : parallélogrammes (bande de largeur « larg » dans le plan)
        self.poly_quai = {}
        for v, (tete, queue) in bouts.items():
            z = niv[v][0]
            d = (queue[0] - tete[0], queue[1] - tete[1])
            L = math.hypot(*d) or 1
            nx, ny = -d[1] / L * larg / 2, d[0] / L * larg / 2
            self.poly_quai[v] = [ecran((tete[0] + nx, tete[1] + ny), z), ecran((queue[0] + nx, queue[1] + ny), z),
                                 ecran((queue[0] - nx, queue[1] - ny), z), ecran((tete[0] - nx, tete[1] - ny), z)]
        self.bouts_quai = {v: (ecran(t, niv[v][0]), ecran(q, niv[v][0])) for v, (t, q) in bouts.items()}
        self._ecarter(niv)
        self.formes = {}
        for v, n in g.noeuds.items():
            if v in self.poly_quai:
                xs = [p[0] for p in self.poly_quai[v]]
                ys = [p[1] for p in self.poly_quai[v]]
                self.formes[v] = ("quai_iso", pygame.Rect(round(min(xs)), round(min(ys)), round(max(xs) - min(xs)) + 1,
                                                          round(max(ys) - min(ys)) + 1))
            else:
                self.formes[v] = self._forme(v, n)
        # couloirs : tout droit ; sur un quai, au point réel de ses accès (0 = tête)
        self.ancres, self.ancre_paire, self.trace, self.index_paire = {}, {}, {}, {}
        self.dans_faisceau: dict[int, int] = {}
        for i, a in enumerate(g.aretes):
            for v in (a.source, a.cible):
                if v in self.bouts_quai:
                    acces = a.extra.get("acces") or []
                    part = sum(x.get("part", .5) for x in acces) / len(acces) if acces else .5
                    (tx, ty), (qx, qy) = self.bouts_quai[v]
                    self.ancres[(i, v)] = (tx + (qx - tx) * part, ty + (qy - ty) * part)
                else:
                    self.ancres[(i, v)] = self.pos[v]
            self.trace[i] = [self.ancres[(i, a.source)], self.ancres[(i, a.cible)]]
            self.ancre_paire[(a.source, a.cible)] = (self.trace[i][0], self.trace[i][-1])
            self.ancre_paire[(a.cible, a.source)] = (self.trace[i][-1], self.trace[i][0])
            self.index_paire[(a.source, a.cible)] = (i, 0)
            self.index_paire[(a.cible, a.source)] = (i, 1)
        self._faisceaux(niv)
        self._etiquettes_etages()
        self._sens_sorties()

    def _faisceaux(self, niv) -> None:
        """Vue Étages : les liaisons verticales qui relient les mêmes zones de deux plateaux (les quais d'un
        niveau comptent comme une seule zone) forment UN faisceau : un trait épais, avec le nombre d'accès écrit
        dessus. Particules et flèches d'évacuation le suivent. Au zoom (× 2,5 et plus), plus de faisceau : chaque
        liaison est dessinée. O(m)."""
        g = self.sc.g
        self.faisceaux, self.trace_detail = [], {}
        if self.camera.z >= ZOOM_DETAIL:
            return
        groupes: dict = {}
        for i, a in enumerate(g.aretes):
            zs, zc = niv[a.source][0], niv[a.cible][0]
            if zs == zc:
                continue
            bas, haut = (a.source, a.cible) if zs < zc else (a.cible, a.source)
            classe = lambda v: ("quais", niv[v][0]) if g.noeuds[v].type == "quai" else (v, niv[v][0])  # noqa: E731
            groupes.setdefault((classe(bas), classe(haut)), []).append((i, bas, haut))
        for (cb, ch), membres in groupes.items():
            if len(membres) < 2:
                continue
            p_bas = [self.ancres[(i, b)] for i, b, _ in membres]
            p_haut = [self.ancres[(i, h)] for i, _, h in membres]
            bas = (sum(x for x, _ in p_bas) / len(p_bas), sum(y for _, y in p_bas) / len(p_bas))
            haut = (sum(x for x, _ in p_haut) / len(p_haut), sum(y for _, y in p_haut) / len(p_haut))
            k = len(self.faisceaux)
            n_acces = sum(max(1, len(g.aretes[i].extra.get("acces") or [])) for i, _, _ in membres)
            self.faisceaux.append({"aretes": [i for i, _, _ in membres], "bas": bas, "haut": haut, "n": n_acces,
                                   "z": min(niv[b][0] for _, b, _ in membres),
                                   "noms": (ch[0] if ch[0] != "quais" else "quais", cb[0] if cb[0] != "quais" else "quais")})
            for i, b, h in membres:   # la liaison suit le faisceau ; son vrai tracé reste pour le survol
                self.trace_detail[i] = self.trace[i]
                a = g.aretes[i]
                self.trace[i] = [bas, haut] if a.source == b else [haut, bas]
                self.ancre_paire[(a.source, a.cible)] = (self.trace[i][0], self.trace[i][-1])
                self.ancre_paire[(a.cible, a.source)] = (self.trace[i][-1], self.trace[i][0])
                self.dans_faisceau[i] = k

    def zone_utile(self) -> pygame.Rect:
        """Le plan sans la bande de la légende (en haut) ni celle des boutons (en bas)."""
        return pygame.Rect(self.rect.x + 4, self.rect.y + BANDE_LEGENDE, self.rect.w - 8,
                           self.rect.h - BANDE_LEGENDE - BANDE_BOUTONS)

    def _etiquettes_etages(self) -> None:
        """Vue Étages : TOUTES les étiquettes sans chevauchement, entre elles et avec les zones (et les bandes de
        quais) : noms des plateaux, nombre d'accès des faisceaux, numéros de voies, noms des sorties (avec le
        niveau de leur porte), « niveau supposé », noms des commerces. Chacune essaie quelques places ; sans
        place libre, elle n'est écrite qu'au survol (ou au zoom, quand la place grandit). O(e · (n + e))."""
        g = self.sc.g
        self.etiquettes: list[tuple[str, pygame.Rect, str | None]] = []   # visibles : (genre, cadre, zone)
        zones = {v: r for v, (f, r) in self.formes.items() if f != "quai_iso"}
        quais = list(self.bouts_quai.values())

        utile = self.zone_utile()

        couloirs = [(t[0], t[-1]) for t in self.trace.values()]

        def libre(r: pygame.Rect, sauf=None, sans_couloir: bool = False) -> bool:
            if not utile.contains(r):
                return False
            if sans_couloir and any(r.clipline(a, b) for a, b in couloirs):
                return False
            if any(r.colliderect(z) for v, z in zones.items() if v != sauf):
                return False
            if any(r.clipline(a, b) for a, b in quais):
                return False
            return r.inflate(4, 4).collidelist([e for _, e, _ in self.etiquettes]) == -1

        def poser(genre, r, zone=None):
            self.etiquettes.append((genre, r, zone))
            return r
        h_voie = R.taille_texte("0", T_VOIE, style.CHIFFRES_GRAS)[1]
        # noms des plateaux (toujours écrits) : près d'un coin, à l'intérieur du cadre
        self.noms_plateaux = {}
        for z, poly in self.plateaux:
            nom = E.nom_plateau(self.gare_id, z)
            titre = nom.upper() if nom else E.numero_plateau(z)
            tw, th_ = R.taille_texte(titre, 15, style.TITRE)
            bloc = pygame.Rect(0, 0, tw + 10, th_ + 16)
            cands = []
            for c in sorted(poly, key=lambda q: (q[0], q[1])):
                for ancre, dx, dy in (("bottomleft", 14, -6), ("topleft", 14, 6), ("bottomright", -14, -6),
                                      ("topright", -14, 6)):
                    r = bloc.copy()
                    setattr(r, ancre, (round(c[0] + dx), round(c[1] + dy)))
                    cands.append(r)
            choix = next((r for r in cands if libre(r)), None)
            if choix is None:
                choix = cands[0].clamp(utile)
            self.noms_plateaux[z] = (titre, nom, poser("plateau", choix))
        # nombre d'accès des faisceaux : sur le trait
        self.etiq_faisceaux = {}
        for k, f in enumerate(self.faisceaux):
            s_ = f"{C.nombre(f['n'])} accès"
            tw, th_ = R.taille_texte(s_, 11, style.CHIFFRES_GRAS)
            choix = None
            for t in (.5, .4, .6, .3, .7, .2, .8):
                r = pygame.Rect(0, 0, tw + 12, th_ + 4)
                r.center = (round(f["bas"][0] + (f["haut"][0] - f["bas"][0]) * t),
                            round(f["bas"][1] + (f["haut"][1] - f["bas"][1]) * t))
                if libre(r):
                    choix = poser("faisceau", r)
                    break
            self.etiq_faisceaux[k] = (s_, choix)
        # numéros de voies à la tête de chaque quai
        self.voies = {}
        for v, (t, q) in sorted(self.bouts_quai.items(), key=lambda kv: (kv[1][0][1], kv[1][0][0])):
            lab = C.numero_quai(g.noeuds[v].extra.get("voies", []))
            w = R.taille_texte(lab, T_VOIE, style.CHIFFRES_GRAS)[0] + 10
            # au-delà de la tête, sinon au-delà de l'autre bout (dans le prolongement du quai)
            L = math.dist(t, q) or 1
            choix = None
            for bout, autre in ((t, q), (q, t)):
                ux, uy = (bout[0] - autre[0]) / L, (bout[1] - autre[1]) / L
                for e in (0, 8):
                    r = pygame.Rect(0, 0, w, h_voie + 2)
                    r.center = (round(bout[0] + ux * (h_voie + e + 4)), round(bout[1] + uy * (h_voie + e + 4)))
                    if libre(r):
                        choix = poser("voie", r, v)
                        break
                if choix:
                    break
            r = choix or pygame.Rect(0, 0, w, h_voie + 2)
            if choix is None:
                r.midbottom = (round(t[0]), round(t[1] - 4))
            self.voies[v] = {"lab": lab, "x": r.centerx, "y": r.bottom, "sens": 1, "mode": "ligne",
                             "visible": choix is not None}
        # noms des sorties (et niveau de leur porte quand elle est à un autre niveau)
        self.noms_sorties = {}
        for v, n in g.noeuds.items():
            if n.type != "sortie":
                continue
            lignes = couper(C.nom_sortie(n.nom), LARGEUR_NOM)
            porte, z = n.extra.get("niveau_porte"), self.niveau(v)
            if porte is not None and z is not None and porte != z:
                lignes = lignes + [f"porte : {E.numero_plateau(porte)}"]
            w = max(R.taille_texte(l, 11)[0] for l in lignes) + 10
            bloc = pygame.Rect(0, 0, w, 16 * len(lignes))
            r0 = self.formes[v][1]
            cands = []
            for e in (0, 10, 22):
                for ancre, p in (("midtop", (r0.centerx, r0.bottom + 5 + e)), ("midbottom", (r0.centerx, r0.y - 5 - e)),
                                 ("midleft", (r0.right + 6 + e, r0.centery)), ("midright", (r0.x - 6 - e, r0.centery))):
                    r = bloc.copy()
                    setattr(r, ancre, p)
                    cands.append(r)
            choix = next((r for r in cands if libre(r, sauf=v)), None)
            if choix is not None:
                poser("sortie", choix, v)
            self.noms_sorties[v] = (lignes, choix or cands[0], choix is not None)
        # « niveau supposé » sous une zone dont le niveau n'a pas de source
        self.mentions_supposees = {}
        for v, (z, sup) in (self.niveaux or {}).items():
            if sup and g.noeuds[v].type in ("carrefour", "sortie") and self.etages:
                r0 = self.formes[v][1]
                tw, th_ = R.taille_texte("niveau supposé", 9, style.CHIFFRES)
                cands = []
                for ancre, p in (("midtop", (r0.centerx, r0.bottom + 8)), ("midbottom", (r0.centerx, r0.y - 8)),
                                 ("midleft", (r0.right + 8, r0.centery)), ("midright", (r0.x - 8, r0.centery))):
                    r = pygame.Rect(0, 0, tw + 10, th_ + 2)
                    setattr(r, ancre, p)
                    cands.append(r)
                choix = next((r for r in cands if libre(r, sauf=v)), None)
                if choix is not None:
                    poser("suppose", choix, v)
                self.mentions_supposees[v] = (choix or cands[0], choix is not None)
        # noms des commerces
        self.noms_commerces = {}
        for v, n in g.noeuds.items():
            if n.type != "magasin":
                continue
            r0 = self.formes[v][1]
            mots = n.nom.split()
            coupes = [[n.nom]] + ([couper(n.nom, max(len(n.nom) // 2, max(len(m) for m in mots)))] if len(mots) > 1 else [])
            choix, premier = None, None
            for lignes in coupes:
                tw = max(R.taille_texte(l, T_COMMERCE, style.TEXTE)[0] for l in lignes)
                th_ = R.taille_texte(n.nom, T_COMMERCE, style.TEXTE)[1]
                for e in (0, 14, 28):
                    for ancre, (x, y), (dx, dy) in (
                            ("midleft", (r0.right + 2, r0.centery), (1, 0)), ("midright", (r0.x - 2, r0.centery), (-1, 0)),
                            ("midtop", (r0.centerx, r0.bottom + 3), (0, 1)), ("midbottom", (r0.centerx, r0.y - 3), (0, -1))):
                        r = pygame.Rect(0, 0, tw + MARGE_PLAQUE, (th_ + 2) * len(lignes))
                        setattr(r, ancre, (x + dx * e, y + dy * e))
                        premier = premier or (ancre, (x + dx * e, y + dy * e), r, lignes)
                        if libre(r, sauf=v, sans_couloir=True):
                            choix = (ancre, (x + dx * e, y + dy * e), poser("commerce", r, v), lignes)
                            break
                    if choix:
                        break
                if choix:
                    break
            self.noms_commerces[v] = (choix or premier) + (choix is not None,)

    def _ecarter(self, niv, fixes: set = frozenset()) -> None:
        """Vue Étages : deux zones d'un même plateau dont les cadres (nom des sorties compris) se recouvrent à
        l'écran sont écartées l'une de l'autre, la plus petite bougeant. Affichage seulement : les données ne
        changent pas. Quelques passes, O(p · k²) pour k zones par plateau."""
        g = self.sc.g
        poids = {"carrefour": 3, "quai": 9, "sortie": 1, "magasin": 1, "sanitaire": 1}
        for _ in range(6):
            bouge = False
            cadres = {}
            for v, n in g.noeuds.items():
                if n.type == "quai":
                    continue
                _, r = self._forme(v, n)
                cadres[v] = r.inflate(16, 34 if n.type == "sortie" else 10)   # place du nom sous une sortie
            vs = list(cadres)
            for i, a in enumerate(vs):
                for b in vs[i + 1:]:
                    if niv[a][0] != niv[b][0] or not cadres[a].colliderect(cadres[b]):
                        continue
                    if a in fixes and b in fixes:
                        continue                                   # deux positions réelles : on n'y touche pas
                    pa = 99 if a in fixes else poids.get(g.noeuds[a].type, 1)
                    pb = 99 if b in fixes else poids.get(g.noeuds[b].type, 1)
                    m, f = (a, b) if pa <= pb else (b, a)          # m bouge, f reste
                    dx, dy = self.pos[m][0] - self.pos[f][0], self.pos[m][1] - self.pos[f][1]
                    d = math.hypot(dx, dy) or 1.0
                    if d < 1:
                        dx, dy = 1.0, 0.0
                    inter = cadres[a].clip(cadres[b])
                    pas = min(inter.w, inter.h) + 2
                    self.pos[m] = (self.pos[m][0] + dx / d * pas, self.pos[m][1] + dy / d * pas)
                    bouge = True
            if not bouge:
                break

    def niveau(self, v: str) -> float | None:
        return self.niveaux[v][0] if self.niveaux and v in self.niveaux else None

    def _placer_voies(self, bandes) -> dict:
        """Numéros de voies à la tête des quais, sans chevauchement : sur une ligne s'ils tiennent, sinon en
        biais (45°), sinon un sur deux en biais (les autres apparaissent au survol du quai). Par groupe de
        quais (même niveau, têtes du même côté). O(q log q)."""
        g = self.sc.g
        groupes: dict = {}
        for v, (r, y_tete, sens) in bandes.items():
            groupes.setdefault((g.noeuds[v].extra.get("niveau", 0) < 0, sens), []).append(v)
        h = R.taille_texte("0", T_VOIE, style.CHIFFRES_GRAS)[1]
        res = {}
        occupe = self._rects_occupes()   # zones, noms des sorties, puis numéros déjà placés (autres groupes)
        for vs in sorted(groupes.values(), key=len, reverse=True):
            vs.sort(key=lambda w: bandes[w][0].centerx)
            labs = {w: C.numero_quai(g.noeuds[w].extra.get("voies", [])) for w in vs}
            larg = {w: R.taille_texte(labs[w], T_VOIE, style.CHIFFRES_GRAS)[0] for w in vs}
            xs = [bandes[w][0].centerx for w in vs]
            ecart = min((b - a for a, b in zip(xs, xs[1:])), default=10 ** 6)
            def tient(k: int) -> bool:   # libellés à k rangs d'écart côte à côte, sans se toucher
                return all(larg[vs[i]] / 2 + larg[vs[i + k]] / 2 + 12 <= xs[i + k] - xs[i]   # plaques comprises
                           for i in range(len(vs) - k))
            if tient(1):
                mode, un_sur = "ligne", 1
            elif tient(2):
                mode, un_sur = "quinconce", 1   # deux rangées : tous les numéros restent écrits
            elif tient(4):
                mode, un_sur = "quinconce", 2   # un numéro sur deux (les autres au survol du quai)
            elif ecart >= h * 1.45:            # en biais : deux libellés voisins sont à ecart / √2 l'un de l'autre
                mode, un_sur = "biais", 1
            else:
                mode, un_sur = "biais", 2
            # à la tête, ou au bout libre du quai (côté opposé) : là où les numéros recouvrent le moins de zones
            # et de noms de sorties
            sens0 = bandes[vs[0]][2]
            y_libre = (max(bandes[w][0].bottom for w in vs) if sens0 > 0 else min(bandes[w][0].top for w in vs))

            rangs = 2 if mode == "quinconce" else 1

            def collisions(au_bout_libre: bool, decal: int) -> int:
                n_ = 0
                for k, w in enumerate(vs):
                    if k % un_sur:
                        continue
                    r, y_tete, sens = bandes[w]
                    if au_bout_libre:
                        y_tete, sens = y_libre, -sens
                    rang = (k // un_sur) % 2 if mode == "quinconce" else 0
                    y = y_tete - sens * (6 + (rang + decal) * (h + 4))
                    lr = pygame.Rect(0, 0, larg[w] + 14, h + 8)
                    setattr(lr, "midbottom" if sens > 0 else "midtop", (r.centerx, y + (2 if sens > 0 else -2)))
                    n_ += sum(1 for o in occupe if lr.colliderect(o))
                return n_
            # le choix sans collision le plus proche de la tête : bout (tête / libre) et éloignement (0 à 2 rangées)
            _, bout_libre, decal = min((collisions(bl, d) * 10 + d + (0.5 if bl else 0), bl, d)
                                       for bl in (False, True) for d in range(3 - rangs + 1))
            # au bout libre, les bandes n'ont pas la même longueur : les numéros s'alignent sur la plus longue
            for k, w in enumerate(vs):
                r, y_tete, sens = bandes[w]
                if bout_libre:   # l'autre extrémité de la bande, et les libellés regardent de l'autre côté
                    y_tete, sens = y_libre, -sens
                rang = (k // un_sur) % 2 if mode == "quinconce" else 0
                res[w] = {"lab": labs[w], "x": r.centerx, "y": y_tete - sens * (6 + (rang + decal) * (h + 4)),
                          "sens": sens, "mode": mode, "visible": k % un_sur == 0}
                if res[w]["visible"]:
                    lr = pygame.Rect(0, 0, larg[w] + 10, h + 2)
                    setattr(lr, "midbottom" if sens > 0 else "midtop", (r.centerx, res[w]["y"]))
                    if lr.collidelist(occupe) != -1:
                        res[w]["visible"] = False   # il recouvrirait une zone ou un nom : au survol seulement
                    else:
                        occupe.append(lr)
        return res

    def _rects_occupes(self) -> list[pygame.Rect]:
        """Ce que les numéros de voies ne doivent pas recouvrir : les zones (hors quais) et les noms des sorties."""
        g = self.sc.g
        res = [r for v, (f, r) in self.formes.items() if f != "quai"]
        for v, n in g.noeuds.items():
            if n.type != "sortie":
                continue
            r = self.formes[v][1]
            for k, ligne in enumerate(couper(C.nom_sortie(n.nom), LARGEUR_NOM)):
                lr = pygame.Rect(0, 0, R.taille_texte(ligne, 11)[0] + 10, 16)
                lr.midtop = (r.centerx, r.bottom + 5 + 16 * k)
                res.append(lr)
        return res

    def _placer_noms_commerces(self) -> dict:
        """Où écrire le nom de chaque commerce : la première position autour de la zone (droite, gauche, dessous,
        dessus, diagonales, puis un peu plus loin) qu'aucun couloir ne traverse et qui ne recouvre aucune zone ;
        sur deux lignes si aucune ne convient sur une seule ; à défaut, la moins encombrée. O(c · (m + n)).
        Résultat : (ancre, point, cadre, lignes)."""
        g = self.sc.g
        segments = [(u, w) for t in self.trace.values() for u, w in zip(t, t[1:])]
        res = {}
        poses: list[pygame.Rect] = []   # noms déjà placés et numéros de voies : jamais recouverts
        h = R.taille_texte("0", T_VOIE, style.CHIFFRES_GRAS)[1]
        for d in getattr(self, "voies", {}).values():
            if d["visible"]:
                lr = pygame.Rect(0, 0, R.taille_texte(d["lab"], T_VOIE, style.CHIFFRES_GRAS)[0] + 10, h + 2)
                setattr(lr, "midbottom" if d["sens"] > 0 else "midtop", (round(d["x"]), round(d["y"])))
                poses.append(lr)
        for v, n in g.noeuds.items():
            if n.type != "magasin":
                continue
            r = self.formes[v][1]
            meilleur = None
            candidats = [(ancre, (x + dx * e, y + dy * e)) for e in (0, 14, 28)   # contre la zone, puis plus loin
                         for ancre, (x, y), (dx, dy) in (
                             ("midleft", (r.right + 2, r.centery), (1, 0)), ("midright", (r.x - 2, r.centery), (-1, 0)),
                             ("midtop", (r.centerx, r.bottom + 3), (0, 1)), ("midbottom", (r.centerx, r.y - 3), (0, -1)),
                             ("topleft", (r.right + 3, r.bottom + 1), (1, 1)),
                             ("topright", (r.x - 3, r.bottom + 1), (-1, 1)),
                             ("bottomleft", (r.right + 3, r.y - 1), (1, -1)),
                             ("bottomright", (r.x - 3, r.y - 1), (-1, -1)))]
            mots = n.nom.split()
            coupes = [[n.nom]] + ([couper(n.nom, max(len(n.nom) // 2, max(len(m) for m in mots)))]
                                  if len(mots) > 1 else [])
            for lignes in coupes:
                tw = max(R.taille_texte(l, T_COMMERCE, style.TEXTE)[0] for l in lignes)
                th_ = R.taille_texte(n.nom, T_COMMERCE, style.TEXTE)[1]
                for ancre, p in candidats:
                    lr = pygame.Rect(0, 0, tw + MARGE_PLAQUE, (th_ + 2) * len(lignes))
                    setattr(lr, ancre, p)
                    gene = lr.inflate(2, 2)
                    coups = sum(1 for a, b in segments if gene.clipline(a, b))
                    coups += 3 * sum(1 for w, (_, rr) in self.formes.items() if w != v and rr.colliderect(lr))
                    coups += 3 * sum(1 for rr in poses if rr.colliderect(lr))
                    if meilleur is None or coups < meilleur[0]:
                        meilleur = (coups, ancre, p, lr, lignes)
                    if coups == 0:
                        break
                if meilleur[0] == 0:
                    break
            res[v] = meilleur[1:] + (True,)
            poses.append(meilleur[3])
        return res

    def _texte_voie(self, surf, d: dict, couleur) -> None:
        if d["mode"] in ("ligne", "quinconce"):   # sur une plaque : les couloirs de tête ne le barrent pas
            R.etiquette(surf, d["lab"], (d["x"], d["y"]), T_VOIE, couleur, self.app.theme.fond, style.CHIFFRES_GRAS,
                        "midbottom" if d["sens"] > 0 else "midtop", alpha=240)
            return
        cle = (d["lab"], tuple(couleur), d["sens"])
        img = self._cache_textes.get(cle)
        if img is None:   # rendu tourné une seule fois (anticrénelé), puis réutilisé
            brut = R.police(str(R._fonte(d["lab"], style.CHIFFRES_GRAS)), T_VOIE).render(d["lab"], True, couleur)
            img = self._cache_textes[cle] = pygame.transform.rotozoom(brut, 45 if d["sens"] > 0 else -45, 1)
        h = R.taille_texte("0", T_VOIE, style.CHIFFRES_GRAS)[1]
        r = img.get_rect()
        if d["sens"] > 0:
            r.bottomleft = (round(d["x"] - h * .55), round(d["y"] + 2))
        else:
            r.topleft = (round(d["x"] - h * .55), round(d["y"] - 2))
        surf.blit(img, r)

    def geometrie(self, i: int, sens: int):
        t = self.trace[i]
        return t if sens == 0 else t[::-1]

    # -- formes du plan ----------------------------------------------------------------------
    def _bande(self, v, n) -> tuple[pygame.Rect, float, int]:
        """Quai : bande verticale (rect), position écran de sa tête, sens (+1 : la tête est en haut)."""
        plan = n.extra.get("plan", {"longueur": 40, "sens": -1})
        L = plan["longueur"] * self.ech
        x, y = self.pos[v]
        r = pygame.Rect(0, 0, round(self.larg_quai), round(L))
        r.center = (round(x), round(y))
        sens = plan["sens"]
        return r, (r.top if sens > 0 else r.bottom), sens

    def _forme(self, v, n) -> tuple[str, pygame.Rect]:
        x, y = self.pos[v]
        if n.type == "quai":
            if "plan" in n.extra:
                return "quai", self._bande(v, n)[0]
            r = pygame.Rect(0, 0, max(150, R.taille_texte(n.nom.upper(), 11, style.TITRE)[0] + 32), 40)
            r.center = (round(x), round(y))
            return "pilule", r
        if n.type == "carrefour":   # hall, mezzanine, galerie : une grande zone nommée
            lignes = couper(n.nom, 20)
            w = max(max(R.taille_texte(l, 12, style.TITRE)[0] for l in lignes) + 26,
                    min(170, 70 + n.capacite_max / 9))
            r = pygame.Rect(0, 0, round(w), 22 + 15 * len(lignes))
        elif n.type == "magasin":
            r = pygame.Rect(0, 0, 24, 18)
        elif n.type == "sanitaire":
            r = pygame.Rect(0, 0, 22, 22)
        else:
            r = pygame.Rect(0, 0, 54, 26) if self._est_metro(n) else pygame.Rect(0, 0, 20, 20)
        r.center = (round(x), round(y))
        return {"carrefour": "hall", "magasin": "commerce", "sanitaire": "wc"}.get(n.type, "sortie"), r

    def points_acces(self) -> list[tuple[float, float]]:
        """Les points « accès au quai » à l'écran (escaliers, escalators, ascenseurs ; pas la tête du quai),
        comme ils sont dessinés sur les bandes (Plan) ou les plateaux (Étages)."""
        res = []
        for v, n in self.sc.g.noeuds.items():
            if n.type != "quai":
                continue
            if self.etages and v in self.bouts_quai:
                (tx, ty), (qx, qy) = self.bouts_quai[v]
                pos = lambda s_: (tx + (qx - tx) * s_, ty + (qy - ty) * s_)   # noqa: E731
            elif not self.etages and self.formes.get(v, ("",))[0] == "quai":
                r, y_tete, sens = self._bande(v, n)
                pos = lambda s_, r=r, y=y_tete, k=sens: (r.centerx, y + k * s_ * r.h)   # noqa: E731
            else:
                continue
            for a in self.sc.g.aretes:
                if v in (a.source, a.cible):
                    res += [pos(acc.get("part", .5)) for acc in a.extra.get("acces", []) if acc["type"] != "tete"]
        return res

    @staticmethod
    def _est_metro(n) -> bool:
        return str(n.extra.get("connecte_a", "")).startswith("RER_")

    def _ancre(self, v, n, a) -> tuple[float, float]:
        """Où le couloir a touche la zone v : sur un quai, à la position réelle de ses accès (0 = tête)."""
        if n.type == "quai" and "plan" in n.extra:
            r, y_tete, sens = self._bande(v, n)
            acces = a.extra.get("acces") or []
            part = sum(x.get("part", .5) for x in acces) / len(acces) if acces else .5
            return (r.centerx, y_tete + sens * part * r.h)
        return self.pos[v]

    # -- mise à jour -----------------------------------------------------------------------
    def maj(self, dt: float) -> None:
        self.t += dt
        pps = self.app.pps_effectif if self.app.lecture else 0
        debits = {}
        for i, a in enumerate(self.sc.g.aretes):
            for sens, cle in ((0, "flux_av"), (1, "flux_ar")):
                debits[(i, sens)] = a.extra.get(cle, 0.0) * pps / PERSONNES_PAR_POINT / 4
        self.particules.maj(dt, debits, 1.0 if self.app.lecture else 0.0)
        inc = self.sc.sim.incendie
        if inc is not None:  # braises au-dessus des foyers
            for v in inc.foyers:
                if random.random() < dt * 30:
                    x, y = self.pos[v]
                    self.braises.append([x + random.uniform(-14, 14), y, random.uniform(-12, 12), random.uniform(-60, -25), 1.0])
        for b in self.braises:
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            b[4] -= dt * .8
        self.braises = [b for b in self.braises if b[4] > 0][-300:]

    # -- dessin ----------------------------------------------------------------------------------
    def dessiner(self, surf: pygame.Surface) -> None:
        """Pendant un geste : l'image rendue au début du geste, déplacée / mise à l'échelle (ImageGeste) ;
        sinon le rendu complet."""
        th = self.app.theme
        cle = (th.nom, self.app.page, self.mode, self.gare_id, tuple(self.rect), self.neutre)
        if self.image_geste.coller(surf, self, cle, th.fond):
            return
        self._dessiner_complet(surf)
        self.image_geste.capturer(surf, self, cle)

    def _cle_dessous(self) -> tuple:
        """Tout ce dont dépendent le fond, les couloirs (et en Étages les plateaux, faisceaux et zones) : mise en
        page, thème, page, survol, sélection et état de chaque zone et de chaque couloir. O(n + m)."""
        app, g, sim = self.app, self.sc.g, self.sc.sim
        th = app.theme
        aretes = tuple((a.taux, a.statut) for a in g.aretes)
        zones = None
        anim = None
        if self.etages:
            zones = (tuple((n.taux, n.statut, n.niveau_fumee) for n in g.noeuds.values()),
                     tuple(sorted(sim.bloques.items())))
            if sim.evacuation and th.lueur:   # lueur des sorties qui palpite (mode nuit) : 12 images par seconde
                anim = int(self.t * 12)
        if self.tapis:   # tapis roulant : chevrons qui avancent
            anim = int(self.t * 30)
        return (self.version, id(self.sc), th.nom, app.page, self.mode, self.neutre, self.survol, app.selection,
                getattr(app, "daltonien", False), sim.evacuation, aretes, zones, anim)

    @property
    def tapis(self) -> bool:
        return any(a.type_passage == "tapis_roulant" for a in self.sc.g.aretes)

    def _dessous(self, surf: pygame.Surface) -> None:
        """Fond, couloirs (Plan) ou plateaux complets (Étages) : rendus une fois dans une image, recollés tant
        que rien ne change (cache_dessous) ; seuls les anneaux « voyageurs bloqués » (qui palpitent) sont
        redessinés à chaque image."""
        th, g = self.app.theme, self.sc.g
        cle = self._cle_dessous()
        r = self.rect.clip(surf.get_rect())
        if self.cache_dessous is not None and self.cache_dessous[0] == cle:
            surf.blit(self.cache_dessous[1], r.topleft)
            anneaux = self.cache_dessous[2]
        else:
            self._anneaux, self._en_couche = [], True
            try:
                surf.fill(th.fond, self.rect)
                if th.sombre:
                    R.lueur(surf, th.fond_2, self.rect.center, max(self.rect.size) * .7, 1.0)
                if self.etages:
                    self._dessiner_etages(surf)
                else:
                    for i, a in enumerate(g.aretes):   # couloirs
                        self._arete(surf, i, a)
            finally:
                self._en_couche = False
            anneaux = self._anneaux
            self.cache_dessous = (cle, surf.subsurface(r).copy(), anneaux)
            self.rendus_dessous += 1
        for rr in anneaux:
            R.rect_arrondi(surf, None, rr.inflate(16 + 3 * math.sin(self.t * 8), 16), 8, 2, th.texte)

    def _dessiner_complet(self, surf: pygame.Surface) -> None:
        th, app = self.app.theme, self.app
        g, sim = self.sc.g, self.sc.sim
        clip = surf.get_clip()
        surf.set_clip(self.rect)
        self._dessous(surf)
        if app.page != "f_sim":  # Incendie : on ne montre que feu, fumée, blocages et évacuation
            self.particules.dessiner(surf, self.geometrie, lambda i: self.couleur(g.aretes[i].taux), 2.4,
                                     th.lueur and not self.neutre, th)
        self._fumee(surf)
        self._evacuation(surf)
        self._chemin_guide(surf)
        if self.etages:   # Étages : les zones du plateau sont dessinées avant le trait ; leurs noms repassent dessus
            for v in self._zones_sous_guide():
                self._noeud(surf, v, g.noeuds[v])
        if not self.etages:
            for v, n in g.noeuds.items():
                self._noeud(surf, v, n)
        else:
            self._etiquettes_finales(surf)
        self._noms_commerces(surf)
        self._feu(surf)
        if self.app.page == "f_sim" and sim.compteurs.t_fin_evacuation is not None:
            self._bilan(surf)
        self._epingle(surf)
        surf.set_clip(clip)

    def _noms_commerces(self, surf) -> None:
        """Numéros de voies et noms des commerces, par-dessus tout le plan, sur une plaque : aucun couloir ni
        aucune zone ne les barre."""
        th = self.app.theme
        for v, d in self.voies.items():
            if d["visible"] or self.survol == v:
                self._texte_voie(surf, d, th.texte)
        coul = R.melange(th.texte_doux, th.texte, .3)
        for v, (ancre, p, cadre, lignes, visible) in self.noms_commerces.items():
            if not visible and self.survol != v:
                continue
            hl = cadre.h / len(lignes)
            for k, l in enumerate(lignes):
                R.etiquette(surf, l, (cadre.centerx, cadre.y + k * hl), T_COMMERCE, coul, th.fond, style.TEXTE,
                            "midtop", alpha=235, marge=MARGE_PLAQUE)

    def _dessiner_etages(self, surf) -> None:
        """Du plateau le plus bas au plus haut : le plateau, ses couloirs, ses zones, puis les liaisons
        verticales qui montent vers le plateau suivant (que celui-ci recouvre en partie : effet de profondeur)."""
        g = self.sc.g
        z_de = {v: self.niveau(v) for v in g.noeuds}
        for k, (z, poly) in enumerate(self.plateaux):
            self._plateau(surf, z, poly)
            for i, a in enumerate(g.aretes):
                if z_de[a.source] == z_de[a.cible] == z:
                    self._arete(surf, i, a)
            for i, a in enumerate(g.aretes):   # liaisons verticales dont le bas est sur ce plateau (sous ses zones)
                if z_de[a.source] != z_de[a.cible] and min(z_de[a.source], z_de[a.cible]) == z \
                        and i not in self.dans_faisceau:
                    self._arete(surf, i, a)
            for k, f in enumerate(self.faisceaux):
                if f["z"] == z:
                    self._faisceau(surf, k, f)
            for v, n in g.noeuds.items():
                if z_de[v] == z:
                    self._noeud(surf, v, n)

    def _faisceau(self, surf, k: int, f: dict) -> None:
        """Un faisceau de liaisons verticales : trait épais ; en Flux, couleur de l'occupation globale de ses
        liaisons ; en Incendie, hachuré dès qu'une liaison est bloquée ; détail des liaisons au survol."""
        th, app = self.app.theme, self.app
        taux, bloque = self.etat_faisceau(k)
        ep = 6 + 2.2 * math.sqrt(f["n"])
        base = th.couloir if th.sombre else R.melange(th.couloir, th.fond, .1)
        survol = self.survol == ("faisceau", k) or self.app.selection == ("faisceau", k)
        if survol:   # le détail : chaque liaison, fine
            for i in f["aretes"]:
                t = self.trace_detail.get(i, self.trace[i])
                R.ligne(surf, R.melange(base, th.fond, .3), t[0], t[-1], 2)
        R.ligne(surf, base, f["haut"], f["bas"], ep)
        if not self.neutre:   # Flux : couleur de l'occupation globale de ses liaisons
            R.ligne(surf, R.melange(base, app.couleur_taux(taux), .85), f["haut"], f["bas"], ep * .45)
        if bloque:   # Incendie : hachures rouges en travers du faisceau dès qu'une liaison est bloquée
            (x0, y0), (x1, y1) = f["haut"], f["bas"]
            L = math.hypot(x1 - x0, y1 - y0) or 1
            ux, uy, nx, ny = (x1 - x0) / L, (y1 - y0) / L, -(y1 - y0) / L, (x1 - x0) / L
            for d in range(4, int(L) - 4, 8):
                cx, cy = x0 + ux * d, y0 + uy * d
                R.ligne(surf, th.haut, (cx - nx * ep * .6 - ux * 3, cy - ny * ep * .6 - uy * 3),
                        (cx + nx * ep * .6 + ux * 3, cy + ny * ep * .6 + uy * 3), 2)
        if survol:
            R.ligne(surf, th.texte, f["haut"], f["bas"], 2)

    def etat_faisceau(self, k: int) -> tuple[float, bool]:
        """(occupation globale, bloqué) d'un faisceau : flux total / capacité totale de ses liaisons pendant le
        pas ; bloqué dès qu'une de ses liaisons l'est."""
        g = self.sc.g
        aretes = [g.aretes[i] for i in self.faisceaux[k]["aretes"]]
        cap = sum(a.capacite_max for a in aretes) * self.sc.sim.dt
        taux = sum(a.flux for a in aretes) / cap if cap else 0.0
        return taux, any(a.statut == "bloqué" for a in aretes)

    def _plateau(self, surf, z: float, poly) -> None:
        """Un niveau : un plateau semi-transparent, son nom lisible (« quais », « rue », « métro ») bien visible
        et son numéro (propre à la gare) en petit."""
        th = self.app.theme
        couche = pygame.Surface(self.rect.size, pygame.SRCALPHA)
        ox, oy = self.rect.topleft
        pts = [(x - ox, y - oy) for x, y in poly]
        fond = (*th.panneau[:3], 200) if th.sombre else (255, 255, 255, 175)
        pygame.draw.polygon(couche, fond, pts)
        surf.blit(couche, self.rect.topleft)
        R.polygone(surf, None, poly, 1.5, th.panneau_bord if th.sombre else R.melange(th.texte_doux, th.fond, .3))
        # nom du plateau : dessiné en dernier (_etiquettes_finales)

    def _etiquettes_finales(self, surf) -> None:
        """Vue Étages : noms des plateaux, nombre d'accès des faisceaux, noms des sorties, « niveau supposé »,
        par-dessus tout (aucun plateau ni faisceau dessiné après ne les recouvre). Placés sans chevauchement
        par _etiquettes_etages ; ceux qui n'ont pas trouvé de place n'apparaissent qu'au survol."""
        th = self.app.theme
        for z, (titre, nom, bloc) in self.noms_plateaux.items():
            r = R.etiquette(surf, titre, bloc.topleft, 15, th.texte, th.fond, style.TITRE, "topleft", alpha=225)
            if nom:
                R.texte(surf, E.numero_plateau(z), (r.x + 5, r.bottom + 1), 10, th.texte_doux, style.CHIFFRES)
        for k, f in enumerate(self.faisceaux):
            s_, r = self.etiq_faisceaux.get(k, ("", None))
            if r is None and self.survol == ("faisceau", k):
                tw, th_ = R.taille_texte(s_, 11, style.CHIFFRES_GRAS)
                r = pygame.Rect(0, 0, tw + 12, th_ + 4)
                r.center = ((f["haut"][0] + f["bas"][0]) / 2, (f["haut"][1] + f["bas"][1]) / 2)
            if r is not None:
                R.etiquette(surf, s_, r.center, 11, th.texte, th.fond, style.CHIFFRES_GRAS, "center", alpha=235)
        for v, (lignes, bloc, visible) in self.noms_sorties.items():
            if visible or self.survol == v:
                for k, ligne in enumerate(lignes):
                    R.etiquette(surf, ligne, (bloc.centerx, bloc.y + 16 * k), 11,
                                th.texte if not ligne.startswith("porte") else th.texte_doux, th.fond, style.TEXTE)
        for v, (bloc, visible) in self.mentions_supposees.items():
            if visible or self.survol == v:
                R.etiquette(surf, "niveau supposé", bloc.center, 9, th.texte_doux, th.fond, style.CHIFFRES,
                            "center", alpha=225)

    def restes_bloques(self) -> dict[str, float]:
        """Voyageurs encore bloqués par zone (dans la zone, ou piégés dans un couloir qui y mène)."""
        sim = self.sc.sim
        return {v: sim.bloques.get(v, 0.0) + sim.pieges_couloir.get(v, 0.0)
                for v in set(sim.bloques) | set(sim.pieges_couloir)}

    def _bilan(self, surf) -> None:
        """Fin de l'évacuation : le plan s'estompe (zones bloquées en hachures claires) ; seules ressortent les
        zones où restent des voyageurs bloqués, avec leur nombre."""
        th, g = self.app.theme, self.sc.g
        voile = pygame.Surface(self.rect.size, pygame.SRCALPHA)
        voile.fill((*th.fond[:3], 185))
        surf.blit(voile, self.rect)
        pale = R.melange(th.haut, th.fond, .6)
        for v, n in g.noeuds.items():
            if n.statut == "bloqué":
                R.hachures(surf, pale, self.formes[v][1].inflate(6, 6), 7, 1)
        for v, n_, cadre, b, s in self.pastilles_bilan():
            self._noeud(surf, v, g.noeuds[v])
            if th.lueur:
                R.lueur(surf, th.haut, cadre.center, max(cadre.size) * .7, .45)
            R.rect_arrondi(surf, None, cadre, 9, 3, th.haut)
        for v, n_, cadre, b, s in self.pastilles_bilan():
            if not b.inflate(14, 14).colliderect(cadre):
                bord = (min(max(b.centerx, cadre.x), cadre.right), min(max(b.centery, cadre.y), cadre.bottom))
                R.ligne(surf, th.haut, b.center, bord, 2)   # la pastille est loin de sa zone : on les relie
            R.rect_arrondi(surf, th.haut, b, b.h // 2)
            R.texte(surf, s, b.center, 12, (255, 255, 255), style.CHIFFRES_GRAS, "center")

    def pastilles_bilan(self) -> list:
        """Pastilles « N bloqués » du bilan : (zone, N, cadre de la zone, pastille, texte). Les N sont arrondis
        au plus fort reste (leur somme = le nombre de bloqués du bilan) ; chaque pastille se place au-dessus de
        sa zone, sinon dessous, à droite ou à gauche, là où elle ne touche ni une autre pastille ni une zone
        mise en avant. O(k²) pour k zones avec des bloqués."""
        restes = self.restes_bloques()
        entiers = C.arrondir_plus_fort_reste(restes, round(sum(restes.values())))
        zones = [(v, n_) for v, n_ in sorted(entiers.items(), key=lambda t: (-t[1], t[0])) if n_ >= 1]
        cadres = {v: self.formes[v][1].inflate(12, 12) for v, _ in zones}
        poses, res = list(cadres.values()), []
        for v, n_ in zones:
            cadre = cadres[v]
            s = f"{C.nombre(n_)} {'bloqué' if n_ == 1 else 'bloqués'}"
            tw, h = R.taille_texte(s, 12, style.CHIFFRES_GRAS)
            b = pygame.Rect(0, 0, tw + 16, h + 6)
            choix = None
            for ancre, p in (("midbottom", (cadre.centerx, cadre.y - 4)), ("midtop", (cadre.centerx, cadre.bottom + 4)),
                             ("midleft", (cadre.right + 4, cadre.centery)), ("midright", (cadre.x - 4, cadre.centery))):
                for e in range(0, 5):   # puis un peu plus loin, par pas de la hauteur d'une pastille
                    dx, dy = {"midbottom": (0, -1), "midtop": (0, 1), "midleft": (1, 0), "midright": (-1, 0)}[ancre]
                    setattr(b, ancre, (p[0] + dx * e * (h + 8), p[1] + dy * e * (h + 8)))
                    if b.inflate(4, 4).collidelist([q for q in poses if q is not cadre]) == -1:
                        choix = b.copy()
                        break
                if choix:
                    break
            choix = choix or b.copy()
            poses.append(choix)
            res.append((v, n_, cadre, choix, s))
        return res

    def _arete(self, surf, i, a) -> None:
        th, app = self.app.theme, self.app
        t = self.trace[i]
        if len(t) > 2:   # couloir d'un quai, par le collecteur
            base = th.couloir if th.sombre else R.melange(th.couloir, th.fond, .1)
            tete = any(x["type"] == "tete" for x in a.extra.get("acces", []))
            ep = 5 if tete else 2.4
            if tete:
                R.polyligne(surf, base, t, ep)
            else:   # souterrain, escalier, ascenseur : trait fin pointillé (le passage n'est pas de plain-pied)
                for u, w in zip(t, t[1:]):
                    R.pointilles(surf, R.melange(base, th.fond, .25), u, w, 2.2, 6, 5)
            if a.statut == "bloqué":
                R.polyligne(surf, th.haut, t, 2.6)
            elif not self.neutre:
                R.polyligne(surf, R.melange(base, app.couleur_taux(a.taux), .85), t, 2)
            if self.survol == i or self.app.selection == i:
                R.polyligne(surf, th.texte, t, 3.5)
            return
        p, q = t[0], t[-1]
        ep = 4 + min(14, (a.largeur or 2) * .9)
        base = th.couloir if th.sombre else R.melange(th.couloir, th.fond, .1)
        if a.type_passage == "ascenseur":
            R.pointilles(surf, base, p, q, 6, 6, 5)
        else:
            R.ligne(surf, base, p, q, ep)
        L = math.dist(p, q) or 1
        ux, uy = (q[0] - p[0]) / L, (q[1] - p[1]) / L
        bord = R.melange(base, th.texte, .25)
        if a.type_passage in ("escalier", "escalator"):  # marches
            for s in range(10, int(L) - 10, 7):
                cx, cy = p[0] + ux * s, p[1] + uy * s
                pygame.draw.line(surf, bord, (cx - uy * ep / 2.4, cy + ux * ep / 2.4), (cx + uy * ep / 2.4, cy - ux * ep / 2.4), 1)
        if a.type_passage == "tapis_roulant":
            for k in range(int(L / 26)):
                s = (k * 26 + self.t * 20) % L
                R.chevron(surf, bord, (p[0] + ux * s, p[1] + uy * s), math.atan2(uy, ux), 4, 1.6)
        if a.statut == "bloqué":
            R.ligne(surf, th.haut, p, q, 2.6)
        elif not self.neutre:
            R.ligne(surf, R.melange(base, app.couleur_taux(a.taux), .85), p, q, 2.2)
        c = th.haut if a.statut == "bloqué" else self.couleur(a.taux)
        if a.sens == "unique":
            for s in (.35, .65):
                R.chevron(surf, th.texte, (p[0] + ux * L * s, p[1] + uy * L * s), math.atan2(uy, ux), 6, 2.4)
        if a.type_passage == "ascenseur":
            m = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            r = pygame.Rect(0, 0, 18, 18)
            r.center = (round(m[0]), round(m[1]))
            R.rect_arrondi(surf, th.panneau, r, 4, 2, c)
            R.chevron(surf, th.texte, (r.centerx, r.centery - 3), -math.pi / 2, 4, 1.6)
            R.chevron(surf, th.texte, (r.centerx, r.centery + 3), math.pi / 2, 4, 1.6)
            if self.sc.sim.evacuation:   # pas d'ascenseur pendant une évacuation incendie
                R.hachures(surf, th.texte_doux, r.inflate(4, 4), 4, 1)
        if a.statut in ("bloqué", "enfumé"):
            m = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            if a.statut == "bloqué":
                for s in (-1, 1):
                    R.ligne(surf, th.haut, (m[0] - 7, m[1] - 7 * s), (m[0] + 7, m[1] + 7 * s), 3.5)
        if self.survol == i or self.app.selection == i:
            R.ligne(surf, th.texte, p, q, 3.5)

    def _taille(self, n) -> tuple[str, float, float]:
        """Compatibilité (repli sans quais réels) : forme et dimensions d'une zone."""
        return "rect", 30, 30

    def _noeud(self, surf, v, n) -> None:
        th = self.app.theme
        forme, r = self.formes[v]
        c = self.couleur(n.taux)
        bloque, enfume = n.statut == "bloqué", n.statut == "enfumé"
        encre = th.texte if th.sombre else th.arrondissement_bord
        fond = th.panneau if th.sombre else (255, 255, 255)
        if forme == "quai_iso":
            self._quai_iso(surf, v, n, c, encre, bloque, enfume)
            return
        if forme == "sortie":
            evac = self.sc.sim.evacuation and not bloque
            coul = th.evacuation if evac else (th.texte if th.sombre else th.couloir)
            if evac and th.lueur:
                R.lueur(surf, th.evacuation, r.center, 40 + 6 * math.sin(self.t * 6), .5)
            R.rect_arrondi(surf, coul, r, 6 if self._est_metro(n) else 5)
            sur = th.texte_inverse if th.sombre or evac else (255, 255, 255)
            if self._est_metro(n):   # logo générique : M (métro) + RER
                R.cercle(surf, sur, (r.x + 13, r.centery), 8, 1.6)
                R.texte(surf, "M", (r.x + 13, r.centery + 1), 10, sur, style.TITRE, "center")
                R.texte(surf, "RER", (r.x + 36, r.centery + 1), 9, sur, style.CHIFFRES_GRAS, "center")
            else:   # picto discret : une flèche qui sort, de la zone vers la rue
                ang = self.sens_sortie.get(v, 0.0)
                dx, dy = math.cos(ang), math.sin(ang)
                cx, cy = r.center
                R.ligne(surf, sur, (cx - dx * 5, cy - dy * 5), (cx + dx * 4, cy + dy * 4), 2.2)
                R.chevron(surf, sur, (cx + dx * 4, cy + dy * 4), ang, 4.5, 2.2)
            if bloque:
                R.hachures(surf, th.haut, r, 6, 2)
            if self.etages and v in self.mentions_supposees:   # sortie dont le niveau n'a pas de source
                self._contour_pointille(surf, r.inflate(10, 10), th.texte_doux)
            if not self.etages:
                self._label(surf, C.nom_sortie(n.nom), (r.centerx, r.bottom + 5), sortie=True)
            else:   # nom : dessiné en dernier (_etiquettes_finales)
                porte, z = n.extra.get("niveau_porte"), self.niveau(v)
                if porte is not None and z is not None and porte != z:
                    # porte à un autre niveau : petite liaison verticale (le niveau est écrit avec le nom)
                    sens = -1 if porte > z else 1
                    x0 = r.right + 4
                    R.ligne(surf, th.texte_doux, (x0, r.centery - sens * 8), (x0, r.centery + sens * 8), 2)
                    R.chevron(surf, th.texte_doux, (x0, r.centery + sens * 8), math.pi / 2 * sens, 3.5, 2)
            if self.survol == v:
                R.rect_arrondi(surf, None, r.inflate(8, 8), 9, 2, th.texte)
            return
        if th.lueur and not bloque and not self.neutre:
            R.lueur(surf, c, r.center, max(r.w, r.h) * .9, .3 + .4 * n.taux)
        if forme == "quai":   # bande du quai, numéro de voies à la tête, repères des accès réels
            R.rect_arrondi(surf, c, r, 3, 0 if th.sombre else 2, encre)
            if n.extra.get("niveau", 0) < 0:   # quai souterrain : contour pointillé
                R.rect_arrondi(surf, None, r.inflate(6, 6), 4, 1, th.texte_doux)
            _, y_tete, sens = self._bande(v, n)
            pass   # numéro de voies : dessiné après toutes les zones (_textes_finaux)
            R.ligne(surf, encre, (r.x - 2, y_tete), (r.right + 2, y_tete), 3)   # la tête (butoirs)
            for i, a in enumerate(self.sc.g.aretes):
                if v not in (a.source, a.cible):
                    continue
                for acc in a.extra.get("acces", []):
                    if acc["type"] == "tete":
                        continue
                    yy = y_tete + sens * acc.get("part", .5) * r.h
                    R.disque(surf, encre, (r.centerx, yy), 2.6 if acc["type"] != "ascenseur" else 3.4)
        elif forme == "pilule":
            R.rect_arrondi(surf, c, r, r.h // 2, 3, encre)
            R.texte(surf, n.nom.upper(), r.center, 11, th.texte if th.sombre else (255, 255, 255), style.TITRE, "center")
        elif forme == "hall":
            R.rect_arrondi(surf, R.melange(fond, c, .55 if not self.neutre else .35), r, 10, 1 if th.sombre else 2, encre)
            for k, l in enumerate(couper(n.nom, 20)):
                R.texte(surf, l, (r.centerx, r.y + 11 + 15 * k), 12, th.texte, style.TITRE, "midtop")
            if self.etages and v in self.mentions_supposees:   # niveau sans source (mention : en dernier)
                self._contour_pointille(surf, r.inflate(10, 10), th.texte_doux)
        elif forme == "commerce":
            R.rect_arrondi(surf, c, r, 4, 1 if th.sombre else 2, encre)   # nom : dessiné après toutes les zones
        else:   # sanitaires
            R.disque(surf, encre, r.center, r.w / 2 + 1)
            R.disque(surf, c, r.center, r.w / 2 - 1)
            R.texte(surf, "WC", r.center, 9, th.texte_inverse if not th.sombre else th.texte, style.CHIFFRES_GRAS, "center")
        if enfume:
            R.rect_arrondi(surf, None, r.inflate(12, 12), 8, 2, th.fumee)
        if bloque:
            R.hachures(surf, th.haut, r.inflate(6, 6), 6, 2)
        piege = self.sc.sim.bloques.get(v, 0)
        if piege > 0.5 and self.sc.sim.evacuation:
            if self._en_couche:   # image en cache : l'anneau qui palpite est redessiné à chaque image
                self._anneaux.append(r.copy())
            else:
                R.rect_arrondi(surf, None, r.inflate(16 + 3 * math.sin(self.t * 8), 16), 8, 2, th.texte)  # voyageurs bloqués
        if self.survol == v or self.app.selection == v:
            R.rect_arrondi(surf, None, r.inflate(10, 10), 8, 2, th.texte)

    def _quai_iso(self, surf, v, n, c, encre, bloque, enfume) -> None:
        """Vue Étages : la bande du quai en parallélogramme, sa tête (butoirs) et les points de ses accès."""
        th = self.app.theme
        poly = self.poly_quai[v]
        R.polygone(surf, c, poly, 0 if th.sombre else 1.5, encre)
        R.ligne(surf, encre, poly[0], poly[3], 3)                   # la tête
        (tx, ty), (qx, qy) = self.bouts_quai[v]
        for a in self.sc.g.aretes:
            if v not in (a.source, a.cible):
                continue
            for acc in a.extra.get("acces", []):
                if acc["type"] != "tete":
                    s_ = acc.get("part", .5)
                    R.disque(surf, encre, (tx + (qx - tx) * s_, ty + (qy - ty) * s_), 2.4)
        if enfume:
            R.polygone(surf, None, poly, 3, th.fumee)
        if bloque:
            R.polygone(surf, None, poly, 3, th.haut)
        if self.survol == v or self.app.selection == v:
            R.polygone(surf, None, poly, 2.5, th.texte)

    def _contour_pointille(self, surf, r: pygame.Rect, couleur) -> None:
        for a, b in ((r.topleft, r.topright), (r.topright, r.bottomright), (r.bottomright, r.bottomleft),
                     (r.bottomleft, r.topleft)):
            R.pointilles(surf, couleur, a, b, 1.6, 5, 4)

    def _label(self, surf, s, pos, sortie: bool = False) -> None:
        """Nom sous une sortie : en entier, sur deux lignes s'il est long (jamais coupé par « … »)."""
        th = self.app.theme
        for k, ligne in enumerate(couper(s, LARGEUR_NOM)):
            R.etiquette(surf, ligne, (pos[0], pos[1] + 16 * k), 11,
                        th.texte if sortie else R.melange(th.texte_doux, th.texte, .4), th.fond, style.TEXTE)

    def _fumee(self, surf) -> None:
        """La fumée, dans une couche semi-transparente gardée en cache : refaite seulement si la fumée, la mise
        en page ou le thème changent, et 8 fois par seconde pour son lent tourbillon. Rien sans fumée."""
        th = self.app.theme
        g = self.sc.g
        niveaux = tuple(n.niveau_fumee for n in g.noeuds.values())
        if not any(f >= 2 for f in niveaux):
            return
        cle = (self.version, id(self.sc), th.nom, niveaux, int(self.t * 8))
        if self.cache_fumee is None or self.cache_fumee[0] != cle:
            self.cache_fumee = (cle, self._couche_fumee())
        surf.blit(self.cache_fumee[1], self.rect.topleft)

    def _couche_fumee(self) -> pygame.Surface:
        th = self.app.theme
        g = self.sc.g
        couche = pygame.Surface(self.rect.size, pygame.SRCALPHA)
        ox, oy = self.rect.topleft
        for v, n in g.noeuds.items():
            f = n.niveau_fumee
            if f < 2:
                continue
            x, y = self.pos[v]
            for k in range(5):
                ang = self.t * .4 + k * 1.26 + hash(v) % 5
                rr = 14 + f * .42
                c = (x - ox + math.cos(ang) * rr * .45, y - oy + math.sin(ang * 1.3) * rr * .3)
                R.lueur(couche, th.fumee, c, rr * (1.1 + .15 * k), min(.7, f / 100 * .7), additif=False)
        for i, a in enumerate(g.aretes):
            f = (g.noeuds[a.source].niveau_fumee + g.noeuds[a.cible].niveau_fumee) / 2
            if f < 5:
                continue
            p, q = self.trace[i][0], self.trace[i][-1]
            for s in (.33, .66):
                c = (p[0] + (q[0] - p[0]) * s - ox, p[1] + (q[1] - p[1]) * s - oy)
                R.lueur(couche, th.fumee, c, 12 + f * .25, min(.55, f / 100 * .55), additif=False)
        return couche

    def _feu(self, surf) -> None:
        th = self.app.theme
        inc = self.sc.sim.incendie
        if inc is None:
            return
        for v in inc.foyers:
            p = self.pos[v]
            fl = .7 + .3 * math.sin(self.t * 23 + hash(v)) * math.sin(self.t * 7)
            if th.lueur:
                R.lueur(surf, th.feu, p, 64 * fl, .9)
                R.lueur(surf, (255, 220, 120), p, 26 * fl, .9)
            else:
                R.disque(surf, R.melange(th.feu, th.fond, .5), p, 34 * fl)
                R.disque(surf, th.feu, p, 18 * fl)
        for x, y, _, _, vie in self.braises:
            c = R.melange((255, 230, 140), th.feu, 1 - vie)
            if th.lueur:
                R.lueur(surf, c, (x, y), 6, vie)
            R.disque(surf, c, (x, y), 1.6)

    def _evacuation(self, surf) -> None:
        sim = self.sc.sim
        if not sim.evacuation or not sim.tables:
            return
        th = self.app.theme
        for pmr, coul in ((False, th.evacuation), (True, style.PMR)):
            table = sim.tables.get((SORTIE, pmr))
            if not table:
                continue
            for u, n in sim.g.noeuds.items():
                if sim.pop[u].get((SORTIE, pmr), 0) < .3:
                    continue
                v = table.get(u)
                if v is None:
                    continue
                i, sens = self.index_paire.get((u, v), (None, 0))
                pts = self.geometrie(i, sens) if i is not None else [self.pos[u], self.pos[v]]
                for p, q in zip(pts, pts[1:]):
                    L = math.dist(p, q)
                    if L < 4:
                        continue
                    ang = math.atan2(q[1] - p[1], q[0] - p[0])
                    for k in range(int(L / 22)):
                        s_ = ((k * 22 + self.t * 46) % L) / L
                        c = (p[0] + (q[0] - p[0]) * s_, p[1] + (q[1] - p[1]) * s_)
                        if th.lueur:
                            R.lueur(surf, coul, c, 10, .5)
                        R.chevron(surf, coul, c, ang, 6, 2.6)

    # -- « Où suis-je ? » : épingle, chemin vers la sortie, voyageur qui marche ------------------------------
    def polyligne_guide(self) -> list[tuple[float, float]]:
        """Le chemin du voyageur à l'écran : du point où il est (sur son couloir) jusqu'à la sortie, en suivant
        le tracé des couloirs (plan : collecteurs des quais ; Étages : liaisons entre plateaux)."""
        gd = self.app.guide
        if gd is None or not gd.chemin:
            return []
        pts: list[tuple[float, float]] = []
        if gd.en_route:
            u, v, f = gd.en_route
            arc = self._trace_paire(u, v)
            pts += arc[self._indice_arc(arc, f)[0]:] if arc else []
            pts[:0] = [self._point_arc(arc, f)] if arc else []
        for u, v in zip(gd.chemin, gd.chemin[1:]):
            pts += self._trace_paire(u, v)
        return pts or [self.pos[gd.chemin[0]]]

    def _trace_paire(self, u: str, v: str) -> list[tuple[float, float]]:
        i, sens = self.index_paire.get((u, v), (None, 0))
        return list(self.geometrie(i, sens)) if i is not None else [self.pos[u], self.pos[v]]

    @staticmethod
    def _indice_arc(arc, f: float) -> tuple[int, float]:
        """Segment de la polyligne `arc` où tombe la fraction f de sa longueur, et la fraction dans ce segment."""
        longs = [math.dist(a, b) for a, b in zip(arc, arc[1:])]
        cible = f * sum(longs)
        for k, L in enumerate(longs):
            if cible <= L or k == len(longs) - 1:
                return k + 1, (cible / L if L else 0.0)
            cible -= L
        return len(arc), 0.0

    def _point_arc(self, arc, f: float) -> tuple[float, float]:
        if len(arc) < 2:
            return arc[0]
        k, t = self._indice_arc(arc, f)
        a, b = arc[k - 1], arc[k]
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)

    def position_marcheur(self) -> tuple[float, float] | None:
        """Où dessiner le voyageur qui marche (« Suivre ») ; None s'il ne marche pas."""
        gd = self.app.guide
        if gd is None or not gd.suivre:
            return None
        if gd.en_route:
            u, v, f = gd.en_route
            return self._point_arc(self._trace_paire(u, v), f)
        return self.pos.get(gd.zone)

    def _zones_sous_guide(self) -> list[str]:
        """Zones nommées (halls, commerces, sorties…) que le trait de l'itinéraire traverse à l'écran."""
        pts = self.polyligne_guide()
        if len(pts) < 2:
            return []
        res = []
        for v, (forme, r) in self.formes.items():
            if forme in ("quai", "quai_iso"):
                continue
            if any(r.clipline(a, b) for a, b in zip(pts, pts[1:])):
                res.append(v)
        return res

    def point_epingle(self, v: str) -> tuple[float, float]:
        """Pointe de l'épingle : le coin haut-gauche d'une zone dessinée en boîte (son nom reste lisible),
        sinon le centre de la zone."""
        forme, r = self.formes.get(v, ("", None))
        if r is not None and forme in ("hall", "pilule"):
            return (r.x + 10, r.y + 3)
        return self.pos[v]

    def couleur_guide(self):
        gd = self.app.guide
        return style.PMR if gd is not None and gd.fauteuil else self.app.theme.itineraire

    def _chemin_guide(self, surf) -> None:
        """Trait épais (bleu foncé ; violet en fauteuil) et flèches blanches qui défilent vers la sortie."""
        pts = self.polyligne_guide()
        if len(pts) < 2:
            return
        th = self.app.theme
        coul = self.couleur_guide()
        R.polyligne(surf, th.fond, pts, 13)
        R.polyligne(surf, coul, pts, 8)
        pas, vitesse = 26.0, 52.0
        decal = (self.t * vitesse) % pas
        for p, q in zip(pts, pts[1:]):
            L = math.dist(p, q)
            if L < 1:
                continue
            ang = math.atan2(q[1] - p[1], q[0] - p[0])
            s_ = decal
            while s_ < L:
                c = (p[0] + (q[0] - p[0]) * s_ / L, p[1] + (q[1] - p[1]) * s_ / L)
                R.chevron(surf, th.fond if th.sombre else (255, 255, 255), c, ang, 4, 2)
                s_ += pas
            decal = (s_ - L) % pas
        fin = pts[-1]   # la sortie visée : un anneau
        R.cercle(surf, coul, fin, 15, 3)

    def _epingle(self, surf) -> None:
        """Épingle « Vous êtes ici » sur la zone choisie, et le voyageur qui marche (« Suivre »)."""
        gd = self.app.guide
        if gd is None:
            return
        th = self.app.theme
        encre = th.texte if not th.sombre else th.fond
        x, y = self.point_epingle(gd.depart)
        tete = (x, y - 24)
        R.polygone(surf, th.accent, [(x - 8, y - 21), (x + 8, y - 21), (x, y)], 2, encre)
        R.disque(surf, th.accent, tete, 11)
        R.cercle(surf, encre, tete, 11, 2)
        R.disque(surf, encre, tete, 4)
        R.etiquette(surf, "Vous êtes ici", (x - 15, y - 33), 12, th.texte, th.fond, style.TITRE, "midright")
        p = self.position_marcheur()
        if p is None:
            return
        px, py = p
        ombre = pygame.Surface((22, 8), pygame.SRCALPHA)
        pygame.draw.ellipse(ombre, (0, 0, 0, 60), ombre.get_rect())
        surf.blit(ombre, (px - 11, py - 3))
        coul = self.couleur_guide()
        corps = pygame.Rect(0, 0, 12, 16)
        corps.midbottom = (round(px), round(py))
        R.rect_arrondi(surf, coul, corps, 5, 2, encre)
        R.disque(surf, coul, (px, py - 21), 6)
        R.cercle(surf, encre, (px, py - 21), 6, 2)

    # -- interactions ----------------------------------------------------------------------------
    def element_sous(self, pos):
        g = self.sc.g
        from .vue_carte import _dist_segment
        for k, f in enumerate(getattr(self, "faisceaux", [])):
            if _dist_segment(pos, f["haut"], f["bas"]) < 6 + math.sqrt(f["n"]):
                if not any(r.collidepoint(pos) for _, r in self.formes.values()):
                    return ("faisceau", k)
        for v, (forme, r) in self.formes.items():
            if forme == "quai_iso":
                if _dist_segment(pos, *self.bouts_quai[v]) < 7:
                    return v
            elif r.inflate(8, 8).collidepoint(pos):
                return v
        for i, a in enumerate(g.aretes):
            t = self.trace[i]
            if any(_dist_segment(pos, u, w) < 5 for u, w in zip(t, t[1:])):
                return i
        return None

    def evenement(self, e) -> bool:
        geste = self.gestes.evenement(e)
        if e.type == pygame.MOUSEMOTION:
            self.survol = (self.element_sous(e.pos) if self.rect.collidepoint(e.pos) and not self.gestes.en_cours
                           else None)
        if geste is None or geste[0] != "clic":
            return geste is not None
        if self.rect.collidepoint(geste[1]):
            return self.activer(self.element_sous(geste[1]))
        return False

    def activer(self, el) -> bool:
        """Clic (ou Entrée au clavier) sur un élément : sur la vue de la gare et la page Incendie, une zone
        reçoit l'épingle « Vous êtes ici » (le feu se choisit parmi les scénarios) ; ailleurs, l'élément est
        sélectionné."""
        if isinstance(el, str) and self.app.page == "f_sim" and self.app.outil_incendie == "feu":
            self.app.basculer_foyer(el)
            return True
        if isinstance(el, str) and self.app.page in ("gare", "f_sim"):
            self.app.poser_epingle(el)
            return True
        if el is not None:
            self.app.selection = el
            return True
        return False

    def info_survol(self) -> list[str] | None:
        g, el = self.sc.g, self.survol
        if el is None:
            return None
        page = self.app.page
        if isinstance(el, tuple):   # faisceau de liaisons verticales
            f = self.faisceaux[el[1]]
            nom = lambda x: "quais" if x == "quais" else g.noeuds[x].nom  # noqa: E731
            aretes = [g.aretes[i] for i in f["aretes"]]
            titre = f"{C.nombre(f['n'])} accès : {nom(f['noms'][0])} ↔ {nom(f['noms'][1])}"
            if page == "g_flux":
                return [titre, f"{C.debit(sum(a.flux for a in aretes) / self.sc.sim.dt)} sur "
                               f"{C.debit(sum(a.capacite_max for a in aretes))} possibles"]
            if page == "f_sim":
                n_bl = sum(1 for a in aretes if a.statut == "bloqué")
                return [titre, f"{n_bl} liaison{'s' if n_bl > 1 else ''} bloquée{'s' if n_bl > 1 else ''}" if n_bl
                        else "aucune liaison bloquée"]
            return [titre, f"{len(aretes)} liaisons ({', '.join(sorted({a.type_passage for a in aretes}))})"]
        if isinstance(el, int):  # couloir : seulement ce qui concerne la page
            a = g.aretes[el]
            passage = "couloir" if a.type_passage == "couloir" else a.type_passage.replace("_", " ")
            titre = f"{passage} : {g.noeuds[a.source].nom} ↔ {g.noeuds[a.cible].nom}"
            if page == "g_flux":
                return [titre, f"{C.debit(a.flux / self.sc.sim.dt)} sur {C.debit(a.capacite_max)} possibles",
                        f"occupation {C.pourcent(a.taux)}"]
            if page == "f_sim":
                return [titre, C.STATUTS.get(a.statut, a.statut),
                        "accessible en fauteuil" if a.pmr else "non accessible en fauteuil"]
            return [titre, f"{C.distance(a.longueur / 1000)} · " + ("accessible en fauteuil" if a.pmr else "non accessible en fauteuil")]
        n = g.noeuds[el]
        if page == "g_flux":   # cohérent avec le total affiché à droite
            total = self.sc.sim.total() or 1
            return [n.nom, f"{C.nombre(n.occupation)} {C.voyageurs(n.occupation)} ici, "
                           f"soit {C.pourcent(n.occupation / total)} des {C.nombre(total)} de la gare",
                    f"occupation de la zone : {C.pourcent(n.taux)} ({C.nombre(n.capacite_max)} places)"]
        if page == "f_sim":
            return [n.nom, f"fumée {C.pourcent(n.niveau_fumee / 100)} · {C.STATUTS.get(n.statut, n.statut)}",
                    "détecteur de fumée : oui" if n.capteur_fumee else "pas de détecteur (détection retardée)"]
        return [n.nom, C.ZONES.get(n.type, n.type)]
