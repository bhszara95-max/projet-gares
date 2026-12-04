"""Visite 3D : affichage Ursina de la scène construite par geometrie.py (PC seulement, Ursina optionnel).

Performance d'abord : toute la gare est UN seul maillage (couleurs par sommet, ombrage simple « cuit » dans les
couleurs : dessus clair, côtés plus sombres), sans collisionneur Panda3D. La marche et les collisions passent par
la géométrie pure (Scene3D.hauteur_sol, pavés solides) : quelques centaines de tests par image.

Commandes : Z Q S D (ou W A S D) pour marcher, souris pour regarder, Maj pour courir, Échap = menu
(téléportation vers chaque hall et chaque quai, reprendre, quitter). Mini-carte en haut à droite.
"""
from __future__ import annotations

import math
import sys

from ursina import (Button, Entity, Mesh, Text, Ursina, Vec3, application, camera, color, held_keys, mouse,
                    scene, time, window)

from .. import conventions as C
from .. import style
from ..ui.etages import numero_plateau
from .geometrie import MARCHE_MAX, Scene3D, construire, vers_minicarte

TH = style.SIGNALETIQUE          # style épuré, jour : la palette « une couleur = un sens » de CONVENTIONS.md
OEIL = 1.65                      # m, hauteur des yeux
VITESSE, VITESSE_COURSE = 4.5, 9.0   # m/s
RAYON = .35                      # m, « épaisseur » du visiteur (collisions)
SENSIBILITE = 40
TAILLE_CARTE = .3                # mini-carte : côté, en unités d'interface
OMBRAGE = {"dessus": 1.0, "dessous": .55, "cote_a": .84, "cote_b": .72}
FACES = [((4, 5, 6, 7), "dessus"), ((3, 2, 1, 0), "dessous"), ((0, 1, 5, 4), "cote_a"), ((2, 3, 7, 6), "cote_a"),
         ((1, 2, 6, 5), "cote_b"), ((3, 0, 4, 7), "cote_b")]


def rgba(c, f: float = 1.0, a: float = 1.0):
    return color.rgba(c[0] / 255 * f, c[1] / 255 * f, c[2] / 255 * f, a)


def maillage(sc: Scene3D) -> Mesh:
    """Tous les pavés en un seul maillage : 6 faces × 2 triangles par pavé, couleur par sommet. O(p)."""
    sommets, triangles, couleurs = [], [], []
    for p in sc.prismes:
        base = getattr(TH, p.couleur)
        for idx, face in FACES:
            k = len(sommets)
            sommets += [p.sommets[i] for i in idx]
            couleurs += [rgba(base, OMBRAGE[face])] * 4
            triangles += [k, k + 1, k + 2, k, k + 2, k + 3]
    return Mesh(vertices=sommets, triangles=triangles, colors=couleurs, static=True)


class Visiteur(Entity):
    """Le visiteur : caméra à hauteur des yeux, marche sur les sols de la scène, s'arrête au bord d'un sol
    (pas de chute), contourne les volumes solides. O(p) par image."""

    def __init__(self, sc: Scene3D, **kw) -> None:
        super().__init__(**kw)
        self.sc = sc
        self.solides = [(p, min(s[1] for s in p.sommets), max(s[1] for s in p.sommets)) for p in sc.prismes
                        if p.solide]
        camera.parent = self
        camera.position = (0, OEIL, 0)
        camera.rotation = (0, 0, 0)
        camera.fov = 80
        self.aller(*sc.depart)

    def aller(self, p, cap: float) -> None:
        self.position = Vec3(*p)
        self.rotation_y = cap
        camera.rotation_x = 0

    def _libre(self, x: float, z: float) -> float | None:
        """La hauteur du sol en (x, z) si l'on peut y aller (un sol à portée de marche, aucun volume)."""
        sol = self.sc.hauteur_sol(x, z, self.y + MARCHE_MAX)
        if sol is None or sol < self.y - MARCHE_MAX:
            return None
        for p, y0, y1 in self.solides:
            if y1 > sol + .1 and y0 < sol + 1.8 and any(
                    p.hauteur_en(x + dx, z + dz) is not None for dx, dz in ((0, 0), (RAYON, 0), (-RAYON, 0),
                                                                             (0, RAYON), (0, -RAYON))):
                return None
        return sol

    def update(self) -> None:
        if not mouse.locked:
            return
        self.rotation_y += mouse.velocity[0] * SENSIBILITE
        camera.rotation_x = max(-85, min(85, camera.rotation_x - mouse.velocity[1] * SENSIBILITE))
        avant = (held_keys["z"] or held_keys["w"]) - held_keys["s"]
        cote = held_keys["d"] - (held_keys["q"] or held_keys["a"])
        if not avant and not cote:
            return
        d = (self.forward * avant + self.right * cote)
        d = Vec3(d.x, 0, d.z).normalized()
        pas = d * (VITESSE_COURSE if held_keys["shift"] else VITESSE) * min(time.dt, .1)
        for dx, dz in ((pas.x, pas.z), (pas.x, 0), (0, pas.z)):   # on glisse le long d'un bord
            sol = self._libre(self.x + dx, self.z + dz)
            if sol is not None:
                self.x += dx
                self.z += dz
                self.y = sol
                return


class Visite:
    def __init__(self, gid: str, mesure: float = 0.0, capture: str | None = None, vue: int | None = None) -> None:
        self.app = Ursina(title=f"Visite 3D · {C.nom_gare(gid, long=True)}", development_mode=False,
                          borderless=False, vsync=True, size=(1600, 900))
        application.fonts_folder = style.POLICES     # polices du projet (assets/polices)
        Text.default_font = style.TEXTE.name
        window.color = rgba(TH.fond_2)
        window.fps_counter.enabled = bool(mesure)
        window.exit_button.enabled = False
        self.sc = construire(gid)
        self.gid = gid
        Entity(model=maillage(self.sc), double_sided=True)
        self._panneaux()
        self.visiteur = Visiteur(self.sc)
        if vue is not None:   # --vue N : partir du N-ième point de téléportation (captures)
            self.visiteur.aller(*self.sc.teleports[vue][1:])
        self.vue = vue
        self.zone = None
        self._interface()
        self.mesure, self.capture, self.t, self.images = mesure, capture, 0.0, 0
        mouse.locked = True
        Entity(update=self._chaque_image)
        Entity(input=self._touche)

    # -- décor -------------------------------------------------------------------------------------------
    def _panneaux(self) -> None:
        """Panneaux de signalétique : fond sombre, texte clair, toujours tournés vers le visiteur."""
        for pn in self.sc.panneaux:
            t = Text(pn.texte, parent=scene, position=pn.position, origin=(0, 0), billboard=True,
                     scale=18 * pn.taille, color=rgba(TH.texte_inverse))
            t.create_background(padding=.012, radius=.006, color=rgba(TH.couloir))
            if pn.genre == "voie":
                t.background.color = rgba(TH.texte)

    # -- interface -----------------------------------------------------------------------------------------
    def _interface(self) -> None:
        self.aide = Text("Z Q S D : marcher · Maj : courir · souris : regarder · Échap : menu",
                         parent=camera.ui, position=window.bottom_left + (.02, .04), origin=(-.5, 0), scale=.9,
                         color=rgba(TH.texte))
        self.aide.create_background(padding=.012, radius=.008, color=rgba(TH.panneau, a=.85))
        self.lieu = Text("", parent=camera.ui, position=window.top_left + (.02, -.03), origin=(-.5, .5), scale=1.1,
                         color=rgba(TH.texte))
        self._minicarte()
        self._menu()

    def _minicarte(self) -> None:
        """Mini-carte en haut à droite : les sols vus de dessus (le niveau du visiteur foncé, les autres pâles),
        et la position du visiteur avec sa direction."""
        coin = window.top_right + (-.02 - TAILLE_CARTE / 2, -.02 - TAILLE_CARTE / 2)
        self.carte = Entity(parent=camera.ui, position=coin)
        Entity(parent=self.carte, model="quad", scale=TAILLE_CARTE + .02, color=rgba(TH.panneau), z=.02)
        self.carte_sols = Entity(parent=self.carte, z=.01)
        self.niveau_carte = None
        self.point = Entity(parent=self.carte, model=Mesh(vertices=[(0, .014, 0), (-.009, -.01, 0), (.009, -.01, 0)],
                                                          triangles=[0, 1, 2]), color=rgba(TH.accent), z=-.01)
        Entity(parent=self.point, model="circle", scale=.012, color=rgba(TH.texte), z=.001)

    def _sols_carte(self, y: float) -> None:
        sommets, triangles, couleurs = [], [], []
        for ys, genre, poly in sorted(self.sc.empreintes, key=lambda e: abs(e[0] - y) < 1):
            proche = abs(ys - y) < 1
            c = {"quai": TH.texte_doux, "couloir": TH.voie_ferree}.get(genre, TH.couloir)
            couleur = rgba(c, a=1.0) if proche else rgba(TH.batiment, a=.9)
            k = len(sommets)
            for x, z in poly:
                u, v = vers_minicarte(self.sc, x, z)
                sommets.append(((u - .5) * TAILLE_CARTE, (v - .5) * TAILLE_CARTE, 0))
            couleurs += [couleur] * 4
            triangles += [k, k + 1, k + 2, k, k + 2, k + 3]
        self.carte_sols.model = Mesh(vertices=sommets, triangles=triangles, colors=couleurs)
        self.carte_sols.double_sided = True

    def _menu(self) -> None:
        """Échap : menu de téléportation (halls, quais), Reprendre, Quitter."""
        self.menu = Entity(parent=camera.ui, enabled=False)
        Entity(parent=self.menu, model="quad", scale=(3, 2), color=rgba(TH.fond, a=.82), z=.1)
        Text(C.nom_gare(self.gid, long=True), parent=self.menu, position=(-.62, .42), scale=2.2, color=rgba(TH.texte),
             font=style.TITRE.name)
        Text("Aller à…", parent=self.menu, position=(-.62, .34), scale=1.1, color=rgba(TH.texte_doux))
        n = len(self.sc.teleports)
        par_col = max(1, math.ceil(n / 3))
        for k, (nom, p, cap) in enumerate(self.sc.teleports):
            col, lig = divmod(k, par_col)
            b = Button(text=nom, parent=self.menu, scale=(.4, .045), position=(-.42 + col * .42, .27 - lig * .055),
                       color=rgba(TH.panneau), highlight_color=rgba(TH.accent), pressed_color=rgba(TH.accent),
                       text_color=rgba(TH.texte), radius=.25)
            b.text_entity.scale *= .9
            b.on_click = (lambda p_=p, c_=cap: self._teleporter(p_, c_))
        Button(text="Reprendre", parent=self.menu, scale=(.3, .055), position=(-.17, -.4), color=rgba(TH.accent),
               highlight_color=rgba(TH.accent, .9), text_color=rgba(TH.sur_accent), on_click=self._basculer_menu,
               radius=.3)
        Button(text="Quitter", parent=self.menu, scale=(.3, .055), position=(.17, -.4), color=rgba(TH.panneau),
               highlight_color=rgba(TH.batiment), text_color=rgba(TH.texte), on_click=application.quit, radius=.3)

    def _teleporter(self, p, cap) -> None:
        self.visiteur.aller(p, cap)
        self._basculer_menu()

    def _basculer_menu(self) -> None:
        self.menu.enabled = not self.menu.enabled
        mouse.locked = not self.menu.enabled

    def _touche(self, key) -> None:
        if key == "escape":
            self._basculer_menu()

    def _chaque_image(self) -> None:
        v = self.visiteur
        if self.niveau_carte is None or abs(self.niveau_carte - v.y) > 1:
            self.niveau_carte = v.y
            self._sols_carte(v.y)
        u, w = vers_minicarte(self.sc, v.x, v.z)
        self.point.position = ((u - .5) * TAILLE_CARTE, (w - .5) * TAILLE_CARTE, -.01)
        self.point.rotation_z = v.rotation_y
        niveau = min(self.sc.niveaux, key=lambda z: abs(self.sc.niveaux[z] - v.y))
        sol = self.sc.sol_sous(v.x, v.z, v.y + .1)
        if sol is not None and sol[1].zone:          # la zone du sol où l'on marche (sinon : la dernière)
            self.zone = sol[1].zone
        elif sol is not None and sol[1].genre == "escalier":
            self.zone = None
        lieu = "escalier" if self.zone is None else self._nom(self.zone)
        self.lieu.text = f"{lieu} · {numero_plateau(niveau)}"
        if self.mesure:
            self._mesurer()

    def _nom(self, v: str) -> str:
        from ..core.graphe import charger_gare
        if not hasattr(self, "_g"):
            self._g = charger_gare(self.gid)
        n = self._g.noeuds[v]
        return f"Quai {C.numero_quai(n.extra.get('voies', []))}" if n.type == "quai" else n.nom

    def _mesurer(self) -> None:
        """--mesure N : le visiteur marche tout seul N secondes ; images par seconde, puis capture et sortie."""
        self.t += time.dt
        if self.t > 1.0:   # après le chargement
            self.images += 1
            if self.vue is None:   # sans --vue : il marche en tournant doucement
                held_keys["z"] = 1
                self.visiteur.rotation_y += 20 * time.dt
        if self.t > 1.0 + self.mesure:
            held_keys["z"] = 0
            print(f"{self.images / self.mesure:.0f} images par seconde ({self.images} images en {self.mesure:.0f} s)")
            if self.capture:
                from panda3d.core import Filename
                application.base.win.saveScreenshot(Filename.from_os_specific(self.capture))
                print("capture :", self.capture)
            application.quit()

    def lancer(self) -> None:
        self.app.run()


def lancer(gid: str, mesure: float = 0.0, capture: str | None = None, vue: int | None = None) -> None:
    Visite(gid, mesure, capture, vue).lancer()


if __name__ == "__main__":
    lancer(sys.argv[1] if len(sys.argv) > 1 else "GARE_EST")
