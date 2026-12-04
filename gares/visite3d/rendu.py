"""Visite 3D : affichage Ursina de la scène construite par geometrie.py (PC seulement, Ursina optionnel).

Performance d'abord : la géométrie est fusionnée PAR MATÉRIAU (trois maillages : opaque, carrelage des halls,
verre de la verrière), couleurs par sommet (palette style.VISITE3D), sans collisionneur Panda3D. Éclairage :
un soleil (lumière directionnelle, ombres portées par une carte d'ombre) + une lumière ambiante, et un brouillard
de distance (shader ECLAIRAGE ci-dessous). La marche et les collisions passent par la géométrie pure
(Scene3D.hauteur_sol, index par cases ; pavés solides).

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

TH = style.SIGNALETIQUE          # interface (textes, mini-carte, menu) : la palette du site
P3 = style.VISITE3D              # la scène 3D : une couleur par type d'élément (CONVENTIONS.md, « Palette 3D »)
OEIL = 1.65                      # m, hauteur des yeux
VITESSE, VITESSE_COURSE = 4.5, 9.0   # m/s
RAYON = .35                      # m, « épaisseur » du visiteur (collisions)
SENSIBILITE = 40
TAILLE_CARTE = .3                # mini-carte : côté, en unités d'interface
DETAILS = {"traverse", "rail", "eveil", "lisere", "banc"}   # petits volumes : ne projettent pas d'ombre (fluidité)
CARRELAGE = 1.2                  # m, côté d'une dalle du carrelage des halls
SANS_DESSOUS = {"traverse", "rail", "eveil", "lisere", "train", "banc", "ballast", "quai", "porte", "mur",
                "tableau", "fond"}   # faces du dessous jamais vues : pas dessinées
FACES = [((4, 5, 6, 7), "dessus"), ((3, 2, 1, 0), "dessous"), ((0, 1, 5, 4), "cote"), ((2, 3, 7, 6), "cote"),
         ((1, 2, 6, 5), "cote"), ((3, 0, 4, 7), "cote")]

ECLAIRAGE_VERTEX = """#version 150
uniform struct { vec4 position; vec3 color; vec3 attenuation; vec3 spotDirection; float spotCosCutoff;
                 float spotExponent; sampler2DShadow shadowMap; mat4 shadowViewMatrix; } p3d_LightSource[1];
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelViewMatrix;
uniform mat3 p3d_NormalMatrix;
uniform mat4 p3d_ModelMatrix;
in vec4 vertex;
in vec3 normal;
in vec4 p3d_Color;
in vec2 p3d_MultiTexCoord0;
out vec2 texcoords;
out vec4 vertex_color;
out vec3 normal_vector;
out vec4 shadow_coord;
out vec3 vertex_world_position;
void main() {
    gl_Position = p3d_ModelViewProjectionMatrix * vertex;
    vec3 vue = vec3(p3d_ModelViewMatrix * vertex);
    vertex_world_position = (p3d_ModelMatrix * vertex).xyz;
    normal_vector = normalize(p3d_NormalMatrix * normal);
    shadow_coord = p3d_LightSource[0].shadowViewMatrix * vec4(vue, 1);
    texcoords = p3d_MultiTexCoord0;
    vertex_color = p3d_Color;
}
"""
ECLAIRAGE_FRAGMENT = """#version 150
uniform struct { vec4 position; vec3 color; vec3 attenuation; vec3 spotDirection; float spotCosCutoff;
                 float spotExponent; sampler2DShadow shadowMap; mat4 shadowViewMatrix; } p3d_LightSource[1];
uniform sampler2D p3d_Texture0;
uniform vec4 p3d_ColorScale;
uniform vec3 ambiante;
uniform vec4 fog_color;
uniform float fog_start;
uniform float fog_end;
uniform vec3 camera_world_position;
uniform float ombre_pas;
in vec2 texcoords;
in vec4 vertex_color;
in vec3 normal_vector;
in vec4 shadow_coord;
in vec3 vertex_world_position;
out vec4 fragment_color;
void main() {
    vec4 base = texture(p3d_Texture0, texcoords) * p3d_ColorScale * vertex_color;
    vec3 n = normalize(normal_vector);
    vec3 L = normalize(p3d_LightSource[0].position.xyz);
    float ndl = max(dot(n, L), 0.0);
    float ombre = 0.0;
    vec4 c = shadow_coord;
    c.z -= 0.0015 * c.w;
    for (int i = 0; i < 2; ++i)
        for (int j = 0; j < 2; ++j)
            ombre += textureProj(p3d_LightSource[0].shadowMap,
                                 c + vec4((i - .5) * ombre_pas, (j - .5) * ombre_pas, 0, 0) * c.w);
    ombre /= 4.0;
    vec3 lum = ambiante + p3d_LightSource[0].color * ndl * ombre;
    vec3 rgb = base.rgb * lum;
    float t = clamp((length(vertex_world_position - camera_world_position) - fog_start) / (fog_end - fog_start), 0., 1.);
    fragment_color = vec4(mix(rgb, fog_color.rgb, t), base.a);
}
"""


def rgba(c, f: float = 1.0, a: float = 1.0):
    return color.rgba(c[0] / 255 * f, c[1] / 255 * f, c[2] / 255 * f, a)


def _normale(pts, centre):
    """Normale d'une face (quadrilatère), tournée vers l'extérieur du volume (à l'opposé de son centre)."""
    (ax, ay, az), (bx, by, bz), (cx, cy, cz), (dx, dy, dz) = pts
    u = (cx - ax, cy - ay, cz - az)
    v = (dx - bx, dy - by, dz - bz)
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    ln = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2) or 1.0
    n = (n[0] / ln, n[1] / ln, n[2] / ln)
    m = [sum(p[k] for p in pts) / 4 for k in range(3)]
    if sum((m[k] - centre[k]) * n[k] for k in range(3)) < 0:
        n = (-n[0], -n[1], -n[2])
    return n


def maillages(sc: Scene3D) -> dict[str, Mesh]:
    """La scène fusionnée par matériau : « opaque » (couleurs par sommet), « carrelage » (dessus des sols des
    halls et des couloirs, motif de dalles en coordonnées du monde), « verre » (verrière). O(p)."""
    paquets = {k: ([], [], [], [], []) for k in ("opaque", "detail", "carrelage", "verre")}   # sommets, tri, coul, norm, uv

    def ajouter(cle, pts, coul, n, uvs):
        so, tr, co, no, uv = paquets[cle]
        k = len(so)
        so += pts
        co += [coul] * 4
        no += [n] * 4
        uv += uvs
        tr += [k, k + 1, k + 2, k, k + 2, k + 3]

    for p in sc.prismes:
        if not p.visible:
            continue
        coul = rgba(P3[p.couleur])
        centre = [sum(s[k] for s in p.sommets) / 8 for k in range(3)]
        carrele = p.marchable and p.genre not in ("quai", "escalier")
        for idx, face in FACES:
            if face == "dessous" and p.genre in SANS_DESSOUS:
                continue
            pts = [p.sommets[i] for i in idx]
            n = _normale(pts, centre)
            if face == "dessus" and carrele:
                ajouter("carrelage", pts, coul, n, [(x / CARRELAGE, z / CARRELAGE) for x, _, z in pts])
            else:
                ajouter("detail" if p.genre in DETAILS else "opaque", pts, coul, n, [(.5, .5)] * 4)
    verre = rgba(P3["verre"], a=style.ALPHA_VERRE)
    for q in sc.vitrage:
        ajouter("verre", q, verre, _normale(q, (q[0][0], q[0][1] - 10, q[0][2])), [(.5, .5)] * 4)
    return {k: Mesh(vertices=so, triangles=tr, colors=co, normals=no, uvs=uv, static=True)
            for k, (so, tr, co, no, uv) in paquets.items() if so}


def _texture_carrelage():
    """Motif simple de dalles (64 px) : joints un peu plus sombres. Couleur donnée par le sommet (le niveau)."""
    from PIL import Image
    from ursina import Texture
    img = Image.new("RGB", (64, 64), (255, 255, 255))
    px = img.load()
    for i in range(64):
        for j in range(64):
            if i < 2 or j < 2:
                px[i, j] = (214, 208, 200)
            elif (i // 32 + j // 32) % 2:
                px[i, j] = (246, 244, 240)
    t = Texture(img)
    from panda3d.core import SamplerState
    t._texture.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    t._texture.setAnisotropicDegree(4)
    return t


def _texture_ciel():
    """Ciel : dégradé vertical, bleu en haut, clair à l'horizon (= couleur du brouillard)."""
    from PIL import Image
    from ursina import Texture
    haut, bas = P3["ciel_haut"], P3["ciel_bas"]
    img = Image.new("RGB", (4, 256))
    for j in range(256):
        t = (j / 255) ** 1.8   # la coupole d'Ursina : ligne 0 = zénith, dernière ligne = horizon (symétrique dessous)
        c = tuple(round(haut[k] + (bas[k] - haut[k]) * t) for k in range(3))
        for i in range(4):
            img.putpixel((i, j), c)
    return Texture(img)


class Visiteur(Entity):
    """Le visiteur : caméra à hauteur des yeux, marche sur les sols de la scène, s'arrête au bord d'un sol
    (pas de chute), contourne les volumes solides. O(p) par image."""

    def __init__(self, sc: Scene3D, **kw) -> None:
        super().__init__(**kw)
        self.sc = sc
        # volumes solides avec leur boîte (x, z) : rejet rapide avant le test exact
        self.solides = [(p, min(s[1] for s in p.sommets), max(s[1] for s in p.sommets),
                         min(s[0] for s in p.sommets) - RAYON, max(s[0] for s in p.sommets) + RAYON,
                         min(s[2] for s in p.sommets) - RAYON, max(s[2] for s in p.sommets) + RAYON)
                        for p in sc.prismes if p.solide]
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
        for p, y0, y1, xa, xb, za, zb in self.solides:
            if not (xa <= x <= xb and za <= z <= zb):
                continue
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
    def __init__(self, gid: str, mesure: float = 0.0, capture: str | None = None, vue: int | str | None = None) -> None:
        self.app = Ursina(title=f"Visite 3D · {C.nom_gare(gid, long=True)}", development_mode=False,
                          borderless=False, vsync=True, size=(1600, 900))
        application.fonts_folder = style.POLICES     # polices du projet (assets/polices)
        Text.default_font = style.TEXTE.name
        window.color = rgba(P3["ciel_bas"])
        window.fps_counter.enabled = bool(mesure)
        window.exit_button.enabled = False
        self.sc = construire(gid)
        self.gid = gid
        self._decor()
        self._panneaux()
        self.visiteur = Visiteur(self.sc)
        self.regard = None         # (cap, tangage) imposés pendant une capture
        if isinstance(vue, int):   # --vue N : partir du N-ième point de téléportation (captures)
            self.visiteur.aller(*self.sc.teleports[vue][1:])
            self.regard = (self.sc.teleports[vue][2], 0.0)
        elif vue == "escalier":    # --vue escalier : en haut de l'escalier qui descend le plus bas, vers le bas
            _, h, b = min(self.sc.rampes, key=lambda r: (r[2][1], -r[1][1]))
            L = math.dist((h[0], h[2]), (b[0], b[2]))
            dx, dz = (b[0] - h[0]) / L, (b[2] - h[2]) / L
            self.visiteur.aller((h[0] - dx * .8, h[1], h[2] - dz * .8), math.degrees(math.atan2(dx, dz)))
            self.regard = (math.degrees(math.atan2(dx, dz)), 42.0)
        self.vue = vue
        self.zone = None
        self._interface()
        self.mesure, self.capture, self.t, self.images = mesure, capture, 0.0, 0
        mouse.locked = True
        Entity(update=self._chaque_image)
        Entity(input=self._touche)

    # -- décor -------------------------------------------------------------------------------------------
    def _decor(self) -> None:
        """Les trois maillages (opaque, carrelage, verre), le soleil (ombres) + l'ambiante, le brouillard, le ciel."""
        from panda3d.core import BitMask32, TransparencyAttrib
        from ursina import DirectionalLight, Shader, Sky
        shader = Shader(language=Shader.GLSL, vertex=ECLAIRAGE_VERTEX, fragment=ECLAIRAGE_FRAGMENT)
        ciel_bas = rgba(P3["ciel_bas"])
        entrees = dict(ambiante=Vec3(*[c / 255 * .78 for c in P3["ambiante"]]), fog_color=ciel_bas,
                       fog_start=style.BROUILLARD[0], fog_end=style.BROUILLARD[1], ombre_pas=.0006,
                       camera_world_position=Vec3(0, 0, 0))
        self.materiaux = {}
        for cle, m in maillages(self.sc).items():
            e = Entity(model=m, shader=shader, double_sided=True)
            for k, v in entrees.items():
                e.set_shader_input(k, v)
            if cle == "carrelage":
                e.texture = _texture_carrelage()
            if cle == "detail":
                e.hide(BitMask32.bit(0))
            if cle == "verre":   # transparent, et sans ombre portée (on ne cache pas le soleil sous la verrière)
                e.setTransparency(TransparencyAttrib.MAlpha)
                e.setDepthWrite(False)
                e.setBin("transparent", 10)
                e.hide(BitMask32.bit(0))
            self.materiaux[cle] = e
        application.base.cam.node().setCameraMask(BitMask32.bit(1))
        self.soleil = DirectionalLight(shadow_map_resolution=(2048, 2048), color=rgba(P3["soleil"], .62))
        self.soleil.look_at(Vec3(.45, -1, .55))
        self.soleil.update_bounds(self.materiaux["opaque"])
        self.ombre_figee = 0   # la scène et le soleil ne bougent pas : la carte d'ombre est calculée une fois
        Sky(texture=_texture_ciel())

    def _panneaux(self) -> None:
        """Signalétique générique (aucun logo) : quais et directions en bleu foncé, sorties en vert, texte blanc.
        Panneau sans orientation : tourné vers le visiteur ; sinon fixe, lisible des deux côtés, suspendu par
        deux tiges s'il le faut. Le tableau des départs est écrit sur son panneau (géométrie)."""
        for pn in self.sc.panneaux:
            fond = rgba(P3[pn.fond])
            blanc = rgba(P3["texte_panneau"])
            if pn.cap is None:
                t = Text(pn.texte, parent=scene, position=pn.position, origin=(0, 0), billboard=True,
                         scale=18 * pn.taille, color=blanc)
                t.create_background(padding=.012, radius=.004, color=fond)
                continue
            nx, nz = math.sin(math.radians(pn.cap)), math.cos(math.radians(pn.cap))
            faces = (1,) if pn.genre == "tableau" else (1, -1)
            for s in faces:
                t = Text(pn.texte, parent=scene, origin=(0, 0), scale=18 * pn.taille, color=blanc,
                         font=style.CHIFFRES.name if pn.genre == "tableau" else Text.default_font,
                         position=(pn.position[0] + nx * .04 * s, pn.position[1], pn.position[2] + nz * .04 * s),
                         rotation_y=pn.cap + (180 if s > 0 else 0))
                if pn.genre != "tableau":
                    t.create_background(padding=.012, radius=.004, color=fond)
            if pn.suspendu:
                larg = Text.get_width(pn.texte) * 18 * pn.taille
                for s in (-1, 1):
                    x, z = pn.position[0] + nz * s * larg * .35, pn.position[2] - nx * s * larg * .35
                    Entity(model="cube", color=rgba(P3["poteau"]), scale=(.05, 1.6, .05),
                           position=(x, pn.position[1] + .35 + .8, z))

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

    def _figer_ombre(self) -> None:
        """Après quelques images, le tampon de la carte d'ombre n'est plus redessiné (scène statique)."""
        self.ombre_figee += 1
        if self.ombre_figee == 5:
            buf = self.soleil._light.getShadowBuffer(application.base.win.getGsg())
            if buf is not None:
                buf.setActive(False)

    def _chaque_image(self) -> None:
        v = self.visiteur
        if self.ombre_figee < 5:
            self._figer_ombre()
        for e in self.materiaux.values():   # le brouillard se compte depuis la caméra
            e.set_shader_input("camera_world_position", camera.world_position)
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
        texte = f"{lieu} · {numero_plateau(niveau)}"
        if texte != self.lieu.text:
            self.lieu.text = texte
            self.lieu.create_background(padding=.012, radius=.008, color=rgba(TH.panneau, a=.85))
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
            if self.regard is not None:   # la souris ne fait pas tourner la vue d'une capture
                self.visiteur.rotation_y, camera.rotation_x = self.regard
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


def lancer(gid: str, mesure: float = 0.0, capture: str | None = None, vue: int | str | None = None) -> None:
    Visite(gid, mesure, capture, vue).lancer()


if __name__ == "__main__":
    lancer(sys.argv[1] if len(sys.argv) > 1 else "GARE_EST")
