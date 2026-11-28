"""Planches PNG du rendu intermédiaire :  python scripts/visualiser.py
Sortie : docs/rendu_intermediaire/*.png
(Aperçu statique ; l'interface animée pygame viendra ensuite.)
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from gares import validation as v  # noqa: E402

SORTIE = RACINE / "docs" / "rendu_intermediaire"
FOND, ENCRE, BLEU = "#EEF3F7", "#14181F", "#9DBBD3"
VERT, ORANGE, ROUGE = "#2E9E6A", "#F08A24", "#D7263D"
COUL_SOURCE = {"parking": "#3D7CC9", "quartier": "#1E4E8C", "gare_RER": "#FFFFFF", "gare_routiere": "#7FA7C9"}
MARQ_SOURCE = {"parking": "o", "quartier": "^", "gare_RER": "s", "gare_routiere": "D"}
STYLE_PASSAGE = {"escalier": (0, (2, 2)), "escalator": (0, (2, 2)), "ascenseur": (0, (6, 2, 1, 2))}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})


def couleur_tau(t: float) -> str:
    return VERT if t < 0.4 else ORANGE if t < 0.8 else ROUGE


def planche_gare(gid: str, g: dict, nom: str) -> Path:
    pos = {n["id"]: (n["x"], n["y"]) for n in g["noeuds"]}
    fig, ax = plt.subplots(figsize=(9, 9), facecolor=FOND)
    ax.set_facecolor(FOND)
    for a in g["aretes"]:
        (x1, y1), (x2, y2) = pos[a["source"]], pos[a["cible"]]
        ls = STYLE_PASSAGE.get(a["type_passage"], "solid")
        ax.plot([x1, x2], [y1, y2], color=ENCRE, lw=0.8 + a["largeur"] * 0.55, ls=ls,
                solid_capstyle="round", zorder=1, alpha=0.85)
        if a["sens"] == "unique":
            ax.annotate("", xy=((x1 + 2 * x2) / 3, (y1 + 2 * y2) / 3), xytext=((2 * x1 + x2) / 3, (2 * y1 + y2) / 3),
                        arrowprops=dict(arrowstyle="-|>", color=ENCRE, lw=1.5), zorder=2)
        ax.text((x1 + x2) / 2, (y1 + y2) / 2, f"{a['capacite_max']}", fontsize=6.5, color="#5B6573",
                ha="center", va="center", zorder=2,
                bbox=dict(boxstyle="round,pad=0.15", fc=FOND, ec="none"))
    for n in g["noeuds"]:
        x, y = pos[n["id"]]
        if n["type"] == "sortie":
            ax.scatter(x, y, s=520, marker="s", c=ENCRE, zorder=3)
            ax.text(x, y, "→", color="white", ha="center", va="center", fontsize=13, weight="bold", zorder=4)
        else:
            tau = n["occupation"] / n["capacite_max"]
            taille = 180 + n["capacite_max"] * 0.9
            ax.scatter(x, y, s=taille * 1.9, c=couleur_tau(tau), alpha=0.18, zorder=2, linewidths=0)
            ax.scatter(x, y, s=taille, c=couleur_tau(tau), edgecolors=ENCRE, linewidths=2.2, zorder=3,
                       marker="h" if n["type"] == "quai" else "o")
            if not n["capteur_fumee"]:
                ax.scatter(x, y, s=60, marker="x", c=ENCRE, zorder=4)
        ax.text(x, y - 9, f"{n['id'].split('_')[1]} · {n['nom']}", fontsize=7.5, ha="center", va="top",
                color=ENCRE, zorder=5, weight="bold" if n["type"] == "sortie" else "normal",
                bbox=dict(boxstyle="round,pad=0.2", fc=FOND, ec="none", alpha=0.85))
    ax.set_title(nom.upper(), loc="left", fontsize=20, weight="bold", color=ENCRE, pad=16)
    ax.text(0, 1.005, "graphe interne · couleur = taux d'occupation τ · épaisseur = largeur · nombre = capacité (pers/min)",
            transform=ax.transAxes, fontsize=8.5, color="#5B6573")
    legende = [Line2D([], [], marker="o", ls="", mfc=VERT, mec=ENCRE, ms=9, label="τ < 0,4"),
               Line2D([], [], marker="o", ls="", mfc=ORANGE, mec=ENCRE, ms=9, label="0,4 ≤ τ < 0,8"),
               Line2D([], [], marker="o", ls="", mfc=ROUGE, mec=ENCRE, ms=9, label="τ ≥ 0,8"),
               Line2D([], [], marker="h", ls="", mfc="white", mec=ENCRE, ms=10, label="quai"),
               Line2D([], [], marker="s", ls="", mfc=ENCRE, mec=ENCRE, ms=9, label="sortie"),
               Line2D([], [], marker="x", ls="", c=ENCRE, ms=7, label="sans capteur"),
               Line2D([], [], color=ENCRE, lw=2, label="couloir / rampe (PMR)"),
               Line2D([], [], color=ENCRE, lw=2, ls=(0, (2, 2)), label="escalier (non PMR)"),
               Line2D([], [], color=ENCRE, lw=2, ls=(0, (6, 2, 1, 2)), label="ascenseur (PMR)")]
    ax.legend(handles=legende, loc="upper left", bbox_to_anchor=(1.01, 1), frameon=False, fontsize=8.5)
    ax.set_aspect("equal")
    ax.margins(0.12)
    ax.axis("off")
    f = SORTIE / f"{gid.lower()}.png"
    fig.savefig(f, dpi=170, bbox_inches="tight", facecolor=FOND)
    plt.close(fig)
    return f


def planche_macro(macro: dict) -> Path:
    import math
    pos = {g["id"]: (g["lon"], g["lat"]) for g in macro["gares"]}
    angle = {"parking": 135, "quartier": 225, "gare_RER": 315, "gare_routiere": 45}
    for s in macro["noeuds_sources"]:  # sources dessinées en couronne autour de leur gare (lisibilité)
        gx, gy = pos[s["gare"]]
        a = math.radians(angle[s["type"]])
        pos[s["id"]] = (gx + 0.0026 * math.cos(a), gy + 0.0026 * 0.66 * math.sin(a))
    fig, ax = plt.subplots(figsize=(11, 8), facecolor=FOND)
    ax.set_facecolor(FOND)
    couleurs_ligne = {"metro": "#6C4BA6", "RER": "#1E4E8C", "bus": "#2E9E6A", "marche": "#5B6573"}
    for c in macro["connexions"]:
        (x1, y1), (x2, y2) = pos[c["source"]], pos[c["cible"]]
        inter = "ligne" in c
        ax.plot([x1, x2], [y1, y2], color=couleurs_ligne.get(c["type_transport"], ENCRE) if inter else ENCRE,
                lw=1 + c["capacite_max"] / 120 if inter else 1.2, alpha=0.8, zorder=1,
                ls="solid" if c["accessibilite_pmr"] else (0, (3, 2)))
        if inter:
            ax.text((x1 + x2) / 2, (y1 + y2) / 2, f"{c['ligne']}\n{c['longueur']} km · {c['temps_traversee']} min",
                    fontsize=7, ha="center", va="center", color=ENCRE,
                    bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=BLEU, lw=0.8), zorder=4)
    for s in macro["noeuds_sources"]:
        x, y = pos[s["id"]]
        ax.scatter(x, y, s=40 + s["flux_generation"] * 0.8, marker=MARQ_SOURCE[s["type"]],
                   c=COUL_SOURCE[s["type"]], edgecolors=ENCRE, linewidths=1.4, zorder=3)
    for g in macro["gares"]:
        x, y = pos[g["id"]]
        ax.scatter(x, y, s=1400, c="#FFD34D", alpha=0.25, zorder=2, linewidths=0)
        ax.scatter(x, y, s=420, c="#FFD34D", edgecolors=ENCRE, linewidths=3, zorder=3)
        dx = 0.0045 if g["id"] == "GARE_EST" else -0.0045 if g["id"] == "GARE_NORD" else 0
        ax.text(x + dx, y + (0.0005 if dx else 0.0030), g["nom"].replace("Paris ", "").upper(),
                ha="left" if dx > 0 else "right" if dx < 0 else "center", fontsize=10,
                weight="bold", color=ENCRE, zorder=5)
    legende = [Line2D([], [], marker=MARQ_SOURCE[t], ls="", mfc=COUL_SOURCE[t], mec=ENCRE, ms=9, label=lab)
               for t, lab in [("parking", "parking"), ("quartier", "quartier (piétons, vélos)"),
                              ("gare_RER", "RER / métro / Transilien"), ("gare_routiere", "gare routière (bus, taxis)")]]
    legende += [Line2D([], [], color=couleurs_ligne[k], lw=3, label=k) for k in ("metro", "RER", "bus", "marche")]
    legende += [Line2D([], [], color=ENCRE, lw=1.5, ls=(0, (3, 2)), label="non accessible PMR")]
    ax.legend(handles=legende, loc="upper left", bbox_to_anchor=(1.0, 1), frameon=False, fontsize=8.5)
    ax.set_title("LES GARES DE PARIS — MACRO-GRAPHE", loc="left", fontsize=20, weight="bold", color=ENCRE, pad=16)
    ax.text(0, 1.005, "taille des sources = flux généré (pers/min) · épaisseur des lignes = capacité · positions approximatives (OSM à venir)",
            transform=ax.transAxes, fontsize=8.5, color="#5B6573")
    ax.set_aspect(1 / 0.66)  # correction approximative lat/lon à Paris
    ax.margins(0.08)
    ax.axis("off")
    f = SORTIE / "macro_graphe.png"
    fig.savefig(f, dpi=170, bbox_inches="tight", facecolor=FOND)
    plt.close(fig)
    return f


def main() -> None:
    SORTIE.mkdir(parents=True, exist_ok=True)
    macro = v.charger_macro()
    print(planche_macro(macro))
    noms = {g["id"]: g["nom"] for g in macro["gares"]}
    for gid, g in v.charger_internes().items():
        print(planche_gare(gid, g, noms[gid]))


if __name__ == "__main__":
    main()
