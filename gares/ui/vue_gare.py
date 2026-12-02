"""Vue « Gare » : plan signalétique d'une gare (quais réels en bandes, halls, couloirs), flux, fumée, évacuation."""
from __future__ import annotations

import math
import random

import pygame

from .. import conventions as C
from .. import style
from ..core.flux import SORTIE
from . import rendu as R
from .camera import Camera, Gestes
from .particules import Particules

PERSONNES_PAR_POINT = 6  # 1 particule ≈ 6 personnes (deux fois moins de particules qu'avant)


LARGEUR_NOM = 26  # caractères par ligne pour les noms de sorties (au-delà : retour à la ligne)
T_VOIE = 12       # taille des numéros de voies
T_COMMERCE = 10   # taille des noms de commerces
MARGE_PLAQUE = 6  # marge intérieure des plaques des noms de commerces
MARGE_COLLECTEUR = 48   # écart entre les têtes de quais et le collecteur des couloirs (place des numéros)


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
        if gare_id != self.gare_id:   # autre gare : vue d'ensemble ; même gare (autre page) : on garde le zoom
            self.camera.recentrer()
        self.rect, self.gare_id = rect, gare_id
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
        # sens de la flèche de chaque sortie : de sa zone vers la sortie (on sort par là)
        self.sens_sortie = {}
        for v, n in g.noeuds.items():
            if n.type == "sortie":
                voisin = next((self.ancre_paire[(v, w)][1] for w in g.voisinage(v) if (v, w) in self.ancre_paire), None)
                x, y = self.pos[v]
                self.sens_sortie[v] = math.atan2(y - voisin[1], x - voisin[0]) if voisin else 0.0
        self._cache_textes: dict = {}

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
            labs = {w: "–".join(g.noeuds[w].extra.get("voies", [])) or "?" for w in vs}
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
                    if meilleur is None or coups < meilleur[0]:
                        meilleur = (coups, ancre, p, lr, lignes)
                    if coups == 0:
                        break
                if meilleur[0] == 0:
                    break
            res[v] = meilleur[1:]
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
        self._noms_commerces(surf)
        self._feu(surf)
        if self.app.page == "f_sim" and sim.compteurs.t_fin_evacuation is not None:
            self._bilan(surf)
        surf.set_clip(clip)

    def _noms_commerces(self, surf) -> None:
        """Numéros de voies et noms des commerces, par-dessus tout le plan, sur une plaque : aucun couloir ni
        aucune zone ne les barre."""
        th = self.app.theme
        for v, d in self.voies.items():
            if d["visible"] or self.survol == v:
                self._texte_voie(surf, d, th.texte)
        coul = R.melange(th.texte_doux, th.texte, .3)
        for v, (ancre, p, cadre, lignes) in self.noms_commerces.items():
            hl = cadre.h / len(lignes)
            for k, l in enumerate(lignes):
                R.etiquette(surf, l, (cadre.centerx, cadre.y + k * hl), T_COMMERCE, coul, th.fond, style.TEXTE,
                            "midtop", alpha=235, marge=MARGE_PLAQUE)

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
        for v, q in sorted(self.restes_bloques().items(), key=lambda t: t[1]):
            if q < .5:
                continue
            _, r = self.formes[v]
            self._noeud(surf, v, g.noeuds[v])
            cadre = r.inflate(12, 12)
            if th.lueur:
                R.lueur(surf, th.haut, cadre.center, max(cadre.size) * .7, .45)
            R.rect_arrondi(surf, None, cadre, 9, 3, th.haut)
            s = f"{C.nombre(q)} {'bloqué' if round(q) == 1 else 'bloqués'}"
            tw, h = R.taille_texte(s, 12, style.CHIFFRES_GRAS)
            b = pygame.Rect(0, 0, tw + 16, h + 6)
            b.midbottom = (cadre.centerx, cadre.y - 4)
            R.rect_arrondi(surf, th.haut, b, b.h // 2)
            R.texte(surf, s, b.center, 12, (255, 255, 255), style.CHIFFRES_GRAS, "center")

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
            self._label(surf, C.nom_sortie(n.nom), (r.centerx, r.bottom + 5), sortie=True)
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
        geste = self.gestes.evenement(e)
        if e.type == pygame.MOUSEMOTION:
            self.survol = (self.element_sous(e.pos) if self.rect.collidepoint(e.pos) and not self.gestes.en_cours
                           else None)
        if geste is None or geste[0] != "clic":
            return geste is not None
        if self.rect.collidepoint(geste[1]):
            el = self.element_sous(geste[1])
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
