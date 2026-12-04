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
python -m gares               # l'application, en plein écran (--fenetre : dans une fenêtre)
pytest                        # 373 tests unitaires
python -m gares --captures    # régénère les captures de docs/captures/
python -m gares --gestes      # journal des gestes du pavé tactile (diagnostic)
python -m gares --planches    # chaque page (jour / nuit) + planche_jour.png et planche_nuit.png (docs/captures/pages/)
```

### Visite 3D (PC seulement, optionnelle, en bonus)

Figée dans son état « J2 » : elle n'évolue plus (pas de mode Flux ni Incendie en 3D, pas de version web).

Une visite à la première personne des 5 gares, construite à partir des mêmes données : niveaux, quais
réels OpenStreetMap, halls, escaliers, sorties avec le nom du lieu. L'ambiance est un décor qui ne change
aucune donnée : verrière (arches, piliers, vitrage) et murs d'après le contour OSM du bâtiment, voies
(ballast, traverses, rails), quelques trains génériques garés, marches avec liseré jaune, panneaux de
voies et de sorties, bancs, tableau des départs, ciel, soleil avec ombres et léger brouillard.
Couleurs : la palette 3D de `docs/CONVENTIONS.md`. Elle n'existe pas dans la version web.

```bash
uv pip install --python C:\venvs\gares ursina   # ou : pip install ursina (dépendance OPTIONNELLE)
python -m gares.visite3d            # Gare de l'Est
python -m gares.visite3d est        # nom de la gare : est, nord, lyon, saint-lazare, montparnasse
python -m gares.visite3d est --mesure 5                      # marche seul 5 s, affiche les images par seconde
python -m gares.visite3d est --mesure 3 --vue 0 --capture docs/captures/22_visite3d_est_hall.png
                                    # --vue N : N-ième point du menu ; --vue escalier : en haut d'un escalier
```

Z Q S D (ou W A S D) + souris pour marcher, Maj pour courir, Échap pour le menu (se téléporter vers
un hall ou un quai, quitter). En haut à droite, la mini-carte montre votre position.
Sans Ursina, l'appli, le site et les tests marchent normalement.

| Gare de l'Est : quai | hall | escalier vers le métro |
|---|---|---|
| ![](docs/captures/21_visite3d_est_quai.png) | ![](docs/captures/22_visite3d_est_hall.png) | ![](docs/captures/23_visite3d_est_escalier.png) |

| Nord | Lyon | Saint-Lazare | Montparnasse |
|---|---|---|---|
| ![](docs/captures/24_visite3d_nord.png) | ![](docs/captures/25_visite3d_lyon.png) | ![](docs/captures/26_visite3d_saint_lazare.png) | ![](docs/captures/27_visite3d_montparnasse.png) |

Fluidité mesurée sur notre PC en marchant : de 64 à 129 images par seconde selon la gare (objectif : 30).

### Données (seulement pour changer les données)

```bash
python scripts/generer_donnees.py          # régénère les JSON (utilise gares/data/osm/ s'il existe)
python scripts/valider.py                  # vérifie les JSON
python scripts/visualiser.py               # planches PNG des gares
python scripts/extraire_osm.py             # re-télécharge OpenStreetMap (internet, ~30 min la 1re fois)
python scripts/extraire_osm.py --seine-seule   # recalcule le tracé de la Seine, SANS internet
python scripts/extraire_osm.py --quais         # quais des gares (railway=platform), internet
python scripts/extraire_osm.py --entrees       # portes des gares (railway=train_station_entrance), internet
python scripts/extraire_osm.py --fond-carte    # fond réaliste de Paris (rues, voies ferrées, parcs), internet
python scripts/extraire_osm.py --plans         # contours des gares (pour comparer les longueurs), internet
python scripts/positions_reelles.py --comparer # position réelle des zones (couche visuelle) + tableau des longueurs
python scripts/extraire_opendata.py            # données SNCF / IDFM, SANS internet (lit data_brut/)
```

`extraire_osm.py` a besoin de `osmnx geopandas shapely` (pas l'application). Il garde ses téléchargements en cache dans `~/.cache/osmnx_gares` : un deuxième lancement va beaucoup plus vite.

Il faut **Python 3.11 ou plus récent**. L'application est 100 % Python : **pygame-ce** pour l'interface, et les algorithmes sont codés à la main.

### Données ouvertes SNCF et IDFM (facultatif)

`scripts/extraire_opendata.py` ne se connecte pas à internet : il lit des fichiers téléchargés à la main dans un dossier `data_brut/` à la racine (ignoré par git), puis écrit de petits JSON dans `gares/data/opendata/`. Ensuite, lancer `python scripts/generer_donnees.py`. Chaque fichier est facultatif : sans lui, l'appli garde ses valeurs actuelles.

| # | Jeu de données | Page | Fichier à mettre dans `data_brut/` |
|---|---|---|---|
| a | SNCF — Fréquentation en gares | [ressources.data.sncf.com/explore/dataset/frequentation-gares](https://ressources.data.sncf.com/explore/dataset/frequentation-gares/export/) | export **CSV** : `frequentation-gares.csv` |
| b | IDFM — Validations sur le réseau ferré : profils horaires par jour type (trimestre le plus récent) | [data.iledefrance-mobilites.fr/…/validations-reseau-ferre-profils-horaires-par-jour-type-2eme-trimestre](https://data.iledefrance-mobilites.fr/explore/dataset/validations-reseau-ferre-profils-horaires-par-jour-type-2eme-trimestre/export/) | export **CSV** : `validations-reseau-ferre-profils-horaires-par-jour-type-2eme-trimestre.csv` |
| c | IDFM — Horaires prévus sur les lignes de transport en commun (GTFS, contient `shapes.txt`) | lien direct : [IDFM-gtfs.zip](https://eu.ftp.opendatasoft.com/stif/GTFS/IDFM-gtfs.zip) (~145 Mo) | `IDFM-gtfs.zip` |
| c′ | IDFM — Tracés des lignes (inutile : le GTFS contient déjà `shapes.txt` ; gardé en secours) | [data.iledefrance-mobilites.fr/…/traces-des-lignes-de-transport-en-commun-idfm](https://data.iledefrance-mobilites.fr/explore/dataset/traces-des-lignes-de-transport-en-commun-idfm/export/) | export **GeoJSON** : `traces-des-lignes-de-transport-en-commun-idfm.geojson` |
| d | SNCF — État de fonctionnement des équipements d'élévatique en gare | [ressources.data.sncf.com/explore/dataset/etat-fonctionnement-elevatique-gare](https://ressources.data.sncf.com/explore/dataset/etat-fonctionnement-elevatique-gare/export/) | export **CSV** : `etat-fonctionnement-elevatique-gare.csv` |
| d | SNCF — Gares de voyageurs (relie les équipements aux gares ; colonnes `Nom_Gare`, `Id_Gare`, `Code_UIC`…) | [data.gouv.fr/datasets/gares-de-voyageurs-1](https://www.data.gouv.fr/datasets/gares-de-voyageurs-1) | `gares-de-voyageurs.csv` |
| d | IDFM — Accessibilité en gare | [data.iledefrance-mobilites.fr/…/accessibilite-en-gare](https://data.iledefrance-mobilites.fr/explore/dataset/accessibilite-en-gare/export/) | export **CSV** : `accessibilite-en-gare.csv` |
| d′ | SNCF — Accessibilité des gares (NeTEx, 16 Mo, facultatif) | [data.gouv.fr/datasets/accessibilite-des-gares](https://www.data.gouv.fr/datasets/accessibilite-des-gares/) | `SNCF_GC_accessibilite_gares.xml` |

Les quais (e) viennent d'OpenStreetMap : `python scripts/extraire_osm.py --quais`.

## Navigation

**Accueil (Paris)** : les 5 gares. Un clic sur une gare ouvre **le plan de la gare** (animé), avec des raccourcis vers :

| Groupe | Pages |
|---|---|
| Simulation | Flux de voyageurs · Incendie & évacuation |
| Itinéraires | Chemin le plus court · Chemin le moins encombré · Chemin accessible PMR |

Le site ne montre que ce qu'on manipule. Les justifications (fonctions de coût, complexités, seuils, JSON, section 4) sont dans le **rapport papier** : voir `docs/RAPPORT_NOTES.md`.

**Incendie** : un sélecteur en haut à droite choisit ce que fait un clic sur le plan. « Allumer un feu » : chaque clic
ajoute un foyer (un nouveau clic le retire), puis Lecture lance l'incendie ; les 3 scénarios restent. « Où suis-je ? » :
l'épingle ci-dessous.

![](docs/captures/34_incendie_deux_foyers.png)

**Où suis-je ?** Sur la vue de la gare et sur la page Incendie (outil « Où suis-je ? »), cliquez une zone : une épingle « Vous êtes ici »
apparaît, avec l'itinéraire vers la sortie (trait épais à flèches, en Plan comme en Étages). À droite : la sortie,
la distance et le temps de marche, les étapes numérotées. Case « en fauteuil » : itinéraire accessible, sans
escalier. « Suivre » : un petit personnage marche jusqu'à la sortie et la caméra l'accompagne (Pause / Reprendre) ; 10 s
réelles pour 1 min simulée, réglable × 0,5 / × 1 / × 2 (la simulation suit cette vitesse).
Pendant un incendie, l'itinéraire est recalculé à chaque pas avec ce que le voyageur sait (information locale ou
globale) ; chaque changement est expliqué (« Itinéraire modifié : Cour de Rome enfumée, nouvel itinéraire par
Quai 27 ») et gardé dans l'historique. Sans sortie possible : « restez dans … et attendez les secours ».

| Épingle et itinéraire | En étages | Suivre (Plan) |
|---|---|---|
| ![](docs/captures/28_ou_suis_je_plan.png) | ![](docs/captures/29_ou_suis_je_etages.png) | ![](docs/captures/30_ou_suis_je_suivre_plan.png) |

| Suivre (Étages, changement de niveau) | Itinéraire modifié par la fumée | Même chose en étages |
|---|---|---|
| ![](docs/captures/31_ou_suis_je_suivre_etages.png) | ![](docs/captures/32_ou_suis_je_fumee_plan.png) | ![](docs/captures/33_ou_suis_je_fumee_etages.png) |

**Raccourcis** : `↑` `↓` page précédente / suivante · `Échap` retour à Paris · `Espace` lecture · `←` `→` pas · `T` thème · `F` plein écran.

**Zoom** (carte et plans), comme Google Maps : glisser à deux doigts sur le pavé tactile = déplacer · pincer = zoom sous le curseur (écarter les doigts = zoomer, rapprocher = dézoomer, × 1 à × 6) · molette de souris = zoom · cliquer-glisser = déplacer · double-clic sur le fond = zoomer · « Recentrer » en bas à gauche après un zoom · `0` recentrer. Les textes gardent leur taille : au zoom, plus de détails apparaissent.

| | |
|---|---|
| ![](docs/captures/02_g_flux.png) | ![](docs/captures/04_f_sim.png) |
| ![](docs/captures/05_itineraire_court.png) | ![](docs/captures/08_incendie_nuit.png) |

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
- **Données SNCF** (fréquentation, équipements, gares de voyageurs, NeTEx accessibilité) : SNCF Gares & Connexions, sous licence [ODbL](https://data.sncf.com/pages/licence).
- **Données Île-de-France Mobilités** : profils horaires et accessibilité en gare sous [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/) ; GTFS sous [Licence Mobilités (IDFM)](https://cloud.fabmob.io/s/eYWWJBdM3fQiFNm) ; tracés des lignes sous ODbL.
- Toutes les sources, avec leur licence et leur présence ou non, sont listées dans l'écran **« Sources »** de l'appli (petit lien en bas du menu).
- **Polices** : Space Grotesk et JetBrains Mono, sous licence OFL (voir `assets/polices`).
- Les propriétaires de la section 4 sont **fictifs**.
