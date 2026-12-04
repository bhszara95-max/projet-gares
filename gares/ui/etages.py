"""Vue en étages (2,5D) : niveau de chaque zone d'une gare et nom lisible de chaque plateau (sans pygame).

Sources (inventaire validé par le groupe, voir docs/rapport/RAPPORT_NOTES.md « Vue en étages ») :
- quais : tag OSM `level` (n.extra["niveau"]) ;
- zones du modèle (halls, mezzanines, couloirs) : NIVEAUX_ZONES ci-dessous, déduites des accès OSM des quais
  ou du nom de la zone ; `suppose=True` quand le niveau est une hypothèse sans source ;
- commerces, WC, sorties : niveau de la zone à laquelle ils sont reliés (hypothèse) ;
- sorties ajoutées : leur porte peut être à un autre niveau (n.extra["niveau_porte"], OSM).
La numérotation (OSM) est propre à chaque gare : sur les plateaux, le NOM (« quais », « rue », « métro »)
est plus visible que le numéro.
"""
from __future__ import annotations

# suffixe de la zone du modèle -> (niveau OSM de la gare, supposé ?)
NIVEAUX_ZONES: dict[str, dict[str, tuple[float, bool]]] = {
    "GARE_EST": {"H1": (0, False), "H2": (0, False),   # halls : même niveau que les têtes de quai (accès OSM)
                 "C1": (-1, False)},                    # couloir métro : 12 accès souterrains OSM vers -1
    "GARE_MONTPARNASSE": {"H1": (0, False),   # hall Maine : rez-de-chaussée (nom), 13 accès OSM vers 0
                          "A1": (0, False),   # batterie d'ascenseurs : au pied des ascenseurs, dans le hall Maine
                          "C1": (1, False),   # mezzanine : niveau +1 (nom), 31 accès OSM vers 1
                          "H2": (3, False),   # hall Pasteur : niveau 3 (règle du générateur, accès OSM vers 3)
                          "C2": (-1, True)},  # couloir métro : niveau SUPPOSÉ (descend vers Montparnasse-Bienvenüe)
    "GARE_NORD": {"H1": (0, False), "H2": (0, False),   # halls : niveau des têtes de quai (accès OSM vers 0)
                  "C1": (-1.5, False)},                 # mezzanine : niveaux -1 ET -2 réunis (SNCF « Niv-2 »,
                                                        # accès OSM vers -1 et -2) : un seul plateau
    "GARE_LYON": {"H1": (1, False), "H2": (1, False),   # halls : niveau des quais (accès de tête OSM vers 1)
                  "C1": (-1.5, False),                  # salle d'échanges : niveaux -1 et -2 réunis
                  "M1": (2, False),                     # restaurant (étage) : plateau « étage » au-dessus du hall 1
                                                        # (hypothèse du groupe : relié par un escalier, sans numéro)
                  "E3": (-1, True)},                    # accès au parking souterrain : niveau SUPPOSÉ
    "GARE_ST_LAZARE": {"G2": (1, False),               # salle des pas perdus : niveau des quais (accès de tête)
                       "H1": (0, False), "H2": (0, False),   # cours du Havre et de Rome : niveau de la rue
                       "G1": (-1, False),               # galerie commerciale : niveau -1 (nom, portes OSM à -1)
                       "C1": (-2, False)},              # couloir métro / RER E : niveau -2 (nom, portes OSM à -2)
}
# vue Étages : orientation fixe de chaque gare (quarts de tour), la plus lisible (calculée une fois : le moins d’étiquettes cachées)
ROTATION: dict[str, int] = {"GARE_EST": 0, "GARE_MONTPARNASSE": 0, "GARE_NORD": 3, "GARE_LYON": 0, "GARE_ST_LAZARE": 0}

# nom lisible de chaque plateau (numérotation OSM de la gare)
PLATEAUX: dict[str, dict[float, str]] = {
    "GARE_EST": {0: "rue · quais", -1: "métro"},
    "GARE_MONTPARNASSE": {3: "hall Pasteur", 2: "quais", 1: "mezzanine", 0: "rue · hall Maine", -1: "métro"},
    "GARE_NORD": {0: "rue · quais", -1.5: "mezzanine RER", -3: "quais RER B / D"},
    "GARE_LYON": {2: "étage", 1: "quais · halls", -1: "parking", -1.5: "salle d'échanges", -3: "quais RER A / D"},
    "GARE_ST_LAZARE": {1: "quais · pas perdus", 0: "rue · cours", -1: "galerie", -2: "métro · RER E"},
}


def gares_en_etages() -> list[str]:
    return list(NIVEAUX_ZONES)


def niveaux(g, gid: str) -> dict[str, tuple[float, bool]] | None:
    """Niveau de chaque zone (niveau, supposé). None si la gare n'a pas encore de vue en étages.
    O(n · d) : un passage pour les zones connues, puis rattachement des autres à une zone voisine."""
    table = NIVEAUX_ZONES.get(gid)
    if table is None:
        return None
    res: dict[str, tuple[float, bool]] = {}
    for v, n in g.noeuds.items():
        suffixe = v.split("_", 1)[1]
        if n.type == "quai" and n.extra.get("niveau") is not None:
            res[v] = (float(n.extra["niveau"]), False)
        elif suffixe in table:
            z, suppose = table[suffixe]
            res[v] = (float(z), suppose)
    for _ in range(3):   # commerces, WC, sorties : la zone voisine (un hall de préférence)
        for v in g.noeuds:
            if v in res:
                continue
            voisins = sorted((w for w in g.voisinage(v) if w in res),
                             key=lambda w: (g.noeuds[w].type != "carrefour", g.noeuds[w].type != "quai", w))
            if voisins:
                res[v] = res[voisins[0]]
    return res


def nom_plateau(gid: str, z: float) -> str:
    return PLATEAUX.get(gid, {}).get(z, "")


def numero_plateau(z: float) -> str:
    """« niveau 0 », « niveau -1 » (numérotation OSM de la gare)."""
    if z == -1.5:   # deux niveaux réunis dans une seule zone des données
        return "niveaux -1 et -2"
    return f"niveau {z:+g}" if z else "niveau 0"
