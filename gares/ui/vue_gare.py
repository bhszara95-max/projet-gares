"""Vue « Gare » : le graphe interne d'une gare, ses flux, la fumée et l'évacuation."""
from __future__ import annotations

import math
import random

import pygame

from .. import style
from ..core.flux import SORTIE
from . import rendu as R
from .particules import Particules

PERSONNES_PAR_POINT = 3


class VueGare:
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

    def preparer(self, rect: pygame.Rect, gare_id: str) -> None:
        self.rect, self.gare_id = rect, gare_id
        g = self.sc.g
        xs = [n.x for n in g.noeuds.values()]
        ys = [n.y for n in g.noeuds.values()]
        zone = rect.inflate(-190, -130).move(0, 6)
        ech = min(zone.w / ((max(xs) - min(xs)) or 1), zone.h / ((max(ys) - min(ys)) or 1))
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        self.pos = {v: (zone.centerx + (n.x - cx) * ech, zone.centery - (n.y - cy) * ech) for v, n in g.noeuds.items()}
        self.particules.vider()
        self.braises.clear()
        self.pos_cle = (rect.topleft, rect.size)

    def geometrie(self, i: int, sens: int):
        a = self.sc.g.aretes[i]
        p, q = self.pos[a.source], self.pos[a.cible]
        return [p, q] if sens == 0 else [q, p]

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
            self._grille(surf)
        else:
            self._grille(surf)
        # couloirs
        for i, a in enumerate(g.aretes):
            self._arete(surf, i, a)
        self.particules.dessiner(surf, self.geometrie, lambda i: app.couleur_taux(g.aretes[i].taux), 2.4, th.lueur, th)
        self._fumee(surf)
        self._evacuation(surf)
        for v, n in g.noeuds.items():
            self._noeud(surf, v, n)
        self._feu(surf)
        surf.set_clip(clip)

    def _grille(self, surf) -> None:
        th = self.app.theme
        c = R.melange(th.fond, th.texte, .05 if th.sombre else .07)
        for x in range(self.rect.x, self.rect.right, 40):
            pygame.draw.line(surf, c, (x, self.rect.y), (x, self.rect.bottom))
        for y in range(self.rect.y, self.rect.bottom, 40):
            pygame.draw.line(surf, c, (self.rect.x, y), (self.rect.right, y))

    def _arete(self, surf, i, a) -> None:
        th, app = self.app.theme, self.app
        p, q = self.pos[a.source], self.pos[a.cible]
        ep = 6 + min(22, (a.largeur or 2) * 1.35)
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
        c = app.couleur_taux(a.taux)
        if a.statut == "bloqué":
            c = th.haut
        R.ligne(surf, R.melange(base, c, .85), p, q, 2.2)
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
            R.ligne(surf, th.accent_2, p, q, 3.5)

    def _taille(self, n) -> tuple[str, float, float]:
        if n.type == "quai":
            return "pilule", 150, 40
        if n.type == "carrefour":
            r = 13 + 15 * math.sqrt(n.capacite_max / 900)
            return "rond", r, r
        if n.type == "magasin":
            return "carre", 30, 30
        if n.type == "sanitaire":
            return "rond", 12, 12
        return "sortie", 46, 28

    def _noeud(self, surf, v, n) -> None:
        th, app = self.app.theme, self.app
        p = self.pos[v]
        forme, w, h = self._taille(n)
        c = app.couleur_taux(n.taux)
        bloque = n.statut == "bloqué"
        enfume = n.statut == "enfumé"
        encre = th.texte if th.sombre else th.arrondissement_bord
        if forme == "sortie":
            r = pygame.Rect(0, 0, w, h)
            r.center = (round(p[0]), round(p[1]))
            coul = th.evacuation if (self.sc.sim.evacuation and not bloque) else (th.texte if th.sombre else th.couloir)
            if self.sc.sim.evacuation and not bloque and th.lueur:
                R.lueur(surf, th.evacuation, p, 40 + 6 * math.sin(self.t * 6), .5)
            R.rect_arrondi(surf, coul, r, 6)
            R.texte(surf, "SORTIE", (r.centerx, r.centery + 1), 10, th.texte_inverse if th.sombre or self.sc.sim.evacuation else (255, 255, 255),
                    style.CHIFFRES_GRAS, "center")
            src = n.extra.get("connecte_a", "")
            mg = self.app.macro.g
            if src in mg.noeuds and mg.noeuds[src].type == "source":
                R.picto(surf, mg.noeuds[src].extra["type_source"], (r.right + 14, r.centery), 20, th)
            elif src in mg.noeuds:
                R.disque(surf, th.accent, (r.right + 14, r.centery), 9)
            if bloque:
                R.hachures(surf, th.haut, r, 6, 2)
            self._label(surf, n.nom, (p[0], r.bottom + 6), sortie=True)
            if self.survol == v:
                R.rect_arrondi(surf, None, r.inflate(8, 8), 9, 2, th.accent_2)
            return
        # lueur d'occupation
        if th.lueur and not bloque:
            R.lueur(surf, c, p, (w if forme != "pilule" else 70) * 1.9, .35 + .4 * n.taux)
        if forme == "pilule":
            r = pygame.Rect(0, 0, w, h)
            r.center = (round(p[0]), round(p[1]))
            if th.sombre:
                R.rect_arrondi(surf, th.panneau, r, h // 2)
                plein = pygame.Rect(r.x, r.y, max(h, int(r.w * min(1, n.taux))), r.h)
                R.rect_arrondi(surf, R.melange(th.panneau, c, .55), plein, h // 2)
                R.rect_arrondi(surf, None, r, h // 2, 2, c)
            else:
                R.rect_arrondi(surf, c, r, h // 2, 3, encre)
            R.texte(surf, n.nom.upper()[:24], (r.centerx, r.centery - 6), 11, th.texte if th.sombre else (255, 255, 255),
                    style.TITRE, "center")
            R.texte(surf, f"{n.occupation:.0f} / {n.capacite_max}", (r.centerx, r.centery + 9), 10,
                    th.texte_doux if th.sombre else (255, 255, 255), style.CHIFFRES, "center")
            zone = r
        elif forme == "carre":
            r = pygame.Rect(0, 0, w, w)
            r.center = (round(p[0]), round(p[1]))
            R.rect_arrondi(surf, th.panneau if th.sombre else c, r, 7, 3 if not th.sombre else 2, c if th.sombre else encre)
            if th.sombre:
                R.rect_arrondi(surf, c, r.inflate(-14, -14), 3)
            zone = r
            self._label(surf, n.nom, (p[0], r.bottom + 5))
        else:
            if th.sombre:
                R.disque(surf, th.panneau, p, w)
                R.arc(surf, R.melange(th.panneau, th.texte, .15), p, w - 2, 0, 2 * math.pi, 4)
                R.arc(surf, c, p, w - 2, -math.pi / 2, -math.pi / 2 + 2 * math.pi * max(.03, min(1, n.taux)), 4)
                R.disque(surf, c, p, w * .38)
            else:
                R.disque(surf, encre, p, w + 2)
                R.disque(surf, c, p, w - 1)
            if n.type == "sanitaire":
                R.texte(surf, "WC", p, 9, th.texte_inverse if not th.sombre else th.texte, style.CHIFFRES_GRAS, "center")
            zone = pygame.Rect(p[0] - w, p[1] - w, 2 * w, 2 * w)
            self._label(surf, n.nom, (p[0], p[1] + w + 5))
        if not n.capteur_fumee:  # capteur absent
            q = (zone.right - 2, zone.top + 2)
            R.disque(surf, th.panneau, q, 7)
            R.cercle(surf, th.texte_doux, q, 7, 1)
            R.ligne(surf, th.texte_doux, (q[0] - 4, q[1] - 4), (q[0] + 4, q[1] + 4), 1.6)
        if enfume:
            if forme == "pilule":
                R.rect_arrondi(surf, None, zone.inflate(14, 14), 26, 2, th.fumee)
            else:
                R.cercle(surf, th.fumee, p, max(w, h) * .75 + 8, 2)
        if bloque:
            R.hachures(surf, th.haut, zone.inflate(6, 6), 6, 2)
            R.texte(surf, "BLOQUÉ", (p[0], zone.top - 10), 10, th.haut, style.CHIFFRES_GRAS, "center")
        piege = self.sc.sim.bloques.get(v, 0)
        if piege > 0.5 and self.sc.sim.evacuation:
            if forme == "pilule":
                R.rect_arrondi(surf, None, zone.inflate(18, 18), 28, 2, th.haut)
            else:
                R.cercle(surf, th.haut, p, max(w, h) * .7 + 12 + 3 * math.sin(self.t * 8), 2)
            R.texte(surf, f"⚠ {piege:.0f}", (zone.right + 6, zone.top - 6), 12, th.haut, style.CHIFFRES_GRAS, "midleft")
        if self.survol == v or self.app.selection == v:
            if forme == "pilule":
                R.rect_arrondi(surf, None, zone.inflate(10, 10), 24, 2, th.accent_2)
            else:
                R.cercle(surf, th.accent_2, p, max(w, h) * .62 + 10, 2.5)

    def _label(self, surf, s, pos, sortie: bool = False) -> None:
        th = self.app.theme
        R.etiquette(surf, s if len(s) < 34 else s[:32] + "…", pos, 11, th.texte if sortie else R.melange(th.texte_doux, th.texte, .4),
                    th.fond, style.TEXTE)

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
        for a in g.aretes:
            f = (g.noeuds[a.source].niveau_fumee + g.noeuds[a.cible].niveau_fumee) / 2
            if f < 5:
                continue
            p, q = self.pos[a.source], self.pos[a.cible]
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
        for pmr, coul in ((False, th.evacuation), (True, (196, 132, 252))):
            table = sim.tables.get((SORTIE, pmr))
            if not table:
                continue
            for u, n in sim.g.noeuds.items():
                if sim.pop[u].get((SORTIE, pmr), 0) < .3:
                    continue
                v = table.get(u)
                if v is None:
                    continue
                p, q = self.pos[u], self.pos[v]
                L = math.dist(p, q) or 1
                ang = math.atan2(q[1] - p[1], q[0] - p[0])
                off = 7 if pmr else -7
                ox, oy = -math.sin(ang) * off * .0, math.cos(ang) * off * .0
                for k in range(int(L / 22)):
                    s = ((k * 22 + self.t * 46) % L) / L
                    c = (p[0] + (q[0] - p[0]) * s + ox, p[1] + (q[1] - p[1]) * s + oy)
                    if th.lueur:
                        R.lueur(surf, coul, c, 10, .5)
                    R.chevron(surf, coul, c, ang, 6, 2.6)

    def _entete(self, surf) -> None:
        th = self.app.theme
        g = self.sc.g
        nom = self.app.macro.g.noeuds[self.gare_id].nom
        x, y = self.rect.x + 28, self.rect.y + 22
        R.texte(surf, "← CARTE   ÉCHAP", (x, y), 11, th.texte_doux, style.CHIFFRES_GRAS)
        R.texte(surf, nom.upper(), (x, y + 18), style.T_ENORME, th.texte, style.TITRE)
        R.texte(surf, f"graphe interne · {len(g.noeuds)} nœuds · {len(g.aretes)} arêtes", (x + 2, y + 72), 13,
                th.texte_doux, style.TEXTE)
        if self.app.mode_feu and not self.sc.sim.incendie:
            R.texte(surf, "MODE INCENDIE — cliquez sur un nœud pour déclencher un feu", (self.rect.centerx, self.rect.bottom - 28),
                    13, th.feu, style.CHIFFRES_GRAS, "center")

    # -- interactions ----------------------------------------------------------------------------
    def element_sous(self, pos):
        g = self.sc.g
        for v, n in g.noeuds.items():
            forme, w, h = self._taille(n)
            p = self.pos[v]
            if forme in ("pilule", "sortie"):
                if abs(pos[0] - p[0]) < w / 2 + 4 and abs(pos[1] - p[1]) < h / 2 + 4:
                    return v
            elif math.dist(pos, p) < max(w, h) * (.6 if forme == "carre" else 1.0) + 4:
                return v
        for i, a in enumerate(g.aretes):
            from .vue_carte import _dist_segment
            if _dist_segment(pos, self.pos[a.source], self.pos[a.cible]) < 7:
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
        if isinstance(el, int):
            a = g.aretes[el]
            return [f"{a.type_passage.replace('_', ' ')} · {g.noeuds[a.source].nom} ↔ {g.noeuds[a.cible].nom}"[:60],
                    f"capacité  {a.capacite_max:.0f} pers/min", f"flux      {a.flux / self.sc.sim.dt:.0f} pers/min",
                    f"τ         {a.taux * 100:.0f} %", f"longueur  {a.longueur:.0f} m · largeur {a.largeur} m",
                    f"PMR {'oui' if a.pmr else 'non'} · {a.sens} · {a.statut}"]
        n = g.noeuds[el]
        return [n.nom, f"type       {n.type}", f"occupation {n.occupation:.0f} / {n.capacite_max}",
                f"τ          {n.taux * 100:.0f} %", f"fumée      {n.niveau_fumee:.0f} / 100 · {n.statut}",
                f"capteur    {'oui' if n.capteur_fumee else 'non (retard δ)'}"]
