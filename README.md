# Gares de Paris : flux, évacuation et graphes

**Site : https://bhszara95-max.github.io/projet-gares/** (rien à installer ; premier chargement d'environ 20 s, avec un écran de chargement et sa barre de progression).
Il occupe toute la fenêtre du navigateur dès l'ouverture ; bouton « Plein écran » (ou touche F) pour tout l'écran.
Chaque page a son adresse, à partager ou à mettre en favori : [#saint-lazare/incendie](https://bhszara95-max.github.io/projet-gares/#saint-lazare/incendie),
`#nord/flux`, `#lyon/itineraires`, `#montparnasse`… (Précédent / Suivant du navigateur fonctionnent). Le bouton « ? », en haut à droite, explique chaque page :
gestes, couleurs, ce qu'on peut cliquer. À la toute première visite, 3 bulles présentent la carte (bouton « Passer »).
Un clic sur un élément de la légende le fait clignoter sur le plan ou la carte.

Projet de théorie des graphes (CY Tech). Le sujet demande de modéliser et simuler une « zone commerciale »
composée de centres. Notre zone : **les 5 grandes gares de Paris** (Nord, Est, Saint-Lazare, Lyon,
Montparnasse). Chaque gare est un macro-nœud qui contient son propre graphe interne.

| Carte de Paris | Incendie | Où suis-je ? |
|---|---|---|
| ![](docs/captures/1_accueil.png) | ![](docs/captures/4_incendie.png) | ![](docs/captures/7_ou_suis_je.png) |

## Ce que fait le projet (suivant les sections du sujet)

| Section | Sur le site |
|---|---|
| **1. La zone** (macro-graphe) | Carte de Paris : 5 gares, 20 sources (parking, gare routière, métro / RER, quartier), liaisons colorées selon leur occupation. |
| **1.2 Itinéraires** | Page Itinéraires : le plus court, le moins encombré et l'accessible (PMR), comparés, avec leurs étapes. |
| **2. Un centre** (graphe interne) | Plan de chaque gare (quais réels, halls, commerces, sorties), en vue Plan ou Étages. |
| **2.5 Simulation de flux** | Page Flux : heure de la journée, jour normal / chargé / exceptionnel ; chaque zone prend la couleur de son occupation (vert, orange, rouge). |
| **3. Incendie** | Page Incendie : un ou plusieurs feux, propagation de la fumée, détecteurs, zones bloquées, évacuation recalculée à chaque pas, bilan. Outil « Où suis-je ? » : l'itinéraire d'un voyageur vers la sortie, qui change avec la fumée. |
| **4. Graphe des propriétés** | Dans le rapport (pas sur le site) ; calculs dans `gares/core/proprietes.py`. |

Le détail exigence par exigence (site, rapport, tests) est dans [`docs/rapport/CONSIGNES.md`](docs/rapport/CONSIGNES.md).

## Lancer l'appli en local (si le site n'est pas accessible)

L'application complète tourne aussi sur l'ordinateur, sans internet, avec exactement les mêmes pages que le site.
Il faut Python 3.11 ou plus récent (https://www.python.org/downloads/ ; sous Windows, cocher « Add Python to PATH »).
Dans un terminal, depuis le dossier du projet :

```bash
python -m venv .venv
.venv\Scripts\activate              # Windows ; macOS / Linux : source .venv/bin/activate
pip install -r requirements.txt
python -m gares                     # plein écran ; Échap : retour à la carte ; F : sortir du plein écran
python -m gares --fenetre           # dans une fenêtre
```

Pour fermer : Alt + F4 (ou sortir du plein écran avec F, puis fermer la fenêtre). Le site, lui, n'a besoin que d'un navigateur.

## Installation

Python 3.11 ou plus récent.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python -m gares               # l'application, directement en plein écran (--fenetre : dans une fenêtre)
pytest                        # les tests
python -m gares --captures    # captures de docs/captures/ (--planches : planche_jour / planche_nuit)
python -m gares --mesure      # temps de chaque changement de page (sur le site : ajouter #mesure à l'adresse)
```

Version web en local : `python scripts/preparer_web.py && python -m pygbag --ume_block 0 --template web/modele_pygbag.tmpl build/site`, puis
http://localhost:8000. Le site en ligne est reconstruit à chaque push (`.github/workflows/web.yml`).

## Structure du code

| Dossier | Contenu |
|---|---|
| `gares/core/` | algorithmes, sans interface : graphe, itinéraires, flux, fumée, graphe des propriétés |
| `gares/ui/` | interface pygame : carte, plans de gare, pages, caméra, « Où suis-je ? » |
| `gares/data/` | données JSON (macro-graphe, graphes internes, propriétaires, extraits OSM et données ouvertes) |
| `scripts/` | génération et validation des données, extraction OSM et SNCF / IDFM, préparation du site |
| `tests/` | tests unitaires (`pytest`) |
| `assets/` | polices |
| `web/` | modèle de page de la version web (pygbag), qui demande le plein écran au premier clic |
| `docs/rapport/` | notes du rapport, corrections des données, conventions graphiques, consignes du sujet |
| `docs/rendu_intermediaire/` | planches du rendu intermédiaire |
| `docs/captures/` | une capture par page, le plan de chaque gare, les planches jour et nuit |

## Algorithmes (codés à la main)

- **Dijkstra** avec tas, O((n + m) log n) : itinéraires selon trois coûts (plus court, moins encombré, accessible) et évacuation vers la sortie la plus proche.
- **Simulation de flux** en temps discret : capacités des zones et des couloirs respectées à chaque pas.
- **Automate cellulaire** pour la fumée (diffusion α, seuils θ1 enfumé / θ2 bloqué, retard δ sans détecteur).
- **Parcours en largeur** (connexité), **Tarjan** (points d'articulation, composantes fortement connexes), **Kahn** (acyclicité du graphe réduit).

Justifications, complexités et réponses aux questions du sujet : [`docs/rapport/RAPPORT_NOTES.md`](docs/rapport/RAPPORT_NOTES.md).

## Données et licences

- **OpenStreetMap** (© contributeurs OpenStreetMap, [ODbL](https://opendatacommons.org/licenses/odbl/)) : positions des gares et des sources, distances à pied, quais, portes, Seine, fond de carte. Extraits une fois par `scripts/extraire_osm.py` ; l'application ne fait aucun appel réseau.
- **SNCF** (fréquentation, équipements, accessibilité) : [ODbL](https://data.sncf.com/pages/licence).
- **Île-de-France Mobilités** : profils horaires et accessibilité sous [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/) ; GTFS sous Licence Mobilités.
- Flux, capacités et liaisons entre gares : estimations du groupe ; les propriétaires (section 4) sont fictifs. Changements de données : [`docs/rapport/CORRECTIONS.md`](docs/rapport/CORRECTIONS.md).
- Polices Space Grotesk et JetBrains Mono (licence OFL).

## Tests

`pytest` lance 370 tests : algorithmes comparés à networkx, invariants de capacité, conservation des voyageurs,
fumée et évacuation, format JSON imposé (section 2.3), données réelles, interface (pages, caméra, « Où suis-je ? »).

## Groupe

- Fatma Ben Hadj Slama
- Michelle Guillas Barenton
- Kaoutar Sahnoun
- Maximilien Wozniak
