# Gares de Paris : flux, évacuation et graphes

**▶ Essayer dans le navigateur : https://bhszara95-max.github.io/projet-gares/** (rien à installer ; le premier chargement prend une vingtaine de secondes)

Projet de théorie des graphes (CY Tech). Il s'agit de modéliser et simuler une « zone commerciale ». Notre adaptation porte sur **les 5 grandes gares de Paris**, chacune vue comme un macro-nœud qui contient son propre graphe interne.

![Accueil](docs/captures/00_accueil.png)

## Lancer

```bash
uv venv --python 3.12 C:\venvs\gares            # environnement HORS de OneDrive
uv pip install --python C:\venvs\gares -r requirements.txt
C:\venvs\gares\Scripts\python -m gares
# ou, si l'environnement est activé :
python -m gares               # l'application
pytest                        # 69 tests unitaires
python -m gares --captures    # régénère les captures de docs/captures/
```

### Données (seulement pour changer les données)

```bash
python scripts/generer_donnees.py          # régénère les JSON (utilise gares/data/osm/ s'il existe)
python scripts/valider.py                  # vérifie les JSON
python scripts/visualiser.py               # planches PNG des gares
python scripts/extraire_osm.py             # re-télécharge OpenStreetMap (internet, ~30 min la 1re fois)
python scripts/extraire_osm.py --seine-seule   # recalcule le tracé de la Seine, SANS internet
```

`extraire_osm.py` a besoin de `osmnx geopandas shapely` (pas l'application). Il garde ses téléchargements en cache dans `~/.cache/osmnx_gares` : un deuxième lancement va beaucoup plus vite.

Il faut **Python 3.11 ou plus récent**. L'application est 100 % Python : **pygame-ce** pour l'interface, et les algorithmes sont codés à la main.

## Navigation

**Accueil (Paris)** : les 5 gares. Un clic sur une gare ouvre **le plan de la gare** (animé), avec des raccourcis vers :

| Groupe | Pages |
|---|---|
| Simulation | Flux de voyageurs · Incendie & évacuation |
| Itinéraires | Chemin le plus court · Chemin le moins encombré · Chemin accessible PMR |

Le site ne montre que ce qu'on manipule. Les justifications (fonctions de coût, complexités, seuils, JSON, section 4) sont dans le **rapport papier** : voir `docs/RAPPORT_NOTES.md`.

**Raccourcis** : `↑` `↓` page précédente / suivante · `Échap` retour à Paris · `Espace` lecture · `←` `→` pas · `T` thème · `D` daltonien · `F` plein écran.

| | |
|---|---|
| ![](docs/captures/02_g_flux.png) | ![](docs/captures/04_f_sim.png) |
| ![](docs/captures/05_z_court.png) | ![](docs/captures/08_incendie_nuit.png) |

## Organisation

```
gares/core/     algorithmes purs : graphe, chemins (Dijkstra), flux, fumée, propriétés (Tarjan, CFC, Kahn)
gares/ui/       interface pygame : app (navigation), vue carte, vue gare, widgets
gares/data/     JSON (format imposé, section 2.3), contours de Paris, Seine
gares/data/osm/ données OpenStreetMap extraites (positions, distances à pied, Seine)
scripts/        génération / validation des données, planches PNG, extraction OSM
tests/          pytest (networkx sert de référence)
docs/           notes pour le rapport, corrections, captures
```

Les justifications, les complexités et les réponses aux questions du sujet sont dans [`docs/RAPPORT_NOTES.md`](docs/RAPPORT_NOTES.md).

## Version web

[pygbag](https://pypi.org/project/pygbag/) fait tourner l'application dans un navigateur (Python compilé en WebAssembly). `main.py` sert de point d'entrée et la boucle principale est asynchrone.

À chaque push sur `main`, le workflow `.github/workflows/web.yml` construit la version web et la publie sur GitHub Pages. Pour la tester en local :

```bash
pip install pygbag
python scripts/preparer_web.py      # build/site : seulement ce que l'appli lit (pas tests/, docs/, scripts/)
python -m pygbag --ume_block 0 build/site   # puis ouvrir http://localhost:8000 (#debug pour voir les erreurs)
```

## Données et crédits

- **Contours des arrondissements** : Ville de Paris, via le projet *click_that_hood*.
- **Données OpenStreetMap** : © contributeurs OpenStreetMap, sous licence [ODbL](https://opendatacommons.org/licenses/odbl/). Ces données donnent la position des gares et de leurs sources, les distances à pied (réseau piéton OSM) et le tracé de la Seine. Elles sont extraites une fois par `scripts/extraire_osm.py` dans `gares/data/osm/`, et la mention est visible sur la carte de l'application. Le détail (ce qui vient d'OSM, ce qui reste estimé) est dans [`docs/CORRECTIONS.md`](docs/CORRECTIONS.md). Sans ce dossier, l'application utilise des valeurs estimées et un tracé de la Seine fait à la main.
- **Polices** : Space Grotesk et JetBrains Mono, sous licence OFL (voir `assets/polices`).
- Les propriétaires de la section 4 sont **fictifs**.
