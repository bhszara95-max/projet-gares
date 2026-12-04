"""Conventions de l'interface : glossaire, noms, formats des nombres. Sans pygame (testable).

Règle : tout texte montré à l'écran passe par ces noms et ces fonctions. Le détail et les raisons
sont dans docs/rapport/CONVENTIONS.md (glossaire, formats, palette, légende).
"""
from __future__ import annotations

from . import config

# --- noms des gares : court (cartes, menus, fil d'Ariane) et long (titres, infobulles) ---------------
NOMS_COURTS = {"GARE_NORD": "Nord", "GARE_EST": "Est", "GARE_ST_LAZARE": "Saint-Lazare", "GARE_LYON": "Lyon",
               "GARE_MONTPARNASSE": "Montparnasse"}
NOMS_LONGS = {"GARE_NORD": "Gare du Nord", "GARE_EST": "Gare de l'Est", "GARE_ST_LAZARE": "Gare Saint-Lazare",
              "GARE_LYON": "Gare de Lyon", "GARE_MONTPARNASSE": "Gare Montparnasse"}

# --- types de zones (nœuds du plan) et de sources, tels qu'affichés --------------------------------------
ZONES = {"quai": "quai", "carrefour": "hall", "magasin": "commerce", "sanitaire": "sanitaires", "sortie": "sortie"}
SOURCES = {"parking": "Parking", "quartier": "Quartier (à pied)", "gare_RER": "Métro / RER",
           "gare_routiere": "Bus / taxis"}
STATUTS = {"libre": "libre", "enfumé": "zone enfumée", "bloqué": "zone bloquée"}

# --- glossaire : (terme retenu, définition, mots à ne plus employer) ---------------------------------------
GLOSSAIRE = [
    ("voyageurs", "les personnes simulées (dans une gare ou entre les gares)", ["personnes", "gens", "usagers", "pers"]),
    ("occupation", "part de la capacité d'une zone utilisée à un instant, en %", ["taux", "τ", "densité", "charge"]),
    ("capacité", "nombre maximal de voyageurs dans une zone, ou par minute dans un couloir", ["cap", "c_max"]),
    ("zone", "un lieu du plan : quai, hall, commerce, sanitaires, sortie", ["nœud", "sommet"]),
    ("couloir", "le passage entre deux zones (escalier, escalator, rampe, ascenseur compris)", ["arête", "lien"]),
    ("quai", "là où l'on monte dans le train", ["voie (pour le quai)"]),
    ("hall", "grande zone de circulation", ["carrefour", "salle"]),
    ("commerce", "boutique, restauration, presse", ["magasin", "boutique"]),
    ("sortie", "accès vers l'extérieur de la gare (rue, parking, bus, métro / RER)", ["issue"]),
    ("itinéraire", "le chemin calculé d'un départ à une arrivée", ["chemin", "trajet", "parcours"]),
    ("étape", "une partie de l'itinéraire faite avec un seul moyen (à pied, une ligne)", ["tronçon", "segment"]),
    ("liaison", "une ligne qui relie deux gares sans correspondance (métro, RER, bus, à pied)", ["connexion", "arête"]),
    ("accessible", "praticable en fauteuil roulant (PMR : personne à mobilité réduite)", ["adapté"]),
    ("feu", "le départ de l'incendie", ["foyer", "source"]),
    ("fumée", "ce qui se propage depuis le feu", ["niveau de fumée f"]),
    ("zone enfumée", "fumée présente : on peut encore passer, mais plus lentement", ["θ1"]),
    ("zone bloquée", "trop de fumée : on ne peut plus passer", ["θ2", "infranchissable"]),
    ("détecteur", "détecteur de fumée d'une zone", ["capteur"]),
    ("alarme", "le moment où l'évacuation commence", ["déclenchement"]),
    ("évacués", "voyageurs sortis de la gare après l'alarme", ["sortis"]),
    ("bloqués", "voyageurs qui ne peuvent plus atteindre aucune sortie", ["piégés"]),
]
MOTS_INTERDITS = sorted({m for _, _, mots in GLOSSAIRE for m in mots if len(m) > 2 and " " not in m
                         and m not in ("taux", "source", "chemin", "sortis", "lien", "salle", "cap")})


# --- formats ---------------------------------------------------------------------------------------------------
def nombre(x: float, decimales: int = 0) -> str:
    """4257.3 -> « 4 257 » ; (1.5, 1) -> « 1,5 ». Espace entre milliers, virgule décimale."""
    s = f"{x:,.{decimales}f}"
    return s.replace(",", " ").replace(".", ",")


def pourcent(fraction: float, strict: bool = False) -> str:
    """0.853 -> « 85 % » (entier, espace avant %). strict : un total incomplet n'affiche jamais « 100 % »
    (0.999 -> « 99 % »), ni un reste non nul « 0 % » (0.001 -> « 1 % »)."""
    p = round(100 * fraction)
    if strict and 0 < fraction < 1:
        p = min(99, max(1, p))
    return f"{p} %"


def duree(minutes: float) -> str:
    """6.33 -> « 6 min 20 » ; 7.7 -> « 7 min 40 » ; 0.5 -> « 30 s » ; 65 -> « 1 h 05 ». Arrondie aux 10 s."""
    s = round(minutes * 6) * 10
    if s < 60:
        return f"{s} s"
    m, s = divmod(s, 60)
    if m >= 60:
        h, m = divmod(m, 60)
        return f"{h} h {m:02d}"
    return f"{m} min {s:02d}" if s else f"{m} min"


def duree_trajet(minutes: float) -> str:
    """Durée d'un itinéraire : à la minute près au-delà de 10 min (« 42 min »), sinon en min et s (« 3 min 40 »)."""
    return duree(round(minutes)) if minutes >= 10 else duree(minutes)


def distance(km: float) -> str:
    """0.65 -> « 650 m » (arrondi à 10 m) ; 5.83 -> « 5,8 km »."""
    if km < 1:
        return f"{round(km * 100) * 10} m"
    return f"{nombre(km, 1)} km"


def heure(h: float) -> str:
    """8 -> « 8 h » ; 18.5 -> « 18 h 30 »."""
    m = round((h % 1) * 60)
    return f"{int(h)} h" if m == 0 else f"{int(h)} h {m:02d}"


def voyageurs(n: float) -> str:
    """Accord : 1 -> « voyageur », 0 ou 2+ -> « voyageurs »."""
    return "voyageur" if round(n) == 1 else "voyageurs"


def debit(par_minute: float) -> str:
    """12.4 -> « 12 voyageurs/min »."""
    return f"{nombre(par_minute)} voyageurs/min"


def facteur(x: float) -> str:
    """1.0 -> « × 1,0 »."""
    return f"× {nombre(x, 1)}"


def seuils_occupation() -> list[tuple[float, str]]:
    """Les 3 classes d'occupation (valeur représentative, libellé) d'après config : une seule source."""
    o, r = config.SEUIL_ORANGE, config.SEUIL_ROUGE
    return [(o / 2, f"moins de {pourcent(o)}"), ((o + r) / 2, f"{round(100 * o)} à {pourcent(r)}"),
            ((1 + r) / 2, f"{pourcent(r)} et plus")]


def phrase_bilan(sim) -> str:
    """Bilan d'évacuation en une phrase. La durée est TOUJOURS donnée avec le nombre de voyageurs bloqués
    (une évacuation plus courte peut seulement vouloir dire plus de bloqués). Chiffres arrondis cohérents :
    évacués + bloqués + en attente d'assistance = présents à l'alarme.
    « En 6 min 20 : 95 % des voyageurs évacués, 115 voyageurs bloqués dans « X » (la fumée a coupé ses 7 couloirs). »
    Les voyageurs en fauteuil qui ne peuvent sortir qu'en ascenseur (pas d'ascenseur en évacuation) sont
    « en attente d'assistance », comptés à part des bloqués."""
    c_ = sim.compteurs
    presents = c_.presents_alarme or (c_.evacues + sim.total())
    bloques = {v: sim.bloques.get(v, 0.0) + sim.pieges_couloir.get(v, 0.0)
               for v in set(sim.bloques) | set(sim.pieges_couloir)}
    n_pres, n_bl = round(presents), round(sum(bloques.values()))
    n_as = round(sum(getattr(sim, "attente_assistance", {}).values()))
    d = duree(sim.dt * (c_.t_fin_evacuation - c_.t_alarme))
    assistance = (f" ; {nombre(n_as)} {voyageurs(n_as)} en fauteuil en attente d'assistance (pas d'ascenseur "
                  f"pendant une évacuation)" if n_as >= 1 else "")
    pct = pourcent((n_pres - n_bl - n_as) / n_pres if n_pres else 1, strict=True)
    if n_bl < 1:
        if n_as < 1:
            return f"En {d} : tous les voyageurs évacués, aucun bloqué."
        return f"En {d} : {pct} des voyageurs évacués, aucun bloqué{assistance}."
    ou = max(bloques, key=bloques.get)
    nom = sim.g.noeuds[ou].nom if ou in sim.g.noeuds else ou
    k = sum(1 for a in sim.g.aretes if ou in (a.source, a.cible))
    raison = "son seul couloir" if k == 1 else f"ses {k} couloirs"
    return (f"En {d} : {pct} des voyageurs évacués, {nombre(n_bl)} {voyageurs(n_bl)} "
            f"{'bloqué' if n_bl == 1 else 'bloqués'} dans « {nom} » (la fumée a coupé {raison}){assistance}.")


def arrondir_plus_fort_reste(valeurs: dict, total: int | None = None) -> dict:
    """Entiers dont la somme vaut exactement `total` (par défaut, la somme arrondie) : chaque valeur garde sa
    partie entière, puis les unités qui manquent vont aux plus forts restes (méthode du plus fort reste).
    Sert aux pastilles « N bloqués » du bilan : leur somme est le nombre de bloqués de la phrase. O(k log k)."""
    if total is None:
        total = round(sum(valeurs.values()))
    base = {k: int(v // 1) for k, v in valeurs.items()}
    manque = total - sum(base.values())
    for k in sorted(valeurs, key=lambda k: (-(valeurs[k] - base[k]), str(k)))[:max(0, manque)]:
        base[k] += 1
    return base


def numero_quai(voies: list) -> str:
    """Numéro écrit à la tête d'un quai : « 5–6 », ou « sans n° » si OSM ne donne pas ses voies."""
    return "–".join(voies) if voies else "sans n°"


def nom_sortie(nom: str) -> str:
    """Nom écrit sous le picto de sortie : le lieu seul (« Sortie rue de Maubeuge » -> « Rue de Maubeuge »),
    le picto disant déjà « sortie ». Un nom qui commence ensuite par un chiffre est gardé en entier."""
    for prefixe in ("Sorties ", "Sortie "):
        if nom.startswith(prefixe):
            reste = nom[len(prefixe):]
            if reste and not reste[0].isdigit():
                return reste[:1].upper() + reste[1:]
    return nom


def nom_gare(gid: str, long: bool = False) -> str:
    return (NOMS_LONGS if long else NOMS_COURTS).get(gid, gid)


def nom_source(type_source: str, gid: str) -> str:
    """« Parking · Nord »."""
    return f"{SOURCES.get(type_source, type_source)} · {nom_gare(gid)}"
