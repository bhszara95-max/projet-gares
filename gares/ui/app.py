# Application pygame : accueil (Paris) → une gare → une page par consigne du sujet.
from __future__ import annotations

import asyncio
import math
import os
import sys
import time
from pathlib import Path

import pygame

from .. import config, opendata, style
from .. import conventions as C
from ..core.chemins import longueur_chemin
from ..core.flux import SORTIE
from ..core.fumee import ParametresIncendie
from . import rendu as R
from .reponses import carte_reponse
from . import liens as L
from . import scenario as S
from . import visite as V
from .scenario import scenario_gare, scenario_macro
from .vue_carte import VueCarte
from .vue_gare import VueGare, couper
from .camera import installer_pincement_navigateur
from .guide import Guide, nom_zone
from . import journee as J
from .widgets import Bouton, Curseur, Interrupteur, Repli, Segments

W, H, BARRE, MENU = config.LARGEUR, config.HAUTEUR, config.BARRE, config.MENU
WEB = sys.platform == "emscripten"  # version navigateur (pygbag)


def net(fw: float, fh: float) -> bool:
    # Fenêtre de 900 à 1080 px de haut : l'image est affichée pixel pour pixel, sans agrandissement
    # (texte net), avec de fines marges en haut et en bas.
    return H <= fh <= round(H * 1.2) and fw >= config.LARGEUR_MIN


def largeur_logique(fw: int, fh: int) -> int:
    # Largeur logique pour une fenêtre fw × fh : hauteur 900, au moins LARGEUR_MIN. Même largeur que la
    # fenêtre si elle peut être affichée pixel pour pixel, sinon même format.
    if fw <= 0 or fh <= 0:
        return W
    if net(fw, fh):
        return int(fw)
    return max(config.LARGEUR_MIN, round(H * fw / fh))


def taille_web(win) -> tuple[tuple[int, int], bool]:
    # Navigateur : taille du canevas, et s'il est affiché pixel pour pixel (pixels réels de l'écran).
    d = float(win.devicePixelRatio or 1)
    iw, ih = int(win.innerWidth), int(win.innerHeight)
    if net(iw * d, ih * d):
        return (int(iw * d), H), True
    return (max(config.LARGEUR_MIN, round(H * iw / max(1, ih))), H), False


# navigateur : place le canevas pixel pour pixel (appelé après le placement de pygbag, qui l'agrandit)
JS_NET = (
    "window.garesNet = function () {\n"
    "  const c = document.getElementById('canvas'); if (!c) return;\n"
    "  const d = window.devicePixelRatio || 1;\n"
    "  const dw = Math.round(innerWidth * d), dh = Math.round(innerHeight * d);\n"
    "  c.style.margin = '0'; c.style.right = 'auto'; c.style.bottom = 'auto';\n"
    "  // décalage en pixels réels ENTIERS (sinon le navigateur rééchantillonne et le texte redevient flou) :\n"
    "  // k / d doit tomber juste en unités CSS (1/64 px)\n"
    "  const entier = (k) => { for (let j = k; j >= 0; j--) if (Math.abs(j / d * 64 - Math.round(j / d * 64)) < 1e-6) return j / d; return 0; };\n"
    "  c.style.left = entier(Math.max(0, Math.floor((dw - c.width) / 2))) + 'px';\n"
    "  c.style.top = entier(Math.max(0, Math.floor((dh - c.height) / 2))) + 'px';\n"
    "  c.style.width = (c.width / d) + 'px'; c.style.height = (c.height / d) + 'px';\n"
    "};"
)
H_TIMELINE = 34  # barre fine : position + repères FEU / ALARME
H_BARRE_HEURES = 46   # page Itinéraires : l'heure de la journée (6 h – 23 h)
D_HEURE_LECTURE = 4.0   # secondes par heure quand la barre des heures défile (à la vitesse ×1)
VITESSES_HEURES = (1, 2, 4, 8)   # bouton de vitesse de la barre des heures
COLONNE = 320

GROUPES = [("1", "Simulation"), ("2", "Itinéraires")]
PAGES = [  # clé, titre, groupe, étiquette, description courte
    ("gare", "La gare", "0", "", "Choisissez ce que vous voulez explorer."),
    ("g_flux", "Flux de voyageurs", "1", "Simulation", "Les voyageurs circulent dans la gare ; chaque zone est colorée selon son occupation."),
    ("f_sim", "Incendie & évacuation", "1", "Simulation", "Un feu se déclare : la fumée se propage et les voyageurs évacuent par les sorties encore libres."),
    ("itin", "Itinéraires", "2", "Itinéraire", "Choisissez un départ : l'itinéraire le plus court, le moins encombré ou accessible en fauteuil."),
]
# onglets de la page Itinéraires
ONGLETS_ITINERAIRE = [("court", "le plus court", "le plus court"), ("fluide", "le moins encombré", "le moins encombré"),
                      ("pmr", "accessible", "accessible en fauteuil")]
TITRES = {p[0]: p[1] for p in PAGES}
TITRES_COURTS = {"gare": "La gare", "g_flux": "Flux", "f_sim": "Incendie", "itin": "Itinéraires"}  # fenêtre étroite
ORDRE = [p[0] for p in PAGES]
COLONNE_REPONSE = 350
Z_SUIVI = 2.4     # « Suivre » : zoom de la caméra qui accompagne le voyageur
PPS_SUIVI = 0.1 / config.DT   # « Suivre » : 10 s réelles pour 1 min simulée
VITESSES_SUIVI = [(0.5, "× 0,5"), (1.0, "× 1"), (2.0, "× 2")]
OUTILS_INCENDIE = [("feu", "Allumer un feu"), ("ici", "Où suis-je ?")]
AIDE_GESTES = "Pincez ou utilisez la molette pour zoomer, glissez pour vous déplacer"
ACCES_QUAI = ("acces", "accès au quai (escalier, escalator, ascenseur)")   # point sur une bande de quai
TYPES_SOURCE = ("parking", "quartier", "gare_RER", "gare_routiere")   # 2e rangée des pages Itinéraire
Y_SOURCES = 144   # haut de la rangée « En partant de » dans la colonne des pages Itinéraire
DEPART_DEFAUT = {"GARE_NORD": "GARE_MONTPARNASSE", "GARE_EST": "GARE_MONTPARNASSE",
                 "GARE_ST_LAZARE": "GARE_MONTPARNASSE", "GARE_LYON": "GARE_ST_LAZARE",
                 "GARE_MONTPARNASSE": "GARE_NORD"}  # départ par défaut : une autre gare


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
        self.plein_ecran_auto = False  # navigateur : le site s'ouvre dans la fenêtre
        # navigateur : le modèle de page (web/modele_pygbag.tmpl) demande lui-même le plein écran, de façon synchrone dans le gestionnaire du clic
        self.modele_web = WEB and modele_web()
        self._cadre_publie = None
        self.echelle, self.decalage = 1.0, (0, 0)  # logique → fenêtre (mis à jour à chaque image)
        self.duree_image = 0.0          # temps de calcul de la dernière image (s), sans l'attente
        self.robot = None               # mesure des changements de page (gares/ui/mesure.py)
        self.horloge = pygame.time.Clock()
        self.daltonien = False
        self.critere, self.connaissance, self.affluence = config.CRITERE_DEFAUT, "globale", config.AFFLUENCE
        self.lecture, self.pas_par_seconde = True, config.PAS_PAR_SECONDE
        self.heure, self.jour = config.HEURE_DEFAUT, config.JOUR_DEFAUT  # profils horaires réels (IDFM)
        self.type_jour = "normal"           # normal / chargé / exceptionnel (page Flux)
        self.detecteurs = True              # scénario d'incendie avec ou sans détecteurs
        self.propagation = "moyenne"        # lente / moyenne / rapide
        self.horloge_t0 = 0                 # pas de simulation où l'horloge vaut self.heure
        self._h_applique = None
        self._feu_affiche = False
        self.params_feu = ParametresIncendie(config.ALPHA, config.THETA1, config.THETA2, config.DELTA, config.SOURCE_FEU)
        self.page, self.gare_active = "accueil", None
        self.guide: Guide | None = None     # « Où suis-je ? » : l'épingle « Vous êtes ici » et son chemin
        self.fauteuil = False               # case « en fauteuil » (chemin accessible, sans escalier)
        self.vitesse_suivi = 1.0            # « Suivre » : × 0,5 / × 1 / × 2 (PPS_SUIVI)
        self.outil_incendie = "feu"         # page Incendie : un clic allume / éteint un foyer, ou pose l'épingle
        self._cle_guide = None              # dernier état de la simulation vu par le guide
        self.crit_iti = "court"               # itinéraire choisi (ligne de l'encadré) de la page Itinéraires
        self.depart_choisi = False            # Itinéraires : une gare de départ a été cliquée
        self.bouton_temps: pygame.Rect | None = None   # Lecture / Pause, au début de la barre de temps
        self._curseur_main = False
        self.macro = scenario_macro(self)
        self.macro.sim.regles.facteurs_gare = self.facteurs_horaires()  # (self.macro n'existait pas encore)
        self.sc_flux: dict = {}
        self.sc_feu: dict = {}
        # états de départ des gares (mise en route faite une seule fois, scenario.py) : précalculés pour le site, gardés en cache sur PC
        self.departs: dict = S.lire_departs(S.FICHIER_DEPARTS, *(() if WEB else (S.CACHE_PC,)))
        self.preparations: dict = {}        # gid -> {"cle", "sc", "reste"} : mise en route en cours
        self.progressif = False             # vrai dans l'appli (principal) : la page s'affiche tout de suite
        self.t_pas = 0.03                   # durée moyenne d'un pas de mise en route (s), pour l'indicateur
        if WEB:   # diagnostic du pavé tactile dans le navigateur
            installer_pincement_navigateur()
            try:
                if "gestes" in str(__import__("platform").window.location.hash):
                    os.environ["GARES_GESTES"] = "1"
            except Exception:
                pass
        self.carte = VueCarte(self)
        self.carte_iti = VueCarte(self)
        self.carte_iti.mode = "itineraire"
        self.vgare = VueGare(self)
        self.selection = None
        self.avance_ouvert = False          # section « Réglages avancés » repliée par défaut
        self.sources_ouvert = False         # écran « Sources » (données et licences)
        self.aide_ouverte = False           # bouton « ? » : gestes, couleurs, ce qu'on peut cliquer
        self.visite = V.Visite()            # mini-visite guidée (première visite seulement, lancée par principal)
        self.clignote: dict | None = None   # légende cliquée : {"sym", "t"} (les éléments concernés clignotent)
        self.items_legende: list = []       # (rectangle, symbole) des éléments de la légende, à chaque image
        self.titres_avances: list[tuple[int, str]] = []
        self.accu, self.en_cours, self.glisse_timeline = 0.0, True, False
        self.transition = None
        self.souris = (0, 0)
        self.notif: tuple[str, float] | None = None
        self.t_recalcul = 0.0
        self.journee: J.Journee | None = None   # barre des heures de la page Itinéraires
        self.barre_heures: pygame.Rect | None = None
        self.bouton_heures: pygame.Rect | None = None
        self.zone_heures: pygame.Rect | None = None
        self.glisse_heures, self.lecture_heures, self.t_heure = False, False, 0.0
        self.vitesse_heures = 1
        self.bouton_vitesse: pygame.Rect | None = None
        self.contenu = pygame.Rect(0, BARRE, self.W, H - BARRE)
        self.carte.preparer(self.contenu)
        for _ in range(40):
            self.macro.avancer()
        self.construire()

    # état
    @property
    def theme(self):
        return style.SIGNALETIQUE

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

    # navigation
    def accueil(self) -> None:
        pos = self.carte.pos.get(self.gare_active) if self.gare_active else None
        self._transition(pos, zoom=-1 if pos else 0)
        self.page = "accueil"
        self.guide = None
        self.construire()

    def ouvrir_gare(self, gid: str, pos=None) -> None:
        if gid not in self.sc_flux:
            cle = self._cle_depart(gid)
            depart = self.departs.get(cle)
            if depart is None and not self.progressif:
                depart = self.depart(gid, cle)
            self.sc_flux[gid] = scenario_gare(self, gid, self.macro.g, depart)
            self.sc_feu[gid] = scenario_gare(self, gid, self.macro.g, depart)
            if depart is None:   # la page s'affiche tout de suite
                self.preparations[gid] = {"cle": cle, "sc": scenario_gare(self, gid, self.macro.g),
                                          "reste": S.MISE_EN_ROUTE}
        self._transition(pos, zoom=1 if pos else 0)
        self.gare_active = gid
        self.page = "gare"
        self.selection = None
        self.guide = None
        self.construire()

    def aller(self, page: str) -> None:
        if page != self.page:
            self._transition(None, 0)
            self.page = page
            if self.guide and self.guide.suivre:   # la caméra suivait le voyageur : vue d'ensemble
                self.vgare.camera.recentrer()
            self.guide = None            # l'épingle appartient à sa page (vue de la gare ou Incendie)
            self.depart_choisi = False   # Itinéraires : « En partant de » seulement après le choix d'une gare
            self.construire()

    # liens directs : l'adresse suit la page (gares/ui/liens.py)
    def adresse(self) -> str:
        return L.adresse(self.page, self.gare_active)

    def aller_adresse(self, fragment: str) -> bool:
        # Va à la page d'une adresse (#nord/flux…). Faux si l'adresse ne désigne aucune page.
        cible = L.lire(fragment)
        if cible is None:
            return False
        page, gid = cible
        if page == "accueil":
            if self.page != "accueil":
                self.accueil()
            return True
        if self.sources_ouvert:
            self.sources_ouvert = False
        if gid != self.gare_active or self.page == "accueil":
            self.ouvrir_gare(gid, self.carte.pos.get(gid) if self.page == "accueil" else None)
        if page != self.page:
            self.aller(page)
        return True

    def installer_adresse(self) -> None:
        # Navigateur : au démarrage, la page de l'adresse.
        if not WEB:
            return
        try:
            win = __import__("platform").window
            win.eval("window.garesNav = null; const garesNote = () => { window.garesNav = location.hash || '#'; };"
                     " window.addEventListener('popstate', garesNote); window.addEventListener('hashchange', garesNote);")
            self.aller_adresse(str(win.location.hash))
        except Exception:
            pass
        self._adresse_publiee = None
        self._publier_adresse(remplacer=True)

    def _publier_adresse(self, remplacer: bool = False) -> None:
        # Navigateur : met l'adresse à jour quand la page change (une entrée d'historique par page).
        a = self.adresse()
        if a == getattr(self, "_adresse_publiee", None):
            return
        self._adresse_publiee = a
        try:
            fn = "replaceState" if remplacer else "pushState"
            cible = repr(a) if a else "location.pathname + location.search"
            __import__("platform").window.eval(f"history.{fn}(null, '', {cible});")
        except Exception:
            pass

    def _suivre_adresse(self) -> None:
        # Navigateur, à chaque image : Précédent / Suivant ou adresse tapée → la page. Page changée → adresse.
        try:
            win = __import__("platform").window
            nav = win.garesNav
        except Exception:
            return
        if nav is not None and str(nav) not in ("", "None", "null", "undefined"):
            try:
                win.eval("window.garesNav = null;")
            except Exception:
                pass
            self.aller_adresse(str(nav))
            self._adresse_publiee = None       # l'entrée d'historique existe déjà : on la remplace (forme normale)
            self._publier_adresse(remplacer=True)
            return
        self._publier_adresse()

    # états de départ (mise en route des gares)
    def _cle_depart(self, gid: str) -> tuple:
        return S.cle_depart(gid, self.facteur_gare(gid), self.critere, self.connaissance)

    def depart(self, gid: str, cle: tuple | None = None) -> dict:
        # État de départ de la gare aux réglages actuels : déjà connu, ou calculé maintenant (synchrone).
        cle = cle or self._cle_depart(gid)
        if cle not in self.departs:
            prep = self.preparations.get(gid)
            if prep and prep["cle"] == cle:
                self._terminer_preparation(gid)
            else:
                self.departs[cle] = S.mettre_en_route(scenario_gare(self, gid, self.macro.g))
                self._garder_departs()
        return self.departs[cle]

    def _garder_departs(self) -> None:
        if not WEB and self.progressif:   # PC : le prochain lancement ouvre les gares sans attendre
            S.ecrire_departs(self.departs, S.CACHE_PC)

    def en_preparation(self, gid: str | None = None) -> bool:
        return (gid or self.gare_active) in self.preparations

    def _avancer_preparations(self, budget: float = .018) -> None:
        # Mise en route progressive : quelques pas par image.
        t0 = time.perf_counter()
        ordre = sorted(self.preparations, key=lambda g: g != self.gare_active)
        for gid in ordre:
            prep = self.preparations[gid]
            while prep["reste"] > 0:
                a = time.perf_counter()
                prep["sc"].avancer()
                prep["reste"] -= 1
                self.t_pas = .8 * self.t_pas + .2 * (time.perf_counter() - a)
                if time.perf_counter() - t0 > budget:
                    break
            if prep["reste"] == 0:
                self._terminer_preparation(gid)
            if time.perf_counter() - t0 > budget:
                return

    def _terminer_preparation(self, gid: str) -> None:
        # Fin de la mise en route : Flux et Incendie repartent de cet état de départ.
        prep = self.preparations.pop(gid, None)
        if prep is None:
            return
        depart = S.mettre_en_route(prep["sc"], prep["reste"])
        self.departs[prep["cle"]] = depart
        self._garder_departs()
        for d in (self.sc_flux, self.sc_feu):
            if gid in d:
                d[gid].reinitialiser(depart)
        if gid == self.gare_active:
            if self.page == "g_flux":
                self.horloge_t0 = self.scenario_page.sim.t
            self._refaire_guide()
            self._cle_guide = None

    def terminer_preparations(self) -> None:
        for gid in list(self.preparations):
            self._terminer_preparation(gid)

    def _pret(self) -> None:
        # Une action va modifier la simulation de la gare affichée : sa mise en route doit être finie.
        if self.gare_active in self.preparations:
            self._terminer_preparation(self.gare_active)

    def attente_restante(self) -> float:
        # Secondes de calcul qu'il reste avant que la gare affichée soit prête (0 si elle l'est).
        prep = self.preparations.get(self.gare_active)
        return 0.0 if prep is None else prep["reste"] * self.t_pas

    def _transition(self, pos, zoom: int) -> None:
        self.transition = {"t": 0.0, "ancien": self.ecran.subsurface(self.contenu).copy(), "pos": pos, "zoom": zoom,
                           "rect": self.contenu.copy()}

    # mise en page
    def construire(self) -> None:
        # Calcule les zones de la page courante et crée ses contrôles.
        # mode daltonien retiré de l'interface pour l'instant
        self.widgets = [
            Bouton(pygame.Rect(self.W - 146, 12, 130, 34), "Plein écran", self.basculer_plein_ecran,
                   actif=lambda: self.plein_ecran),
            Bouton(pygame.Rect(self.W - 190, 12, 34, 34), "?", self._basculer_aide,
                   actif=lambda: self.aide_ouverte),   # aide discrète, à côté de Plein écran
            Bouton(pygame.Rect(self.W - 290, 12, 92, 34), "Sources", lambda: setattr(self, "sources_ouvert", True)),
        ]
        self.timeline = None
        self.barre_heures = None
        if self.page == "accueil":
            self.contenu = pygame.Rect(0, BARRE, self.W, H - BARRE)
            carte = pygame.Rect(self.contenu.x, self.contenu.y, self.contenu.w, self.contenu.h - H_BARRE_HEURES - 30)
            self.barre_heures = pygame.Rect(carte.x + 28, carte.bottom + 14, carte.w - 56, H_BARRE_HEURES)
            self.carte.preparer(carte)
            self.liste_gares = pygame.Rect(self.W - 330, BARRE + 24, 306, 0)
            self._boutons_camera(carte, self.carte)
            return
        self.menu = pygame.Rect(0, BARRE, MENU, H - BARRE)
        self.contenu = pygame.Rect(MENU, BARRE, self.W - MENU, H - BARRE)
        self.corps = pygame.Rect(MENU + 28, BARRE + 96, self.W - MENU - 56, H - BARRE - 110)
        # précédent / suivant
        if self.page == "gare":
            larg = self.corps.w - (COLONNE + 16 if self.guide else 0)   # épingle posée : la colonne du chemin
            plan = pygame.Rect(self.corps.x, self.corps.y + 36, larg, self.corps.h - 36)
            self.vgare.preparer(plan, self.gare_active)
            self._boutons_camera(plan, self.vgare)
            self._boutons_etages(plan)
            if self.guide:
                self.colonne = pygame.Rect(plan.right + 16, plan.y, COLONNE, plan.h)
                self._controles_guide(self.colonne.x + 20, self.colonne.y + 20, self.colonne.w - 40)
            return
        # plus de Précédent / Suivant : le menu de gauche mène à chaque page
        self.visuel = pygame.Rect(self.corps.x, self.corps.y, self.corps.w - COLONNE_REPONSE - 20, self.corps.h)
        self.reponse = pygame.Rect(self.visuel.right + 20, self.corps.y, COLONNE_REPONSE, self.corps.h)
        p = self.page
        if p == "itin":
            # plus d'onglets : cliquer une ligne de l'encadré. Sous la carte, la barre des heures
            self.visuel.h -= H_BARRE_HEURES + 8
            self.barre_heures = pygame.Rect(self.visuel.x, self.visuel.bottom + 8, self.visuel.w, H_BARRE_HEURES)
            self.carte_iti.preparer(self.visuel)
            self._boutons_camera(self.visuel, self.carte_iti)
            # les 4 départs possibles : les autres gares, en gros boutons nommés
            autres = [v for v, n in self.macro.g.noeuds.items() if n.type == "gare" and v != self.gare_active]
            bw = (self.reponse.w - 44 - 10) / 2
            for k, gid in enumerate(autres):
                r = pygame.Rect(self.reponse.x + 22 + (k % 2) * (bw + 10), self.reponse.y + 46 + (k // 2) * 46, bw, 38)
                self.widgets.append(Bouton(r, C.nom_gare(gid), lambda g_=gid: self._choisir_depart(g_),
                                           actif=lambda g_=gid: self.gare_de_depart() == g_))
            # 2e rangée : d'où l'on part, autour de la gare de départ (ses 4 sources)
            sw = (self.reponse.w - 44 - 10) / 2
            for k, ts in enumerate(TYPES_SOURCE if self.depart_choisi else ()):
                r = pygame.Rect(self.reponse.x + 22 + (k % 2) * (sw + 10),
                                self.reponse.y + Y_SOURCES + 22 + (k // 2) * 38, sw, 30)
                self.widgets.append(Bouton(r, C.SOURCES[ts], lambda t_=ts: self._choisir_source(t_),
                                           actif=lambda t_=ts: self._source_choisie() == t_))
            self.carte_iti.criteres_affiches = [self.crit_iti]
            self.carte_iti.arrivee = self.gare_active
            if self.carte_iti.depart in (None, self.gare_active) or \
                    self.macro.g.noeuds[self.carte_iti.depart].extra.get("gare") == self.gare_active:
                self.carte_iti.depart = DEPART_DEFAUT[self.gare_active]
            self.carte_iti.calculer_itineraires()
        elif p in ("g_flux", "f_sim"):
            plan = pygame.Rect(self.corps.x, self.corps.y, self.corps.w - COLONNE - 16, self.corps.h - H_TIMELINE - 8)
            self.vgare.preparer(plan, self.gare_active)
            self._boutons_camera(plan, self.vgare)
            self._boutons_etages(plan)
            self.timeline = pygame.Rect(self.corps.x, plan.bottom + 8, self.corps.w, H_TIMELINE)
            self.colonne = pygame.Rect(plan.right + 16, self.corps.y, COLONNE, plan.h)
            self._n_widgets_fixes = len(self.widgets)
            self._controles("flux" if p == "g_flux" else "incendie")

    def _boutons_camera(self, r: pygame.Rect, vue) -> None:
        # En bas à gauche de la carte ou du plan (jamais zoomé) : « Recentrer », seulement quand on a zoomé ou déplacé.
        self.zone_aide = (pygame.Rect(r.x + 12, r.bottom - 46, 110, 34), vue)
        self.widgets.append(Bouton(self.zone_aide[0], "Recentrer", self.recentrer,
                                   visible=lambda: not vue.camera.identite))

    def _aide_gestes(self, surf) -> None:
        # Indication discrète, la première fois qu'on ouvre une carte ou un plan.
        zone = getattr(self, "zone_aide", None)
        if zone is None or self.transition or zone[1].gestes.deja_bouge or not zone[1].camera.identite:
            return
        th = self.theme
        R.etiquette(surf, AIDE_GESTES, (zone[0].x, zone[0].centery), 12, th.texte_doux, th.fond, style.TEXTE,
                    "midleft", alpha=225)

    def _boutons_etages(self, r: pygame.Rect) -> None:
        # « Plan / Étages » en bas à droite du plan, seulement pour une gare dont les niveaux sont connus.
        modes = self.vgare.modes()
        if len(modes) < 2:
            return
        noms = {"plan": "Plan", "etages": "Étages"}
        seg = pygame.Rect(r.right - 196, r.bottom - 42, 184, 30)   # en bas à droite : la légende garde le haut
        self.widgets.append(Segments(seg, [(m, noms[m]) for m in modes], lambda: self.vgare.mode,
                                     self._regler_mode))

    def _regler_mode(self, m: str) -> None:
        # Plan de la gare : « Plan » ou « Étages » (zoom remis à × 1).
        if m != self.vgare.mode and m in self.vgare.modes():
            self.vgare.mode = m
            self.vgare.camera.recentrer()
            self.vgare.camera_changee()
            self.construire()

    def _regler_etages(self, v: bool) -> None:
        self._regler_mode("etages" if v else "plan")

    def recentrer(self) -> None:
        # Bouton « Recentrer » ou touche 0 : vue d'ensemble de la carte ou du plan.
        vue = self.vue_active()
        cam = getattr(vue, "camera", None)
        if cam is not None and cam.recentrer():
            vue.camera_changee()

    def _controles(self, p: str) -> None:
        # Colonne de droite : l'action de la page, puis le chiffre clé. Le reste dans « Réglages » (replié).
        c = self.colonne
        x, w, y = c.x + 20, c.w - 40, c.y + 20
        self.titres_avances = []
        self.textes_avances: list[tuple[int, str]] = []
        sc = self.scenario_page
        if p == "flux":  # visibles : l'heure (action principale), le jour, puis le chiffre clé
            self.horloge_t0 = sc.sim.t if sc else 0
            self.widgets += [Curseur(pygame.Rect(x, y + 4, w, 34), "Heure de la journée", 6, 23, lambda: self.heure,
                                     self._regler_heure, "{:.0f} h", 1),
                             Segments(pygame.Rect(x, y + 76, w, 32), [(k, k) for k in config.JOURS],
                                      lambda: self.type_jour, self._regler_jour)]
            self.titres_avances = [(y + 60, "Jour")]
            self.y_chiffres = y + 132
            y_repli = y + 252
        else:
            self.widgets.append(Segments(pygame.Rect(x, y, w, 32), OUTILS_INCENDIE, lambda: self.outil_incendie,
                                         self._choisir_outil))
            y += 52
            self._feu_affiche = bool(sc and sc.sim.incendie)
            if not self._feu_affiche:   # avant le feu : choisir un scénario (les compteurs sont cachés)
                self.titres_avances = [(y, "Choisir un scénario")]
                for k, (cle, lab) in enumerate((("commerce", "Feu dans un commerce"), ("quai", "Feu sur un quai"),
                                                ("hall", "Feu dans le hall principal (difficile)"))):
                    self.widgets.append(Bouton(pygame.Rect(x, y + 20 + k * 44, w, 36), lab,
                                               lambda c_=cle: self.lancer_scenario(c_), principal=(k == 0)))
                self.y_chiffres = None
                y_repli = y + 172
            else:                        # après : Recommencer, compteurs, bilan
                self.widgets.append(Bouton(pygame.Rect(x, y, w, 40), "Recommencer", self.reinitialiser, principal=True))
                self.y_chiffres = y + 66
                y_repli = y + 66 + 250   # place pour le bilan : phrase + trois gros chiffres
                if self.guide:           # épingle posée : les compteurs sur une ligne, le chemin dessous
                    y_repli = y + 96
            if self.guide and not self.avance_ouvert:   # « Vous êtes ici ». « Réglages » tout en bas
                self._controles_guide(x, y_repli, w)
                y_repli = c.bottom - 44
        self.widgets.append(Repli(pygame.Rect(x, y_repli, w, 30), "Réglages", lambda: self.avance_ouvert,
                                  self._basculer_avance))
        if not self.avance_ouvert:
            return
        y = y_repli + 46
        vitesse = lambda r: Curseur(r, "Vitesse de lecture", 1, 30, lambda: self.pas_par_seconde,  # noqa: E731
                                    lambda v: setattr(self, "pas_par_seconde", v), "{:.0f}", 1)
        if p == "flux":
            self.titres_avances += [(y + 50, "Les voyageurs choisissent")]
            self.widgets += [
                vitesse(pygame.Rect(x, y, w, 30)),
                Segments(pygame.Rect(x, y + 68, w, 34), [("court", "le plus court"), ("fluide", "le moins encombré")],
                         lambda: self.critere, lambda v: (setattr(self, "critere", v), self.appliquer())),
            ]
        else:   # Lecture / Pause : dans la barre de temps
            self.titres_avances += [(y + 44, "Propagation de la fumée"), (y + 100, "Détecteurs de fumée"),
                                    (y + 156, "Information des voyageurs")]
            self.textes_avances += [(y + 212, "locale : chacun ne voit que les zones voisines ;"),
                                    (y + 226, "globale : tout le monde connaît les zones bloquées.")]
            self.widgets += [
                vitesse(pygame.Rect(x, y, w, 30)),
                Segments(pygame.Rect(x, y + 60, w, 30), [(k, k) for k in config.PROPAGATION],
                         lambda: self.propagation, self._regler_propagation),
                Segments(pygame.Rect(x, y + 116, w, 30), [(True, "oui"), (False, "non")],
                         lambda: self.detecteurs, self._regler_detecteurs),
                Segments(pygame.Rect(x, y + 172, w, 30), [("globale", "globale"), ("locale", "locale")],
                         lambda: self.connaissance, lambda v: (setattr(self, "connaissance", v), self.appliquer())),
            ]

    # page Incendie : un ou plusieurs foyers
    def _choisir_outil(self, outil: str) -> None:
        self.outil_incendie = outil
        self.construire()

    def basculer_foyer(self, v: str) -> None:
        # Outil « Allumer un feu » : un clic ajoute un foyer, un nouveau clic sur un foyer le retire.
        self._pret()
        sc = self.scenario_page
        if sc is None:
            return
        if not sc.au_present:
            sc.aller_a(len(sc.historique) - 1)
        inc = sc.sim.incendie
        if inc is not None and v in inc.foyers:
            inc.foyers.discard(v)
            if not inc.foyers and inc.t == 0:   # rien n'a encore brûlé : plus de feu du tout
                sc.sim.incendie = None
                sc.evenements = [e for e in sc.evenements if e[1] != "feu"]
            sc.historique[-1] = sc.sim.instantane()
            self.notifier(f"Foyer retiré : {nom_zone(sc.g, v)}")
        else:
            if inc is None:
                sc.allumer(v, self.params_feu)
                self.lecture = False
            else:
                inc.allumer(v)
                sc.historique[-1] = sc.sim.instantane()
            n = len(sc.sim.incendie.foyers)
            self.notifier(f"{n} foyer{'s' if n > 1 else ''} : cliquez d'autres zones, puis Lecture"
                          if not self.lecture else f"Foyer ajouté : {nom_zone(sc.g, v)}")
        self._cle_guide = None
        self.construire()

    @property
    def suivi_actif(self) -> bool:
        gd = self.guide
        return bool(gd and gd.suivre and not gd.pause and not gd.arrive)

    @property
    def pps_effectif(self) -> float:
        # Pas de simulation par seconde réelle : pendant « Suivre », la vitesse du voyageur (PPS_SUIVI × 0,5 / 1 / 2), que la simulation (et l'incendie) suit.
        return PPS_SUIVI * self.vitesse_suivi if self.suivi_actif else self.pas_par_seconde

    # « Où suis-je ? »
    def poser_epingle(self, v: str) -> None:
        # Clic sur une zone (vue de la gare, Incendie) : épingle « Vous êtes ici » et chemin vers la sortie.
        sc = self.scenario_page
        if sc is None:
            return
        if self.guide and self.guide.suivre and self.vgare.camera.recentrer():   # la caméra suivait : vue d'ensemble
            self.vgare.camera_changee()
        self.guide = Guide(sc.g, v, fauteuil=self.fauteuil)
        self._cle_guide = None
        self._maj_guide()
        self.construire()

    def retirer_epingle(self) -> None:
        self.guide = None
        if self.vgare.camera.recentrer():
            self.vgare.camera_changee()
        self.construire()

    def _refaire_guide(self) -> None:
        # Le scénario a été recommencé (nouveau graphe) : même épingle, voyageur remis au départ.
        if self.guide and self.scenario_page:
            self.guide = Guide(self.scenario_page.g, self.guide.depart, fauteuil=self.fauteuil)
            self._cle_guide = None
            self._maj_guide()

    def _instant_feu(self) -> str:
        sc = self.scenario_page
        t_feu = next((t for t, lab in sc.evenements if lab == "feu"), None) if sc else None
        if t_feu is None or sc.sim.t <= t_feu:
            return ""
        return f"{C.duree((sc.sim.t - t_feu) * config.DT)} après le départ du feu"

    def _maj_guide(self) -> None:
        # À chaque pas de la simulation (ou retour en arrière), le chemin est recalculé avec l'état connu.
        gd, sc = self.guide, self.scenario_page
        if gd is None or sc is None:
            return
        cle = (id(sc.sim), sc.sim.t, sc.index, self.connaissance)
        if cle == self._cle_guide:
            return
        self._cle_guide = cle
        sim = sc.sim if self.page == "f_sim" else None   # vue de la gare : pas de feu, la sortie la plus proche
        gd.calculer(sim, self.connaissance, self._instant_feu())

    def _basculer_fauteuil(self) -> None:
        self.fauteuil = not self.fauteuil
        gd = self.guide
        if gd:   # pas un « changement d'itinéraire » de l'historique
            gd.fauteuil = self.fauteuil
            gd.chemin = gd._calcul(gd.origine)

    def _basculer_suivre(self) -> None:
        gd = self.guide
        if gd is None:
            return
        if not gd.suivre or gd.arrive:
            gd.demarrer()
            self.lecture = True      # le voyageur marche en temps simulé : la simulation tourne
        else:
            gd.pause = not gd.pause

    def _libelle_suivre(self) -> str:
        gd = self.guide
        if gd is None or not gd.suivre:
            return "Suivre"
        if gd.arrive:
            return "Revoir"
        return "Reprendre" if gd.pause else "Pause"

    def _controles_guide(self, x: int, y: int, w: int) -> None:
        # Colonne de droite, section « Vous êtes ici » : en fauteuil, Suivre / Pause, Fermer.
        self.y_guide = y
        y += 20 * (len(couper(nom_zone(self.guide.g, self.guide.depart), 30)[:2]) - 1)   # nom sur deux lignes
        self.widgets.append(Interrupteur(pygame.Rect(x, y + 52, w, 28), "en fauteuil", lambda: self.fauteuil,
                                         self._basculer_fauteuil))
        bw = (w - 10) * .58
        self.bouton_suivre = Bouton(pygame.Rect(x, y + 90, bw, 36), "Suivre", self._basculer_suivre, principal=True)
        self.widgets += [self.bouton_suivre,
                         Bouton(pygame.Rect(x + bw + 10, y + 90, w - bw - 10, 36), "Fermer", self.retirer_epingle),
                         Segments(pygame.Rect(x + 70, y + 136, w - 70, 28), VITESSES_SUIVI,
                                  lambda: self.vitesse_suivi, lambda v: setattr(self, "vitesse_suivi", v))]

    def _dessiner_guide(self, surf) -> None:
        # « Vous êtes ici » : zone, sortie, distance, étapes et changements d'itinéraire.
        gd = self.guide
        if gd is None or not hasattr(self, "y_guide") or (self.page == "f_sim" and self.avance_ouvert):
            return
        th = self.theme
        c = self.colonne
        x, w, y = c.x + 20, c.w - 40, self.y_guide
        bas = c.bottom - (54 if self.page == "f_sim" else 14)
        self.bouton_suivre.libelle = self._libelle_suivre()
        R.texte(surf, "VOUS ÊTES ICI", (x, y), 10, th.texte_doux, style.CHIFFRES_GRAS)
        lignes_lieu = couper(nom_zone(gd.g, gd.depart), 30)[:2]
        for k, l in enumerate(lignes_lieu):
            R.texte(surf, l, (x, y + 16 + 20 * k), 17, th.texte, style.TITRE)
        R.texte(surf, "Vitesse", (x, y + 150 + 20 * (len(lignes_lieu) - 1)), 12, th.texte_doux, ancre="midleft")
        y += 182 + 20 * (len(lignes_lieu) - 1)
        coul = self.vgare.couleur_guide()
        if not gd.chemin:
            for k, l in enumerate(couper(gd.message_sans_chemin(), 36)):
                R.texte(surf, l, (x, y + 18 * k), 14, th.haut, style.TITRE)
            y += 18 * len(couper(gd.message_sans_chemin(), 36)) + 12
        elif gd.arrive:
            R.texte(surf, f"Sorti : {nom_zone(gd.g, gd.zone)}", (x, y), 15, th.texte, style.TITRE)
            y += 30
        else:
            R.texte(surf, "SORTIE", (x, y), 10, th.texte_doux, style.CHIFFRES_GRAS)
            for k, l in enumerate(couper(nom_zone(gd.g, gd.sortie()), 30)[:2]):
                R.texte(surf, l, (x, y + 14 + 19 * k), 16, th.texte, style.TITRE)
            y += 14 + 19 * min(2, len(couper(nom_zone(gd.g, gd.sortie()), 30))) + 4
            R.texte(surf, f"{C.distance(gd.distance() / 1000)} · {C.duree(gd.duree())} à pied", (x, y), 13,
                    th.texte_doux)
            y += 26
        if gd.historique and gd.chemin:   # la dernière explication, bien visible
            lignes = couper(gd.historique[-1].phrase, 38)
            boite = pygame.Rect(x - 8, y - 4, w + 16, 16 * len(lignes) + 10)
            R.rect_arrondi(surf, R.melange(th.panneau, th.accent, .12), boite, 6)
            for k, l in enumerate(lignes):
                R.texte(surf, l, (x, y + 16 * k), 12, th.texte, style.TEXTE)
            y += boite.h + 8
        # étapes numérotées (le reste du chemin)
        etapes = gd.etapes()
        place_hist = 26 + 44 * min(3, len(gd.historique)) if gd.historique else 0
        n_max = max(2, int((bas - place_hist - y - 18) // 34))
        if len(etapes) > 1:
            R.texte(surf, "ÉTAPES", (x, y), 10, th.texte_doux, style.CHIFFRES_GRAS)
            y += 18
            montrees = etapes if len(etapes) <= n_max else etapes[:n_max - 1] + [None] + etapes[-1:]
            for k, e in enumerate(montrees):
                if e is None:
                    R.texte(surf, "…", (x + 9, y), 13, th.texte_doux, ancre="midtop")
                    y += 18
                    continue
                num = etapes.index(e) + 1
                R.disque(surf, coul, (x + 9, y + 9), 9)
                R.texte(surf, str(num), (x + 9, y + 9), 10, (255, 255, 255), style.CHIFFRES_GRAS, "center")
                noms = couper(e.nom, 34)[:2]
                for j, l in enumerate(noms):
                    R.texte(surf, l, (x + 26, y + 1 + 16 * j), 13, th.texte, style.TEXTE)
                yy = y + 1 + 16 * len(noms)
                if num > 1:
                    R.texte(surf, f"{C.distance(e.distance / 1000)} · {C.duree(e.duree)}", (x + 26, yy), 11,
                            th.texte_doux)
                    yy += 15
                y = max(y + 26, yy + 6)
        if gd.historique:   # historique des changements (les plus récents)
            y = max(y + 6, bas - place_hist)
            R.texte(surf, "CHANGEMENTS D'ITINÉRAIRE", (x, y), 10, th.texte_doux, style.CHIFFRES_GRAS)
            y += 16
            for ch in gd.historique[-3:][::-1]:
                tete = f"{ch.instant} · " if ch.instant else ""
                morceaux = couper(tete + ch.phrase, 46)[:3]
                for k, l in enumerate(morceaux):
                    R.texte(surf, l, (x, y + 13 * k), 10, th.texte_doux)
                y += 13 * len(morceaux) + 5

    def _suivre_camera(self, dt: float) -> None:
        # « Suivre » : la caméra zoome et accompagne le voyageur en douceur (sauf pendant un geste).
        gd, v = self.guide, self.vgare
        if gd is None or not gd.suivre or gd.pause or v.gestes.geste_actif:
            return
        p = v.position_marcheur()
        if p is None:
            return
        cam = v.camera
        k = min(1.0, dt * 2.5)
        change = cam.zoomer(1 + (Z_SUIVI / cam.z - 1) * k, p) if abs(cam.z - Z_SUIVI) > .01 else False
        cx, cy = v.rect.center
        if math.dist(p, (cx, cy)) > 1:
            change = cam.deplacer((cx - p[0]) * k, (cy - p[1]) * k) or change
        if change:
            v.camera_changee()

    def _basculer_avance(self) -> None:
        # Ouvre / ferme « Réglages avancés » sans recréer le plan (les particules et la fumée continuent).
        self.avance_ouvert = not self.avance_ouvert
        del self.widgets[self._n_widgets_fixes:]
        self._controles("flux" if self.page == "g_flux" else "incendie")

    # actions
    def reinitialiser(self) -> None:
        sc = self.scenario_page
        if sc:
            sc.reinitialiser(self.depart(self.gare_active))
            self._refaire_guide()
            self.construire()

    def evacuer(self) -> None:
        self._pret()
        sc = self.scenario_page
        if sc and not sc.sim.evacuation:
            if not sc.au_present:
                sc.aller_a(len(sc.historique) - 1)
            sc.sim.declencher_evacuation()
            sc.evenements.append((sc.sim.t, "alarme"))

    def heure_courante(self) -> float:
        # Heure de la journée simulée : l'heure choisie + le temps écoulé depuis (page Flux).
        sc = self.scenario_page
        if self.page != "g_flux" or sc is None:
            return float(self.heure)
        return self.heure + max(0, sc.sim.t - self.horloge_t0) * config.DT / 60

    def facteur_gare(self, gid: str) -> float:
        # Multiplicateur des entrées d'une gare : affluence × profil horaire réel à l'heure simulée (1 sans données).
        return S.facteur_gare(gid, self.heure_courante(), self.jour, self.affluence)

    def facteurs_horaires(self) -> dict[str, float]:
        # Profil horaire de chaque gare à l'heure simulée (macro-graphe. L'affluence s'applique à part).
        return {v: opendata.facteur_horaire(v, int(self.heure_courante()) % 24, self.jour)
                for v, n in self.macro.g.noeuds.items() if n.type == "gare"} if hasattr(self, "macro") else {}

    def _regler_heure(self, v: float) -> None:
        self.heure = int(round(v))
        sc = self.scenario_page
        self.horloge_t0 = sc.sim.t if sc else 0
        self.appliquer()

    def _regler_jour(self, v: str) -> None:
        self.type_jour, self.affluence = v, config.JOURS[v]
        self.appliquer()

    def _regler_detecteurs(self, v: bool) -> None:
        if v != self.detecteurs:
            self.detecteurs = v
            for gid, sc in self.sc_feu.items():   # les détecteurs font partie du scénario : on le recommence
                if gid not in self.preparations:
                    sc.reinitialiser(self.depart(gid))
            self.construire()

    def _regler_propagation(self, v: str) -> None:
        self.propagation = v
        self.params_feu.alpha = config.PROPAGATION[v]
        self.appliquer()

    def lancer_scenario(self, kind: str) -> None:
        # Scénario prêt à l'emploi : feu dans un commerce, sur le quai le plus chargé, ou dans le hall principal.
        self._pret()
        sc = self.scenario_page
        if sc is None:
            return
        sc.reinitialiser(self.depart(self.gare_active))
        g = sc.sim.g
        if kind == "commerce":
            v = next(x for x, n in g.noeuds.items() if n.type == "magasin")
        elif kind == "quai":
            v = max((x for x, n in g.noeuds.items() if n.type == "quai"), key=sc.sim.occupation)
        else:
            v = config.HALL_PRINCIPAL[self.gare_active]
        sc.allumer(v, self.params_feu)
        self._refaire_guide()
        self.lecture = True
        self.construire()

    def appliquer(self) -> None:
        self._h_applique = int(self.heure_courante())
        self._cle_guide = None   # information locale / globale : le chemin de l'épingle est recalculé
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

    # cartes « réponse »
    def _choisir_onglet(self, crit: str) -> None:
        # Onglet de la page Itinéraires : le tracé affiché et les étapes suivent (fondu de style.D_ITINERAIRE).
        if crit != self.crit_iti:
            self.crit_iti = crit
            self.carte_iti.criteres_affiches = [crit]
            self.carte_iti.calculer_itineraires()

    def _choisir_depart(self, gid: str) -> None:
        self.carte_iti.depart = gid
        self.carte_iti.calculer_itineraires()
        if not self.depart_choisi:   # la rangée « En partant de » apparaît après le choix d'une gare
            self.depart_choisi = True
            if self.page == "itin":
                self.construire()

    def gare_de_depart(self) -> str | None:
        # La gare de départ choisie (celle de la source, si l'on part d'une source).
        d = self.carte_iti.depart
        if d is None:
            return None
        n = self.macro.g.noeuds[d]
        return n.extra.get("gare") if n.type == "source" else d

    def _source_choisie(self) -> str | None:
        d = self.carte_iti.depart
        n = self.macro.g.noeuds[d] if d else None
        return n.extra.get("type_source") if n is not None and n.type == "source" else None

    def _choisir_source(self, type_source: str) -> None:
        # Partir d'une source de la gare de départ. Un 2e clic sur la même source repart de la gare.
        gare = self.gare_de_depart()
        if self._source_choisie() == type_source:
            self._choisir_depart(gare)
            return
        for v, n in self.macro.g.noeuds.items():
            if n.type == "source" and n.extra.get("gare") == gare and n.extra.get("type_source") == type_source:
                self._choisir_depart(v)
                return

    def resume_itineraires(self) -> dict:
        # Pour chaque critère : chemin, durée (min), distance (km), étapes [(moyen, distance km, durée min)].
        g, ci = self.macro.g, self.carte_iti
        res = {}
        for crit in ("court", "fluide", "pmr"):
            ch, _ = ci.itineraires.get(crit, ([], 0))
            if not ch:
                res[crit] = None
                continue
            etapes = []
            for u, v in zip(ch, ch[1:]):
                a = g.arete(u, v)
                moyen = "à pied" if a.type_passage == "marche" or not a.extra.get("ligne") else a.extra["ligne"]
                if etapes and etapes[-1][0] == moyen:
                    m, d, t = etapes[-1]
                    etapes[-1] = (m, d + a.longueur, t + a.temps_traversee)
                else:
                    etapes.append((moyen, a.longueur, a.temps_traversee))
            res[crit] = {"chemin": ch, "minutes": sum(e[2] for e in etapes),
                         "km": longueur_chemin(g, ch), "etapes": etapes}
        return res

    def dessiner_comparaison(self, surf) -> None:
        # Colonne des pages Itinéraire : départs, puis les 3 critères comparés dans un même encadré, puis les étapes de l'itinéraire de la page.
        from .reponses import fond_carte
        from .vue_carte import tracer_itineraire
        th, r = self.theme, self.reponse
        fond_carte(surf, th, r)
        x, w = r.x + 22, r.w - 44
        R.texte(surf, "DÉPART", (x, r.y + 22), 10, th.texte_doux, style.CHIFFRES_GRAS)
        if self.depart_choisi:
            R.texte(surf, f"EN PARTANT DE ({C.nom_gare(self.gare_de_depart()).upper()})", (x, r.y + Y_SOURCES), 10,
                    th.texte_doux, style.CHIFFRES_GRAS)
        res = self.resume_itineraires()
        y = r.y + Y_SOURCES + (22 + 2 * 38 + 14 if self.depart_choisi else 4)
        R.texte(surf, f"ARRIVÉE : {C.nom_gare(self.gare_active, long=True).upper()}", (x, y), 10, th.texte_doux,
                style.CHIFFRES_GRAS)
        y += 24
        page = self.crit_iti
        noms = {c: lab for c, lab, _ in ONGLETS_ITINERAIRE}
        self.lignes_comparaison = []
        ref = res.get("court")
        fond = (255, 255, 255)
        for crit in ("court", "fluide", "pmr"):
            ligne = pygame.Rect(x - 8, y - 6, w + 16, 44)
            self.lignes_comparaison.append((ligne, crit))   # cliquer une ligne = choisir cet itinéraire
            if crit == page:   # la ligne choisie : fond marqué + barre d'accent à gauche
                R.rect_arrondi(surf, R.melange(fond, th.accent, .12), ligne, 6)
            elif ligne.collidepoint(self.souris):   # survol : surbrillance légère (curseur main)
                R.rect_arrondi(surf, R.melange(fond, th.texte, .05), ligne, 6)
            tracer_itineraire(surf, th, crit, [(x, y + 8), (x + 26, y + 8)],
                              [(x, y + 8), (x + 26, y + 8)] if crit == "pmr" else ())
            R.texte(surf, noms[crit], (x + 36, y), 13, th.texte, style.TITRE if crit == page else style.TEXTE)
            d = res.get(crit)
            if not d:
                R.texte(surf, "impossible", (x + w, y), 13, th.texte_doux, style.CHIFFRES, "topright")
            else:
                R.texte(surf, f"{C.duree_trajet(d['minutes'])} · {C.distance(d['km'])}", (x + w, y), 13, th.texte,
                        style.CHIFFRES_GRAS, "topright")
                if crit != "court" and ref:
                    if d["chemin"] == ref["chemin"]:
                        note = "le même itinéraire que le plus court"
                    else:
                        ecart = d["minutes"] - ref["minutes"]
                        note = (f"soit {C.duree_trajet(abs(ecart))} de {'plus' if ecart > 0 else 'moins'} que le plus court"
                                if abs(ecart) >= .5 else "aussi rapide que le plus court")
                    R.texte(surf, note, (x + 36, y + 18), 11, th.texte_doux)
            y += 50
        d = res.get(page)
        y += 6
        R.texte(surf, f"ÉTAPES ({noms[page].upper()})", (x, y), 10, th.texte_doux, style.CHIFFRES_GRAS)
        y += 22
        if not d:
            R.texte(surf, "Aucun itinéraire possible.", (x, y), 13, th.texte)
            return
        for moyen, km, minutes in d["etapes"]:
            R.texte(surf, moyen, (x, y), 13, th.texte)
            info = f"{C.distance(km)} · {C.duree_trajet(minutes)}" if moyen == "à pied" else C.duree_trajet(minutes)
            R.texte(surf, info, (x + w, y), 13, th.texte, style.CHIFFRES_GRAS, "topright")
            y += 21

    def blocs_reponse(self, p: str):
        if p != "itin":
            return None
        g, ci = self.macro.g, self.carte_iti
        crit = self.crit_iti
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

    # dessin : cadre
    def dessiner_barre(self, surf) -> None:
        th = self.theme
        r = pygame.Rect(0, 0, self.W, BARRE)
        surf.fill(th.panneau, r)
        pygame.draw.line(surf, th.panneau_bord, (0, BARRE - 1), (self.W, BARRE - 1), 1)
        R.disque(surf, th.accent, (30, BARRE // 2), 9)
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
        pygame.draw.line(surf, th.panneau_bord, (r.right - 1, r.y), (r.right - 1, r.bottom), 1)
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
            R.rect_arrondi(surf, R.melange(th.panneau, th.accent, .13), item, 6)
        elif item.collidepoint(self.souris):
            R.rect_arrondi(surf, R.melange(th.panneau, th.texte, .06), item, 6)
        R.texte(surf, "Vue de la gare", (item.x + 16, item.centery), 13, th.accent if actif else th.texte,
                style.CHIFFRES_GRAS if actif else style.TEXTE, "midleft")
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
                    R.rect_arrondi(surf, R.melange(th.panneau, th.accent, .13), item, 6)
                elif survol:
                    R.rect_arrondi(surf, R.melange(th.panneau, th.texte, .06), item, 6)
                R.texte(surf, titre, (item.x + 16, item.centery), 13,
                        th.accent if actif else th.texte if survol else R.melange(th.texte, th.panneau, .25),
                        style.CHIFFRES_GRAS if actif else style.TEXTE, "midleft")
                self.liens_menu.append((item, lambda c=cle: self.aller(c)))
                y += 29
            y += 6

    def _maj_curseur(self) -> None:
        # Curseur main au-dessus de ce qui se clique (contrôles, liens, lignes de l'encadré des itinéraires).
        p = self.souris
        cliquables = [w.rect for w in self.widgets if w.est_visible()]
        cliquables += [r for r, a in getattr(self, "miettes", []) if a]
        if self.page != "accueil":
            cliquables += [r for r, _ in getattr(self, "liens_menu", [])]
        if self.page == "itin":
            cliquables += [r for r, _ in getattr(self, "lignes_comparaison", [])]
        if self.page == "gare":
            cliquables += [r for r, _ in getattr(self, "liens_cartes", [])]
        if self.page == "accueil":
            cliquables += [r for r, _ in getattr(self, "liens_gares", [])]
        if self.timeline and self.bouton_temps:
            cliquables.append(self.bouton_temps)
        if self.barre_heures:
            cliquables.append(self.barre_heures)
        cliquables += [r for r, _ in self.items_legende]
        if self.visite.active:   # bulles de la visite : seuls Passer et Suivant se cliquent
            cliquables = [getattr(self, "_visite_passer", pygame.Rect(0, 0, 0, 0)),
                          getattr(self, "_visite_suivant", pygame.Rect(0, 0, 0, 0))]
        main = not self.sources_ouvert and any(r.collidepoint(p) for r in cliquables)
        if main != self._curseur_main:
            self._curseur_main = main
            try:
                pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_HAND if main else pygame.SYSTEM_CURSOR_ARROW)
            except (pygame.error, AttributeError):   # pas de curseur système (fenêtre factice, navigateur)
                pass

    def _changer_gare(self, gid: str) -> None:
        page = self.page
        self.ouvrir_gare(gid)
        self.page = page
        self.construire()

    def question(self) -> tuple[str, str]:
        # Titre-question de la page et sa consigne d'action (une seule).
        nom = C.nom_gare(self.gare_active, long=True)
        if self.page == "g_flux":
            return (f"Où la {nom} est-elle chargée ?",
                    "Choisissez l'heure et le jour : chaque zone prend la couleur de son occupation.")
        if self.page == "f_sim":
            return ("Que se passe-t-il en cas d'incendie ?",
                    "Allumez un ou plusieurs feux (clic sur une zone, ou un scénario à droite), puis Lecture.")
        if self.page == "itin":
            return (f"Comment venir à la {nom} ?", "Choisissez votre gare de départ à droite, puis d'où vous en partez.")
        cle, titre, grp, etiquette, desc = next(p for p in PAGES if p[0] == self.page)
        return titre, desc

    def dessiner_entete(self, surf) -> None:
        th = self.theme
        titre, consigne = self.question()
        x, y = self.contenu.x + 28, self.contenu.y + 18
        R.texte(surf, TITRES[self.page].upper(), (x, y), 10, th.texte_doux, style.CHIFFRES_GRAS)
        R.texte(surf, titre, (x, y + 14), 30, th.texte, style.TITRE)
        R.texte(surf, consigne, (x + 1, y + 54), 13, th.texte_doux)

    # dessin : pages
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
        fond = th.panneau
        R.carte(surf, th, r, 16)
        R.texte(surf, "LES GARES", (r.x + 20, r.y + 18), 10, th.texte_doux, style.CHIFFRES_GRAS)
        self.liens_gares = []
        for k, n in enumerate(gares):
            item = pygame.Rect(r.x + 8, r.y + 42 + k * 62, r.w - 16, 56)
            if item.collidepoint(self.souris) or self.carte._gare_survolee() == n.id:
                R.rect_arrondi(surf, R.melange(fond, th.accent, .09), item, 6)
            R.texte(surf, C.nom_gare(n.id), (item.x + 14, item.y + 8), 16, th.texte, style.TITRE)
            R.texte(surf, C.pourcent(n.taux), (item.right - 14, item.y + 9), 13, th.texte, style.CHIFFRES_GRAS, "topright")
            piste = pygame.Rect(item.x + 14, item.y + 36, item.w - 28, 6)
            R.rect_arrondi(surf, R.melange(fond, th.texte, .1), piste, 3)
            R.rect_arrondi(surf, self.couleur_taux(n.taux), pygame.Rect(piste.x, piste.y, max(6, piste.w * min(1, n.taux)), 6), 3)
            self.liens_gares.append((item, n.id))
        self._legende(surf, self.items_occupation(), pygame.Rect(32, BARRE + 108, 10, 10))
        self.dessiner_barre_heures(surf)

    def dessiner_simulation(self, surf) -> None:
        th = self.theme
        self.vgare.dessiner(surf)
        c = self.colonne
        fond = th.panneau
        R.carte(surf, th, c, 16)
        x, w = c.x + 20, c.w - 40
        sim = self.scenario_page.sim
        y = self.y_chiffres
        if self.page == "g_flux":  # le chiffre clé de la page, avec son repère
            cap = sum(n.capacite_max for n in sim.g.noeuds.values() if n.type != "sortie")
            R.texte(surf, f"À {C.heure(int(self.heure_courante() * 60) / 60)}", (x, y), 10, th.texte_doux,
                    style.CHIFFRES_GRAS)
            R.texte(surf, f"{C.nombre(sim.total())} voyageurs", (x, y + 16), 30, th.texte, style.TITRE)
            R.texte(surf, f"{C.pourcent(sim.total() / cap)} de la capacité de la gare ({C.nombre(cap)} places)",
                    (x, y + 56), 12, th.texte_doux)
            self._legende(surf, self.items_occupation() + [ACCES_QUAI])
        else:
            c_ = sim.compteurs
            piege = (sum(sim.bloques.values()) + sum(sim.pieges_couloir.values())) if sim.evacuation else 0
            lignes = [("Évacués", C.nombre(c_.evacues)), ("Bloqués", C.nombre(piege))] if sim.incendie else []
            assistance = sum(sim.attente_assistance.values()) if sim.evacuation else 0
            if sim.incendie and assistance >= 0.5:   # en fauteuil, sans ascenseur : comptés à part des bloqués
                lignes.append(("En attente d'assistance", C.nombre(assistance)))
            if sim.incendie and not sim.evacuation:
                lignes = [("Alarme", "pas encore : la fumée n'est pas détectée")]
            if c_.t_fin_evacuation is not None and c_.t_alarme is not None and not self.guide:
                self._bilan(surf, x, y, w, sim)
                lignes = []
            if self.guide and sim.incendie and sim.evacuation:   # épingle : les compteurs sur une ligne
                R.texte(surf, f"Évacués {C.nombre(c_.evacues)}  ·  Bloqués {C.nombre(piege)}", (x, y + 4), 14,
                        th.texte, style.TEXTE)
                lignes = []
            for k, (lab, v) in enumerate(lignes):
                if lab == "Alarme":
                    R.texte(surf, "Alarme : pas encore (fumée pas encore détectée)", (x, y + 4), 12, th.texte_doux)
                    continue
                yy = y + k * 34
                R.texte(surf, lab, (x, yy + 4), 13, th.texte_doux)
                R.texte(surf, v, (x + w, yy), 20, th.texte,  # pendant l'incendie, rouge = feu ou zone bloquée seulement
                        style.CHIFFRES_GRAS, "topright")
            if not sim.incendie and not self.guide:  # avant le feu : une seule phrase, au centre du plan
                self._phrase_centrale(surf, "Cliquez une ou plusieurs zones pour allumer un feu, puis Lecture"
                                      if self.outil_incendie == "feu" else "Cliquez une zone : vous êtes ici")
            else:
                self._legende(surf, [("feu", "feu"), ("fumee", "fumée"), ("bloque", "zone bloquée"),
                                     ("evac", "évacuation"), ("evac_pmr", "évacuation accessible"), ACCES_QUAI])
        self._dessiner_guide(surf)
        for yy, titre in self.titres_avances:
            R.texte(surf, titre.upper(), (x, yy), 10, th.texte_doux, style.CHIFFRES_GRAS)
        for yy, texte in getattr(self, "textes_avances", []):
            R.texte(surf, texte, (x, yy), 11, th.texte_doux)
        self.dessiner_timeline(surf)

    def phrase_bilan(self, sim) -> str:
        return C.phrase_bilan(sim)

    def chiffres_bilan(self, sim) -> list[tuple[str, int]]:
        # Les trois chiffres du bilan, arrondis comme dans la phrase.
        c_ = sim.compteurs
        presents = round(c_.presents_alarme or (c_.evacues + sim.total()))
        bloques = round(sum(sim.bloques.values()) + sum(sim.pieges_couloir.values()))
        assistance = round(sum(sim.attente_assistance.values()))
        return [("évacués", presents - bloques - assistance), ("bloqués", bloques),
                ("en attente d'assistance", assistance)]

    def _bilan(self, surf, x: int, y: int, w: int, sim) -> None:
        # Bilan de fin d'évacuation (la fumée est alors figée) : une phrase, puis trois gros chiffres.
        th = self.theme
        R.texte(surf, "BILAN", (x, y - 2), 10, th.texte_doux, style.CHIFFRES_GRAS)
        lignes = couper(self.phrase_bilan(sim), 34)
        for k, ligne in enumerate(lignes):
            R.texte(surf, ligne, (x, y + 16 + 19 * k), 14, th.texte, style.TITRE)
        yy = y + 16 + 19 * len(lignes) + 18
        cw = w / 3
        for k, (lab, n) in enumerate(self.chiffres_bilan(sim)):
            cx = x + k * cw
            coul = th.haut if lab == "bloqués" and n > 0 else th.texte
            R.texte(surf, C.nombre(n), (cx, yy), 28, coul, style.TITRE)
            for j, l in enumerate(couper(lab, 12)):
                R.texte(surf, l, (cx, yy + 36 + 13 * j), 11, th.texte_doux)

    def _phrase_centrale(self, surf, s: str) -> None:
        # Une phrase au centre du plan. Un voile léger pâlit le plan derrière, qui reste visible et cliquable.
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
        # Légende des 3 classes d'occupation (seuils de config, libellés de conventions).
        return [("texte", "occupation")] + [(("taux", t), lab) for t, lab in C.seuils_occupation()]

    def _symbole(self, surf, sym, cx: float, y: float) -> int:
        # Symbole de la légende (et de l'aide) centré en (cx, y). Renvoie la place en plus qu'il prend.
        th = self.theme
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
            return 8
        elif sym == "depart":
            R.disque(surf, R.melange(th.fond, th.texte, .45), (cx, y), 4)
        elif sym == "acces":   # un bout de bande de quai et le point d'un accès (escalier, ascenseur…)
            encre = th.arrondissement_bord
            R.rect_arrondi(surf, R.melange(th.fond, th.texte, .5),
                           pygame.Rect(cx - 4, y - 8, 8, 16), 2, 1, encre)
            R.disque(surf, encre, (cx, y), 2.6)
        elif sym == "accent":   # gares cliquables, sélection
            R.disque(surf, th.accent, (cx, y), 6)
            R.cercle(surf, th.texte, (cx, y), 6, 1.5)
        elif sym == "neutre":   # plan gris : pas de couleur d'occupation sur cette page
            R.rect_arrondi(surf, R.melange(th.fond, th.texte, .35), pygame.Rect(cx - 7, y - 4, 14, 8), 3)
        elif sym == "sortie":   # picto des sorties : une flèche qui sort
            R.rect_arrondi(surf, th.texte, pygame.Rect(cx - 6, y - 6, 12, 12), 3)
            R.chevron(surf, th.fond, (cx, y), 0, 3.5, 1.8)
        return 0

    def _legende(self, surf, items, r: pygame.Rect | None = None) -> None:
        # LA légende de l'appli : une seule ligne, en haut à gauche du visuel de la page (plan ou carte).
        th = self.theme
        r = r or (self.visuel if self.page == "itin" else self.vgare.rect)
        tailles = [R.taille_texte(lab, 11)[0] for _, lab in items]
        largeur = sum(t + (8 if sym == "texte" else 38 if str(sym).startswith("iti_") else 30)
                      for (sym, _), t in zip(items, tailles)) + 10
        boite = pygame.Rect(r.x + 4, r.y + 4, largeur, 26)
        # tout le coin de la légende prend la couleur du fond : le plan
        surf.fill(th.fond, pygame.Rect(r.x, r.y, boite.right + 4 - r.x, boite.bottom + 4 - r.y).clip(r))
        plaque = pygame.Surface(boite.size, pygame.SRCALPHA)
        pygame.draw.rect(plaque, (*th.fond[:3], 255), plaque.get_rect(), border_radius=13)   # opaque
        surf.blit(plaque, boite)
        R.rect_arrondi(surf, None, boite, 13, 1, R.melange(th.texte_doux, th.fond, .5))
        x, y = boite.x + 12, boite.centery
        for (sym, lab), tw in zip(items, tailles):
            if sym == "texte":
                R.texte(surf, lab, (x, y), 11, th.texte_doux, style.TEXTE, "midleft")
                x += tw + 14
                continue
            dx = 8 if str(sym).startswith("iti_") else 0
            zone = pygame.Rect(x - 6, boite.y + 3, 6 + dx + 18 + tw + 6, boite.h - 6)
            self.items_legende.append((zone, sym))   # cliquable : les éléments concernés clignotent
            actif = self.clignote is not None and self.clignote["sym"] == sym
            if actif or (zone.collidepoint(self.souris) and not self.transition):
                R.rect_arrondi(surf, R.melange(th.fond, th.accent, .45 if actif else .22), zone, 10)
            cx = x + 6 + self._symbole(surf, sym, x + 6, y)
            R.texte(surf, lab, (cx + 12, y), 11, th.texte, style.TEXTE, "midleft")
            x = cx + 12 + tw + 18

    # légende cliquable : les éléments concernés clignotent
    @staticmethod
    def _classe(t: float) -> int:
        return 0 if t < config.SEUIL_ORANGE else 1 if t < config.SEUIL_ROUGE else 2

    def cibles_legende(self, sym) -> list:
        # Ce que désigne un élément de la légende, à l'écran.
        def autour(p, d):
            return pygame.Rect(round(p[0] - d / 2), round(p[1] - d / 2), d, d)
        p = self.page
        if p == "accueil":
            if isinstance(sym, tuple):
                g = self.macro.g
                return [autour(self.carte.pos[v], 70) for v, n in g.noeuds.items()
                        if n.type == "gare" and v in self.carte.pos and self._classe(n.taux) == self._classe(sym[1])]
            return []
        if p == "itin":
            c = self.carte_iti
            if str(sym).startswith("iti_"):
                pts = c.traces.get(sym[4:]) or []
                return [("ligne", pts)] if len(pts) > 1 else []
            if sym == "depart":
                return [autour(q, 26) for v, q in c.pos.items() if v != c.arrivee and v != c.depart]
            return []
        vg = self.vgare
        if not getattr(vg, "formes", None) or self.scenario_page is None:
            return []
        sim = self.scenario_page.sim
        g = sim.g

        def zones(filtre):
            return [vg.formes[v][1].inflate(10, 10) for v, n in g.noeuds.items() if v in vg.formes and filtre(v, n)]
        if isinstance(sym, tuple):
            if vg.neutre:
                return []
            return zones(lambda v, n: n.type != "sortie" and self._classe(n.taux) == self._classe(sym[1]))
        if sym == "acces":
            return [autour(q, 16) for q in vg.points_acces()]
        if sym == "feu":
            return [autour(vg.pos[v], 54) for v in (sim.incendie.foyers if sim.incendie else ()) if v in vg.pos]
        if sym == "fumee":
            return zones(lambda v, n: n.statut == "enfumé")
        if sym == "bloque":
            return zones(lambda v, n: n.statut == "bloqué")
        if sym in ("evac", "evac_pmr"):
            if not sim.evacuation:
                return []
            pmr = sym == "evac_pmr"
            return zones(lambda v, n: n.type != "sortie" and sim.pop[v].get((SORTIE, pmr), 0) >= .3)
        if sym in ("itineraire", "itineraire_pmr") or str(sym).startswith("iti_"):
            pts = vg.polyligne_guide() if self.guide else []
            return [("ligne", pts)] if len(pts) > 1 else []
        return []

    def cliquer_legende(self, sym) -> None:
        # Clic sur un élément de la légende : ce qu'il désigne clignote. Re-clic : on arrête.
        if self.clignote is not None and self.clignote["sym"] == sym:
            self.clignote = None
            return
        if not self.cibles_legende(sym):
            self.clignote = None
            self.notifier("Rien de ce type sur le plan pour l'instant")
            return
        self.clignote = {"sym": sym, "t": 0.0}

    def _dessiner_clignote(self, surf) -> None:
        # Les éléments désignés par la légende : un contour qui bat 3 fois (couleur d'accent).
        if self.clignote is None:
            return
        th = self.theme
        t = self.clignote["t"]
        a = .5 - .5 * math.cos(2 * math.pi * t * 3 / style.D_CLIGNOTE)       # 3 battements
        a *= min(1.0, (style.D_CLIGNOTE - t) / .3)                           # fin en fondu
        if a <= .02:
            return
        r = self.carte.rect if self.page == "accueil" else (self.visuel if self.page == "itin" else self.vgare.rect)
        calque = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        for c in self.cibles_legende(self.clignote["sym"]):
            if isinstance(c, tuple):   # itinéraire : le trait, épaissi
                R.polyligne(calque, (*th.accent[:3], 190), c[1], 20)
                continue
            rayon = c.w // 2 if c.w == c.h else min(12, c.h // 2)   # un point : un rond. Une zone : ses coins
            R.rect_arrondi(calque, (*th.accent[:3], 40), c, rayon)
            R.rect_arrondi(calque, None, c, rayon, 3, th.texte)
        calque.set_alpha(round(255 * a))
        clip = surf.get_clip()
        surf.set_clip(r)
        surf.blit(calque, (0, 0))
        surf.set_clip(clip)

    # carte de Paris et page Itinéraires : la barre des heures
    def _journee(self) -> J.Journee:
        # Le calcul des heures, refait si le critère des voyageurs ou l'affluence changent.
        cle = (self.critere, self.affluence, self.jour)
        if self.journee is None or self.journee.cle != cle:
            self.journee = J.Journee(*cle)
        return self.journee

    def _maj_heures(self, dt: float, anime: bool) -> None:
        j = self._journee()
        if not j.pret and not anime:
            j.avancer()
        if self.lecture_heures and not self.glisse_heures:
            self.t_heure += dt
            if self.t_heure >= D_HEURE_LECTURE / self.vitesse_heures:
                self.t_heure = 0.0
                h = self.heure + 1 if self.heure + 1 in J.HEURES else J.HEURES[0]
                if h in j.etats:   # on n'avance pas sur une heure pas encore calculée
                    self._choisir_heure(h)

    def _choisir_heure(self, h: int) -> None:
        # La carte passe à l'heure h : occupation de cette heure (si calculée), itinéraires recalculés.
        h = max(J.HEURES[0], min(J.HEURES[-1], int(h)))
        etat = self._journee().etats.get(h)
        if h == self.heure and (h, etat is not None) == getattr(self, "_heure_posee", None):
            return   # déjà à cette heure (en glissant sur la même heure)
        self._heure_posee = (h, etat is not None)
        self.heure = h
        self.horloge_t0 = 0
        self.appliquer()
        if etat is not None:
            self.macro.sim.restaurer(etat)
            self.macro.historique = [self.macro.sim.instantane()]
            self.macro.series = [self.macro.sim.total()]
            self.macro.index = 0
        c = self.carte_iti
        avant = {k: v[0] for k, v in c.itineraires.items()}
        anim = c.anim_iti
        c.calculer_itineraires()
        if {k: v[0] for k, v in c.itineraires.items()} == avant:
            c.anim_iti = anim   # même chemin : on ne rejoue pas l'animation du tracé
        self.t_recalcul = 0.0

    def _heure_sous(self, x: float) -> int:
        z = self.zone_heures
        return J.HEURES[0] + round((x - z.x) / max(1, z.w) * (len(J.HEURES) - 1))

    def _evenement_heures(self, e) -> bool:
        # Clic sur Lecture / Pause, ou clic / glisser sur la barre pour choisir l'heure.
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.barre_heures.collidepoint(e.pos):
            if self.bouton_heures and self.bouton_heures.collidepoint(e.pos):
                self.lecture_heures = not self.lecture_heures
                self.t_heure = 0.0
                return True
            if self.bouton_vitesse and self.bouton_vitesse.collidepoint(e.pos):
                k = VITESSES_HEURES.index(self.vitesse_heures) if self.vitesse_heures in VITESSES_HEURES else 0
                self.vitesse_heures = VITESSES_HEURES[(k + 1) % len(VITESSES_HEURES)]
                self.lecture_heures = True   # changer de vitesse lance la lecture
                return True
            if self.zone_heures is not None:
                self.glisse_heures = True
                self._choisir_heure(self._heure_sous(e.pos[0]))
            return True
        if e.type == pygame.MOUSEMOTION and self.glisse_heures:
            self._choisir_heure(self._heure_sous(e.pos[0]))
            return True
        if e.type == pygame.MOUSEBUTTONUP and e.button == 1 and self.glisse_heures:
            self.glisse_heures = False
            return True
        return False

    def dessiner_barre_heures(self, surf) -> None:
        # Sous la carte : 6 h – 23 h, la poignée à l'heure choisie, Lecture / Pause et la vitesse.
        # Carte de Paris : chaque heure prend la couleur de la gare la plus chargée.
        # Itinéraires : en couleur, les heures où « le moins encombré » prend un autre chemin que « le plus court ».
        th, r, j = self.theme, self.barre_heures, self._journee()
        zone = pygame.Rect(r.x + 52, r.y + 16, r.w - 126, 4)
        self.zone_heures = zone
        # vitesse, au bout de la barre
        bv = pygame.Rect(0, 0, 50, 28)
        bv.midright = (r.right, zone.centery)
        self.bouton_vitesse = bv
        survol_v = bv.collidepoint(self.souris)
        R.rect_arrondi(surf, R.melange(th.fond, th.accent, .22 if survol_v else .12), bv, 14)
        R.texte(surf, f"×{self.vitesse_heures}", bv.center, 13, th.accent, style.CHIFFRES_GRAS, "center")
        b = pygame.Rect(0, 0, 30, 30)
        b.center = (r.x + 16, zone.centery)
        self.bouton_heures = b
        survol = b.collidepoint(self.souris)
        R.disque(surf, R.melange(th.accent, (255, 255, 255), .2 if survol else 0), b.center, 15)
        cx, cy = b.center
        if self.lecture_heures:   # pause : deux barres
            for dx in (-4, 4):
                R.rect_arrondi(surf, th.sur_accent, pygame.Rect(cx + dx - 2, cy - 6, 4, 12), 1)
        else:                     # lecture : triangle
            R.polygone(surf, th.sur_accent, [(cx - 4, cy - 7), (cx - 4, cy + 7), (cx + 7, cy)])
        n = len(J.HEURES)
        pas = zone.w / (n - 1)
        x_h = lambda h: zone.x + pas * (h - J.HEURES[0])  # noqa: E731
        R.rect_arrondi(surf, R.melange(th.fond, th.texte, .2), zone, 2)
        if not j.pret:   # la partie pas encore calculée, plus pâle
            fait = pygame.Rect(zone.x, zone.y, max(0, x_h(J.HEURES[0] + len(j.etats) - 1) - zone.x), zone.h)
            R.rect_arrondi(surf, R.melange(th.fond, th.texte, .45), fait, 2)
        else:
            R.rect_arrondi(surf, R.melange(th.fond, th.texte, .45), zone, 2)
        if self.page == "accueil":   # chaque heure : la couleur de la gare la plus chargée
            for h, (tn, _) in j.taux.items():
                t = max(tn[v] for v in j.gares)
                x0, x1 = max(zone.x, x_h(h) - pas / 2), min(zone.right, x_h(h) + pas / 2)
                R.rect_arrondi(surf, self.couleur_taux(t), pygame.Rect(x0 + 1, zone.centery - 5, x1 - x0 - 2, 10), 4)
        # blocs d'heures où le moins encombré suit un même chemin. Colorés s'il diffère du plus court,
        # deux teintes en alternance pour voir où il change
        c = self.carte_iti
        coul = th.itineraire_clair
        teintes = (coul, R.melange(coul, th.texte, .35))
        fluides = j.chemins_fluides(self.macro.g, c.depart, c.arrivee) if self.page == "itin" else {}
        blocs: list[list] = []   # [première heure, dernière heure, chemin, différent]
        for h in sorted(fluides):
            ch, diff = fluides[h]
            if blocs and blocs[-1][2] == ch and blocs[-1][1] == h - 1:
                blocs[-1][1] = h
            else:
                blocs.append([h, h, ch, diff])
        k = 0
        for h0, h1, _, diff in blocs:
            if diff:
                x0, x1 = max(zone.x, x_h(h0) - pas / 2), min(zone.right, x_h(h1) + pas / 2)
                R.rect_arrondi(surf, teintes[k % 2], pygame.Rect(x0 + 1, zone.centery - 5, x1 - x0 - 2, 10), 4)
                k += 1
        etiquette_tous = pas >= 34
        for h in J.HEURES:
            gx = x_h(h)
            pygame.draw.line(surf, th.texte_doux, (gx, zone.bottom + 3), (gx, zone.bottom + 7), 1)
            if (etiquette_tous or h % 2 == 0) and h != self.heure:
                R.texte(surf, f"{h} h", (gx, zone.bottom + 9), 9, th.texte_doux, style.CHIFFRES, "midtop")
        h = min(max(self.heure, J.HEURES[0]), J.HEURES[-1])
        px = x_h(h)
        R.disque(surf, th.accent, (px, zone.centery), 9)
        R.cercle(surf, th.texte, (px, zone.centery), 9, 2.5)
        R.texte(surf, f"{h} h", (px, zone.bottom + 9), 10, th.texte, style.CHIFFRES_GRAS, "midtop")
        # légende, au-dessus de la barre à droite
        if not j.pret:
            lab = "calcul des heures…"
        elif self.page == "accueil":
            lab = "occupation de la gare la plus chargée, heure par heure"
        else:
            lab = "le moins encombré prend un autre chemin (un bloc par chemin)"
        tw, _ = R.taille_texte(lab, 10, style.TEXTE)
        lx = zone.right - tw
        if j.pret and self.page == "itin":
            R.rect_arrondi(surf, coul, pygame.Rect(lx - 20, r.y - 1, 14, 8), 3)
        R.texte(surf, lab, (lx, r.y - 3), 10, th.texte_doux)

    def dessiner_timeline(self, surf) -> None:
        # Barre fine : la position dans le temps et les repères FEU / ALARME (glisser pour revenir en arrière).
        th = self.theme
        r = self.timeline
        sc = self.scenario_page
        zone = pygame.Rect(r.x + 44, r.y + 22, r.w - 52, 3)
        self.zone_timeline = zone
        # Lecture / Pause, au début de la barre
        b = pygame.Rect(0, 0, 30, 30)
        b.center = (r.x + 16, zone.centery)
        self.bouton_temps = b
        survol = b.collidepoint(self.souris)
        R.disque(surf, R.melange(th.accent, (255, 255, 255), .2 if survol else 0), b.center, 15)
        cx, cy = b.center
        if self.lecture:   # pause : deux barres
            for dx in (-4, 4):
                R.rect_arrondi(surf, th.sur_accent, pygame.Rect(cx + dx - 2, cy - 6, 4, 12), 1)
        else:              # lecture : triangle
            R.polygone(surf, th.sur_accent, [(cx - 4, cy - 7), (cx - 4, cy + 7), (cx + 7, cy)])
        R.rect_arrondi(surf, R.melange(th.fond, th.texte, .2), zone, 2)
        n = len(sc.series)
        for t, lab in sc.evenements:
            ex = zone.x + zone.w * (t - sc.historique[0]["t"]) / max(1, n - 1)
            coul = th.feu if lab == "feu" else th.texte  # ALARME en encre : le rouge reste au feu
            pygame.draw.line(surf, coul, (ex, zone.y - 7), (ex, zone.bottom + 5), 2)
            # FEU à gauche de son repère, ALARME à droite
            R.texte(surf, lab.upper(), (ex - 4, zone.y - 9) if lab == "feu" else (ex + 4, zone.y - 9), 9, coul,
                    style.CHIFFRES_GRAS, "bottomright" if lab == "feu" else "bottomleft")
        if self.page == "g_flux":   # graduations en heures de la journée
            t0 = sc.historique[0]["t"]
            minute = lambda t: (self.heure * 60 + (t - self.horloge_t0) * config.DT)  # noqa: E731
            m_deb, m_fin = minute(t0), minute(t0 + max(1, n - 1))
            m = (int(m_deb) // 10 + 1) * 10
            while m <= m_fin and m_fin > m_deb:
                gx = zone.x + zone.w * (m - m_deb) / (m_fin - m_deb)
                plein = m % 60 == 0
                pygame.draw.line(surf, th.texte_doux, (gx, zone.bottom + 2), (gx, zone.bottom + (8 if plein else 4)), 1)
                if plein or (m_fin - m_deb) < 90:
                    R.texte(surf, C.heure(m / 60), (gx, zone.bottom + 9), 9, th.texte_doux, style.CHIFFRES, "midtop")
                m += 10
        px = zone.x + zone.w * sc.index / max(1, n - 1)
        R.disque(surf, th.accent, (px, zone.centery), 9)   # poignée bien visible
        R.cercle(surf, th.texte, (px, zone.centery), 9, 2.5)
        if self.page == "g_flux":
            R.etiquette(surf, C.heure(int(self.heure_courante() * 60) / 60), (px, zone.y - 8), 10, th.texte,
                        th.fond, style.CHIFFRES_GRAS, "midbottom")

    def dessiner_gare(self, surf) -> None:
        # Page d'une gare : son plan, en grand et animé, avec des raccourcis vers les 5 pages.
        th = self.theme
        n = self.macro.g.noeuds[self.gare_active]
        x0, y0 = self.contenu.x + 28, self.contenu.y + 18
        R.texte(surf, C.nom_gare(self.gare_active, long=True), (x0, y0 + 4), 30, th.texte, style.TITRE)
        self.vgare.dessiner(surf)  # plan neutre : seulement les noms des quais et des sorties
        if self.guide:
            self._legende(surf, [("iti_pmr" if self.fauteuil else "iti_court", "itinéraire vers la sortie"), ACCES_QUAI],
                          self.vgare.rect)
            c = self.colonne
            R.carte(surf, th, c, 16)
            self._dessiner_guide(surf)
        else:
            self._legende(surf, [ACCES_QUAI], self.vgare.rect)
            R.texte(surf, "Cliquez une zone : comment sortir d'ici ?", (self.vgare.rect.right, y0 + 16), 13,
                    th.texte_doux, ancre="topright")
        # raccourcis
        self.liens_cartes = []
        x, y = self.corps.x, self.corps.y - 8
        cles = [p[0] for p in PAGES if p[2] in ("1", "2")]
        # se resserre sur une fenêtre étroite
        for noms, marge, ecart in ((TITRES, 58, 10), (TITRES, 54, 6), (TITRES_COURTS, 58, 10), (TITRES_COURTS, 54, 6)):
            if sum(R.taille_texte(noms[c], 13)[0] + marge for c in cles) + ecart * (len(cles) - 1) <= self.corps.w:
                break
        for cle in cles:
            lab = noms[cle]
            w = R.taille_texte(lab, 13)[0] + marge
            r = pygame.Rect(x, y, w, 34)
            survol = r.collidepoint(self.souris)
            fond = th.panneau
            R.carte(surf, th, r, 17, R.melange(fond, th.accent, .12) if survol else fond)
            icone = {"g_flux": "flux", "f_sim": "feu", "itin": "court"}[cle]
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
        legende = {c: lab for c, _, lab in ONGLETS_ITINERAIRE}
        self._legende(surf, [(f"iti_{self.crit_iti}", legende[self.crit_iti]), ("depart", "départ possible (cliquez)")])
        if p == "itin":
            self.dessiner_comparaison(surf)
            self.dessiner_barre_heures(surf)

    def vue_active(self):
        if self.page == "accueil":
            return self.carte
        if self.page == "gare":
            return self.vgare
        if self.page == "itin":
            return self.carte_iti
        return self.vgare

    def dessiner(self) -> None:
        surf = self.ecran
        self.items_legende = []
        self.dessiner_contenu(surf)
        geste = self.geste_en_cours
        if not self.transition and not geste:   # pendant un geste : rien n'est redessiné sur l'image
            self._dessiner_clignote(surf)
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
                    fx, fy = (pos[0] - r0.x) / r0.w, (pos[1] - r0.y) / r0.h
                    vue = pygame.Rect(round(pos[0] - w * fx), round(pos[1] - h * fy), max(1, w), max(1, h))
                    visible = vue.clip(rect)
                    if visible.w <= 0 or visible.h <= 0:
                        continue
                    # seule la partie visible est agrandie (sinon l'image entière, jusqu'à 3,5 fois, à chaque image)
                    src = pygame.Rect(int((visible.x - vue.x) / z), int((visible.y - vue.y) / z),
                                      max(1, round(visible.w / z)), max(1, round(visible.h / z))).clip(img.get_rect())
                    if src.w <= 0 or src.h <= 0:
                        continue
                    im = pygame.transform.smoothscale(img.subsurface(src), visible.size)
                    im.set_alpha(int(255 * a))
                    surf.blit(im, visible.topleft)
            else:  # changement de page : fondu + léger glissement
                ancien = tr["ancien"]
                ancien.set_alpha(int(255 * (1 - e)))
                nouveau.set_alpha(int(255 * e))
                surf.blit(nouveau, (rect.x, rect.y + 14 * (1 - e)))
                surf.blit(ancien, tr["rect"].topleft)
        if self.page != "accueil":
            self.dessiner_menu(surf)
        info = None if geste else self.vue_active().info_survol()
        if info and not self.transition:
            self._infobulle(surf, [l for l in info if l])
        self._aide_gestes(surf)
        self.dessiner_barre(surf)
        for w in self.widgets:
            if w.est_visible():
                w.dessiner(surf, self.theme)
        self._maj_curseur()
        self._indicateur_preparation(surf)
        if self.notif:
            s, t = self.notif
            wt, _ = R.taille_texte(s, 13)
            r = pygame.Rect(0, 0, wt + 40, 40)
            r.midbottom = (self.W // 2, H - 24)
            R.rect_arrondi(surf, self.theme.texte, r, 20)
            R.texte(surf, s, r.center, 13, self.theme.fond, ancre="center", alpha=int(255 * min(1, t * 2)))
        if self.sources_ouvert:
            self._dessiner_sources(surf)
        if self.aide_ouverte:
            self._dessiner_aide(surf)
        if self.visite.active:
            self._dessiner_visite(surf)

    # aide (« ? »)
    def _basculer_aide(self) -> None:
        self.aide_ouverte = not self.aide_ouverte

    def contenu_aide(self) -> dict:
        # Ce que l'aide montre sur la page courante : gestes, couleurs (symboles de la légende), clics.
        p = self.page
        occupation = [((0, .2), "moins de 40 % d'occupation : fluide"), ((0, .6), "40 à 80 % : chargé"),
                      ((0, .9), "80 % et plus : saturé")]
        couleurs = {
            "accueil": occupation + [("accent", "une gare : cliquez-la pour ouvrir son plan")],
            "gare": [("neutre", "plan en gris : l'occupation se voit sur la page Flux"),
                     ACCES_QUAI, ("sortie", "une sortie de la gare"),
                     ("itineraire", "itinéraire vers la sortie (après un clic sur une zone)"),
                     ("itineraire_pmr", "le même, en fauteuil (sans escalier)")],
            "g_flux": occupation + [ACCES_QUAI, ("sortie", "une sortie de la gare")],
            "f_sim": [("feu", "feu"), ("fumee", "fumée"), ("bloque", "zone bloquée (trop de fumée)"),
                      ("evac", "sens de l'évacuation"), ("evac_pmr", "évacuation accessible en fauteuil"),
                      ("itineraire", "« Où suis-je ? » : itinéraire vers la sortie")],
            "itin": [("iti_court", "le plus court (trait plein)"), ("iti_fluide", "le moins encombré (tirets)"),
                     ("iti_pmr", "accessible en fauteuil (un rond par étape)"), ("depart", "un départ possible")],
        }[p]
        clics = {
            "accueil": ["Une gare (sur la carte ou dans la liste) : son plan et ses pages",
                        "« Sources », en haut à droite : d'où viennent les données"],
            "gare": ["Le menu de gauche : Flux, Incendie, Itinéraires, ou une autre gare",
                     "Une zone du plan : « Où suis-je ? », l'itinéraire vers la sortie",
                     "« Plan / Étages », en bas à droite : la gare niveau par niveau"],
            "g_flux": ["« Heure de la journée » et le jour, à droite",
                       "Lecture / Pause, et la barre de temps pour revenir en arrière",
                       "Survolez une zone : son nombre de voyageurs et son occupation"],
            "f_sim": ["« Allumer un feu » : cliquez une ou plusieurs zones, puis Lecture",
                      "Ou un scénario prêt, à droite (commerce, quai, hall principal)",
                      "« Où suis-je ? » : cliquez une zone pour suivre un voyageur jusqu'à la sortie",
                      "« Réglages » : propagation, détecteurs, information locale ou globale"],
            "itin": ["Une gare de départ, à droite, puis d'où vous partez",
                     "Une ligne de l'encadré : affiche cet itinéraire et ses étapes"],
        }[p]
        clics.append("Un élément de la légende, en haut à gauche : il clignote sur la "
                     + ("carte" if p in ("accueil", "itin") else "plan"))
        gestes = [("Pincer, ou molette", "zoomer"), ("Glisser (deux doigts, ou clic maintenu)", "se déplacer"),
                  ("Double-clic sur le fond", "zoomer"), ("« Recentrer », ou touche 0", "vue d'ensemble")]
        touches = "Espace : lecture / pause · Échap : retour à la carte · F : plein écran"
        return {"gestes": gestes, "couleurs": couleurs, "clics": clics, "touches": touches}

    def _dessiner_aide(self, surf) -> None:
        # Aide de la page : gestes, couleurs, ce qu'on peut cliquer. Un clic ou une touche la ferme.
        th = self.theme
        voile = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        voile.fill((*th.fond[:3], 200))
        surf.blit(voile, (0, 0))
        a = self.contenu_aide()
        hauteur = 120 + 28 * max(len(a["gestes"]) + 1 + len(a["clics"]) + 1, len(a["couleurs"])) + 40
        r = pygame.Rect(0, 0, 900, hauteur)
        r.center = (self.W // 2, H // 2)
        R.carte(surf, th, r, 18)
        titre = "Comment utiliser la carte" if self.page == "accueil" else f"Comment utiliser : {TITRES[self.page]}"
        R.texte(surf, titre, (r.x + 32, r.y + 26), style.T_TITRE, th.texte, style.TITRE)
        R.texte(surf, "clic ou touche pour fermer", (r.right - 32, r.y + 32), style.T_PETIT, th.texte_doux,
                ancre="topright")
        g, d = r.x + 32, r.x + 490
        y = r.y + 84
        R.texte(surf, "SE DÉPLACER", (g, y), style.T_MINI + 1, th.texte_doux, style.CHIFFRES_GRAS)
        y += 24
        for geste, effet in a["gestes"]:
            R.texte(surf, geste, (g, y), style.T_PETIT + 1, th.texte)
            R.texte(surf, effet, (g + 430 - 36, y), style.T_PETIT + 1, th.texte_doux, ancre="topright")
            y += 28
        y += 10
        R.texte(surf, "CE QU'ON PEUT CLIQUER", (g, y), style.T_MINI + 1, th.texte_doux, style.CHIFFRES_GRAS)
        y += 24
        for c in a["clics"]:
            R.disque(surf, th.accent, (g + 4, y + 9), 3.5)
            R.texte(surf, c, (g + 16, y), style.T_PETIT + 1, th.texte)
            y += 28
        y = r.y + 84
        R.texte(surf, "COULEURS ET SYMBOLES", (d, y), style.T_MINI + 1, th.texte_doux, style.CHIFFRES_GRAS)
        y += 24
        for sym, lab in a["couleurs"]:
            dx = self._symbole(surf, sym, d + 14, y + 9)
            R.texte(surf, lab, (d + 34 + dx, y), style.T_PETIT + 1, th.texte)
            y += 28
        R.texte(surf, a["touches"], (r.x + 32, r.bottom - 34), style.T_PETIT, th.texte_doux)

    # mini-visite guidée (3 bulles, première visite)
    def cible_visite(self, cible: str) -> tuple[tuple[float, float], pygame.Rect | None]:
        # Ce que montre la bulle : (point visé, rectangle à entourer ou None).
        if cible == "gare":
            gid = "GARE_ST_LAZARE" if "GARE_ST_LAZARE" in self.carte.pos else next(iter(self.carte.pos))
            x, y = self.carte.pos[gid]
            return (x, y), pygame.Rect(round(x) - 24, round(y) - 24, 48, 48)
        if cible == "aide":
            r = next(w.rect for w in self.widgets if getattr(w, "libelle", "") == "?")
            return r.midbottom, r.inflate(10, 10)
        zone = self.contenu
        return ((zone.x + self.liste_gares.x) / 2, zone.centery), None

    def finir_visite(self) -> None:
        self.visite.passer()
        V.marquer_vue()

    def _evenement_visite(self, e) -> bool:
        # Bulles de la visite au premier plan : « Passer » ou Échap la ferme.
        if self.page != "accueil":    # on a quitté l'accueil (lien, Précédent) : la visite s'arrête
            self.finir_visite()
            return False
        if e.type == pygame.MOUSEMOTION:
            self.souris = e.pos
            return True
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            if getattr(self, "_visite_passer", pygame.Rect(0, 0, 0, 0)).collidepoint(e.pos):
                self.finir_visite()
            elif not self.visite.suivante():
                self.finir_visite()
            return True
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                self.finir_visite()
            elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE, pygame.K_RIGHT):
                if not self.visite.suivante():
                    self.finir_visite()
            return True
        return e.type in (pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL, pygame.FINGERDOWN, pygame.FINGERUP,
                          pygame.FINGERMOTION)

    def _dessiner_visite(self, surf) -> None:
        # Une bulle de la visite : titre, une phrase, « 1 / 3 », Passer et Suivant. La cible est entourée.
        if self.page != "accueil":
            return
        th = self.theme
        cible, titre, texte = self.visite.courante()
        point, anneau = self.cible_visite(cible)
        voile = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        voile.fill((*th.texte[:3], 45))
        surf.blit(voile, (0, 0))
        if anneau is not None:   # la cible, entourée d'un anneau qui respire
            t = pygame.time.get_ticks() / 1000
            gonfle = round(4 + 3 * math.sin(t * 4))
            R.rect_arrondi(surf, None, anneau.inflate(gonfle, gonfle), min(anneau.w, anneau.h) // 2 + 4, 3, th.accent)
        lignes = couper(texte, 50)
        r = pygame.Rect(0, 0, 400, 112 + 20 * len(lignes))
        if cible == "aide":        # sous le bouton « ? », calée à droite
            r.topright = (min(self.W - 16, round(point[0]) + 60), round(point[1]) + 22)
        elif cible == "gare":      # sous la gare (les étiquettes des gares restent visibles)
            r.midtop = (round(point[0]), round(point[1]) + 42)
        else:
            r.center = (round(point[0]), round(point[1]))
        r.clamp_ip(pygame.Rect(16, BARRE + 8, self.W - 32, H - BARRE - 24))
        R.carte(surf, th, r, 16)
        R.texte(surf, titre, (r.x + 24, r.y + 20), 17, th.texte, style.TITRE)
        for k, l in enumerate(lignes):
            R.texte(surf, l, (r.x + 24, r.y + 52 + 20 * k), style.T_PETIT + 1, th.texte_doux)
        bas = r.bottom - 30
        R.texte(surf, f"{self.visite.etape + 1} / {len(V.ETAPES)}", (r.x + 24, bas), style.T_PETIT, th.texte_doux,
                style.CHIFFRES, "midleft")
        dernier = self.visite.etape == len(V.ETAPES) - 1
        lab = "C'est parti" if dernier else "Suivant"
        wl, _ = R.taille_texte(lab, 13, style.TITRE)
        suivant = pygame.Rect(0, 0, wl + 36, 34)
        suivant.midright = (r.right - 20, bas)
        R.rect_arrondi(surf, th.texte, suivant, 17)
        R.texte(surf, lab, suivant.center, 13, th.fond, style.TITRE, "center")
        self._visite_suivant = suivant
        if dernier:
            self._visite_passer = pygame.Rect(0, 0, 0, 0)
        else:
            wp, hp = R.taille_texte("Passer", 13)
            self._visite_passer = pygame.Rect(0, 0, wp + 16, 30)
            self._visite_passer.midright = (suivant.x - 10, bas)
            R.texte(surf, "Passer", self._visite_passer.center, 13,
                    th.texte if self._visite_passer.collidepoint(self.souris) else th.texte_doux, ancre="center")
        if cible == "gare":   # petite pointe de la bulle, vers la gare au-dessus
            x = max(r.x + 24, min(r.right - 24, round(point[0])))
            pts = [(x - 10, r.y + 1), (x, r.y - 11), (x + 10, r.y + 1)]
            R.polygone(surf, th.panneau, pts)

    def _indicateur_preparation(self, surf) -> None:
        # Petit indicateur, en haut du plan, tant que la gare affichée se met en route.
        attente = self.attente_restante() if self.page in ("g_flux", "f_sim") else 0.0
        if attente <= 0:
            self._indicateur = False
            return
        if attente <= .2 and not getattr(self, "_indicateur", False):
            return
        self._indicateur = True
        th = self.theme
        prep = self.preparations[self.gare_active]
        fait = 1 - prep["reste"] / S.MISE_EN_ROUTE
        s = f"Mise en route de la gare… {C.pourcent(fait)}"
        wt, _ = R.taille_texte(s, 13)
        r = pygame.Rect(0, 0, wt + 64, 38)
        r.midtop = (self.vgare.rect.centerx, self.vgare.rect.y + 52)
        R.carte(surf, th, r, 19)
        c = (r.x + 24, r.centery)
        R.cercle(surf, R.melange(th.panneau, th.texte_doux, .35), c, 8, 2.5)
        a0 = (time.perf_counter() * 5) % (2 * math.pi)
        R.arc(surf, th.accent, c, 8, a0, a0 + 1.9, 3)
        R.texte(surf, s, (r.x + 42, r.centery), 13, th.texte, ancre="midleft")

    def _dessiner_sources(self, surf) -> None:
        # Écran « Sources » : d'où viennent les données, sous quelle licence, présentes ou non (repli).
        th = self.theme
        voile = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        voile.fill((*th.fond[:3], 215))
        surf.blit(voile, (0, 0))
        lignes = opendata.sources()
        r = pygame.Rect(0, 0, 860, 150 + 58 * len(lignes))
        r.center = (self.W // 2, H // 2)
        fond = th.panneau
        R.carte(surf, th, r, 18)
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
        R.carte(surf, th, r, 12)
        R.texte(surf, lignes[0], (x + 14, y + 10), 13, th.texte, style.TITRE)
        for k, l in enumerate(lignes[1:]):
            R.texte(surf, l, (x + 14, y + 32 + 18 * k), 12, th.texte_doux, style.CHIFFRES)

    # événements
    def evenement(self, e) -> None:
        if e.type == pygame.QUIT:
            self.en_cours = False
            return
        if self.visite.active and self._evenement_visite(e):
            return
        if self.aide_ouverte:   # aide au premier plan : un clic (n'importe où) ou une touche la ferme
            if (e.type == pygame.MOUSEBUTTONDOWN and e.button == 1) or e.type == pygame.KEYDOWN:
                self.aide_ouverte = False
            if e.type == pygame.MOUSEMOTION:
                self.souris = e.pos
            return
        if e.type == pygame.KEYDOWN and getattr(e, "unicode", "") == "?":
            self._basculer_aide()
            return
        if self.sources_ouvert:  # écran « Sources » au premier plan : un clic ou Échap le ferme
            if (e.type == pygame.MOUSEBUTTONDOWN and e.button == 1) or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                self.sources_ouvert = False
            if e.type == pygame.MOUSEMOTION:
                self.souris = e.pos
            return
        if e.type == pygame.MOUSEMOTION:
            self.souris = e.pos
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:   # légende : faire clignoter ce qu'elle désigne
            sym = next((sy for r, sy in self.items_legende if r.collidepoint(e.pos)), None)
            if sym is not None:
                self.cliquer_legende(sym)
                return
        if WEB and not self.modele_web and self.plein_ecran_auto and e.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN, pygame.FINGERDOWN):
            # navigateur : le plein écran exige un geste de l'utilisateur
            self.plein_ecran_auto = False
            if not (e.type == pygame.KEYDOWN and e.key == pygame.K_f) and not any(
                    w.libelle == "Plein écran" and w.rect.collidepoint(getattr(e, "pos", (-1, -1)))
                    for w in self.widgets if hasattr(w, "libelle")):
                try:
                    doc = __import__("platform").document
                    if not doc.fullscreenElement:
                        doc.documentElement.requestFullscreen()
                except Exception:
                    pass
        if e.type == pygame.KEYDOWN:
            k = e.key
            if k == pygame.K_SPACE and self.simule:
                self._basculer_lecture()
            elif k == pygame.K_ESCAPE and self.page != "accueil":
                self.accueil()
            elif k == pygame.K_f:
                self.basculer_plein_ecran()
            elif k in (pygame.K_0, pygame.K_KP0):
                self.recentrer()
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
        if self.barre_heures and self._evenement_heures(e):
            return
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            if self.timeline and self.bouton_temps and self.bouton_temps.collidepoint(e.pos):
                self._basculer_lecture()
                return
            for r, action in getattr(self, "miettes", []):
                if action and r.collidepoint(e.pos):
                    action()
                    return
            if self.page != "accueil":
                for r, action in getattr(self, "liens_menu", []):
                    if r.collidepoint(e.pos):
                        action()
                        return
            if self.page == "itin":
                for r, crit in getattr(self, "lignes_comparaison", []):
                    if r.collidepoint(e.pos):
                        self._choisir_onglet(crit)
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
            if w.est_visible() and w.evenement(e):
                return
        self.vue_active().evenement(e)

    # boucle
    @property
    def geste_en_cours(self) -> bool:
        # Un geste (glisser, deux doigts, pincement, molette) est en cours sur la vue affichée.
        gestes = getattr(self.vue_active(), "gestes", None)
        return gestes is not None and gestes.geste_actif

    def maj(self, dt: float) -> None:
        vue = self.vue_active()
        gestes = getattr(vue, "gestes", None)
        geste = gestes is not None and gestes.geste_actif
        image = getattr(vue, "image_geste", None)
        if gestes is not None and not (geste and image is not None and image.prete):
            gestes.appliquer()   # une seule mise en page par image
        if geste:   # pendant un geste : simulation et mise en route en pause
            self._maj_hors_vue(dt)
            return
        # pendant l'animation d'un changement de page : simulation et mise en route en pause (un pas coûte
        # 15 à 40 ms, 40 à 70 ms dans le navigateur : il ferait sauter l'animation)
        anime = self.transition is not None
        self.accu += dt * self.pps_effectif if self.lecture and not anime else 0
        n = 0
        # au plus un pas de simulation par image : un pas coûte 15 à 40 ms
        while self.accu >= 1 and n < 1:
            self.accu -= 1
            n += 1
            # carte et itinéraires : l'heure en pause fige l'occupation (sinon « moins encombré » change tout seul)
            if self.page not in ("accueil", "itin") or self.lecture_heures:
                self.macro.avancer()
            if self.simule and self.scenario_page and not self.en_preparation():
                self.scenario_page.avancer()
        self.accu = min(self.accu, 1)
        if self.preparations and not anime:
            self._avancer_preparations()
        if self.clignote is not None:
            self.clignote["t"] += dt
            if self.clignote["t"] >= style.D_CLIGNOTE:
                self.clignote = None
        for w in self.widgets:
            w.maj(dt, self.souris)
        if self.page == "accueil":
            self.carte.maj(dt)
            self._maj_heures(dt, anime)
        elif self.page == "itin":
            self.carte_iti.maj(dt)
            self._maj_heures(dt, anime)
            self.t_recalcul += dt
            if self.t_recalcul > 2:  # le critère « moins encombré » dépend de l'occupation actuelle
                self.t_recalcul = 0
                anim = self.carte_iti.anim_iti
                self.carte_iti.calculer_itineraires()
                self.carte_iti.anim_iti = anim
        elif self.page in ("gare", "g_flux", "f_sim"):
            self.vgare.maj(dt)
            sc = self.scenario_page
            if self.guide and sc:   # « Où suis-je ? » : recalcul à chaque pas, marche en temps simulé
                self._maj_guide()
                if self.lecture:
                    self.guide.avancer(dt * self.pps_effectif * config.DT)
                self._suivre_camera(dt)
            if self.page == "g_flux" and int(self.heure_courante()) != self._h_applique:
                self.appliquer()
            if self.page == "f_sim" and sc and bool(sc.sim.incendie) != self._feu_affiche:
                self.construire()   # avant / après le feu : la colonne de droite change
            if (self.page == "f_sim" and self.lecture and sc and sc.au_present
                    and sc.sim.compteurs.t_fin_evacuation is not None):
                self._basculer_lecture()  # évacuation terminée : la fumée est figée, on s'arrête sur le bilan
        self._maj_hors_vue(dt)

    def _maj_hors_vue(self, dt: float) -> None:
        # Transition de page et message : avancent aussi pendant un geste.
        if self.transition:
            self.transition["t"] += dt / (style.D_TRANSITION if self.transition["zoom"] else .35)
            if self.transition["t"] >= 1:
                self.transition = None
        if self.notif:
            self.notif = (self.notif[0], self.notif[1] - dt)
            if self.notif[1] <= 0:
                self.notif = None

    # taille de la fenêtre, plein écran
    def adapter(self) -> None:
        # Recalcule la largeur logique d'après la fenêtre. Refait la mise en page si elle change.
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
        # PC : plein écran de la fenêtre. Navigateur : plein écran du navigateur (Fullscreen API).
        if WEB:
            if self.modele_web:
                return   # déjà fait par le modèle de page, dans le gestionnaire du clic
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
        # Navigateur : le canevas prend le format de la page (redimensionnement, plein écran).
        win = __import__("platform").window
        self.plein_ecran = bool(win.document.fullscreenElement)
        taille, pixel_pour_pixel = taille_web(win)
        if self.fenetre.get_size() != taille:
            self.fenetre = pygame.display.set_mode(taille)
            self.adapter()
            win.window_resize()  # pygbag recalcule la taille d'affichage du canevas avec le nouveau format
        cle = (int(win.innerWidth), int(win.innerHeight), float(win.devicePixelRatio or 1), taille)
        if pixel_pour_pixel and cle != getattr(self, "_cle_net", None):
            self._cle_net = cle   # après pygbag (100 ms) : le canevas n'est plus agrandi, le texte reste net
            try:
                win.eval(JS_NET + " setTimeout(garesNet, 250); setTimeout(garesNet, 800);")
            except Exception:
                pass
        elif not pixel_pour_pixel and getattr(self, "_cle_net", None):
            self._cle_net = None
            win.window_resize()   # pygbag reprend le placement (canevas agrandi)
        fond = "#%02X%02X%02X" % self.theme.fond   # marges éventuelles : couleur du fond
        if fond != getattr(self, "_fond_publie", None):
            self._fond_publie = fond
            try:
                win.eval(f"document.body.style.backgroundColor = '{fond}';")
            except Exception:
                pass
        if self.modele_web:
            self._publier_bouton(win)

    def cadre_bouton_plein_ecran(self) -> tuple[float, float, float, float] | None:
        # Cadre du bouton « Plein écran » en fractions de la fenêtre (0 à 1), pour le modèle de page web.
        b = next((w for w in self.widgets if getattr(w, "libelle", None) == "Plein écran"), None)
        if b is None:
            return None
        fw, fh = self.fenetre.get_size()
        s, (ox, oy) = self.echelle, self.decalage
        r = b.rect
        return (round((ox + r.left * s) / fw, 4), round((oy + r.top * s) / fh, 4),
                round((ox + r.right * s) / fw, 4), round((oy + r.bottom * s) / fh, 4))

    def _publier_bouton(self, win) -> None:
        cadre = self.cadre_bouton_plein_ecran()
        if cadre != self._cadre_publie:
            self._cadre_publie = cadre
            try:
                win.eval(f"window.garesBouton = {list(cadre) if cadre else 'null'};")
            except Exception:
                pass

    def _vers_logique(self, e):
        # Convertit la position de la souris (fenêtre mise à l'échelle) en coordonnées logiques.
        if not hasattr(e, "pos") or (self.echelle == 1 and self.decalage == (0, 0)):
            return e
        s, (ox, oy) = self.echelle, self.decalage
        d = dict(e.dict)
        d["pos"] = (int((e.pos[0] - ox) / s), int((e.pos[1] - oy) / s))
        if "rel" in d:
            d["rel"] = (int(e.rel[0] / s), int(e.rel[1] / s))
        return pygame.event.Event(e.type, d)

    def page_prete(self) -> bool:
        # Plus rien à préparer pour la page courante (mesure des changements de page).
        return self.page not in ("g_flux", "f_sim") or not self.en_preparation()

    def frame(self) -> None:
        dt = min(self.horloge.tick(config.FPS) / 1000, 1 / 20)
        if self.robot is not None:
            try:
                next(self.robot)
            except StopIteration:
                self.robot = None
        t_debut = time.perf_counter()
        if WEB:
            self._suivre_adresse()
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
        elif net(fw, fh) and fw == self.W:   # pixel pour pixel : texte net, fines marges en haut et en bas
            self.echelle, self.decalage = 1.0, (0, (fh - H) // 2)
            self.fenetre.fill(self.theme.fond)
            self.fenetre.blit(self.ecran, self.decalage)
        else:  # même proportions : pas de déformation
            s = min(fw / self.W, fh / H)
            w, h = round(self.W * s), round(H * s)
            self.echelle, self.decalage = s, ((fw - w) // 2, (fh - h) // 2)
            if (w, h) != (fw, fh):
                self.fenetre.fill(self.theme.fond)
            pygame.transform.smoothscale(self.ecran, (w, h), self.fenetre.subsurface(pygame.Rect(self.decalage, (w, h))))
        pygame.display.flip()
        self.duree_image = time.perf_counter() - t_debut


def demande_mesure() -> bool:
    if os.environ.get("GARES_MESURE"):
        return True
    if WEB:
        try:
            return "mesure" in str(__import__("platform").window.location.hash)
        except Exception:
            return False
    return False


def lancer_mesure(app: "App", t_ouverture: float) -> None:
    # Enchaîne les changements de page et affiche le tableau des temps (console. window.garesMesure).
    from . import mesure
    zoom_seul = mesure_zoom_seule()
    if not zoom_seul:
        mesure.instrumenter()
    resultats: list = []
    gestes: list = []
    lieu = "navigateur" if WEB else "natif"

    def robot():
        if not zoom_seul:
            yield from mesure.robot(app, resultats)
            print(mesure.tableau(resultats, f"{lieu} : ouverture de l'appli {round(1000 * t_ouverture)} ms"))
        yield from mesure.robot_gestes(app, gestes)
        print(mesure.tableau_gestes(gestes, f"{lieu} : temps par image pendant les gestes (zoom puis glisser)"))
        if WEB:
            import json as _json
            donnees = _json.dumps({"ouverture_ms": round(1000 * t_ouverture), "etapes": resultats, "gestes": gestes})
            __import__("platform").window.eval("window.garesMesure = " + _json.dumps(donnees) + ";")
        elif os.environ.get("GARES_MESURE_FIN"):
            app.en_cours = False
    app.robot = robot()


def mesure_zoom_seule() -> bool:
    # « #mesure-zoom » ou python main.py --mesure-zoom : seulement la fluidité des gestes, sans instrumenter.
    if os.environ.get("GARES_MESURE") == "zoom":
        return True
    if WEB:
        try:
            return "mesure-zoom" in str(__import__("platform").window.location.hash)
        except Exception:
            return False
    return False


def modele_web() -> bool:
    # Navigateur : la page vient-elle de notre modèle (web/modele_pygbag.tmpl) ?
    try:
        v = __import__("platform").window.garesModele
        return v is True or str(v).lower() == "true"
    except Exception:
        return False


def taille_fenetre() -> tuple[int, int]:
    # Fenêtre de départ : au format de l'écran, la plus grande qui tient (avec une marge).
    try:
        dw, dh = pygame.display.get_desktop_sizes()[0]
    except Exception:
        return W, H
    return int(dw * .92), int(dh * .86)


def signaler_chargement(cle: str, valeur) -> None:
    # Navigateur : informe l'écran de chargement de la page (web/modele_pygbag.tmpl) : garesEtape, garesPret, garesErreur.
    if not WEB:
        return
    try:
        import json as _json
        __import__("platform").window.eval(f"window.{cle} = {_json.dumps(valeur)};")
    except Exception:
        pass


async def principal() -> None:
    try:
        await _principal()
    except Exception as e:   # le site ne reste pas noir
        signaler_chargement("garesErreur", f"{type(e).__name__} : {e}")
        raise


async def _principal() -> None:
    signaler_chargement("garesEtape", "appli")
    pygame.init()
    if WEB:  # navigateur : le canevas prend le format de la page (suivre_navigateur)
        win = __import__("platform").window
        fenetre = pygame.display.set_mode(taille_web(win)[0])
    elif os.environ.get("GARES_FENETRE"):   # python main.py --fenetre : dans une fenêtre
        fenetre = pygame.display.set_mode(taille_fenetre(), pygame.RESIZABLE)
    else:   # PC : plein écran dès le démarrage
        fenetre = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    t0 = time.perf_counter()
    app = App(fenetre)
    app.progressif = True   # la page s'affiche tout de suite
    t_ouverture = time.perf_counter() - t0
    if not WEB and not os.environ.get("GARES_FENETRE"):
        app.plein_ecran, app.taille_fenetree = True, taille_fenetre()
    if demande_mesure():   # diagnostic : python main.py --mesure
        lancer_mesure(app, t_ouverture)
    else:
        app.installer_adresse()   # navigateur : lien direct (#nord/flux…), Précédent / Suivant
        if app.page == "accueil" and not V.deja_vue():   # toute première visite : 3 bulles, passables
            app.visite.commencer()
    app.frame()
    signaler_chargement("garesPret", True)   # première image dessinée : l'écran de chargement s'efface
    while app.en_cours:
        app.frame()
        await asyncio.sleep(0)
    pygame.quit()


def lancer() -> None:
    asyncio.run(principal())


# captures d'écran (README, rapport) : une capture par page, puis le plan de chaque gare
def capturer(dossier: str = "docs/captures") -> list[Path]:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    app = App(pygame.display.set_mode((1600, H)))  # captures au format 16:9
    out = Path(dossier)
    out.mkdir(parents=True, exist_ok=True)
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
    snap("1_accueil")
    app.carte.survol = None
    app.souris = (0, 0)
    app.ouvrir_gare("GARE_ST_LAZARE", app.carte.pos["GARE_ST_LAZARE"])
    anim(40)
    snap("2_gare")
    app.aller("g_flux")
    anim(40)
    snap("3_flux")
    # Incendie : deux foyers allumés au clic (sujet 3.1), puis Lecture
    app.aller("f_sim")
    anim(20)
    app._choisir_outil("feu")
    app.vgare.activer("LAZ_M1")
    app.vgare.activer("LAZ_Q5")
    app._basculer_lecture()
    for _ in range(60):
        app.maj(1 / 30)
    app.notif = None
    anim(5)
    snap("4_incendie")
    app.aller("itin")
    app._choisir_depart(DEPART_DEFAUT[app.gare_active])
    app._choisir_onglet(ONGLETS_ITINERAIRE[0][0])
    anim(40)
    snap("5_itineraires")
    # vue Étages (Montparnasse, 5 niveaux), page Flux
    app.ouvrir_gare("GARE_MONTPARNASSE", app.carte.pos["GARE_MONTPARNASSE"])
    app.aller("g_flux")
    app._regler_etages(True)
    anim(60)
    snap("6_etages")
    app._regler_etages(False)
    # « Où suis-je ? » : itinéraire vers la sortie modifié par la fumée
    app.ouvrir_gare("GARE_ST_LAZARE", app.carte.pos["GARE_ST_LAZARE"])
    app.aller("f_sim")
    anim(10)
    app.poser_epingle("LAZ_G2")
    app.lancer_scenario("commerce")
    while not app.guide.historique:
        app.maj(1 / 30)
    anim(10)
    snap("7_ou_suis_je")
    app.retirer_epingle()
    # un plan par gare (thème jour)
    for gid in ("GARE_NORD", "GARE_EST", "GARE_ST_LAZARE", "GARE_LYON", "GARE_MONTPARNASSE"):
        app.ouvrir_gare(gid, app.carte.pos[gid])
        anim(50)
        snap(f"plan_{gid[5:].lower()}")
    return fichiers


# planches : chaque page dans les deux thèmes, assemblées en deux images (rapport, soutenance)
PLANCHE = ["1_accueil", "2_plan", "3_flux", "4_incendie_avant", "5_incendie_bilan",
           "6_itineraire_court", "6_itineraire_fluide", "6_itineraire_pmr"]


def capturer_planches(dossier: str = "docs/captures", gare: str = "GARE_ST_LAZARE") -> list[Path]:
    # planche.png : toutes les pages sur une seule image.
    import tempfile
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    Path(dossier).mkdir(parents=True, exist_ok=True)
    tmp = tempfile.TemporaryDirectory()
    out = Path(tmp.name)
    fichiers: list[Path] = []
    for theme in ("jour",):
        app = App(pygame.display.set_mode((1600, H)))

        def anim(n=40):
            for _ in range(n):
                app.maj(1 / 30)
                app.dessiner()

        def snap(nom):
            anim(1)
            f = out / f"{nom}_{theme}.png"
            pygame.image.save(app.ecran, str(f))

        anim(60)
        snap("1_accueil")
        app.ouvrir_gare(gare, app.carte.pos[gare])
        anim(50)
        snap("2_plan")
        app.aller("g_flux")
        anim(120)
        g = app.vgare.sc.g
        v = max((x for x, n in g.noeuds.items() if n.type == "carrefour"), key=lambda x: g.noeuds[x].occupation)
        app.vgare.survol, app.souris = v, tuple(map(int, app.vgare.pos[v]))   # infobulle d'une zone
        anim(2)
        snap("3_flux")
        app.vgare.survol, app.souris = None, (0, 0)
        app.aller("f_sim")
        anim(30)
        snap("4_incendie_avant")
        app.lancer_scenario("hall")
        app.pas_par_seconde = 30
        for _ in range(4000):   # jusqu'au bilan : fin de l'évacuation
            app.maj(1 / 20)
            if app.scenario_page.sim.compteurs.t_fin_evacuation is not None:
                break
        anim(5)
        snap("5_incendie_bilan")
        app.pas_par_seconde = config.PAS_PAR_SECONDE
        app.aller("itin")
        app._choisir_depart(DEPART_DEFAUT[app.gare_active])
        for crit, _, _ in ONGLETS_ITINERAIRE:
            app._choisir_onglet(crit)
            anim(50)
            snap(f"6_itineraire_{crit}")
    for theme in ("jour",):
        planche = pygame.Surface((3200, 900))
        for k, nom in enumerate(PLANCHE):
            img = pygame.image.load(str(out / f"{nom}_{theme}.png"))
            planche.blit(pygame.transform.smoothscale(img, (800, 450)), ((k % 4) * 800, (k // 4) * 450))
        f = Path(dossier) / "planche.png"
        pygame.image.save(planche, str(f))
        fichiers.append(f)
    tmp.cleanup()
    return fichiers
