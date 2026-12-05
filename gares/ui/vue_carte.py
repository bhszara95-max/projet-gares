"""Vue « Carte » : Paris, les 5 gares (macro-nœuds), leurs sources et les connexions."""
from __future__ import annotations

import json
import math

import pygame

from .. import conventions as C
from .. import fond as F
from .. import opendata, style
from ..core import chemins
from ..core.graphe import DATA
from . import rendu as R
from .camera import Camera, Gestes
from .fond_cache import FondCache, ImageGeste
from .particules import Particules

# placement des 4 sources en couronne autour de chaque gare (angles écran, degrés) — évite les chevauchements
# Nord et Est sont très proches : pictos de Nord vers le haut / la droite, ceux d'Est vers le bas
ANGLES = {"GARE_NORD": (250, 280, 310, 340), "GARE_EST": (60, 95, 130, 165),
          "GARE_ST_LAZARE": (60, 100, 140, 180), "GARE_LYON": (-110, -70, -30, 10),
          "GARE_MONTPARNASSE": (120, 160, 200, 240)}
ORDRE_SOURCES = ("parking", "quartier", "gare_RER", "gare_routiere")
ETIQUETTE = {"GARE_NORD": (-1, -1),"GARE_EST": (1, 0), "GARE_ST_LAZARE": (-1, 0), "GARE_LYON": (1, 1),
             "GARE_MONTPARNASSE": (1, 1)}
NUMEROS = {"Louvre": 1, "Bourse": 2, "Temple": 3, "Hôtel-de-Ville": 4, "Panthéon": 5, "Luxembourg": 6,
           "Palais-Bourbon": 7, "Élysée": 8, "Opéra": 9, "Enclos-St-Laurent": 10, "Popincourt": 11, "Reuilly": 12,
           "Gobelins": 13, "Observatoire": 14, "Vaugirard": 15, "Passy": 16, "Batignolles-Monceau": 17,
           "Butte-Montmartre": 18, "Buttes-Chaumont": 19, "Ménilmontant": 20}
COULEURS_CRITERES = {c: t[0] for c, t in style.TRAITS_ITINERAIRE.items()}  # bleu foncé, bleu clair, violet
RAYON_COURONNE = 50
DECALAGE_BADGE_MARCHE = 96  # px : la pastille « à pied » est posée à côté du trait, pas dessus
MENTION_OSM = "© contributeurs OpenStreetMap"


def charger_seine(data=DATA) -> tuple[dict, bool]:
    """Tracé de la Seine pour la carte et un booléen « vient d'OSM ».

    Lit gares/data/osm/seine_carte.json (produit par scripts/extraire_osm.py) s'il existe,
    sinon le tracé fait à la main gares/data/carte/seine.json (repli). Même format :
    {"seine": [[lon, lat], ...], "iles": [[[lon, lat], ...], ...]}. Aucun appel réseau.
    """
    osm = data / "osm" / "seine_carte.json"
    try:
        seine = json.loads(osm.read_text("utf-8"))
        if len(seine.get("seine", [])) >= 2:
            return seine, True
    except (OSError, ValueError):
        pass
    return json.loads((data / "carte" / "seine.json").read_text("utf-8")), False


class VueCarte:
    def __init__(self, app) -> None:
        self.app = app
        self.arr = json.loads((DATA / "carte" / "arrondissements.geojson").read_text("utf-8"))
        self.seine, self.seine_osm = charger_seine()
        macro = json.loads((DATA / "gares_paris.json").read_text("utf-8"))
        # mention ODbL dès qu'une donnée affichée vient d'OSM (Seine ou positions / distances)
        self.mention_osm = self.seine_osm or "licence_geo" in macro
        self.cache_fond = FondCache()   # fond rendu une fois, seulement déplacé pendant un geste
        self.particules = Particules()
        self.t = 0.0
        self.survol: str | int | None = None
        self.depart: str | None = None
        self.arrivee: str | None = None
        self.itineraires: dict[str, tuple[list[str], float]] = {}
        self.anim_iti = 0.0
        self.anciens: dict[str, list[tuple[float, float]]] = {}   # tracé précédent, en fondu (changement de départ)
        self.traces: dict[str, list[tuple[float, float]]] = {}    # tracé affiché
        self.mode = "accueil"  # accueil | itineraire | zone
        self.criteres_affiches: list[str] | None = None
        self.camera = Camera()      # zoom + décalage (molette, glisser, double-clic, boutons)
        self.gestes = Gestes(self)
        self.image_geste = ImageGeste()   # pendant un geste : l'image de la carte, seulement déplacée

    # -- géométrie ------------------------------------------------------------------
    def camera_changee(self) -> None:
        """Zoom ou déplacement : positions et fond recalculés ; pictos et textes gardent leur taille."""
        self.preparer(self.rect)

    def preparer(self, rect: pygame.Rect) -> None:
        self.rect = rect
        self.camera.cadrer(rect.x, rect.y, rect.w, rect.h)
        xs = [c[0] for f in self.arr["features"] for p in f["geometry"]["coordinates"] for r in p for c in r]
        ys = [c[1] for f in self.arr["features"] for p in f["geometry"]["coordinates"] for r in p for c in r]
        self.lon0, self.lat0 = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        k = math.cos(math.radians(self.lat0))
        w, h = (max(xs) - min(xs)) * k, max(ys) - min(ys)
        self.k = k
        g = self.app.macro.g
        # cadrage sur les gares (Paris déborde de l'écran : effet « zoom » sur la zone utile)
        gx = [n.x for n in g.noeuds.values() if n.type == "gare"]
        gy = [n.y for n in g.noeuds.values() if n.type == "gare"]
        self.lon0, self.lat0 = (min(gx) + max(gx)) / 2, (min(gy) + max(gy)) / 2
        self.echelle = min((rect.w - 380) / ((max(gx) - min(gx)) * k), (rect.h - 230) / (max(gy) - min(gy)))
        self.cx, self.cy = rect.centerx, rect.centery + 10
        self.pos: dict[str, tuple[float, float]] = {}
        for v, n in g.noeuds.items():
            if n.type == "gare":
                self.pos[v] = self.proj(n.x, n.y)
        for v, n in g.noeuds.items():
            if n.type == "source":
                gare = n.extra["gare"]
                ang = math.radians(ANGLES[gare][ORDRE_SOURCES.index(n.extra["type_source"])])
                gx, gy = self.pos[gare]
                self.pos[v] = (gx + RAYON_COURONNE * math.cos(ang), gy + RAYON_COURONNE * math.sin(ang))
        self.geo: list[list[tuple[float, float]]] = []
        for i, a in enumerate(g.aretes):
            p0, p2 = self.pos[a.source], self.pos[a.cible]
            reel = None
            if g.noeuds[a.source].type == "gare" and g.noeuds[a.cible].type == "gare":
                reel = opendata.trace(a.extra.get("ligne", ""), a.source, a.cible)  # tracé GTFS IDFM, s'il existe
            if reel:
                pts = [self.proj(x, y) for x, y in reel]
                pts[0], pts[-1] = p0, p2  # raccordé exactement aux pictos des gares
            elif g.noeuds[a.source].type == "gare" and g.noeuds[a.cible].type == "gare":
                dx, dy = p2[0] - p0[0], p2[1] - p0[1]
                L = math.hypot(dx, dy)
                signe = 1 if (i % 2) else -1
                ctrl = ((p0[0] + p2[0]) / 2 - dy / L * L * .14 * signe, (p0[1] + p2[1]) / 2 + dx / L * L * .14 * signe)
                pts = R.bezier(p0, ctrl, p2, 28)
            else:
                pts = [p0, p2]
            self.geo.append(pts)
        self.traces, self.anciens = {}, {}

    def proj(self, lon: float, lat: float) -> tuple[float, float]:
        """Longitude / latitude -> écran, à travers la caméra."""
        return self.camera.vers_ecran((self.cx + (lon - self.lon0) * self.k * self.echelle,
                                       self.cy - (lat - self.lat0) * self.echelle))

    def geometrie(self, i: int, sens: int):
        pts = self.geo[i]
        return pts if sens == 0 else pts[::-1]

    # -- fond (arrondissements, Seine), mis en cache ----------------------------------------
    def _fond(self, th) -> pygame.Surface:
        """Rendu complet du fond pour la caméra actuelle (mis en cache par FondCache)."""
        s = pygame.Surface(self.rect.size)
        ox, oy = self.rect.topleft
        # dégradé radial du fond
        s.fill(th.fond)
        if th.sombre:
            R.lueur(s, th.fond_2, (self.cx - ox, self.cy - oy), max(self.rect.size) * .75, 1.0, additif=True)
        polys = []
        for f in self.arr["features"]:
            nom = f["properties"]["nom"]
            for poly in f["geometry"]["coordinates"]:
                pts = [(x - ox, y - oy) for x, y in (self.proj(*c) for c in poly[0])]
                polys.append((nom, pts))
        for nom, pts in polys:
            fill = th.arrondissement if NUMEROS.get(nom, 0) % 2 else th.arrondissement_2
            R.polygone(s, fill, pts)
        self._fond_reel(s, th, ox, oy)
        # Seine
        seine = [(x - ox, y - oy) for x, y in (self.proj(*c) for c in self.seine["seine"])]
        if th.sombre:
            for p in seine[::1]:
                R.lueur(s, th.seine, p, 26, .22)
            R.polyligne(s, R.melange(th.seine, th.fond, .45), seine, 9)
            R.polyligne(s, th.seine_bord, seine, 2.2)
        else:
            R.polyligne(s, th.seine_bord, seine, 16)
            R.polyligne(s, th.seine, seine, 9)
        for ile in self.seine["iles"]:
            pts = [(x - ox, y - oy) for x, y in (self.proj(*c) for c in ile)]
            R.polygone(s, th.arrondissement, pts, th.epaisseur_limite, th.limite_arrondissement)
        for nom, pts in polys:
            R.polygone(s, None, pts, th.epaisseur_limite, th.limite_arrondissement)   # fines et claires
        if th.sombre:  # vignette
            v = pygame.Surface(self.rect.size, pygame.SRCALPHA)
            for k in range(14):
                pygame.draw.rect(v, (0, 0, 0, 10), v.get_rect().inflate(-k * 28, -k * 28), 28)
            s.blit(v, (0, 0))
        return s

    def _fond_reel(self, s, th, ox: int, oy: int) -> None:
        """Fond OSM discret (couche visuelle) : parcs, rues principales, rues secondaires au zoom (× 2 et plus),
        voies ferrées qui arrivent dans les gares. Rien si carte_fond.json manque (repli)."""
        d = F.carte()
        if d is None:
            return
        larg, haut = s.get_size()

        def pts(ligne):
            return [(x - ox, y - oy) for x, y in (self.proj(lon, lat) for lon, lat in ligne)]

        def visible(p):
            xs, ys = [x for x, _ in p], [y for _, y in p]
            return max(xs) >= 0 and min(xs) <= larg and max(ys) >= 0 and min(ys) <= haut
        for poly in d.get("parcs", []):
            p = pts(poly)
            if len(p) > 2 and visible(p):
                R.polygone(s, th.parc, p)
        couches = [("rues", th.rue, 2)] + ([("rues_locales", th.rue, 1)] if self.camera.z >= 2 else [])
        for cle, coul, ep in couches:
            for ligne in d.get(cle, []):
                p = pts(ligne)
                if len(p) > 1 and visible(p):
                    pygame.draw.aalines(s, coul, False, p)
                    if ep > 1:
                        pygame.draw.aalines(s, coul, False, [(x + .7, y + .7) for x, y in p])
        for ligne in d.get("rail", []):
            p = pts(ligne)
            if len(p) > 1 and visible(p):
                pygame.draw.aalines(s, th.voie_ferree, False, p)

    # -- mise à jour ----------------------------------------------------------------------
    def maj(self, dt: float) -> None:
        self.t += dt
        self.anim_iti = min(1.0, self.anim_iti + dt / style.D_ITINERAIRE)
        sim = self.app.macro.sim
        debits = {}
        pps = self.app.pas_par_seconde if self.app.lecture else 0
        for i, a in enumerate(self.app.macro.g.aretes):
            for sens, cle in ((0, "flux_av"), (1, "flux_ar")):
                debits[(i, sens)] = a.extra.get(cle, 0.0) * pps / 6.0  # 1 point ≈ 6 personnes
        self.particules.maj(dt, debits, 1.0 if self.app.lecture else 0.0)

    # -- dessin ------------------------------------------------------------------------------
    def aretes_chemin(self) -> set[int]:
        """Indices des connexions du (des) chemin(s) affiché(s)."""
        g = self.app.macro.g
        res = set()
        for crit, (chemin, _) in self.itineraires.items():
            if self.criteres_affiches is None or crit in self.criteres_affiches:
                for u, v in zip(chemin, chemin[1:]):
                    res |= {j for j, a in enumerate(g.aretes) if {a.source, a.cible} == {u, v}}
        return res

    def gares_etiquetees(self) -> set[str]:
        """Itinéraire : les gares de départ et d'arrivée gardent leur grande étiquette (les gares traversées
        ont leur nom en petit, voir dessiner)."""
        g = self.app.macro.g
        res = {self.arrivee} if self.arrivee else set()
        if self.depart:
            n = g.noeuds[self.depart]
            res.add(self.depart if n.type == "gare" else n.extra["gare"])
        return res

    def dessiner(self, surf: pygame.Surface) -> None:
        """Pendant un geste : l'image rendue au début du geste, déplacée / mise à l'échelle (ImageGeste) ;
        sinon le rendu complet."""
        th = self.app.theme
        cle = (th.nom, self.mode, tuple(self.rect))
        if self.image_geste.coller(surf, self, cle, th.fond):
            return
        self._dessiner_complet(surf)
        self.image_geste.capturer(surf, self, cle)

    def _dessiner_complet(self, surf: pygame.Surface) -> None:
        if self.mode == "itineraire":
            self._dessiner_itineraire(surf)
            return
        th, app = self.app.theme, self.app
        g = app.macro.g
        clip = surf.get_clip()
        surf.set_clip(self.rect)
        self.cache_fond.dessiner(surf, self.rect, (th.nom, tuple(self.rect)), self.camera, lambda: self._fond(th),
                                 self.gestes.geste_actif, th.fond)
        couche = surf if not th.lueur else surf
        # arêtes (celles des sources seulement si leurs sources sont visibles)
        gare_vue = self._gare_survolee()
        for i, a in enumerate(g.aretes):
            pts = self.geo[i]
            inter = g.noeuds[a.source].type == "gare" and g.noeuds[a.cible].type == "gare"
            if not inter and self.mode == "accueil" and g.noeuds[a.source].extra.get("gare") != gare_vue:
                continue
            ep = 2.5 + 7 * a.capacite_max / 900 if inter else 3
            c = app.couleur_taux(a.taux)
            base = R.melange(th.fond, th.texte, .12) if th.sombre else R.melange(th.fond, th.texte, .55)
            if not a.pmr and inter:
                for p, q in zip(pts, pts[1:]):
                    R.pointilles(couche, base, p, q, ep, 9, 6)
            else:
                R.polyligne(couche, base, pts, ep)
            if not a.pmr and inter:
                for p, q in zip(pts, pts[1:]):
                    R.pointilles(couche, c, p, q, max(1.6, ep * .35), 9, 6)
            else:
                R.polyligne(couche, c, pts, max(1.6, ep * .35))
            if self.survol == i:
                R.polyligne(couche, th.texte, pts, ep + 3)
        visibles = {i for i, a in enumerate(g.aretes) if self.mode != "accueil" or g.noeuds[a.cible].type == "gare"
                    and (g.noeuds[a.source].type == "gare" or g.noeuds[a.source].extra.get("gare") == gare_vue)}
        sauv = self.particules.liste
        self.particules.liste = {k: v for k, v in sauv.items() if k[0] in visibles}
        self.particules.dessiner(surf, self.geometrie, lambda i: app.couleur_taux(g.aretes[i].taux),
                                 2.0, th.lueur, th)
        self.particules.liste = sauv
        self._itineraires(surf)
        # badges des lignes inter-gares
        for i, a in enumerate(g.aretes):
            if a.extra.get("ligne"):
                p, _ = R.point_sur(self.geo[i], .5)
                if a.type_passage == "marche":  # trait court (Nord–Est) : pastille sur le côté, reliée au trait
                    q = _cote(self.geo[i], p, DECALAGE_BADGE_MARCHE)
                    R.pointilles(surf, th.texte_doux, p, q, 1.5, 3, 3)
                    R.disque(surf, th.texte_doux, p, 2.5)
                    p = q
                self._badge(surf, a, p)
        # sources : visibles autour de la gare survolée (accueil) ou partout (itinéraires)
        gare_vue = self._gare_survolee()
        for v, n in g.noeuds.items():
            if n.type == "source" and (self.mode != "accueil" or n.extra["gare"] == gare_vue):
                p = self.pos[v]
                if self.survol == v or v in (self.depart, self.arrivee):
                    R.cercle(surf, self._couleur_chemin() if v in (self.depart, self.arrivee) else th.texte, p, 17, 2.5)
                R.picto(surf, n.extra["type_source"], p, 22, th)
        # gares
        for v, n in g.noeuds.items():
            if n.type == "gare":
                self._gare(surf, v, n)
        if self.mention_osm:  # licence ODbL : visible sur l'accueil et les itinéraires, sur un fond semi-transparent
            R.etiquette(surf, MENTION_OSM, (self.rect.right - 12, self.rect.bottom - 8), 11, th.texte_doux,
                        th.fond, style.TEXTE, "bottomright", alpha=235)
        surf.set_clip(clip)

    def _dessiner_itineraire(self, surf: pygame.Surface) -> None:
        """Pages Chemin : seul le chemin de la page ressort ; tout le reste est pâle, fin et sans détail."""
        th, app = self.app.theme, self.app
        g = app.macro.g
        clip = surf.get_clip()
        surf.set_clip(self.rect)
        self.cache_fond.dessiner(surf, self.rect, (th.nom, tuple(self.rect)), self.camera, lambda: self._fond(th),
                                 self.gestes.geste_actif, th.fond)
        pale = R.melange(th.arrondissement, th.texte, .2 if th.sombre else .3)
        chemin = self.aretes_chemin()
        for i, pts in enumerate(self.geo):  # toutes les connexions : trait très pâle et fin
            if i not in chemin:
                R.polyligne(surf, pale, pts, 1.5)
        # particules seulement sur le chemin
        sauv = self.particules.liste
        self.particules.liste = {k: v for k, v in sauv.items() if k[0] in chemin}
        self.particules.dessiner(surf, self.geometrie, lambda i: app.couleur_taux(g.aretes[i].taux), 2.0, th.lueur, th)
        self.particules.liste = sauv
        self._itineraires(surf)
        for i in sorted(chemin):  # pastilles des lignes empruntées
            a = g.aretes[i]
            if a.extra.get("ligne"):
                p, _ = R.point_sur(self.geo[i], .5)
                if a.type_passage == "marche":
                    q = _cote(self.geo[i], p, DECALAGE_BADGE_MARCHE)
                    R.pointilles(surf, th.texte_doux, p, q, 1.5, 3, 3)
                    p = q
                self._badge(surf, a, p)
        # sources : le départ en grand, les autres en petits points (picto au survol)
        for v, n in g.noeuds.items():
            if n.type != "source":
                continue
            p = self.pos[v]
            if v == self.depart:
                R.cercle(surf, self._couleur_chemin(), p, 22, 3)
                R.picto(surf, n.extra["type_source"], p, 30, th)
            elif self.survol == v:
                R.picto(surf, n.extra["type_source"], p, 22, th)
            else:
                R.disque(surf, pale, p, 4)
        # gares : départ et arrivée avec étiquette, les autres en petits points pâles
        etiquetees = self.gares_etiquetees()
        sur_chemin = {x for i in chemin for x in (g.aretes[i].source, g.aretes[i].cible)}
        coul_chemin = COULEURS_CRITERES[(self.criteres_affiches or ["court"])[0]]
        coul_chemin = getattr(th, coul_chemin) if isinstance(coul_chemin, str) else coul_chemin
        for v, n in g.noeuds.items():
            if n.type != "gare":
                continue
            if v in etiquetees:
                self._gare(surf, v, n)
            else:  # gare traversée : point à la couleur du chemin ; autre gare : petit point pâle
                p = self.pos[v]
                if v in sur_chemin:   # gare traversée : son nom aussi, en plus petit
                    R.disque(surf, th.fond if th.sombre else (255, 255, 255), p, 8)
                    R.cercle(surf, coul_chemin, p, 8, 3)
                    sx, sy = ETIQUETTE[v]
                    R.etiquette(surf, C.nom_gare(v), (p[0] + (14 if sx > 0 else -14), p[1] + sy * 14), 12, th.texte,
                                th.fond, style.TITRE, "midleft" if sx > 0 else "midright", alpha=225)
                else:
                    R.disque(surf, pale, p, 7 if self.survol != v else 9)
                if self.survol == v:
                    R.cercle(surf, th.texte, p, 13, 2)
        if self.mention_osm:
            R.etiquette(surf, MENTION_OSM, (self.rect.right - 12, self.rect.bottom - 8), 11, th.texte_doux,
                        th.fond, style.TEXTE, "bottomright", alpha=235)
        surf.set_clip(clip)

    def _couleur_chemin(self):
        """Bleu « itinéraire », ou violet « accessible » sur la page PMR."""
        c = COULEURS_CRITERES[(self.criteres_affiches or ["court"])[0]]
        return getattr(self.app.theme, c) if isinstance(c, str) else c

    def _gare_survolee(self) -> str | None:
        g = self.app.macro.g
        if isinstance(self.survol, str):
            n = g.noeuds[self.survol]
            return self.survol if n.type == "gare" else n.extra["gare"]
        return None

    def _badge(self, surf, a, p) -> None:
        th = self.app.theme
        lab = a.extra["ligne"].replace("Métro ", "M").replace("RER ", "RER ").replace("Bus ", "Bus ")
        lab = "à pied" if a.type_passage == "marche" else lab
        w, h = R.taille_texte(lab, 11, style.CHIFFRES_GRAS)
        r = pygame.Rect(0, 0, w + 14, h + 6)
        r.center = (round(p[0]), round(p[1]))
        # pastille neutre : la couleur ne porte pas de sens ici (une couleur = un sens, docs/rapport/CONVENTIONS.md)
        if a.type_passage == "marche":
            R.rect_arrondi(surf, th.fond, r, 9, 1, th.texte_doux)
            R.texte(surf, lab, r.center, 11, th.texte_doux, style.CHIFFRES_GRAS, "center")
        else:
            R.rect_arrondi(surf, th.texte, r, 9)
            R.texte(surf, lab, r.center, 11, th.fond, style.CHIFFRES_GRAS, "center")

    def _gare(self, surf, v, n) -> None:
        th, app = self.app.theme, self.app
        p = self.pos[v]
        tau = n.taux
        c = app.couleur_taux(tau)
        pulse = .5 + .5 * math.sin(self.t * (2 + 4 * tau) + hash(v) % 7)
        if th.lueur:
            R.lueur(surf, th.accent, p, 46 + 10 * pulse, .45)
            R.lueur(surf, c, p, 30, .5 + .3 * pulse)
        else:
            R.disque(surf, R.melange(th.accent, th.fond, .55), p, 30 + 3 * pulse)
        R.disque(surf, th.fond if th.sombre else (255, 255, 255), p, 24)
        R.arc(surf, R.melange(th.fond, th.texte, .18), p, 21, 0, 2 * math.pi, 5)
        R.arc(surf, c, p, 21, -math.pi / 2, -math.pi / 2 + 2 * math.pi * max(.02, min(1, tau)), 5)
        R.disque(surf, th.accent, p, 12)
        if not th.sombre:
            R.cercle(surf, th.arrondissement_bord, p, 12, 3)
            R.cercle(surf, th.arrondissement_bord, p, 24, 3)
        if v in (self.depart, self.arrivee):
            R.cercle(surf, self._couleur_chemin(), p, 29, 3)
        elif self.survol == v or (self.mode == "zone" and v == app.gare_active):
            R.cercle(surf, th.texte, p, 29, 3)
        # étiquette (pages Chemin : seulement le nom, l'occupation n'est pas le sujet)
        sx, sy = ETIQUETTE[v]
        nom = C.nom_gare(v).upper()
        avec_occupation = self.mode != "itineraire"
        w1, h1 = R.taille_texte(nom, 15, style.TITRE)
        info = f"{C.pourcent(tau)} · {C.nombre(n.occupation)} voyageurs"
        w2 = R.taille_texte(info, 11, style.CHIFFRES)[0] if avec_occupation else 0
        w = max(w1, w2) + (22 if avec_occupation else 24)
        r = pygame.Rect(0, 0, w, 46 if avec_occupation else 30)
        ox = 36 + w / 2 if sx > 0 else -(36 + w / 2)
        r.center = (round(p[0] + ox), round(p[1] + sy * 40))
        fond = th.panneau if th.sombre else (255, 255, 255)
        R.rect_arrondi(surf, fond, r, 10, 2 if not th.sombre else 1, th.panneau_bord if th.sombre else th.texte)
        if not avec_occupation:
            R.texte(surf, nom, r.center, 15, th.texte, style.TITRE, "center")
            return
        bande = pygame.Rect(r.x, r.y, 5, r.h)
        R.rect_arrondi(surf, c, bande.inflate(0, -14).move(6, 0), 2)
        R.texte(surf, nom, (r.x + 16, r.y + 6), 15, th.texte, style.TITRE)
        R.texte(surf, info, (r.x + 16, r.y + 27), 11, th.texte_doux, style.CHIFFRES)

    def _itineraires(self, surf) -> None:
        if not self.itineraires:
            return
        th = self.app.theme
        g = self.app.macro.g
        affiches = [(c, v) for c, v in self.itineraires.items() if self.criteres_affiches is None or c in self.criteres_affiches]
        e = R.ease_out(self.anim_iti)
        if e < 1:  # changement de départ : l'ancien tracé s'efface pendant que le nouveau se dessine
            for crit, pts in self.anciens.items():
                if (self.criteres_affiches is None or crit in self.criteres_affiches) and len(pts) > 1:
                    coul = COULEURS_CRITERES[crit]
                    coul = getattr(th, coul) if isinstance(coul, str) else coul
                    R.polyligne(surf, R.melange(coul, th.arrondissement, e), pts, 4)
        for k, (crit, (chemin, cout)) in enumerate(affiches):
            if not chemin:
                continue
            coul = COULEURS_CRITERES[crit]
            coul = getattr(th, coul) if isinstance(coul, str) else coul
            decal = (k - 1) * 7 if len(affiches) > 1 else 0
            pts_tot = []
            for u, v in zip(chemin, chemin[1:]):
                i = next(j for j, a in enumerate(g.aretes) if {a.source, a.cible} == {u, v})
                pts = self.geo[i] if g.aretes[i].source == u else self.geo[i][::-1]
                pts_tot += _decaler(pts, decal)
            self.traces[crit] = pts_tot
            n = max(2, int(len(pts_tot) * e))
            tracer_itineraire(surf, th, crit, pts_tot[:n],
                              [self.pos[x] for x in chemin[:max(1, round(len(chemin) * e))]])
            liseré = R.melange(th.fond, th.texte, .85) if th.sombre else (255, 255, 255)
            for s in [(self.t * .25 + j / 6) % 1 for j in range(6)]:
                p, ang = R.point_sur(pts_tot[:n], s)
                R.chevron(surf, coul if crit == "pmr" else liseré, p, ang, 4, 2)

    # -- interactions ----------------------------------------------------------------------------
    def element_sous(self, pos) -> str | int | None:
        g = self.app.macro.g
        visible = self._gare_survolee()
        for v, p in self.pos.items():
            n = g.noeuds[v]
            if n.type == "source" and self.mode == "accueil" and n.extra["gare"] != visible:
                continue
            if math.dist(p, pos) < (26 if n.type == "gare" else 13):
                return v
        if self.mode == "itineraire":  # les connexions pâles ne réagissent pas au survol
            return None
        for i, pts in enumerate(self.geo):
            for a, b in zip(pts, pts[1:]):
                if _dist_segment(pos, a, b) < 6:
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
        """Clic (ou Entrée au clavier) : sur l'accueil, une gare s'ouvre ; sur Itinéraires, un point devient le
        départ."""
        g = self.app.macro.g
        if isinstance(el, str):
            if self.mode == "itineraire":
                if el != self.arrivee:
                    self.depart = el
                    self.calculer_itineraires()
                return True
            if g.noeuds[el].type == "gare":
                self.app.ouvrir_gare(el, self.pos[el])
                return True
        return False

    def calculer_itineraires(self) -> None:
        g = self.app.macro.g
        if not self.depart or not self.arrivee:
            self.itineraires = {}
            return
        self.anciens = dict(self.traces)
        self.itineraires = {c: chemins.itineraire(g, self.depart, self.arrivee, c) for c in chemins.CRITERES}
        self.anim_iti = 0.0

    def info_survol(self) -> list[str] | None:
        g, el = self.app.macro.g, self.survol
        if el is None:
            return None
        if self.mode == "itineraire":  # seulement le nom : le reste de la page parle du chemin
            if isinstance(el, int):
                return None
            n = g.noeuds[el]
            return [C.nom_gare(el, long=True) if n.type == "gare" else C.nom_source(n.extra["type_source"], n.extra["gare"])]
        if isinstance(el, int):
            a = g.aretes[el]
            nom = a.extra.get("ligne") or f"{g.noeuds[a.source].nom.split(' — ')[0]} → {g.noeuds[a.cible].nom}"
            return [nom, f"{C.distance(a.longueur)} · {C.duree(a.temps_traversee)}",
                    f"en ce moment : {C.debit(a.flux / self.app.macro.sim.dt)} ({C.pourcent(a.taux)} de la capacité)",
                    "accessible en fauteuil" if a.pmr else "non accessible en fauteuil"]
        n = g.noeuds[el]
        if n.type == "source":
            return [C.nom_source(n.extra["type_source"], n.extra["gare"]),
                    f"{C.debit(n.extra['flux_generation'])} vers la gare"]
        return [C.nom_gare(el, long=True), f"{C.nombre(n.occupation)} voyageurs · occupation {C.pourcent(n.taux)}",
                "clic : ouvrir la gare" if self.mode == "accueil" else ""]


def tracer_itineraire(surf, th, critere: str, pts, etapes=()) -> None:
    """Trait d'un itinéraire selon son critère (style.TRAITS_ITINERAIRE) : couleur ET forme, avec un liseré
    clair dessous pour rester visible sur la carte et sur le fond Nuit.
    plus court : plein épais ; moins encombré : tirets ; accessible : fin, avec un rond à chaque étape."""
    cle, forme, ep = style.TRAITS_ITINERAIRE[critere]
    coul = getattr(th, cle) if isinstance(cle, str) else cle
    liseré = R.melange(th.fond, th.texte, .85) if th.sombre else (255, 255, 255)
    if len(pts) < 2:
        return
    if forme == "tirets":   # en thème Nuit, liseré sombre : les espaces entre tirets restent bien visibles
        if th.sombre:
            liseré = R.melange(th.fond, th.texte, .08)
        R.polyligne_tirets(surf, liseré, pts, ep + 3.5, style.TIRET, style.ESPACE_TIRET)
        R.polyligne_tirets(surf, coul, pts, ep, style.TIRET, style.ESPACE_TIRET)
        return
    R.polyligne(surf, liseré, pts, ep + 3.5)
    R.polyligne(surf, coul, pts, ep)
    if forme == "etapes":
        for p in etapes:
            R.disque(surf, liseré, p, style.RAYON_ETAPE + 2)
            R.disque(surf, coul, p, style.RAYON_ETAPE)


def _cote(pts, p, d: float) -> tuple[float, float]:
    """Point à `d` px de `p`, perpendiculaire à la polyligne `pts`, du côté du haut de l'écran."""
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    L = math.hypot(x1 - x0, y1 - y0) or 1
    nx, ny = -(y1 - y0) / L, (x1 - x0) / L
    if ny > 0:
        nx, ny = -nx, -ny
    return p[0] + nx * d, p[1] + ny * d


def _dist_segment(p, a, b) -> float:
    ax, ay, bx, by = *a, *b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy or 1.0
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    return math.dist(p, (ax + t * dx, ay + t * dy))


def _decaler(pts, d):
    if not d:
        return list(pts)
    res = []
    for k, p in enumerate(pts):
        a = pts[max(0, k - 1)]
        b = pts[min(len(pts) - 1, k + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1
        res.append((p[0] - dy / L * d, p[1] + dx / L * d))
    return res
