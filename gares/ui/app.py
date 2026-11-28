"""Application pygame : accueil (Paris) → une gare → une page par consigne du sujet.

Navigation :
  barre du haut   : fil d'Ariane  Paris › Gare › Page   + thème / daltonien
  accueil         : carte de Paris, clic sur une gare
  page d'une gare : menu latéral (une entrée par consigne), contenu, contrôles seulement si utiles
La fenêtre s'adapte à l'écran : tout est dessiné sur une surface logique de 1440 × 900, mise à l'échelle.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pygame

from .. import config, style
from ..core.chemins import longueur_chemin
from ..core.fumee import ParametresIncendie
from . import rendu as R
from .reponses import carte_reponse
from .scenario import scenario_gare, scenario_macro
from .vue_carte import VueCarte
from .vue_gare import VueGare
from .widgets import Bouton, Curseur, Segments

W, H, BARRE, MENU = config.LARGEUR, config.HAUTEUR, config.BARRE, config.MENU
H_TIMELINE = 64
COLONNE = 320

GROUPES = [("1", "Simulation"), ("2", "Itinéraires")]
PAGES = [  # clé, titre, groupe, étiquette, description courte
    ("gare", "La gare", "0", "", "Choisissez ce que vous voulez explorer."),
    ("g_flux", "Flux de voyageurs", "1", "Simulation", "Les voyageurs circulent dans la gare ; chaque zone est colorée selon son taux d'occupation."),
    ("f_sim", "Incendie & évacuation", "1", "Simulation", "Cliquez sur un nœud du plan pour allumer un feu, puis observez l'évacuation."),
    ("z_court", "Chemin le plus court", "2", "Itinéraire", "Cliquez un point de départ sur la carte : le chemin le plus court jusqu'à la gare."),
    ("z_fluide", "Chemin le moins encombré", "2", "Itinéraire", "Cliquez un point de départ sur la carte : le chemin qui évite les zones chargées."),
    ("z_pmr", "Chemin accessible PMR", "2", "Itinéraire", "Cliquez un point de départ sur la carte : un chemin praticable en fauteuil roulant."),
]
TITRES = {p[0]: p[1] for p in PAGES}
ORDRE = [p[0] for p in PAGES]
COLONNE_REPONSE = 350
DEPART_DEFAUT = {"GARE_NORD": "QUARTIER_MONTPARNASSE", "GARE_EST": "QUARTIER_MONTPARNASSE",
                 "GARE_ST_LAZARE": "QUARTIER_MONTPARNASSE", "GARE_LYON": "QUARTIER_ST_LAZ",
                 "GARE_MONTPARNASSE": "QUARTIER_ST_LAZ"}
FORMULES = {"court": "w(e) = longueur", "fluide": "w(e) = longueur · (1 + 4τe² + 4τv²)", "pmr": "w(e) = longueur si PMR, sinon ∞"}


class _VueVide:
    def evenement(self, e) -> bool:
        return False

    def info_survol(self):
        return None


_VUE_VIDE = _VueVide()


class App:
    def __init__(self, fenetre: pygame.Surface | None = None) -> None:
        pygame.init()
        pygame.display.set_caption("Gares de Paris — flux, évacuation, graphes")
        self.fenetre = fenetre or pygame.display.set_mode((W, H))
        self.ecran = pygame.Surface((W, H))
        self.horloge = pygame.time.Clock()
        self.theme_idx, self.daltonien = 1, False
        self.critere, self.connaissance, self.affluence = config.CRITERE_DEFAUT, "globale", config.AFFLUENCE
        self.lecture, self.pas_par_seconde = True, config.PAS_PAR_SECONDE
        self.params_feu = ParametresIncendie(config.ALPHA, config.THETA1, config.THETA2, config.DELTA, config.SOURCE_FEU)
        self.page, self.gare_active = "accueil", None
        self.macro = scenario_macro(self)
        self.sc_flux: dict = {}
        self.sc_feu: dict = {}
        self.carte = VueCarte(self)
        self.carte_iti = VueCarte(self)
        self.carte_iti.mode = "itineraire"
        self.vgare = VueGare(self)
        self.selection = None
        self.accu, self.en_cours, self.glisse_timeline = 0.0, True, False
        self.transition = None
        self.souris = (0, 0)
        self.notif: tuple[str, float] | None = None
        self.t_recalcul = 0.0
        self.contenu = pygame.Rect(0, BARRE, W, H - BARRE)
        self.carte.preparer(self.contenu)
        for _ in range(40):
            self.macro.avancer()
        self.construire()

    # -- état -----------------------------------------------------------------------------
    @property
    def theme(self):
        return style.THEMES[self.theme_idx]

    @property
    def scenario_page(self):
        if self.gare_active is None:
            return None
        return (self.sc_feu if self.page == "f_sim" else self.sc_flux).get(self.gare_active)

    @property
    def scenario_gare(self):  # compatibilité
        return self.scenario_page

    @property
    def mode_feu(self) -> bool:
        return self.page == "f_sim"

    @property
    def simule(self) -> bool:
        return self.page in ("gare", "g_flux", "f_sim")

    def couleur_taux(self, t: float):
        bas, moyen, haut = style.DALTONIEN if self.daltonien else (self.theme.bas, self.theme.moyen, self.theme.haut)
        if t < config.SEUIL_ORANGE:
            return bas
        return moyen if t < config.SEUIL_ROUGE else haut

    def notifier(self, s: str) -> None:
        self.notif = (s, 2.5)

    # -- navigation -----------------------------------------------------------------------------
    def accueil(self) -> None:
        pos = self.carte.pos.get(self.gare_active) if self.gare_active else None
        self._transition(pos, zoom=-1 if pos else 0)
        self.page = "accueil"
        self.construire()

    def ouvrir_gare(self, gid: str, pos=None) -> None:
        for d in (self.sc_flux, self.sc_feu):
            if gid not in d:
                d[gid] = scenario_gare(self, gid, self.macro.g)
                for _ in range(60):
                    d[gid].avancer()
        self._transition(pos, zoom=1 if pos else 0)
        self.gare_active = gid
        self.page = "gare"
        self.selection = None
        self.construire()

    def aller(self, page: str) -> None:
        if page != self.page:
            self._transition(None, 0)
            self.page = page
            self.construire()

    def _transition(self, pos, zoom: int) -> None:
        self.transition = {"t": 0.0, "ancien": self.ecran.subsurface(self.contenu).copy(), "pos": pos, "zoom": zoom,
                           "rect": self.contenu.copy()}

    # -- mise en page -----------------------------------------------------------------------------
    def construire(self) -> None:
        """Calcule les zones de la page courante et crée ses contrôles."""
        bx = W - 230
        self.widgets = [
            Bouton(pygame.Rect(bx, 12, 100, 34), "Jour" if self.theme.sombre else "Nuit", self._basculer_theme),
            Bouton(pygame.Rect(bx + 110, 12, 104, 34), "Daltonien", lambda: setattr(self, "daltonien", not self.daltonien),
                   actif=lambda: self.daltonien),
        ]
        self.timeline = None
        if self.page == "accueil":
            self.contenu = pygame.Rect(0, BARRE, W, H - BARRE)
            self.carte.preparer(self.contenu)
            self.liste_gares = pygame.Rect(W - 330, BARRE + 24, 306, 0)
            return
        self.menu = pygame.Rect(0, BARRE, MENU, H - BARRE)
        self.contenu = pygame.Rect(MENU, BARRE, W - MENU, H - BARRE)
        self.corps = pygame.Rect(MENU + 28, BARRE + 96, W - MENU - 56, H - BARRE - 110)
        # précédent / suivant
        k = ORDRE.index(self.page)
        if self.page == "gare":
            plan = pygame.Rect(self.corps.x, self.corps.y + 36, self.corps.w, self.corps.h - 36)
            self.vgare.preparer(plan, self.gare_active)
            return
        if k > 0:
            self.widgets.append(Bouton(pygame.Rect(self.contenu.right - 262, BARRE + 30, 112, 34), "← Précédent",
                                       lambda: self.aller(ORDRE[k - 1])))
        if k < len(ORDRE) - 1:
            self.widgets.append(Bouton(pygame.Rect(self.contenu.right - 140, BARRE + 30, 112, 34), "Suivant →",
                                       lambda: self.aller(ORDRE[k + 1])))
        self.visuel = pygame.Rect(self.corps.x, self.corps.y, self.corps.w - COLONNE_REPONSE - 20, self.corps.h)
        self.reponse = pygame.Rect(self.visuel.right + 20, self.corps.y, COLONNE_REPONSE, self.corps.h)
        p = self.page
        if p in ("z_court", "z_fluide", "z_pmr"):
            self.carte_iti.preparer(self.visuel)
            self.carte_iti.criteres_affiches = [p[2:]]
            self.carte_iti.arrivee = self.gare_active
            if self.carte_iti.depart in (None, self.gare_active) or \
                    self.macro.g.noeuds[self.carte_iti.depart].extra.get("gare") == self.gare_active:
                self.carte_iti.depart = DEPART_DEFAUT[self.gare_active]
            self.carte_iti.calculer_itineraires()
        elif p in ("g_flux", "f_sim"):
            plan = pygame.Rect(self.corps.x, self.corps.y, self.corps.w - COLONNE - 16, self.corps.h - H_TIMELINE - 8)
            self.vgare.preparer(plan, self.gare_active)
            self.timeline = pygame.Rect(self.corps.x, plan.bottom + 8, self.corps.w, H_TIMELINE)
            self.colonne = pygame.Rect(plan.right + 16, self.corps.y, COLONNE, plan.h)
            self._controles("flux" if p == "g_flux" else "incendie")

    def _controles(self, p: str) -> None:
        c = self.colonne
        x, w, y = c.x + 20, c.w - 40, c.y + 20
        bw = (w - 8) / 2
        self.bouton_lecture = Bouton(pygame.Rect(x, y, bw, 40), "Pause" if self.lecture else "Lecture", self._basculer_lecture, principal=True)
        self.widgets += [self.bouton_lecture, Bouton(pygame.Rect(x + bw + 8, y, bw, 40), "Recommencer", self.reinitialiser)]
        y += 62
        self.widgets.append(Curseur(pygame.Rect(x, y, w, 30), "Vitesse (pas / s)", 1, 30, lambda: self.pas_par_seconde,
                                    lambda v: setattr(self, "pas_par_seconde", v), "{:.0f}", 1))
        y += 46
        if p == "flux":
            self.widgets += [
                Curseur(pygame.Rect(x, y, w, 30), "Affluence", .3, 2.5, lambda: self.affluence,
                        lambda v: (setattr(self, "affluence", v), self.appliquer()), "× {:.1f}", .1),
                Segments(pygame.Rect(x, y + 66, w, 34), [("court", "Plus court"), ("fluide", "Moins encombré")],
                         lambda: self.critere, lambda v: (setattr(self, "critere", v), self.appliquer())),
            ]
            self.y_stats = y + 124
        else:
            hw = (w - 16) / 2
            self.widgets += [
                Curseur(pygame.Rect(x, y, hw, 30), "α diffusion", .02, .5, lambda: self.params_feu.alpha,
                        lambda v: self._feu("alpha", v), "{:.2f}", .01),
                Curseur(pygame.Rect(x + hw + 16, y, hw, 30), "δ retard", 0, 20, lambda: self.params_feu.delta,
                        lambda v: self._feu("delta", int(v)), "{:.0f}", 1),
                Curseur(pygame.Rect(x, y + 44, hw, 30), "θ1 enfumé", 5, 90, lambda: self.params_feu.theta1,
                        lambda v: self._feu("theta1", min(v, self.params_feu.theta2 - 5)), "{:.0f}", 1),
                Curseur(pygame.Rect(x + hw + 16, y + 44, hw, 30), "θ2 bloqué", 10, 100, lambda: self.params_feu.theta2,
                        lambda v: self._feu("theta2", max(v, self.params_feu.theta1 + 5)), "{:.0f}", 1),
                Segments(pygame.Rect(x, y + 106, w, 34), [("globale", "Info globale"), ("locale", "Info locale")],
                         lambda: self.connaissance, lambda v: (setattr(self, "connaissance", v), self.appliquer())),
                Bouton(pygame.Rect(x, y + 152, w, 38), "Déclencher l'évacuation", self.evacuer),
            ]
            self.y_stats = y + 214
        self.y_titre_routage = y + 48 if p == "flux" else y + 88

    # -- actions ----------------------------------------------------------------------------------
    def reinitialiser(self) -> None:
        sc = self.scenario_page
        if sc:
            sc.reinitialiser()
            for _ in range(60):
                sc.avancer()
            self.construire()

    def evacuer(self) -> None:
        sc = self.scenario_page
        if sc and not sc.sim.evacuation:
            if not sc.au_present:
                sc.aller_a(len(sc.historique) - 1)
            sc.sim.declencher_evacuation()
            sc.evenements.append((sc.sim.t, "alarme"))

    def appliquer(self) -> None:
        for sc in [self.macro, *self.sc_flux.values(), *self.sc_feu.values()]:
            sc.sim.critere, sc.sim.connaissance = self.critere, self.connaissance
            sc.sim.regles.facteur = self.affluence
            if sc.sim.incendie:
                sc.sim.incendie.p = self.params_feu

    def _feu(self, cle, v) -> None:
        setattr(self.params_feu, cle, v)
        self.appliquer()

    def _basculer_lecture(self) -> None:
        self.lecture = not self.lecture
        if hasattr(self, "bouton_lecture"):
            self.bouton_lecture.libelle = "Pause" if self.lecture else "Lecture"

    def _basculer_theme(self) -> None:
        self.theme_idx = (self.theme_idx + 1) % len(style.THEMES)
        self.construire()

    # -- cartes « réponse » ------------------------------------------------------------------------
    def blocs_reponse(self, p: str):
        if p not in ("z_court", "z_fluide", "z_pmr"):
            return None
        g, ci = self.macro.g, self.carte_iti
        crit = p[2:]
        ch, _ = ci.itineraires.get(crit, ([], 0))
        court, _ = ci.itineraires.get("court", ([], 0))
        nd = g.noeuds[ci.depart]
        dep = nd.nom.replace("Paris ", "") if nd.type == "gare" else \
            f"{nd.nom.split(' — ')[0]}, {g.noeuds[nd.extra['gare']].nom.replace('Paris ', '')}"
        b = [("titre", "Départ"), ("texte", dep),
             ("titre", "Arrivée"), ("texte", g.noeuds[self.gare_active].nom.replace("Paris ", "")),
             ("titre", "Trajet")]
        if not ch:
            return b + [("texte", "Aucun chemin possible.")]
        for u, v in zip(ch, ch[1:]):
            a = g.arete(u, v)
            b.append(("valeur", (a.extra.get("ligne") or "à pied",
                                 f"→ {g.noeuds[v].nom.replace('Paris ', '').split(' — ')[0][:16]}")))
        temps = sum(g.arete(u, v).temps_traversee for u, v in zip(ch, ch[1:]))
        b += [("espace", 6), ("valeur", ("Distance", f"{longueur_chemin(g, ch):.1f} km")),
              ("valeur", ("Durée estimée", f"{temps:.0f} min"))]
        if crit != "court" and court and abs(longueur_chemin(g, ch) - longueur_chemin(g, court)) > 1e-9:
            b.append(("valeur", ("Détour / plus court", f"+ {longueur_chemin(g, ch) - longueur_chemin(g, court):.1f} km")))
        return b

    # -- dessin : cadre -------------------------------------------------------------------------------
    def dessiner_barre(self, surf) -> None:
        th = self.theme
        r = pygame.Rect(0, 0, W, BARRE)
        surf.fill(th.panneau, r)
        pygame.draw.line(surf, th.panneau_bord, (0, BARRE - 1), (W, BARRE - 1), 1 if th.sombre else 3)
        R.disque(surf, th.accent, (30, BARRE // 2), 9)
        if not th.sombre:
            R.cercle(surf, th.texte, (30, BARRE // 2), 9, 2)
        x = 52
        self.miettes = []
        items = [("Paris", self.accueil)]
        if self.page != "accueil":
            nom = self.macro.g.noeuds[self.gare_active].nom.replace("Paris ", "")
            items += [(nom, lambda: self.aller("gare"))] + ([] if self.page == "gare" else [(TITRES[self.page], None)])
        for k, (lab, action) in enumerate(items):
            dernier = k == len(items) - 1
            taille, fonte = (17, style.TITRE) if k == 0 else (15, style.TEXTE)
            coul = th.texte if dernier else th.texte_doux
            rr = R.texte(surf, lab.upper() if k == 0 else lab, (x, BARRE // 2), taille, coul, fonte, "midleft")
            if action and rr.collidepoint(self.souris):
                pygame.draw.line(surf, th.texte, (rr.x, rr.bottom + 1), (rr.right, rr.bottom + 1), 2)
            self.miettes.append((rr.inflate(10, 16), action))
            x = rr.right + 14
            if not dernier:
                R.chevron(surf, th.texte_doux, (x, BARRE // 2), 0, 5, 2)
                x += 18

    def dessiner_menu(self, surf) -> None:
        th = self.theme
        r = self.menu
        surf.fill(th.panneau, r)
        pygame.draw.line(surf, th.panneau_bord, (r.right - 1, r.y), (r.right - 1, r.bottom), 1 if th.sombre else 3)
        n = self.macro.g.noeuds[self.gare_active]
        x = r.x + 20
        R.texte(surf, n.nom.replace("Paris ", "").upper(), (x, r.y + 16), 18, th.texte, style.TITRE)
        # changer de gare sans quitter la page
        self.liens_menu = []
        cx = x
        for gid, ng in self.macro.g.noeuds.items():
            if ng.type != "gare":
                continue
            code = {"GARE_NORD": "NORD", "GARE_EST": "EST", "GARE_ST_LAZARE": "LAZ", "GARE_LYON": "LYON",
                    "GARE_MONTPARNASSE": "MONT"}[gid]
            w = R.taille_texte(code, 10, style.CHIFFRES_GRAS)[0] + 12
            chip = pygame.Rect(cx, r.y + 46, w, 20)
            if gid == self.gare_active:
                R.rect_arrondi(surf, th.accent, chip, 10)
                coul = th.sur_accent
            else:
                R.rect_arrondi(surf, R.melange(th.panneau, th.texte, .12 if chip.collidepoint(self.souris) else .06), chip, 10)
                coul = th.texte_doux
            R.texte(surf, code, chip.center, 10, coul, style.CHIFFRES_GRAS, "center")
            if gid != self.gare_active:
                self.liens_menu.append((chip, lambda g=gid: self._changer_gare(g)))
            cx += w + 4
        y = r.y + 80
        item = pygame.Rect(r.x + 8, y, r.w - 16, 30)
        actif = self.page == "gare"
        if actif:
            R.rect_arrondi(surf, R.melange(th.panneau, th.accent, .22 if th.sombre else .35), item, 8)
            R.rect_arrondi(surf, th.accent, pygame.Rect(item.x, item.y + 6, 4, item.h - 12), 2)
        elif item.collidepoint(self.souris):
            R.rect_arrondi(surf, R.melange(th.panneau, th.texte, .06), item, 8)
        R.texte(surf, "Vue de la gare", (item.x + 16, item.centery), 13, th.texte, style.TITRE if actif else style.TEXTE, "midleft")
        self.liens_menu.append((item, lambda: self.aller("gare")))
        y += 40
        for num, nom_groupe in GROUPES:
            R.texte(surf, f"{num} · {nom_groupe}".upper(), (x, y + 8), 10, th.texte_doux, style.CHIFFRES_GRAS)
            y += 26
            for cle, titre, grp, _, _ in PAGES:
                if grp != num:
                    continue
                item = pygame.Rect(r.x + 8, y, r.w - 16, 28)
                actif, survol = cle == self.page, item.collidepoint(self.souris)
                if actif:
                    R.rect_arrondi(surf, R.melange(th.panneau, th.accent, .22 if th.sombre else .35), item, 8)
                    R.rect_arrondi(surf, th.accent, pygame.Rect(item.x, item.y + 6, 4, item.h - 12), 2)
                elif survol:
                    R.rect_arrondi(surf, R.melange(th.panneau, th.texte, .06), item, 8)
                R.texte(surf, titre, (item.x + 16, item.centery), 13, th.texte if actif or survol else R.melange(th.texte, th.panneau, .25),
                        style.TITRE if actif else style.TEXTE, "midleft")
                self.liens_menu.append((item, lambda c=cle: self.aller(c)))
                y += 29
            y += 6

    def _changer_gare(self, gid: str) -> None:
        page = self.page
        self.ouvrir_gare(gid)
        self.page = page
        self.construire()

    def dessiner_entete(self, surf) -> None:
        th = self.theme
        cle, titre, grp, etiquette, desc = next(p for p in PAGES if p[0] == self.page)
        x, y = self.contenu.x + 28, self.contenu.y + 18
        R.texte(surf, etiquette.upper(), (x, y), 10, th.accent if th.sombre else th.texte_doux, style.CHIFFRES_GRAS)
        R.texte(surf, titre, (x, y + 14), 30, th.texte, style.TITRE)
        R.texte(surf, desc, (x + 1, y + 54), 13, th.texte_doux)

    # -- dessin : pages ------------------------------------------------------------------------------
    def dessiner_accueil(self, surf) -> None:
        th = self.theme
        self.carte.dessiner(surf)
        # titre
        R.texte(surf, "PARIS", (36, BARRE + 26), 46, th.texte, style.TITRE)
        R.texte(surf, "5 grandes gares · choisissez-en une", (38, BARRE + 80), 15, th.texte_doux)
        # liste des gares
        g = self.macro.g
        gares = [n for n in g.noeuds.values() if n.type == "gare"]
        r = self.liste_gares
        r.h = 52 + len(gares) * 62
        fond = th.panneau if th.sombre else (255, 255, 255)
        R.rect_arrondi(surf, fond, r, 14, 1 if th.sombre else 2, th.panneau_bord if th.sombre else th.texte)
        R.texte(surf, "LES GARES", (r.x + 20, r.y + 18), 10, th.texte_doux, style.CHIFFRES_GRAS)
        self.liens_gares = []
        for k, n in enumerate(gares):
            item = pygame.Rect(r.x + 8, r.y + 42 + k * 62, r.w - 16, 56)
            if item.collidepoint(self.souris) or self.carte._gare_survolee() == n.id:
                R.rect_arrondi(surf, R.melange(fond, th.accent, .18), item, 10)
            R.texte(surf, n.nom.replace("Paris ", ""), (item.x + 14, item.y + 8), 16, th.texte, style.TITRE)
            R.texte(surf, f"{n.taux * 100:.0f} %", (item.right - 14, item.y + 9), 13, th.texte, style.CHIFFRES_GRAS, "topright")
            piste = pygame.Rect(item.x + 14, item.y + 36, item.w - 28, 6)
            R.rect_arrondi(surf, R.melange(fond, th.texte, .1), piste, 3)
            R.rect_arrondi(surf, self.couleur_taux(n.taux), pygame.Rect(piste.x, piste.y, max(6, piste.w * min(1, n.taux)), 6), 3)
            self.liens_gares.append((item, n.id))
        y = r.bottom + 14
        R.texte(surf, "taux d'occupation τ", (r.x + 4, y), 11, th.texte_doux)
        for k, (lab, t) in enumerate([("< 0,4", .1), ("0,4 – 0,8", .5), ("≥ 0,8", .9)]):
            cx = r.x + 4 + k * 100
            R.rect_arrondi(surf, self.couleur_taux(t), pygame.Rect(cx, y + 22, 16, 9), 3)
            R.texte(surf, lab, (cx + 22, y + 17), 11, th.texte, style.CHIFFRES)

    def dessiner_simulation(self, surf) -> None:
        th = self.theme
        self.vgare.dessiner(surf)
        c = self.colonne
        fond = th.panneau if th.sombre else (255, 255, 255)
        R.rect_arrondi(surf, fond, c, 14, 1 if th.sombre else 2, th.panneau_bord if th.sombre else th.texte)
        x, w = c.x + 20, c.w - 40
        sc = self.scenario_page
        sim = sc.sim
        if self.page == "g_flux":
            R.texte(surf, "ROUTAGE DES VOYAGEURS", (x, self.y_titre_routage), 10, th.texte_doux, style.CHIFFRES_GRAS)
            occ = sim.total()
            lignes = [("Personnes dans la gare", f"{occ:,.0f}"), ("Entrées", f"{sim.compteurs.entres:,.0f}"),
                      ("Parties en train", f"{sim.compteurs.partis_train:,.0f}")]
            y = self.y_stats
        else:
            R.texte(surf, "INFORMATION DES VOYAGEURS", (x, self.y_titre_routage), 10, th.texte_doux, style.CHIFFRES_GRAS)
            y = self.y_stats
            etat = "ÉVACUATION" if sim.evacuation else ("FEU NON DÉTECTÉ" if sim.incendie else "AUCUN FEU")
            coul = th.haut if sim.evacuation else (th.feu if sim.incendie else th.bas)
            pill = pygame.Rect(x, y, R.taille_texte(etat, 11, style.CHIFFRES_GRAS)[0] + 18, 22)
            R.rect_arrondi(surf, coul, pill, 11)
            R.texte(surf, etat, pill.center, 11, th.sur_accent if not th.sombre else th.texte_inverse, style.CHIFFRES_GRAS, "center")
            y += 34
            c_ = sim.compteurs
            piege = (sum(sim.bloques.values()) + sum(sim.pieges_couloir.values())) if sim.evacuation else 0
            lignes = [("Personnes dans la gare", f"{sim.total():,.0f}"), ("Évacuées", f"{c_.evacues:,.0f}"),
                      ("Bloquées", f"{piege:,.0f}")]
            if c_.t_fin_evacuation is not None and c_.t_alarme is not None:
                lignes.append(("Durée d'évacuation", f"{(c_.t_fin_evacuation - c_.t_alarme) * sim.dt:.1f} min"))
            if not sim.incendie:
                R.texte(surf, "→ cliquez sur un nœud du plan", (x, c.bottom - 30), 12, th.feu, style.TEXTE)
        for k, (lab, v) in enumerate(lignes):
            yy = y + k * 24
            R.texte(surf, lab, (x, yy), 12, th.texte_doux)
            R.texte(surf, v.replace(",", " "), (x + w, yy), 13, th.texte, style.CHIFFRES_GRAS, "topright")
        if self.page == "g_flux":
            yy = y + len(lignes) * 24 + 18
            R.texte(surf, "τ = occupation / capacité", (x, yy), 11, th.texte_doux)
            for k, (lab, t) in enumerate([("< 0,4", .1), ("0,4 – 0,8", .5), ("≥ 0,8", .9)]):
                cx = x + k * 92
                R.rect_arrondi(surf, self.couleur_taux(t), pygame.Rect(cx, yy + 24, 16, 9), 3)
                R.texte(surf, lab, (cx + 22, yy + 19), 11, th.texte, style.CHIFFRES)
        self.dessiner_timeline(surf)

    def dessiner_timeline(self, surf) -> None:
        th = self.theme
        r = self.timeline
        fond = th.panneau if th.sombre else (255, 255, 255)
        R.rect_arrondi(surf, fond, r, 12, 1 if th.sombre else 2, th.panneau_bord if th.sombre else th.texte)
        sc = self.scenario_page
        zone = pygame.Rect(r.x + 150, r.y + 14, r.w - 176, r.h - 28)
        self.zone_timeline = zone
        t_min = sc.sim.t * sc.sim.dt
        R.texte(surf, f"TEMPS  {int(t_min):02d}:{int(t_min * 60) % 60:02d}", (r.x + 20, r.y + 14), 10, th.texte_doux, style.CHIFFRES_GRAS)
        R.texte(surf, "glisser pour revenir" if sc.au_present else "◀ dans le passé", (r.x + 20, r.y + 32), 11,
                th.texte_doux if sc.au_present else th.accent_2, style.TEXTE)
        n = len(sc.series)
        m = max(sc.series) or 1
        pts = [(zone.x + zone.w * i / max(1, n - 1), zone.bottom - zone.h * v / m) for i, v in enumerate(sc.series)]
        if len(pts) > 1:
            pas = max(1, len(pts) // 400)
            pts = pts[::pas] + [pts[-1]]
            couche = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
            R.polygone(couche, (*th.accent_2, 40), [(zone.x, zone.bottom)] + pts + [(pts[-1][0], zone.bottom)])
            surf.blit(couche, (0, 0))
            R.polyligne(surf, th.accent_2, pts, 2)
        for j, (t, lab) in enumerate(sc.evenements):
            ex = zone.x + zone.w * (t - sc.historique[0]["t"]) / max(1, n - 1)
            coul = th.feu if lab == "feu" else th.haut
            pygame.draw.line(surf, coul, (ex, zone.y - 4), (ex, zone.bottom), 2)
            R.texte(surf, lab.upper(), (ex + 4, zone.y - 4 + (j % 2) * 13), 9, coul, style.CHIFFRES_GRAS)
        px = zone.x + zone.w * sc.index / max(1, n - 1)
        pygame.draw.line(surf, th.texte, (px, zone.y - 6), (px, zone.bottom + 4), 2)
        R.disque(surf, th.accent, (px, zone.bottom + 4), 6)

    def dessiner_gare(self, surf) -> None:
        """Page d'une gare : son plan, en grand et animé, avec des raccourcis vers les 5 pages."""
        th = self.theme
        n = self.macro.g.noeuds[self.gare_active]
        x0, y0 = self.contenu.x + 28, self.contenu.y + 18
        R.texte(surf, n.nom.replace("Paris ", ""), (x0, y0 + 4), 30, th.texte, style.TITRE)
        g = self.sc_flux[self.gare_active].g
        R.texte(surf, f"Plan de la gare · {len(g.noeuds)} nœuds · {len(g.aretes)} couloirs · {len(g.sorties())} sorties",
                (x0 + 1, y0 + 46), 13, th.texte_doux)
        self.vgare.dessiner(surf)
        # raccourcis
        self.liens_cartes = []
        x, y = self.corps.x, self.corps.y - 8
        for cle in [p[0] for p in PAGES if p[2] in ("1", "2")]:
            lab = TITRES[cle]
            w = R.taille_texte(lab, 13)[0] + 58
            r = pygame.Rect(x, y, w, 34)
            survol = r.collidepoint(self.souris)
            fond = th.panneau if th.sombre else (255, 255, 255)
            R.rect_arrondi(surf, R.melange(fond, th.accent, .25) if survol else fond, r, 17, 1 if th.sombre else 2,
                           th.panneau_bord if th.sombre else th.texte)
            icone = {"g_flux": "flux", "f_sim": "feu", "z_court": "court", "z_fluide": "fluide", "z_pmr": "pmr"}[cle]
            self._icone(surf, icone, (r.x + 22, r.centery), petit=True)
            R.texte(surf, lab, (r.x + 42, r.centery), 13, th.texte, ancre="midleft")
            self.liens_cartes.append((r, cle))
            x += w + 10
        lx, ly = self.corps.x + 6, self.corps.bottom - 24
        R.texte(surf, "occupation", (lx, ly), 11, th.texte_doux)
        for k, (lab, t) in enumerate([("< 0,4", .1), ("0,4 – 0,8", .5), ("≥ 0,8", .9)]):
            cx = lx + 80 + k * 92
            R.rect_arrondi(surf, self.couleur_taux(t), pygame.Rect(cx, ly + 4, 14, 8), 3)
            R.texte(surf, lab, (cx + 20, ly), 11, th.texte, style.CHIFFRES)

    def _icone(self, surf, kind: str, c, petit: bool = False) -> None:
        th = self.theme
        if not petit:
            R.disque(surf, R.melange(th.fond, th.accent, .35), c, 22)
        x, y = c
        if kind == "flux":
            for k in range(3):
                R.disque(surf, self.couleur_taux((.1, .5, .9)[k]), (x - 10 + k * 10, y), 4)
        elif kind == "feu":
            R.disque(surf, th.feu, (x, y + 3), 9)
            R.disque(surf, (255, 210, 110), (x, y + 5), 4)
            R.polygone(surf, th.feu, [(x - 7, y), (x, y - 13), (x + 7, y)])
        else:
            coul = {"court": th.accent_2, "fluide": th.accent, "pmr": (196, 132, 252)}[kind]
            R.polyligne(surf, coul, [(x - 11, y + 8), (x - 3, y - 2), (x + 4, y + 4), (x + 11, y - 8)], 3.5)
            R.disque(surf, th.texte, (x - 11, y + 8), 3)
            R.disque(surf, th.texte, (x + 11, y - 8), 3)

    def dessiner_contenu(self, surf) -> None:
        th = self.theme
        surf.fill(th.fond, self.contenu)
        p = self.page
        if p == "accueil":
            self.dessiner_accueil(surf)
            return
        if p == "gare":
            self.dessiner_gare(surf)
            return
        self.dessiner_entete(surf)
        if p in ("g_flux", "f_sim"):
            self.dessiner_simulation(surf)
            return
        self.vue_active().dessiner(surf)
        blocs = self.blocs_reponse(p)
        if blocs is not None:
            carte_reponse(surf, th, self.reponse, blocs, "ITINÉRAIRE")

    def vue_active(self):
        if self.page == "accueil":
            return self.carte
        if self.page == "gare":
            return self.vgare
        if self.page in ("z_court", "z_fluide", "z_pmr"):
            return self.carte_iti
        return self.vgare

    def dessiner(self) -> None:
        surf = self.ecran
        self.dessiner_contenu(surf)
        if self.transition:
            tr = self.transition
            e = R.ease_in_out(tr["t"])
            rect = self.contenu
            nouveau = surf.subsurface(rect).copy()
            surf.fill(self.theme.fond, rect)
            if tr["zoom"]:  # entrée / sortie d'une gare : zoom vers le point cliqué
                pos = tr["pos"]
                z_old = 1 + 2.5 * e if tr["zoom"] > 0 else 1 - .4 * e
                z_new = .6 + .4 * e if tr["zoom"] > 0 else 3.5 - 2.5 * e
                couches = ((nouveau, z_new, e, rect), (tr["ancien"], z_old, 1 - e, tr["rect"]))
                for img, z, a, r0 in couches:
                    w, h = int(r0.w * z), int(r0.h * z)
                    im = pygame.transform.smoothscale(img, (max(1, w), max(1, h)))
                    im.set_alpha(int(255 * a))
                    fx, fy = (pos[0] - r0.x) / r0.w, (pos[1] - r0.y) / r0.h
                    surf.blit(im, (pos[0] - w * fx, pos[1] - h * fy))
            else:  # changement de page : fondu + léger glissement
                ancien = tr["ancien"]
                ancien.set_alpha(int(255 * (1 - e)))
                nouveau.set_alpha(int(255 * e))
                surf.blit(nouveau, (rect.x, rect.y + 14 * (1 - e)))
                surf.blit(ancien, tr["rect"].topleft)
        if self.page != "accueil":
            self.dessiner_menu(surf)
        info = self.vue_active().info_survol()
        if info and not self.transition:
            self._infobulle(surf, [l for l in info if l])
        self.dessiner_barre(surf)
        for w in self.widgets:
            w.dessiner(surf, self.theme)
        if self.notif:
            s, t = self.notif
            wt, _ = R.taille_texte(s, 13)
            r = pygame.Rect(0, 0, wt + 40, 40)
            r.midbottom = (W // 2, H - 24)
            R.rect_arrondi(surf, self.theme.texte, r, 20)
            R.texte(surf, s, r.center, 13, self.theme.fond, ancre="center", alpha=int(255 * min(1, t * 2)))

    def _infobulle(self, surf, lignes) -> None:
        th = self.theme
        w = max([R.taille_texte(l, 12, style.CHIFFRES)[0] for l in lignes[1:]] + [R.taille_texte(lignes[0], 13, style.TITRE)[0]]) + 28
        h = 34 + 18 * (len(lignes) - 1)
        x = min(self.souris[0] + 18, W - w - 8)
        y = min(self.souris[1] + 18, H - h - 8)
        r = pygame.Rect(x, y, w, h)
        ombre = pygame.Surface((w + 16, h + 16), pygame.SRCALPHA)
        pygame.draw.rect(ombre, (0, 0, 0, 60), ombre.get_rect(), border_radius=14)
        surf.blit(ombre, (x - 4, y + 2))
        R.rect_arrondi(surf, th.panneau if th.sombre else (255, 255, 255), r, 10, 1 if th.sombre else 2, th.accent if th.sombre else th.texte)
        R.texte(surf, lignes[0], (x + 14, y + 10), 13, th.texte, style.TITRE)
        for k, l in enumerate(lignes[1:]):
            R.texte(surf, l, (x + 14, y + 32 + 18 * k), 12, th.texte_doux, style.CHIFFRES)

    # -- événements ---------------------------------------------------------------------------------------
    def evenement(self, e) -> None:
        if e.type == pygame.QUIT:
            self.en_cours = False
            return
        if e.type == pygame.MOUSEMOTION:
            self.souris = e.pos
        if e.type == pygame.KEYDOWN:
            k = e.key
            if k == pygame.K_SPACE and self.simule:
                self._basculer_lecture()
            elif k == pygame.K_ESCAPE and self.page != "accueil":
                self.accueil()
            elif k == pygame.K_t:
                self._basculer_theme()
            elif k == pygame.K_d:
                self.daltonien = not self.daltonien
            elif self.page != "accueil" and k in (pygame.K_DOWN, pygame.K_PAGEDOWN):
                self.aller(ORDRE[min(len(ORDRE) - 1, ORDRE.index(self.page) + 1)])
            elif self.page != "accueil" and k in (pygame.K_UP, pygame.K_PAGEUP):
                self.aller(ORDRE[max(0, ORDRE.index(self.page) - 1)])
            elif k == pygame.K_RIGHT and self.simule:
                self.lecture = True
                self._basculer_lecture()
                self.scenario_page.avancer()
            elif k == pygame.K_LEFT and self.simule:
                self.lecture = True
                self._basculer_lecture()
                self.scenario_page.aller_a(self.scenario_page.index - 1)
            return
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            for r, action in getattr(self, "miettes", []):
                if action and r.collidepoint(e.pos):
                    action()
                    return
            if self.page != "accueil":
                for r, action in getattr(self, "liens_menu", []):
                    if r.collidepoint(e.pos):
                        action()
                        return
            if self.page == "gare":
                for r, cle in getattr(self, "liens_cartes", []):
                    if r.collidepoint(e.pos):
                        self.aller(cle)
                        return
            else:
                for r, gid in getattr(self, "liens_gares", []):
                    if r.collidepoint(e.pos):
                        self.ouvrir_gare(gid, self.carte.pos[gid])
                        return
            if self.timeline and self.timeline.collidepoint(e.pos):
                self.glisse_timeline = True
        if e.type == pygame.MOUSEBUTTONUP and e.button == 1:
            self.glisse_timeline = False
        if self.glisse_timeline and e.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEMOTION):
            z, sc = self.zone_timeline, self.scenario_page
            self.lecture = True
            self._basculer_lecture()
            sc.aller_a(round((e.pos[0] - z.x) / z.w * (len(sc.historique) - 1)))
            return
        for w in self.widgets:
            if w.evenement(e):
                return
        self.vue_active().evenement(e)

    # -- boucle --------------------------------------------------------------------------------------------
    def maj(self, dt: float) -> None:
        self.accu += dt * self.pas_par_seconde if self.lecture else 0
        n = 0
        while self.accu >= 1 and n < 4:
            self.accu -= 1
            n += 1
            self.macro.avancer()
            if self.simule and self.scenario_page:
                self.scenario_page.avancer()
        self.accu = min(self.accu, 1)
        for w in self.widgets:
            w.maj(dt, self.souris)
        if self.page == "accueil":
            self.carte.maj(dt)
        elif self.page in ("z_court", "z_fluide", "z_pmr"):
            self.carte_iti.maj(dt)
            self.t_recalcul += dt
            if self.t_recalcul > 2:  # le critère « moins encombré » dépend de l'occupation actuelle
                self.t_recalcul = 0
                anim = self.carte_iti.anim_iti
                self.carte_iti.calculer_itineraires()
                self.carte_iti.anim_iti = anim
        elif self.page in ("gare", "g_flux", "f_sim"):
            self.vgare.maj(dt)
        if self.transition:
            self.transition["t"] += dt / (style.D_TRANSITION if self.transition["zoom"] else .35)
            if self.transition["t"] >= 1:
                self.transition = None
        if self.notif:
            self.notif = (self.notif[0], self.notif[1] - dt)
            if self.notif[1] <= 0:
                self.notif = None

    def _vers_logique(self, e):
        """Convertit la position de la souris (fenêtre mise à l'échelle) en coordonnées logiques."""
        fw, fh = self.fenetre.get_size()
        if (fw, fh) == (W, H) or not hasattr(e, "pos"):
            return e
        d = dict(e.dict)
        d["pos"] = (int(e.pos[0] * W / fw), int(e.pos[1] * H / fh))
        if "rel" in d:
            d["rel"] = (int(e.rel[0] * W / fw), int(e.rel[1] * H / fh))
        return pygame.event.Event(e.type, d)

    def frame(self) -> None:
        dt = min(self.horloge.tick(config.FPS) / 1000, 1 / 20)
        for e in pygame.event.get():
            if e.type == pygame.VIDEORESIZE:
                self.fenetre = pygame.display.get_surface()
                continue
            self.evenement(self._vers_logique(e))
        self.maj(dt)
        self.dessiner()
        if self.fenetre.get_size() == (W, H):
            self.fenetre.blit(self.ecran, (0, 0))
        else:
            pygame.transform.smoothscale(self.ecran, self.fenetre.get_size(), self.fenetre)
        pygame.display.flip()


def taille_fenetre() -> tuple[int, int]:
    """La plus grande fenêtre au format 1440 × 900 qui tient dans l'écran (avec une marge)."""
    try:
        dw, dh = pygame.display.get_desktop_sizes()[0]
    except Exception:
        return W, H
    s = min(1.0, dw * .94 / W, dh * .86 / H)
    return int(W * s), int(H * s)


async def principal() -> None:
    pygame.init()
    fenetre = pygame.display.set_mode(taille_fenetre(), pygame.RESIZABLE)
    app = App(fenetre)
    while app.en_cours:
        app.frame()
        await asyncio.sleep(0)
    pygame.quit()


def lancer() -> None:
    asyncio.run(principal())


# --- captures d'écran (README, rapport) -----------------------------------------------------------
def capturer(dossier: str = "docs/captures") -> list[Path]:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    app = App(pygame.display.set_mode((W, H)))
    out = Path(dossier)
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.png"):
        f.unlink()
    fichiers = []

    def anim(n=40, dt=1 / 30):
        for _ in range(n):
            app.maj(dt)
            app.dessiner()

    def snap(nom):
        anim(1)
        f = out / f"{nom}.png"
        pygame.image.save(app.ecran, str(f))
        fichiers.append(f)

    for _ in range(60):
        app.macro.avancer()
    app.carte.survol = "GARE_ST_LAZARE"
    app.souris = tuple(map(int, app.carte.pos["GARE_ST_LAZARE"]))
    anim(60)
    snap("00_accueil")
    app.carte.survol = None
    app.souris = (0, 0)
    app.ouvrir_gare("GARE_ST_LAZARE", app.carte.pos["GARE_ST_LAZARE"])
    for k, page in enumerate(ORDRE):
        app.aller(page)
        if page == "f_sim":
            app.scenario_page.allumer("LAZ_M2", app.params_feu)
            sc = app.scenario_page
            while not sc.sim.evacuation:
                sc.avancer()
            for _ in range(4):
                sc.avancer()
            app.pas_par_seconde = 1
        anim(30)
        snap(f"{k + 1:02d}_{page}")
        app.pas_par_seconde = config.PAS_PAR_SECONDE
    app.theme_idx = 0
    app.aller("f_sim")
    anim(20)
    snap("07_incendie_nuit")
    app.accueil()
    anim(40)
    snap("08_accueil_nuit")
    return fichiers
