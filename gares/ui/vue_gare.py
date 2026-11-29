"""Vue « Gare » : plan signalétique d'une gare (quais réels en bandes, halls, couloirs), flux, fumée, évacuation."""
from __future__ import annotations

import math
import random

import pygame

from .. import conventions as C
from .. import style
from ..core.flux import SORTIE
from . import rendu as R
from .particules import Particules

PERSONNES_PAR_POINT = 6  # 1 particule ≈ 6 personnes (deux fois moins de particules qu'avant)


LARGEUR_NOM = 26  # caractères par ligne pour les noms de sorties (au-delà : retour à la ligne)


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

    @property
    def sc(self):
        return self.app.scenario_page

    @property
    def neutre(self) -> bool:
        """Pas de couleurs d'occupation : vue de la gare et page Incendie."""
        return self.app.page != "g_flux"

    def couleur(self, taux: float):
        """Couleur d'occupation (page Flux) ou gris neutre (autres pages)."""
        th = self.app.theme
        if self.neutre:
            return R.melange(th.fond, th.texte, .42 if th.sombre else .5)
        return self.app.couleur_taux(taux)

    def preparer(self, rect: pygame.Rect, gare_id: str) -> None:
        self.rect, self.gare_id = rect, gare_id
        self.survol = None  # le survol d'une autre gare n'a plus de sens (évite un KeyError)
        g = self.sc.g
        xs = [n.x for n in g.noeuds.values()]
        # le cadrage tient compte de la longueur des bandes de quais, pas seulement de leur centre
        ys = [n.y + d * n.extra["plan"]["longueur"] / 2 for n in g.noeuds.values() if "plan" in n.extra for d in (-1, 1)]
        ys += [n.y for n in g.noeuds.values()]
        zone = rect.inflate(-190, -130).move(0, 6)
        ech = min(zone.w / ((max(xs) - min(xs)) or 1), zone.h / ((max(ys) - min(ys)) or 1))
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        self.pos = {v: (zone.centerx + (n.x - cx) * ech, zone.centery - (n.y - cy) * ech) for v, n in g.noeuds.items()}
        self.ech = ech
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
        y_bas = max((r.bottom for r in surf_), default=0) + 32   # sous les numéros de voies
        y_haut = min((r.top for r in surf_), default=0) - 32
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
        self.particules.vider()
        self.braises.clear()
        self.pos_cle = (rect.topleft, rect.size)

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
            r = pygame.Rect(0, 0, 54 if self._est_metro(n) else 48, 26)
        r.center = (round(x), round(y))
        return {"carrefour": "hall", "magasin": "commerce", "sanitaire": "wc"}.get(n.type, "sortie"), r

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
        pps = self.app.pas_par_seconde if self.app.lecture else 0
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
        th, app = self.app.theme, self.app
        g, sim = self.sc.g, self.sc.sim
        clip = surf.get_clip()
        surf.set_clip(self.rect)
        surf.fill(th.fond, self.rect)
        if th.sombre:
            R.lueur(surf, th.fond_2, self.rect.center, max(self.rect.size) * .7, 1.0)
        # couloirs
        for i, a in enumerate(g.aretes):
            self._arete(surf, i, a)
        if app.page != "f_sim":  # Incendie : on ne montre que feu, fumée, blocages et évacuation
            self.particules.dessiner(surf, self.geometrie, lambda i: self.couleur(g.aretes[i].taux), 2.4,
                                     th.lueur and not self.neutre, th)
        self._fumee(surf)
        self._evacuation(surf)
        for v, n in g.noeuds.items():
            self._noeud(surf, v, n)
        self._feu(surf)
        surf.set_clip(clip)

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
        if forme == "sortie":
            evac = self.sc.sim.evacuation and not bloque
            coul = th.evacuation if evac else (th.texte if th.sombre else th.couloir)
            if evac and th.lueur:
                R.lueur(surf, th.evacuation, r.center, 40 + 6 * math.sin(self.t * 6), .5)
            R.rect_arrondi(surf, coul, r, 6)
            sur = th.texte_inverse if th.sombre or evac else (255, 255, 255)
            if self._est_metro(n):   # logo générique : M (métro) + RER
                R.cercle(surf, sur, (r.x + 13, r.centery), 8, 1.6)
                R.texte(surf, "M", (r.x + 13, r.centery + 1), 10, sur, style.TITRE, "center")
                R.texte(surf, "RER", (r.x + 36, r.centery + 1), 9, sur, style.CHIFFRES_GRAS, "center")
            else:
                R.texte(surf, "SORTIE", (r.centerx, r.centery + 1), 10, sur, style.CHIFFRES_GRAS, "center")
            if bloque:
                R.hachures(surf, th.haut, r, 6, 2)
            self._label(surf, n.nom, (r.centerx, r.bottom + 6), sortie=True)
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
            lab = "–".join(n.extra.get("voies", [])) or "?"
            rang = sorted((w for w, m in self.sc.g.noeuds.items() if m.type == "quai"),
                          key=lambda w: self.pos[w][0]).index(v)
            decal = 9 + (12 if rang % 2 else 0)   # quinconce : deux hauteurs de libellés
            R.texte(surf, lab, (r.centerx, y_tete - sens * decal), 9, th.texte, style.CHIFFRES_GRAS, "center")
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
        elif forme == "commerce":
            R.rect_arrondi(surf, c, r, 4, 1 if th.sombre else 2, encre)
            R.texte(surf, n.nom, (r.right + 5, r.centery), 10, th.texte_doux, style.TEXTE, "midleft")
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
            R.rect_arrondi(surf, None, r.inflate(16 + 3 * math.sin(self.t * 8), 16), 8, 2, th.texte)  # voyageurs bloqués
        if self.survol == v or self.app.selection == v:
            R.rect_arrondi(surf, None, r.inflate(10, 10), 8, 2, th.texte)

    def _label(self, surf, s, pos, sortie: bool = False) -> None:
        """Nom sous une sortie : en entier, sur deux lignes s'il est long (jamais coupé par « … »)."""
        th = self.app.theme
        for k, ligne in enumerate(couper(s, LARGEUR_NOM)):
            R.etiquette(surf, ligne, (pos[0], pos[1] + 16 * k), 11,
                        th.texte if sortie else R.melange(th.texte_doux, th.texte, .4), th.fond, style.TEXTE)

    def _fumee(self, surf) -> None:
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
        surf.blit(couche, self.rect.topleft)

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

    # -- interactions ----------------------------------------------------------------------------
    def element_sous(self, pos):
        g = self.sc.g
        for v, (forme, r) in self.formes.items():
            if r.inflate(8, 8).collidepoint(pos):
                return v
        from .vue_carte import _dist_segment
        for i, a in enumerate(g.aretes):
            t = self.trace[i]
            if any(_dist_segment(pos, u, w) < 5 for u, w in zip(t, t[1:])):
                return i
        return None

    def evenement(self, e) -> bool:
        if e.type == pygame.MOUSEMOTION:
            self.survol = self.element_sous(e.pos) if self.rect.collidepoint(e.pos) else None
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.rect.collidepoint(e.pos):
            el = self.element_sous(e.pos)
            if isinstance(el, str) and self.app.mode_feu:
                self.sc.allumer(el, self.app.params_feu)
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
