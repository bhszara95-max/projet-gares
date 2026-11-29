"""Application pygame : accueil (Paris) → une gare → une page par consigne du sujet.

Navigation :
  barre du haut   : fil d'Ariane  Paris › Gare › Page   + plein écran / thème (mode daltonien retiré pour l'instant)
  accueil         : carte de Paris, clic sur une gare
  page d'une gare : menu latéral (une entrée par consigne), contenu, contrôles seulement si utiles
La fenêtre s'adapte à l'écran : tout est dessiné sur une surface logique de hauteur 900, dont la largeur
suit le format de la fenêtre (au moins 1280), puis mise à l'échelle. Plein écran : bouton ou touche F.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pygame

from .. import config, opendata, style
from .. import conventions as C
from ..core.chemins import longueur_chemin
from ..core.fumee import ParametresIncendie
from . import rendu as R
from .reponses import carte_reponse
from .scenario import scenario_gare, scenario_macro
from .vue_carte import VueCarte
from .vue_gare import VueGare, couper
from .widgets import Bouton, Curseur, Repli, Segments

W, H, BARRE, MENU = config.LARGEUR, config.HAUTEUR, config.BARRE, config.MENU
WEB = sys.platform == "emscripten"  # version navigateur (pygbag)


def largeur_logique(fw: int, fh: int) -> int:
    """Largeur logique pour une fenêtre fw × fh : même format, hauteur 900, au moins LARGEUR_MIN."""
    if fw <= 0 or fh <= 0:
        return W
    return max(config.LARGEUR_MIN, round(H * fw / fh))
H_TIMELINE = 34  # barre fine : position + repères FEU / ALARME
COLONNE = 320

GROUPES = [("1", "Simulation"), ("2", "Itinéraires")]
PAGES = [  # clé, titre, groupe, étiquette, description courte
    ("gare", "La gare", "0", "", "Choisissez ce que vous voulez explorer."),
    ("g_flux", "Flux de voyageurs", "1", "Simulation", "Les voyageurs circulent dans la gare ; chaque zone est colorée selon son occupation."),
    ("f_sim", "Incendie & évacuation", "1", "Simulation", "Un feu se déclare : la fumée se propage et les voyageurs évacuent par les sorties encore libres."),
    ("z_court", "Itinéraire le plus court", "2", "Itinéraire", "Cliquez un point de départ sur la carte : l'itinéraire le plus court jusqu'à la gare."),
    ("z_fluide", "Itinéraire le moins encombré", "2", "Itinéraire", "Cliquez un point de départ sur la carte : l'itinéraire qui évite les zones chargées."),
    ("z_pmr", "Itinéraire accessible (PMR)", "2", "Itinéraire", "Cliquez un point de départ sur la carte : un itinéraire accessible en fauteuil roulant."),
]
TITRES = {p[0]: p[1] for p in PAGES}
TITRES_COURTS = {"gare": "La gare", "g_flux": "Flux", "f_sim": "Incendie", "z_court": "Plus court",
                 "z_fluide": "Moins encombré", "z_pmr": "Accessible (PMR)"}  # raccourcis, fenêtre étroite
ORDRE = [p[0] for p in PAGES]
COLONNE_REPONSE = 350
DEPART_DEFAUT = {"GARE_NORD": "QUARTIER_MONTPARNASSE", "GARE_EST": "QUARTIER_MONTPARNASSE",
                 "GARE_ST_LAZARE": "QUARTIER_MONTPARNASSE", "GARE_LYON": "QUARTIER_ST_LAZ",
                 "GARE_MONTPARNASSE": "QUARTIER_ST_LAZ"}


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
        self.W = largeur_logique(*self.fenetre.get_size())
        self.ecran = pygame.Surface((self.W, H))
        self.plein_ecran, self.taille_fenetree = False, self.fenetre.get_size()
        self.echelle, self.decalage = 1.0, (0, 0)  # logique → fenêtre (mis à jour à chaque image)
        self.horloge = pygame.time.Clock()
        self.theme_idx, self.daltonien = 1, False
        self.critere, self.connaissance, self.affluence = config.CRITERE_DEFAUT, "globale", config.AFFLUENCE
        self.lecture, self.pas_par_seconde = True, config.PAS_PAR_SECONDE
        self.heure, self.jour = config.HEURE_DEFAUT, config.JOUR_DEFAUT  # profils horaires réels (IDFM)
        self.params_feu = ParametresIncendie(config.ALPHA, config.THETA1, config.THETA2, config.DELTA, config.SOURCE_FEU)
        self.page, self.gare_active = "accueil", None
        self.macro = scenario_macro(self)
        self.macro.sim.regles.facteurs_gare = self.facteurs_horaires()  # (self.macro n'existait pas encore)
        self.sc_flux: dict = {}
        self.sc_feu: dict = {}
        self.carte = VueCarte(self)
        self.carte_iti = VueCarte(self)
        self.carte_iti.mode = "itineraire"
        self.vgare = VueGare(self)
        self.selection = None
        self.avance_ouvert = False          # section « Réglages avancés » repliée par défaut
        self.sources_ouvert = False         # écran « Sources » (données et licences)
        self.titres_avances: list[tuple[int, str]] = []
        self.accu, self.en_cours, self.glisse_timeline = 0.0, True, False
        self.transition = None
        self.souris = (0, 0)
        self.notif: tuple[str, float] | None = None
        self.t_recalcul = 0.0
        self.contenu = pygame.Rect(0, BARRE, self.W, H - BARRE)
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
        bx = self.W - 116
        # mode daltonien retiré de l'interface pour l'instant (palette gardée dans style.DALTONIEN)
        self.widgets = [
            Bouton(pygame.Rect(bx - 240, 12, 90, 34), "Sources", lambda: setattr(self, "sources_ouvert", True)),
            Bouton(pygame.Rect(bx - 140, 12, 130, 34), "Plein écran", self.basculer_plein_ecran,
                   actif=lambda: self.plein_ecran),
            Bouton(pygame.Rect(bx, 12, 100, 34), "Jour" if self.theme.sombre else "Nuit", self._basculer_theme),
        ]
        self.timeline = None
        if self.page == "accueil":
            self.contenu = pygame.Rect(0, BARRE, self.W, H - BARRE)
            self.carte.preparer(self.contenu)
            self.liste_gares = pygame.Rect(self.W - 330, BARRE + 24, 306, 0)
            return
        self.menu = pygame.Rect(0, BARRE, MENU, H - BARRE)
        self.contenu = pygame.Rect(MENU, BARRE, self.W - MENU, H - BARRE)
        self.corps = pygame.Rect(MENU + 28, BARRE + 96, self.W - MENU - 56, H - BARRE - 110)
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
            self._n_widgets_fixes = len(self.widgets)
            self._controles("flux" if p == "g_flux" else "incendie")

    def _controles(self, p: str) -> None:
        """Colonne de droite : au plus 2 boutons et le chiffre clé de la page.
        Tous les autres réglages vont dans « Réglages avancés », repliée par défaut."""
        c = self.colonne
        x, w, y = c.x + 20, c.w - 40, c.y + 20
        hw = (w - 16) / 2
        self.titres_avances = []
        if p == "flux":  # visibles : Lecture/Pause, Affluence, « Personnes dans la gare »
            self.bouton_lecture = Bouton(pygame.Rect(x, y, w, 40), "Pause" if self.lecture else "Lecture",
                                         self._basculer_lecture, principal=True)
            self.widgets += [self.bouton_lecture,
                             Curseur(pygame.Rect(x, y + 64, w, 30), "Affluence", .3, 2.5, lambda: self.affluence,
                                     lambda v: (setattr(self, "affluence", v), self.appliquer()), "× {:.1f}", .1)]
            self.y_chiffres = y + 124
            y_repli = y + 206
        else:  # visibles : Recommencer, « Évacués », « Bloqués » (+ durée à la fin)
            self.widgets.append(Bouton(pygame.Rect(x, y, w, 40), "Recommencer", self.reinitialiser, principal=True))
            self.y_chiffres = y + 66
            y_repli = y + 66 + 3 * 34 + 14
        self.widgets.append(Repli(pygame.Rect(x, y_repli, w, 30), "Réglages avancés", lambda: self.avance_ouvert,
                                  self._basculer_avance))
        if not self.avance_ouvert:
            return
        y = y_repli + 46
        vitesse = lambda r: Curseur(r, "Vitesse de lecture", 1, 30, lambda: self.pas_par_seconde,  # noqa: E731
                                    lambda v: setattr(self, "pas_par_seconde", v), "{:.0f}", 1)
        if p == "flux":
            self.titres_avances = [(y + 50, "Routage des voyageurs")]
            self.widgets += [
                vitesse(pygame.Rect(x, y, w, 30)),
                Segments(pygame.Rect(x, y + 68, w, 34), [("court", "Plus court"), ("fluide", "Moins encombré")],
                         lambda: self.critere, lambda v: (setattr(self, "critere", v), self.appliquer())),
                Bouton(pygame.Rect(x, y + 118, w, 36), "Recommencer", self.reinitialiser),
            ]
        else:
            self.bouton_lecture = Bouton(pygame.Rect(x, y - 4, hw, 34), "Pause" if self.lecture else "Lecture",
                                         self._basculer_lecture)
            self.titres_avances = [(y + 140, "Information des voyageurs")]
            self.widgets += [
                self.bouton_lecture,
                vitesse(pygame.Rect(x + hw + 16, y, hw, 30)),
                Curseur(pygame.Rect(x, y + 46, hw, 30), "α diffusion", .02, .5, lambda: self.params_feu.alpha,
                        lambda v: self._feu("alpha", v), "{:.2f}", .01),
                Curseur(pygame.Rect(x + hw + 16, y + 46, hw, 30), "δ retard", 0, 20, lambda: self.params_feu.delta,
                        lambda v: self._feu("delta", int(v)), "{:.0f}", 1),
                Curseur(pygame.Rect(x, y + 92, hw, 30), "θ1 enfumé", 5, 90, lambda: self.params_feu.theta1,
                        lambda v: self._feu("theta1", min(v, self.params_feu.theta2 - 5)), "{:.0f}", 1),
                Curseur(pygame.Rect(x + hw + 16, y + 92, hw, 30), "θ2 bloqué", 10, 100, lambda: self.params_feu.theta2,
                        lambda v: self._feu("theta2", max(v, self.params_feu.theta1 + 5)), "{:.0f}", 1),
                Segments(pygame.Rect(x, y + 158, w, 34), [("globale", "Info globale"), ("locale", "Info locale")],
                         lambda: self.connaissance, lambda v: (setattr(self, "connaissance", v), self.appliquer())),
                Bouton(pygame.Rect(x, y + 206, w, 36), "Déclencher l'évacuation", self.evacuer),
            ]

    def _basculer_avance(self) -> None:
        """Ouvre / ferme « Réglages avancés » sans recréer le plan (les particules et la fumée continuent)."""
        self.avance_ouvert = not self.avance_ouvert
        del self.widgets[self._n_widgets_fixes:]
        self._controles("flux" if self.page == "g_flux" else "incendie")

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

    def facteur_gare(self, gid: str) -> float:
        """Multiplicateur des entrées d'une gare : affluence × profil horaire réel à l'heure simulée (1 sans données)."""
        return self.affluence * opendata.facteur_horaire(gid, self.heure, self.jour)

    def facteurs_horaires(self) -> dict[str, float]:
        """Profil horaire de chaque gare à l'heure simulée (macro-graphe ; l'affluence s'applique à part)."""
        return {v: opendata.facteur_horaire(v, self.heure, self.jour)
                for v, n in self.macro.g.noeuds.items() if n.type == "gare"} if hasattr(self, "macro") else {}

    def appliquer(self) -> None:
        self.macro.sim.regles.facteur = self.affluence
        self.macro.sim.regles.facteurs_gare = self.facteurs_horaires()
        for gid, sc in [*self.sc_flux.items(), *self.sc_feu.items()]:
            sc.sim.regles.facteur = self.facteur_gare(gid)
        for sc in [self.macro, *self.sc_flux.values(), *self.sc_feu.values()]:
            sc.sim.critere, sc.sim.connaissance = self.critere, self.connaissance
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
        nd = g.noeuds[ci.depart]
        nom = lambda v: C.nom_gare(v) if g.noeuds[v].type == "gare" else C.SOURCES.get(  # noqa: E731
            g.noeuds[v].extra["type_source"], v)
        dep = C.nom_gare(ci.depart) if nd.type == "gare" else C.nom_source(nd.extra["type_source"], nd.extra["gare"])
        b = [("titre", "Départ"), ("texte", dep),
             ("titre", "Arrivée"), ("texte", C.nom_gare(self.gare_active, long=True)),
             ("titre", "Étapes")]
        if not ch:
            return b + [("texte", "Aucun itinéraire possible.")]
        for u, v in zip(ch, ch[1:]):
            a = g.arete(u, v)
            b.append(("valeur", (a.extra.get("ligne") or "à pied", f"→ {nom(v)}")))
        temps = sum(g.arete(u, v).temps_traversee for u, v in zip(ch, ch[1:]))
        b += [("espace", 6), ("valeur", ("Distance", C.distance(longueur_chemin(g, ch)))),
              ("valeur", ("Durée estimée", C.duree(temps)))]
        return b  # départ, arrivée, étapes, distance, durée : rien d'autre

    # -- dessin : cadre -------------------------------------------------------------------------------
    def dessiner_barre(self, surf) -> None:
        th = self.theme
        r = pygame.Rect(0, 0, self.W, BARRE)
        surf.fill(th.panneau, r)
        pygame.draw.line(surf, th.panneau_bord, (0, BARRE - 1), (self.W, BARRE - 1), 1 if th.sombre else 3)
        R.disque(surf, th.accent, (30, BARRE // 2), 9)
        if not th.sombre:
            R.cercle(surf, th.texte, (30, BARRE // 2), 9, 2)
        x = 52
        self.miettes = []
        items = [("Paris", self.accueil)]
        if self.page != "accueil":
            nom = C.nom_gare(self.gare_active)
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
        R.texte(surf, C.nom_gare(self.gare_active, long=True).upper(), (x, r.y + 16), 18, th.texte, style.TITRE)
        # changer de gare sans quitter la page
        self.liens_menu = []
        cx, cy = x, r.y + 46
        for gid, ng in self.macro.g.noeuds.items():
            if ng.type != "gare":
                continue
            code = C.nom_gare(gid)   # noms en entier (plus d'abréviations « LAZ », « MONT »)
            w = R.taille_texte(code, 11, style.TEXTE)[0] + 16
            if cx + w > r.right - 14:   # retour à la ligne
                cx, cy = x, cy + 26
            chip = pygame.Rect(cx, cy, w, 22)
            if gid == self.gare_active:
                R.rect_arrondi(surf, th.accent, chip, 10)
                coul = th.sur_accent
            else:
                R.rect_arrondi(surf, R.melange(th.panneau, th.texte, .12 if chip.collidepoint(self.souris) else .06), chip, 10)
                coul = th.texte_doux
            R.texte(surf, code, chip.center, 11, coul, style.TEXTE, "center")
            if gid != self.gare_active:
                self.liens_menu.append((chip, lambda g=gid: self._changer_gare(g)))
            cx += w + 4
        y = cy + 36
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
            R.texte(surf, C.nom_gare(n.id), (item.x + 14, item.y + 8), 16, th.texte, style.TITRE)
            R.texte(surf, C.pourcent(n.taux), (item.right - 14, item.y + 9), 13, th.texte, style.CHIFFRES_GRAS, "topright")
            piste = pygame.Rect(item.x + 14, item.y + 36, item.w - 28, 6)
            R.rect_arrondi(surf, R.melange(fond, th.texte, .1), piste, 3)
            R.rect_arrondi(surf, self.couleur_taux(n.taux), pygame.Rect(piste.x, piste.y, max(6, piste.w * min(1, n.taux)), 6), 3)
            self.liens_gares.append((item, n.id))
        self._legende(surf, self.items_occupation(), pygame.Rect(32, BARRE + 108, 10, 10))

    def dessiner_simulation(self, surf) -> None:
        th = self.theme
        self.vgare.dessiner(surf)
        c = self.colonne
        fond = th.panneau if th.sombre else (255, 255, 255)
        R.rect_arrondi(surf, fond, c, 14, 1 if th.sombre else 2, th.panneau_bord if th.sombre else th.texte)
        x, w = c.x + 20, c.w - 40
        sim = self.scenario_page.sim
        y = self.y_chiffres
        if self.page == "g_flux":  # le chiffre clé de la page
            R.texte(surf, "VOYAGEURS DANS LA GARE", (x, y), 10, th.texte_doux, style.CHIFFRES_GRAS)
            R.texte(surf, C.nombre(sim.total()), (x, y + 16), 34, th.texte, style.TITRE)
            self._legende(surf, self.items_occupation())
        else:
            c_ = sim.compteurs
            piege = (sum(sim.bloques.values()) + sum(sim.pieges_couloir.values())) if sim.evacuation else 0
            lignes = [("Évacués", C.nombre(c_.evacues)), ("Bloqués", C.nombre(piege))]
            if c_.t_fin_evacuation is not None and c_.t_alarme is not None:
                self._bilan(surf, x, y, w, sim)
                lignes = []
            for k, (lab, v) in enumerate(lignes):
                yy = y + k * 34
                R.texte(surf, lab, (x, yy + 4), 13, th.texte_doux)
                R.texte(surf, v, (x + w, yy), 20, th.texte,  # pendant l'incendie, rouge = feu ou zone bloquée seulement
                        style.CHIFFRES_GRAS, "topright")
            if not sim.incendie:  # avant le feu : une seule phrase, au centre du plan
                self._phrase_centrale(surf, "Cliquez un endroit pour déclencher un feu")
            else:
                self._legende(surf, [("feu", "feu"), ("fumee", "fumée"), ("bloque", "zone bloquée"),
                                     ("evac", "évacuation"), ("evac_pmr", "évacuation accessible")])
        for yy, titre in self.titres_avances:
            R.texte(surf, titre.upper(), (x, yy), 10, th.texte_doux, style.CHIFFRES_GRAS)
        self.dessiner_timeline(surf)

    def _bilan(self, surf, x: int, y: int, w: int, sim) -> None:
        """Bilan de fin d'évacuation (la fumée est alors figée) : pourcentage évacué, durée, bloqués et où."""
        th, c_ = self.theme, sim.compteurs
        presents = c_.presents_alarme or (c_.evacues + sim.total())
        bloques = {v: sim.bloques.get(v, 0.0) + sim.pieges_couloir.get(v, 0.0)
                   for v in set(sim.bloques) | set(sim.pieges_couloir)}
        # chiffres arrondis cohérents entre eux : évacués + bloqués = présents (affichés)
        n_presents = round(presents)
        n_bloques = round(sum(bloques.values()))
        n_evacues = n_presents - n_bloques
        pct = 100 * n_evacues / n_presents if n_presents else 100
        R.texte(surf, f"{C.pourcent(pct / 100, strict=True)} évacués", (x, y - 4), 26, th.texte, style.TITRE)
        R.texte(surf, f"en {C.duree(sim.dt * (c_.t_fin_evacuation - c_.t_alarme))}", (x, y + 28), 15, th.texte, style.TITRE)
        R.texte(surf, f"{C.nombre(n_evacues)} {C.voyageurs(n_evacues)} sur {C.nombre(n_presents)} présents à l'alarme",
                (x, y + 52), 12, th.texte_doux)
        if n_bloques >= 1:
            ou = max(bloques, key=bloques.get)
            nom = sim.g.noeuds[ou].nom if ou in sim.g.noeuds else ou
            texte = f"{C.nombre(n_bloques)} {C.voyageurs(n_bloques)} {'bloqué' if n_bloques == 1 else 'bloqués'}, surtout : {nom}"
            for k, ligne in enumerate(couper(texte, 40)):  # en entier, sur plusieurs lignes
                R.texte(surf, ligne, (x, y + 72 + 17 * k), 12, th.texte, style.TITRE)
        else:
            R.texte(surf, "Aucun voyageur bloqué.", (x, y + 72), 12, th.texte_doux)

    def _phrase_centrale(self, surf, s: str) -> None:
        """Une phrase au centre du plan. Un voile léger pâlit le plan derrière, qui reste visible et cliquable."""
        th = self.theme
        voile = pygame.Surface(self.vgare.rect.size, pygame.SRCALPHA)
        voile.fill((*th.fond[:3], 120))
        surf.blit(voile, self.vgare.rect)
        tw, thh = R.taille_texte(s, 18, style.TITRE)
        r = pygame.Rect(0, 0, tw + 48, thh + 26)
        r.center = self.vgare.rect.center
        plaque = pygame.Surface(r.size, pygame.SRCALPHA)
        pygame.draw.rect(plaque, (*th.fond[:3], 225), plaque.get_rect(), border_radius=r.h // 2)
        surf.blit(plaque, r)
        R.rect_arrondi(surf, None, r, r.h // 2, 2, th.feu)
        R.texte(surf, s, r.center, 18, th.texte, style.TITRE, "center")

    def items_occupation(self) -> list:
        """Légende des 3 classes d'occupation (seuils de config, libellés de conventions)."""
        return [("texte", "occupation")] + [(("taux", t), lab) for t, lab in C.seuils_occupation()]

    def _legende(self, surf, items, r: pygame.Rect | None = None) -> None:
        """LA légende de l'appli : une seule ligne, en haut à gauche du visuel de la page (plan ou carte).
        items : (symbole, libellé). Symboles : texte, (taux, t), feu, fumee, bloque, evac, evac_pmr,
        itineraire, itineraire_pmr, depart."""
        th = self.theme
        r = r or (self.visuel if self.page in ("z_court", "z_fluide", "z_pmr") else self.vgare.rect)
        tailles = [R.taille_texte(lab, 11)[0] for _, lab in items]
        largeur = sum(t + (8 if sym == "texte" else 38 if str(sym).startswith("iti_") else 30)
                      for (sym, _), t in zip(items, tailles)) + 10
        boite = pygame.Rect(r.x + 4, r.y + 4, largeur, 26)
        plaque = pygame.Surface(boite.size, pygame.SRCALPHA)
        pygame.draw.rect(plaque, (*th.fond[:3], 220), plaque.get_rect(), border_radius=13)
        surf.blit(plaque, boite)
        x, y = boite.x + 12, boite.centery
        for (sym, lab), tw in zip(items, tailles):
            if sym == "texte":
                R.texte(surf, lab, (x, y), 11, th.texte_doux, style.TEXTE, "midleft")
                x += tw + 14
                continue
            cx = x + 6
            if isinstance(sym, tuple):  # pastille d'occupation
                R.rect_arrondi(surf, self.couleur_taux(sym[1]), pygame.Rect(cx - 7, y - 4, 14, 8), 3)
            elif sym == "feu":
                R.disque(surf, th.feu, (cx, y), 5)
            elif sym == "fumee":
                R.disque(surf, th.fumee, (cx, y), 6)
            elif sym == "bloque":
                for s in (-1, 1):
                    R.ligne(surf, th.haut, (cx - 5, y - 5 * s), (cx + 5, y + 5 * s), 2.4)
            elif sym in ("evac", "evac_pmr"):
                R.chevron(surf, th.evacuation if sym == "evac" else style.PMR, (cx, y), 0, 5, 2.4)
            elif sym in ("itineraire", "itineraire_pmr"):
                R.ligne(surf, th.itineraire if sym == "itineraire" else style.PMR, (cx - 7, y), (cx + 7, y), 4)
            elif sym.startswith("iti_"):   # forme du trait de l'itinéraire, à côté de sa couleur
                from .vue_carte import tracer_itineraire
                crit = sym[4:]
                tracer_itineraire(surf, th, crit, [(cx - 12, y), (cx + 12, y)],
                                  [(cx - 12, y), (cx + 12, y)] if crit == "pmr" else ())
                cx += 8
            elif sym == "depart":
                R.disque(surf, R.melange(th.fond, th.texte, .45), (cx, y), 4)
            R.texte(surf, lab, (cx + 12, y), 11, th.texte, style.TEXTE, "midleft")
            x = cx + 12 + tw + 18

    def dessiner_timeline(self, surf) -> None:
        """Barre fine : la position dans le temps et les repères FEU / ALARME (glisser pour revenir en arrière)."""
        th = self.theme
        r = self.timeline
        sc = self.scenario_page
        zone = pygame.Rect(r.x + 8, r.y + 22, r.w - 16, 3)
        self.zone_timeline = zone
        R.rect_arrondi(surf, R.melange(th.fond, th.texte, .14 if th.sombre else .2), zone, 2)
        n = len(sc.series)
        for t, lab in sc.evenements:
            ex = zone.x + zone.w * (t - sc.historique[0]["t"]) / max(1, n - 1)
            coul = th.feu if lab == "feu" else th.texte  # ALARME en encre : le rouge reste au feu
            pygame.draw.line(surf, coul, (ex, zone.y - 7), (ex, zone.bottom + 5), 2)
            # FEU à gauche de son repère, ALARME à droite : les deux libellés ne se chevauchent jamais
            R.texte(surf, lab.upper(), (ex - 4, zone.y - 9) if lab == "feu" else (ex + 4, zone.y - 9), 9, coul,
                    style.CHIFFRES_GRAS, "bottomright" if lab == "feu" else "bottomleft")
        px = zone.x + zone.w * sc.index / max(1, n - 1)
        R.disque(surf, th.accent, (px, zone.centery), 7)
        R.cercle(surf, th.texte if not th.sombre else th.fond, (px, zone.centery), 7, 2)

    def dessiner_gare(self, surf) -> None:
        """Page d'une gare : son plan, en grand et animé, avec des raccourcis vers les 5 pages."""
        th = self.theme
        n = self.macro.g.noeuds[self.gare_active]
        x0, y0 = self.contenu.x + 28, self.contenu.y + 18
        R.texte(surf, C.nom_gare(self.gare_active, long=True), (x0, y0 + 4), 30, th.texte, style.TITRE)
        self.vgare.dessiner(surf)  # plan neutre : seulement les noms des quais et des sorties
        # raccourcis
        self.liens_cartes = []
        x, y = self.corps.x, self.corps.y - 8
        cles = [p[0] for p in PAGES if p[2] in ("1", "2")]
        # se resserre sur une fenêtre étroite (largeur logique 1280) pour tenir sur une ligne
        # titres complets si la place le permet, sinon titres courts (jamais de texte qui déborde)
        for noms, marge, ecart in ((TITRES, 58, 10), (TITRES, 54, 6), (TITRES_COURTS, 58, 10), (TITRES_COURTS, 54, 6)):
            if sum(R.taille_texte(noms[c], 13)[0] + marge for c in cles) + ecart * (len(cles) - 1) <= self.corps.w:
                break
        for cle in cles:
            lab = noms[cle]
            w = R.taille_texte(lab, 13)[0] + marge
            r = pygame.Rect(x, y, w, 34)
            survol = r.collidepoint(self.souris)
            fond = th.panneau if th.sombre else (255, 255, 255)
            R.rect_arrondi(surf, R.melange(fond, th.accent, .25) if survol else fond, r, 17, 1 if th.sombre else 2,
                           th.panneau_bord if th.sombre else th.texte)
            icone = {"g_flux": "flux", "f_sim": "feu", "z_court": "court", "z_fluide": "fluide", "z_pmr": "pmr"}[cle]
            self._icone(surf, icone, (r.x + 22, r.centery), petit=True)
            R.texte(surf, lab, (r.x + 42, r.centery), 13, th.texte, ancre="midleft")
            self.liens_cartes.append((r, cle))
            x += w + ecart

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
            coul = {"court": th.itineraire, "fluide": th.itineraire_clair, "pmr": style.PMR}[kind]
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
        self._legende(surf, [({"z_court": "iti_court", "z_fluide": "iti_fluide", "z_pmr": "iti_pmr"}[p],
                              {"z_court": "le plus court", "z_fluide": "le moins encombré",
                               "z_pmr": "accessible en fauteuil"}[p]),
                             ("depart", "départ possible (cliquez)")])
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
            r.midbottom = (self.W // 2, H - 24)
            R.rect_arrondi(surf, self.theme.texte, r, 20)
            R.texte(surf, s, r.center, 13, self.theme.fond, ancre="center", alpha=int(255 * min(1, t * 2)))
        if self.sources_ouvert:
            self._dessiner_sources(surf)

    def _dessiner_sources(self, surf) -> None:
        """Écran « Sources » : d'où viennent les données, sous quelle licence, présentes ou non (repli)."""
        th = self.theme
        voile = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        voile.fill((*th.fond[:3], 215))
        surf.blit(voile, (0, 0))
        lignes = opendata.sources()
        r = pygame.Rect(0, 0, 860, 150 + 58 * len(lignes))
        r.center = (self.W // 2, H // 2)
        fond = th.panneau if th.sombre else (255, 255, 255)
        R.rect_arrondi(surf, fond, r, 16, 1 if th.sombre else 2, th.panneau_bord if th.sombre else th.texte)
        R.texte(surf, "Sources des données", (r.x + 32, r.y + 26), style.T_TITRE, th.texte, style.TITRE)
        R.texte(surf, "Tout est lu dans des fichiers du projet : l'application ne se connecte jamais à internet.",
                (r.x + 32, r.y + 66), style.T_PETIT + 1, th.texte_doux)
        y = r.y + 104
        for src in lignes:
            ok = src["present"]
            R.texte(surf, src["contenu"], (r.x + 32, y), style.T_TEXTE, th.texte, style.TITRE)
            lien = src["lien"].replace("https://", "").replace("www.", "").rstrip("/")
            R.texte(surf, f"{src['producteur']} · {src['licence']} : {lien}", (r.x + 32, y + 22), style.T_PETIT,
                    th.texte_doux)
            etat = "présent" if ok else "absent : modèle actuel gardé"
            if ok and src["manquantes"]:  # ex. une gare sans équipements connus : le modèle est gardé pour elle
                noms = ", ".join(C.nom_gare(g) for g in src["manquantes"])
                etat = f"données manquantes : {noms}"
            R.texte(surf, etat, (r.right - 32, y + 10), style.T_PETIT, th.bas if ok else th.texte_doux,
                    style.CHIFFRES_GRAS if ok else style.CHIFFRES, "topright")
            y += 58
        R.texte(surf, "Licences : ODbL (data.sncf.com/pages/licence, opendatacommons.org) · Licence Ouverte 2.0 "
                      "(etalab.gouv.fr) · Licence Mobilités (IDFM) · polices : SIL OFL", (r.x + 32, r.bottom - 34),
                style.T_MINI + 1, th.texte_doux)
        R.texte(surf, "clic ou Échap pour fermer", (r.right - 32, r.y + 30), style.T_PETIT, th.texte_doux, ancre="topright")

    def _infobulle(self, surf, lignes) -> None:
        th = self.theme
        w = max([R.taille_texte(l, 12, style.CHIFFRES)[0] for l in lignes[1:]] + [R.taille_texte(lignes[0], 13, style.TITRE)[0]]) + 28
        h = 34 + 18 * (len(lignes) - 1)
        x = min(self.souris[0] + 18, self.W - w - 8)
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
        if self.sources_ouvert:  # écran « Sources » au premier plan : un clic ou Échap le ferme
            if (e.type == pygame.MOUSEBUTTONDOWN and e.button == 1) or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                self.sources_ouvert = False
            if e.type == pygame.MOUSEMOTION:
                self.souris = e.pos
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
            elif k == pygame.K_f:
                self.basculer_plein_ecran()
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
            elif self.page == "accueil":  # la liste « Les gares » n'existe que sur l'accueil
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
            sc = self.scenario_page
            if (self.page == "f_sim" and self.lecture and sc and sc.au_present
                    and sc.sim.compteurs.t_fin_evacuation is not None):
                self._basculer_lecture()  # évacuation terminée : la fumée est figée, on s'arrête sur le bilan
        if self.transition:
            self.transition["t"] += dt / (style.D_TRANSITION if self.transition["zoom"] else .35)
            if self.transition["t"] >= 1:
                self.transition = None
        if self.notif:
            self.notif = (self.notif[0], self.notif[1] - dt)
            if self.notif[1] <= 0:
                self.notif = None

    # -- taille de la fenêtre, plein écran -----------------------------------------------------------
    def adapter(self) -> None:
        """Recalcule la largeur logique d'après la fenêtre ; refait la mise en page si elle change."""
        self.fenetre = pygame.display.get_surface() or self.fenetre
        w = largeur_logique(*self.fenetre.get_size())
        if w == self.W:
            return
        self.W = w
        self.ecran = pygame.Surface((w, H))
        self.transition = None  # l'image de l'ancienne page n'a plus la bonne taille
        self.carte.preparer(pygame.Rect(0, BARRE, w, H - BARRE))  # sert aussi aux zooms gare ↔ Paris
        self.construire()

    def basculer_plein_ecran(self) -> None:
        """PC : plein écran de la fenêtre. Navigateur : plein écran du navigateur (Fullscreen API)."""
        if WEB:
            doc = __import__("platform").document
            if doc.fullscreenElement:
                doc.exitFullscreen()
            else:
                doc.documentElement.requestFullscreen()
            return  # la nouvelle taille est lue par suivre_navigateur()
        self.plein_ecran = not self.plein_ecran
        if self.plein_ecran:
            self.taille_fenetree = self.fenetre.get_size()
            pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            pygame.display.set_mode(self.taille_fenetree, pygame.RESIZABLE)
        self.adapter()

    def suivre_navigateur(self) -> None:
        """Navigateur : le canevas prend le format de la page (redimensionnement, plein écran)."""
        win = __import__("platform").window
        self.plein_ecran = bool(win.document.fullscreenElement)
        taille = (largeur_logique(int(win.innerWidth), int(win.innerHeight)), H)
        if self.fenetre.get_size() != taille:
            self.fenetre = pygame.display.set_mode(taille)
            self.adapter()
            win.window_resize()  # pygbag recalcule la taille d'affichage du canevas avec le nouveau format

    def _vers_logique(self, e):
        """Convertit la position de la souris (fenêtre mise à l'échelle) en coordonnées logiques."""
        if not hasattr(e, "pos") or (self.echelle == 1 and self.decalage == (0, 0)):
            return e
        s, (ox, oy) = self.echelle, self.decalage
        d = dict(e.dict)
        d["pos"] = (int((e.pos[0] - ox) / s), int((e.pos[1] - oy) / s))
        if "rel" in d:
            d["rel"] = (int(e.rel[0] / s), int(e.rel[1] / s))
        return pygame.event.Event(e.type, d)

    def frame(self) -> None:
        dt = min(self.horloge.tick(config.FPS) / 1000, 1 / 20)
        if WEB:
            self.t_navigateur = getattr(self, "t_navigateur", 0) + dt
            if self.t_navigateur > .25:
                self.t_navigateur = 0
                self.suivre_navigateur()
        for e in pygame.event.get():
            if e.type in (pygame.VIDEORESIZE, pygame.WINDOWSIZECHANGED):
                self.adapter()
                continue
            self.evenement(self._vers_logique(e))
        self.maj(dt)
        self.dessiner()
        fw, fh = self.fenetre.get_size()
        if (fw, fh) == (self.W, H):
            self.echelle, self.decalage = 1.0, (0, 0)
            self.fenetre.blit(self.ecran, (0, 0))
        else:  # même proportions : pas de déformation ; marges éventuelles couleur du fond
            s = min(fw / self.W, fh / H)
            w, h = round(self.W * s), round(H * s)
            self.echelle, self.decalage = s, ((fw - w) // 2, (fh - h) // 2)
            if (w, h) != (fw, fh):
                self.fenetre.fill(self.theme.fond)
            pygame.transform.smoothscale(self.ecran, (w, h), self.fenetre.subsurface(pygame.Rect(self.decalage, (w, h))))
        pygame.display.flip()


def taille_fenetre() -> tuple[int, int]:
    """Fenêtre de départ : au format de l'écran, la plus grande qui tient (avec une marge)."""
    try:
        dw, dh = pygame.display.get_desktop_sizes()[0]
    except Exception:
        return W, H
    return int(dw * .92), int(dh * .86)


async def principal() -> None:
    pygame.init()
    if WEB:  # navigateur : le canevas prend le format de la page (suivre_navigateur)
        win = __import__("platform").window
        fenetre = pygame.display.set_mode((largeur_logique(int(win.innerWidth), int(win.innerHeight)), H))
    else:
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
    app = App(pygame.display.set_mode((1600, H)))  # captures au format 16:9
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
    anim(40)
    snap("01_gare")
    app.aller("g_flux")
    anim(40)
    snap("02_g_flux")
    app.aller("f_sim")
    anim(40)
    snap("03_f_avant_feu")
    sc = app.scenario_page
    sc.allumer("LAZ_M2", app.params_feu)
    while not sc.sim.evacuation:
        sc.avancer()
    for _ in range(4):
        sc.avancer()
    app.pas_par_seconde = 1
    anim(30)
    snap("04_f_sim")
    app.pas_par_seconde = config.PAS_PAR_SECONDE
    for k, page in enumerate(("z_court", "z_fluide", "z_pmr")):
        app.aller(page)
        anim(40)
        snap(f"{k + 5:02d}_{page}")
    app.theme_idx = 0
    app.aller("f_sim")
    anim(20)
    snap("08_incendie_nuit")
    app.accueil()
    anim(40)
    snap("09_accueil_nuit")
    app.theme_idx = 1   # un plan par gare (thème jour)
    for gid in ("GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"):
        app.ouvrir_gare(gid, app.carte.pos[gid])
        anim(50)
        snap(f"plan_{gid[5:].lower()}")
    return fichiers
