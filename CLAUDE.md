# CLAUDE.md — Projet Graphes : les gares de Paris

> Claude Code lit ce fichier automatiquement au début de chaque session. Il donne le contexte du projet et les règles à respecter quand on modifie quelque chose.
> **Garde-le à jour** : si tu changes la structure, une convention ou une commande, mets ce fichier à jour dans le même commit.

---

## Le projet en bref

Il s'agit d'un projet d'école en théorie des graphes : CY Tech, double diplôme ingénieur informatique + design. Le sujet complet est dans `docs/ref/projet_3.pdf`.

Le sujet parle d'une « zone commerciale composée de centres ». Notre adaptation, ce sont **les 5 grandes gares de Paris** : Nord, Est, Saint-Lazare, Lyon et Montparnasse.

- **Macro-graphe** : nœuds sources (parking, gare routière, RER/métro, quartier) → gares (macro-nœuds), avec des connexions inter-gares par lignes de métro.
- **Graphe interne** de chaque gare : magasins, sanitaires, carrefours, sorties (et éventuellement quais et halls).
- **Fonctionnalités** :
  - itinéraires (le plus court, le moins encombré, PMR) ;
  - simulation de flux en temps discret ;
  - incendie (diffusion de fumée, blocage, évacuation recalculée) ;
  - graphe des propriétés.
- **Le design compte autant que l'algo** : le rendu visuel doit rester très soigné et ne jamais ressembler à un template.

Les documents de référence sont dans `docs/ref/` : le sujet, nos notes de départ et notre carte de Paris. Ce dossier reste **local** : il est dans `.gitignore` et n'est pas publié sur GitHub. Rien dans le code ni dans les tests ne doit en dépendre.

## Commandes

```bash
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -r requirements.txt                      # installer les dépendances
python -m gares                                      # lancer l'application (plein écran ; --fenetre : dans une fenêtre)
python -m gares --captures                           # régénérer docs/captures/
python -m gares --planches                           # pages jour / nuit + planches (docs/captures/pages/)
python -m gares --palette                            # écran de test des conventions (palette, légende, formats)
python -m gares.visite3d [est|nord|lyon|saint-lazare|montparnasse]   # visite 3D (bonus, figée à J2), PC seulement (pip install ursina, optionnel)
pytest                                               # tests unitaires
python scripts/generer_donnees.py                    # régénérer les JSON (lit gares/data/osm/ s'il existe)
python scripts/extraire_osm.py                       # re-télécharger les données OpenStreetMap (internet)
python scripts/extraire_osm.py --seine-seule         # recalculer seine_carte.json, sans internet
python scripts/extraire_osm.py --quais               # quais des gares -> gares/data/osm/quais.json (internet)
python scripts/extraire_osm.py --entrees             # portes des gares -> gares/data/osm/entrees.json (internet)
python scripts/extraire_osm.py --fond-carte          # fond réaliste de Paris -> carte_fond.json (internet)
python scripts/extraire_osm.py --plans               # fond des gares -> plans_fond.json (internet ; plus affiché, sert au tableau des longueurs)
python scripts/positions_reelles.py --comparer       # positions réelles des zones -> positions.json + tableau des longueurs (sans internet)
python scripts/orientation_etages.py                 # vue Étages : orientation la plus lisible de chaque gare (-> ROTATION)
python scripts/extraire_opendata.py                  # SNCF / IDFM -> gares/data/opendata/ (lit data_brut/, sans internet)
python scripts/preparer_web.py && python -m pygbag --ume_block 0 build/site   # version web en local (http://localhost:8000)
                                                     # publiée sur GitHub Pages par .github/workflows/web.yml à chaque push
```
Python 3.11+. Tout le projet est **100 % Python** : pas de JavaScript, pas de HTML écrit à la main.
> Si une commande change, mets cette section à jour.

## Structure

```
gares/core/      algorithmes purs (aucun import pygame) : graphe.py, chemins.py, flux.py, fumee.py, proprietes.py
gares/data/      JSON : macro-graphe, graphes internes des gares, proprietaires.json
gares/ui/        app.py (navigation accueil → gare → pages, menu, fil d'Ariane, timeline, mise à l'échelle)
                 guide.py (« Où suis-je ? », pur : épingle, chemin vers la sortie, Suivre, changements),
                 reponses.py (carte d'itinéraire), vue_carte.py, vue_gare.py, camera.py (zoom), fond_cache.py (fond en image), etages.py (niveaux),
                 widgets.py, particules.py, rendu.py (primitives de dessin), scenario.py (historique)
gares/visite3d/  visite 3D à la première personne (PC seulement) : geometrie.py (pur : données -> sols, quais, rampes,
                 marches, panneaux, décor : verrière, murs OSM, voies, trains, bancs, tableau ; testé sans fenêtre),
                 rendu.py (Ursina : maillages fusionnés par matériau, shader soleil + ambiante + ombres + brouillard,
                 ciel, marche, mini-carte, menu Échap)
gares/style.py   tokens de design (couleurs, polices, espacements, durées, easings)
gares/config.py  paramètres (seuils τ, α, θ1, θ2, δ, Δt, vitesse, heure simulée)
gares/opendata.py  chargement des données ouvertes (sans pygame), avec repli si un fichier manque
gares/fond.py    fond réaliste OSM (carte, plans, positions réelles), sans pygame, None si un fichier manque
gares/conventions.py  glossaire, noms des gares, formats (nombres, %, durées, distances) — voir docs/CONVENTIONS.md
gares/data/opendata/  frequentation.json, profils_horaires.json, lignes.json, accessibilite.json (SNCF / IDFM)
data_brut/       fichiers SNCF / IDFM téléchargés à la main (NON versionné, liste dans le README)
gares/data/osm/  extraits OpenStreetMap : distances.json (positions, distances à pied, règles appliquées),
                 gares.geojson, sources.geojson, seine.geojson, seine_carte.json (Seine prête pour la carte),
                 quais.json (quais réels et leurs accès, extraire_osm.py --quais), journal_quais.json (quais / accès écartés),
                 entrees.json (portes réelles des gares, extraire_osm.py --entrees),
                 carte_fond.json (fond réaliste de la carte de Paris : couche visuelle seulement),
                 plans_fond.json, positions.json (plus lus par l'appli : comparaison des longueurs, RAPPORT_NOTES)
scripts/         extraire_osm.py (osmnx/Overpass) — seul endroit qui touche au réseau ; extraire_opendata.py (hors ligne) ;
                 generer_donnees.py, valider.py, visualiser.py, preparer_web.py (dossier de la version web)
assets/          polices (.ttf), pictos, carte de Paris
tests/           tests pytest du core
docs/            prompt initial, références, CORRECTIONS.md, RAPPORT_NOTES.md, CONSIGNES.md (sujet → où c'est rempli)
```
> Adapte si la structure réelle diffère, puis corrige ce bloc.

## Règles à respecter quand tu modifies quelque chose

### Données
- **Les JSON sont générés par `scripts/generer_donnees.py`.** Pour changer une donnée, modifie le script puis relance-le. Ne modifie jamais les JSON à la main. Ensuite, lance `python scripts/valider.py`, puis `python scripts/visualiser.py` pour régénérer les planches.
- Le projet est construit : données, algorithmes (`gares/core/`), interface (`gares/ui/`), 373 tests (dont `tests/test_guide.py` : « Où suis-je ? » (chemin sans feu = Dijkstra, recalcul quand une zone devient bloquée, message sans chemin, fauteuil sans escalier, information locale, Suivre et sa vitesse, clic = épingle, deux foyers simultanés) ; `tests/test_visite3d.py` : géométrie 3D sans fenêtre, escaliers praticables, aucun sol au-dessus d'un escalier (5 gares), palette 3D, murs, verrière, trains, pas dans le web ; `tests/test_reel.py` : fond OSM de la carte, couche visuelle seulement, plans sans fond OSM ; `tests/test_pave_tactile.py` : deux doigts, pincement, molette ; `tests/test_etages.py` : vue en étages ; `tests/test_camera.py` : caméra, bornes, clics à tout zoom ; `tests/test_ui.py` : pages, onglets, numéros de voies et noms lisibles, bilan ; `tests/test_evacuation_regles.py` : règles d'évacuation réelles ; `tests/test_attente_hall.py` : attente dans le hall ; `tests/test_plan.py` : quais réels, aucun accès inventé, sorties réelles sourcées ; `tests/test_connaissance.py` : information locale / globale ; `tests/test_conventions.py` : formats, palette, vocabulaire banni ; `tests/test_evacuation.py` : conservation des personnes et fumée figée ; `tests/test_osm.py` : chargement OSM et repli ; `tests/test_opendata.py` : extraction SNCF / IDFM, chargement et repli). Voir `README.md`, `docs/RAPPORT_NOTES.md` et `docs/CONSIGNES.md` (chaque exigence du sujet → site, rapport, tests ; à tenir à jour). Pars de là, ne recommence pas de zéro.
- Si tu changes un modèle (coût, flux, fumée), mets à jour `docs/RAPPORT_NOTES.md` et lance `python -m gares --captures`.
- Le JSON des graphes internes **doit garder le format imposé** par la section 2.3 du sujet, avec ses clés en français : `noeuds`, `aretes`, `capacite_max`, `occupation`, `capteur_fumee`, `niveau_fumee`, `statut`, `sens`, `pmr`, `longueur`. Ne renomme jamais ces clés.
- Les IDs sont en MAJUSCULES_AVEC_UNDERSCORE et doivent être uniques. Chaque gare a ses 4 sources.
- Toute modification de données (valeurs, nouvelles gares, nouvelles arêtes) est notée dans `docs/CORRECTIONS.md`.
- **Fond réaliste OSM = couche visuelle UNIQUEMENT, sur la carte de Paris seulement** (décision du groupe, 04/12/2026 : plus de mode « Réel » sur les plans de gare) : `carte_fond.json` (rues, voies ferrées, parcs) ne change AUCUNE donnée du graphe ni aucun résultat (`tests/test_reel.py`). Sans ce fichier : carte schématique (repli). Le décor reste discret (tokens `parc`, `rue`, `voie_ferree`, `batiment`). Fluidité : le fond est rendu une fois dans une image en mémoire et seulement déplacé pendant un geste (`gares/ui/fond_cache.py`, `Gestes.geste_actif`), redessiné à la fin du geste (`tests/test_camera.py`). `plans_fond.json` et `positions.json` ne sont plus lus par l'appli pygame (ils servent au tableau des longueurs de `RAPPORT_NOTES.md` et à la visite 3D).
- **OpenStreetMap** : l'appli ne fait jamais d'appel réseau. Elle lit seulement `gares/data/osm/`. Pour changer de zone ou de rayon, modifie `scripts/extraire_osm.py` et relance-le, puis `generer_donnees.py`.
- **Repli obligatoire** : sans `gares/data/osm/`, le générateur, l'appli et les tests doivent marcher avec les valeurs estimées (`DECALAGE`, `ACCES` dans `generer_donnees.py`, Seine de `gares/data/carte/seine.json`).
- **Règles OSM décidées par le groupe** (constantes en tête de `extraire_osm.py`) : une source par type, la plus proche ; longueur minimale de 50 m ; vol d'oiseau × 1,3 si la source est à moins de 150 m et que la marche dépasse 3 fois cette distance ; gare routière sans parkings ; quartier hors du bâtiment de la gare. Les liaisons métro, RER et bus entre gares ne viennent pas d'OSM.
- **osmnx** : toute modification de `ox.settings` qui change le texte des requêtes (par exemple `requests_timeout`) invalide le cache `~/.cache/osmnx_gares`. Tout serait alors retéléchargé (~30 min). Les distances viennent du réseau piéton OSM (projection EPSG:2154). La mention « © contributeurs OpenStreetMap » doit rester visible dans l'appli et dans le README (licence ODbL).
- **Données ouvertes SNCF / IDFM** : `extraire_opendata.py` lit seulement `data_brut/` (jamais internet) et écrit `gares/data/opendata/`. L'appli et le générateur passent par `gares/opendata.py` ou `charger_opendata()`. Sans fichier, **repli obligatoire** : facteur horaire 1, valeurs du groupe, `INTER_GARES`. Nos gares sont reconnues par leur nom exact (`GARES` dans le script) ; n'additionne pas une gare voisine (Haussmann Saint-Lazare). La fréquentation sert aux **proportions** entre gares, pas en valeur absolue. Licences (fiches officielles, novembre 2026) : ODbL pour les jeux SNCF (https://data.sncf.com/pages/licence) ; Licence Ouverte 2.0 pour les profils horaires et l'accessibilité IDFM ; Licence Mobilités (IDFM) pour le GTFS IDFM ; ODbL pour OSM. Affichées dans l'écran « Sources » (`opendata.SOURCES`) et le README.
- Unités : capacités en personnes par pas de temps, distances en km entre les gares et en m à l'intérieur d'une gare.

### Algorithmes
- `gares/core/` reste **pur** : aucun import de pygame. L'UI appelle le core, jamais l'inverse.
- Les invariants `occupation ≤ capacite_max` (nœuds) et `flux ≤ capacite_max` (arêtes) doivent tenir à chaque pas de temps.
- **Évacuation incendie** (règles réelles, `tests/test_evacuation_regles.py`) : pas d'ascenseur (`chemins.capacite_evacuation`, `pmr_evacuation`) ; un escalator compte comme un escalier de même largeur ; routage au coût « moins encombré » avec l'état connu, réparti entre les couloirs sans grand détour au prorata de leur capacité (`repartition_vers`, `TOLERANCE_DETOUR`) ; un voyageur en fauteuil sans sortie possible sans ascenseur est « en attente d'assistance » (`Simulation.attente_assistance`), jamais compté avec les bloqués.
- **Attente dans le hall** : une part des voyageurs qui vont vers un quai attend d'abord dans le hall principal (`config.PART_ATTENTE_HALL`, `config.DUREE_ATTENTE_HALL`, `ReglesGare(hall=…)`). Hypothèses notées dans `RAPPORT_NOTES.md`.
- Tout changement dans `gares/core/` → ajouter ou mettre à jour un test. **`pytest` doit passer avant chaque commit.**
- Les algorithmes (Dijkstra, flux, diffusion, Tarjan, CFC) sont **codés à la main**. `networkx` est autorisé seulement dans les tests, pour vérifier nos résultats.
- Code typé (type hints), dataclasses pour les nœuds et arêtes, docstrings en français avec la complexité des algorithmes.
- Si tu changes une fonction de coût, un seuil ou une règle de diffusion, mets à jour la justification dans `docs/RAPPORT_NOTES.md`. On s'en sert pour le rapport.

### Design
- **Conventions** (`docs/CONVENTIONS.md`) : glossaire, formats, palette « une couleur = un sens », légende unique. Tout texte affiché passe par `gares/conventions.py` (`nom_gare`, `nombre`, `pourcent`, `duree`, `distance`…). Écris « voyageurs », « occupation », « itinéraire », « détecteur » ; jamais « personnes », « τ », « chemin », « capteur » (vérifié par `tests/test_conventions.py`). Une seule légende : `App._legende`, en haut à gauche du visuel.
- Toutes les couleurs, typos, durées et easings passent par les **tokens** de `gares/style.py`. Pas de couleur en dur dans les composants.
- Seuils d'occupation par défaut : vert si τ < 0,4, orange si 0,4 ≤ τ < 0,8, rouge si τ ≥ 0,8. Ils sont définis une seule fois, dans un fichier de config.
- Mode daltonien : **retiré de l'interface pour l'instant** (décision du groupe). La palette `style.DALTONIEN` et `app.daltonien` restent dans le code ; si on le remet, il devra marcher sur chaque page.
- Interdits : look « fenêtre pygame par défaut » (fond noir, police système, rectangles bruts), widgets gris génériques, emojis en guise d'icônes. Polices `.ttf` choisies dans `assets/`, anticrénelage partout (`pygame.gfxdraw`), surfaces semi-transparentes et effets de lueur (glow).
- Les animations doivent rester fluides (60 fps) : boucle à `dt` fixe pour la simulation, rendu découplé, surfaces mises en cache, particules dans des tableaux numpy.
- Après un changement visuel, lance l'appli, vérifie le rendu (capture avec `pygame.image.save`) (capture d'écran si possible) et décris ce qui a changé.

### Git
- Fais des petits commits, avec des messages clairs en français (`feat:`, `fix:`, `style:`, `data:`, `docs:`).
- Ne casse jamais la version web (pygbag → GitHub Pages, https://bhszara95-max.github.io/projet-gares/) :
  - `main.py` doit garder `import pygame` (sinon pygbag ne charge pas pygame) ;
  - écrire `from pygame import gfxdraw`, jamais `import pygame.gfxdraw` (pygbag le prend pour un paquet PyPI) ;
  - l'appli n'importe que la bibliothèque standard et pygame (pas numpy, matplotlib, networkx, osmnx) ;
  - **Visite 3D** : bonus PC, **figée à J2** (décision du groupe, 04/12/2026 : pas de J3 / J4, pas d'exécutable, pas de 3D web ; on ne la retouche plus) ; décor seulement (aucune donnée du graphe modifiée) ; couleurs = `style.VISITE3D` (palette 3D de `docs/CONVENTIONS.md` : vert = sortie, violet = ascenseur, jamais rouge ni ambre) ; elle lit aussi `plans_fond.json` (contour OSM du bâtiment, sinon un rectangle de repli) ; au moins 30 images/s (`--mesure`) : géométrie fusionnée par matériau, carte d'ombre calculée une fois, petits détails sans ombre ;
  - **Ursina est optionnel** : seul `gares/visite3d/rendu.py` l'importe ; `visite3d` est exclu du site (`INUTILES` dans `preparer_web.py`) et `geometrie.py` reste pur (ni pygame ni Ursina, testé) ;
  - un nouveau fichier de données lu par l'appli dans `gares/data/osm/` doit être ajouté à `OSM_LUS` dans `scripts/preparer_web.py`.

## Navigation (à respecter)
- Accueil = carte de Paris. Clic sur une gare → plan de la gare (animé, raccourcis) → 3 pages : Flux, Incendie, Itinéraires (`PAGES` dans `app.py`). La page Itinéraires n'a pas d'onglets : l'encadré compare les trois itinéraires (plus court / moins encombré / accessible, `ONGLETS_ITINERAIRE`) et cliquer une ligne choisit le tracé et les étapes (curseur main, surbrillance au survol, ligne choisie marquée).
- **Le moins de boutons possible** (décision du groupe, 04/12/2026) : pas de Précédent / Suivant (le menu de gauche suffit) ; pas de − / + (pincer ou molette) : « Recentrer » seulement quand on a zoomé, et une indication discrète (`AIDE_GESTES`) jusqu'au premier zoom ou déplacement (`Gestes.deja_bouge`) ; en haut, seulement Plein écran ; « Sources » et « Mode nuit » sont deux petits liens en bas du menu (sous la liste des gares sur l'accueil, `App._liens_discrets`) ; Lecture / Pause au début de la barre de temps (Flux et Incendie) ; curseur main sur tout ce qui se clique (`App._maj_curseur`).
- Le site ne contient QUE l'interactif. Explications, JSON, section 4 = rapport papier (`docs/RAPPORT_NOTES.md`), pas de page pour ça.
- Chaque page ne montre QUE les contrôles utiles à sa consigne. Pas de détails non pertinents.
- **Une page = une seule idée.** Ce dont la page ne parle pas est caché ou très pâle ; les détails n'apparaissent qu'au survol (infobulle adaptée à la page) ; les réglages secondaires vont dans « Réglages avancés » (widget `Repli`, replié par défaut).
  - Plans de gare (phase 2, « signalétique ») : quais **réels** (OSM) en bandes parallèles numérotées, têtes alignées ; halls en grandes zones nommées ; commerces nommés (sur une plaque, du côté qu'aucun couloir ne traverse, sur deux lignes si besoin) ; sorties : un picto discret (flèche qui sort) et le nom du lieu (`C.nom_sortie`), jamais de badge « SORTIE » ; accès métro / RER avec un logo générique ; numéros de voies en 12 px sur une plaque, sans chevauchement (une ligne, deux rangées, un sur deux, en biais en dernier recours ; à la tête ou au bout libre, là où ils ne recouvrent rien, `VueGare._placer_voies`) ; couloirs des quais par un collecteur au pied des bandes, points d'accès réels marqués sur les bandes et expliqués dans la légende (« accès au quai »). Les noms des zones sont toujours visibles. Pas de quadrillage ni de chiffres permanents. Couleurs d'occupation **uniquement** sur Flux (`VueGare.neutre`) ; sur la vue de la gare et sur Incendie, le plan reste gris.
  - **Sorties** : une sortie n'est ajoutée que si elle existe (porte OSM ou libellé de l'inventaire SNCF), avec sa source (`SORTIES_REELLES` dans `generer_donnees.py`, `tests/test_plan.py`), quel que soit son effet sur les résultats.
  - **Information locale / globale** : les voyageurs ne se guident que sur l'état **connu** (détecté, ou découvert en butant : `Simulation.decouverts`), jamais l'état réel ; en locale, seulement leur zone et ses voisines (`tests/test_connaissance.py`).
  - **Accès des quais** : uniquement des accès réels et sourcés (OSM ou SNCF élévatique), jamais un accès ajouté pour réduire le nombre de bloqués (`tests/test_plan.py`). Raccordement accès → zone : `zone_cible` dans `generer_donnees.py`, règles dans `docs/CORRECTIONS.md`.
  - Chaque page : un titre-question (`App.question`), UNE consigne d'action, le résultat en une phrase avec unité et repère.
  - **« Où suis-je ? »** (`gares/ui/guide.py`, `tests/test_guide.py`) : sur la vue de la gare, et sur Incendie avec l'outil « Où suis-je ? » (avant, pendant, après le feu), un clic sur une zone pose l'épingle « Vous êtes ici ». Itinéraire vers la sortie : trait épais à flèches qui défilent (bleu foncé ; violet « en fauteuil »), en Plan et en Étages ; colonne de droite : zone, case « en fauteuil », Suivre / Pause / Reprendre, Retirer, sortie, distance et temps de marche, étapes numérotées, dernière explication et historique des changements. Tout vient du cœur : `prochains_pas_vers` (sans feu : « court » ou « pmr » vers toutes les sorties ; pendant le feu : état connu `Simulation.statut_connu`, information locale = la zone du voyageur et ses voisines, règles d'évacuation après l'alarme), recalcul à chaque pas et à chaque zone atteinte, demi-tour si la zone devant devient bloquée ; sans chemin : « Aucune sortie accessible : restez dans … et attendez les secours » (fauteuil : « en attente d'assistance »). Suivre : marche au temps de traversée des couloirs, en temps simulé, à sa propre vitesse (`PPS_SUIVI` : 10 s réelles pour 1 min simulée, réglage × 0,5 / × 1 / × 2) que la simulation suit pendant le Suivre (`App.pps_effectif`) ; la caméra zoome (`Z_SUIVI`) et suit en douceur, sauf pendant un geste. Étiquettes toujours lisibles au-dessus du trait (en Étages, les zones traversées sont redessinées par-dessus, `_zones_sous_guide`). Phrase : « nouvel itinéraire par … » (glossaire).
  - Flux : action principale = curseur « Heure de la journée » (6 h – 23 h, profils réels), jour normal / chargé / exceptionnel (`config.JOURS`), chiffre clé « N voyageurs, X % de la capacité », timeline graduée en heures.
  - Incendie : sélecteur d'outil en tête de la colonne (`OUTILS_INCENDIE`) : « Allumer un feu » (par défaut ; chaque clic ajoute un foyer, re-clic le retire, `App.basculer_foyer` ; au premier foyer la simulation attend Lecture ; sujet 3.1 : un ou plusieurs foyers) / « Où suis-je ? » (clic = épingle). Avant le feu, 3 scénarios prêts à l'emploi (commerce, quai, hall principal « difficile ») et aucun compteur ; après, Recommencer, Évacués, Bloqués, puis le bilan en une phrase (`App.phrase_bilan`). Alarme automatique. Réglages en mots simples (propagation lente / moyenne / rapide = `config.PROPAGATION`, détecteurs oui / non, information locale / globale expliquée) ; α, θ1, θ2, δ restent dans `config.py`.
  - Itinéraires : « Comment venir à la Gare X ? », les 4 autres gares en gros boutons de départ, puis une 2e rangée « En partant de » : les 4 sources de la gare de départ (libellés `C.SOURCES` ; un 2e clic repart de la gare) ; l'arrivée = la gare ouverte ; les 3 critères comparés dans un encadré (écart avec le plus court, phrase si même itinéraire), puis les étapes (distance et durée de chaque marche).
  - Timeline : une barre fine (la position et les repères FEU / ALARME). Légende : une seule ligne, en haut à gauche du plan.
  - Bilan d'incendie (fin de l'évacuation) : le plan s'estompe (zones bloquées en hachures claires), seules ressortent les zones où restent des voyageurs bloqués, avec leur nombre ; à droite, la phrase puis trois gros chiffres : évacués / bloqués / en attente d'assistance (`App.chiffres_bilan`).
  - Carte de Paris : limites d'arrondissements fines et claires (`limite_arrondissement`, `epaisseur_limite` dans `style.py`) : l'itinéraire reste l'élément le plus visible.
  - Itinéraires : couleur ET forme (`style.TRAITS_ITINERAIRE`) — plus court bleu foncé plein épais, moins encombré bleu clair en tirets, accessible violet fin avec un rond par étape ; reconnaissables en noir et blanc (`tests/test_conventions.py`).
  - Page Itinéraires : seuls le chemin de l'onglet, ses particules et ses pastilles ressortent. Seules les gares de départ et d'arrivée ont une grande étiquette (le nom seul) ; une gare traversée a son nom en petit ; seul le picto du départ est en grand. Fondu de `style.D_ITINERAIRE` (0,3 s) au changement de départ ou d'onglet.
- **Zoom et déplacement** (`gares/ui/camera.py`, `tests/test_camera.py`) : une caméra par vue (carte d'accueil, carte d'itinéraire, plan de gare) ; comme Google Maps : glisser à deux doigts sur le pavé tactile = déplacer (toutes directions), pincer (= molette + Ctrl) = zoom sous le curseur, molette de souris (crans entiers) = zoom (`interpreter_molette`, `tests/test_pave_tactile.py`) ; clic-glisser = déplacer, double-clic sur le fond = zoomer ; mise en page refaite une fois par image (`Gestes.appliquer`) ; diagnostic : `python -m gares --gestes` ou `#gestes` dans l'adresse web ; sens du pincement : écarter les doigts = zoomer, rapprocher = dézoomer, zoom continu exp(K · y) borné par événement (`K_PINCEMENT_PC`, `K_PINCEMENT_WEB`, `PINCEMENT_MAX`) ; dans le navigateur, SDL ne transmet pas le Ctrl du pincement : il est lu dans l'événement wheel (`ctrlKey`, `installer_pincement_navigateur`) ; « Recentrer » en bas à gauche (après un zoom), touche 0 = recentrer ; zoom de × 1 à × 6, décalage borné (on ne perd jamais le plan). La caméra déplace les POSITIONS et la vue refait sa mise en page (`camera_changee`) : textes, pictos et cadres gardent leur taille, la place gagnée affiche plus de détails (tous les numéros de voies). Clics et survols : sur les positions écran, donc justes à tout zoom ; un clic est un appui relâché sans glisser. Légende, panneau de droite et boutons ne sont jamais zoomés.
- **Vue Étages** (2,5D, `gares/ui/etages.py`, `tests/test_etages.py`) : bouton « Plan / Étages » en bas à droite du plan (vue de la gare, Flux, Incendie), seulement pour une gare dont les niveaux sont dans `NIVEAUX_ZONES` (les 5 gares). Deux modes seulement : « Plan » (le schéma, par défaut) et « Étages ». Un plateau isométrique par niveau, nom lisible (`PLATEAUX`) plus visible que le numéro OSM ; liaisons verticales pour les couloirs qui changent de niveau, regroupées en **faisceaux** quand elles relient les mêmes zones de deux plateaux (les quais d'un niveau comptent pour une zone) : trait épais « N accès », couleur d'occupation globale en Flux, hachuré dès qu'une liaison est bloquée en Incendie, détail au survol ou au zoom (× 2,5, `ZOOM_DETAIL`) ; **aucune étiquette ne se chevauche** (`_etiquettes_etages`, testé) : sans place libre, elle n'apparaît qu'au survol ou au zoom ; écart entre plateaux calculé niveau par niveau ; bandes de la légende et des boutons réservées ; ascenseurs hachurés en évacuation ; orientation fixe par gare, la plus lisible (`ROTATION` dans `etages.py`, calculée par `scripts/orientation_etages.py` : le moins d'étiquettes cachées), pas de bouton de rotation ; occupation, fumée et flèches d'évacuation comme sur le plan. Niveau supposé (sans source) : contour en pointillés + « niveau supposé ». Aucune zone inventée : deux niveaux réunis dans une zone restent un seul plateau (« −1 / −2 »).
- Ajouter une page : une entrée dans `PAGES`, une branche dans `construire()` et `vue_active()`.
- Résolution logique : hauteur 900 fixe, largeur = format de la fenêtre (`app.W`, au moins `config.LARGEUR_MIN` = 1280 ; 1600 en 16:9). Dessine toujours en coordonnées logiques et place ce qui est à droite à partir de `self.W`, jamais d'une largeur en dur. Le menu (`MENU`) et la colonne de droite (`COLONNE_REPONSE`) gardent leur largeur ; la carte et les plans prennent le reste. Plein écran : dès le démarrage sur PC (`--fenetre` pour une fenêtre) ; dans le navigateur, demandé au premier clic (geste obligatoire, `App.plein_ecran_auto`) ; puis bouton de la barre ou touche F (Fullscreen API via `platform`).
- Sous Windows, l'environnement Python est dans `C:\venvs\gares` (hors OneDrive) : `C:\venvs\gares\Scripts\python -m gares`.

## Recettes : où changer quoi

| Je veux…                                     | Fichier(s) à toucher                                  |
|----------------------------------------------|-------------------------------------------------------|
| changer un flux, une capacité, une distance  | `gares/data/` (+ `docs/CORRECTIONS.md`)               |
| ajouter une gare ou une source               | `gares/data/` macro-graphe + nouveau JSON interne + position sur la carte |
| changer le rayon ou les types de sources OSM  | `scripts/extraire_osm.py` puis le relancer            |
| changer une règle de longueur OSM / écarter un point OSM | `LONGUEUR_MIN`, `SEUIL_VOL`, `EXCLUS`… dans `scripts/extraire_osm.py`, relancer, puis `generer_donnees.py` + `CORRECTIONS.md` |
| placer les pictos / étiquettes sur la carte   | `ANGLES`, `ETIQUETTE`, `DECALAGE_BADGE_MARCHE` dans `gares/ui/vue_carte.py` |
| modifier le plan intérieur d'une gare        | `gares/data/<gare>_interne.json`                      |
| changer les seuils vert/orange/rouge         | `gares/config.py` + `RAPPORT_NOTES.md`                |
| régler α, θ1, θ2, δ par défaut               | `gares/config.py`                                     |
| ajouter / changer une donnée ouverte         | `scripts/extraire_opendata.py` (+ `FICHIERS`, `GARES`), `gares/opendata.py`, `tests/test_opendata.py`, README |
| changer l'heure simulée par défaut           | `HEURE_DEFAUT`, `JOUR_DEFAUT` dans `gares/config.py` |
| changer couleurs / typos / animations        | `gares/style.py` (thèmes NUIT et SIGNALETIQUE), puis `python -m gares --palette` et `docs/CONVENTIONS.md` |
| changer un mot, un format de nombre          | `gares/conventions.py` + `docs/CONVENTIONS.md`        |
| modifier le comportement des voyageurs       | `gares/core/flux.py` (ReglesGare, ReglesMacro)        |
| régler la fumée                              | `gares/core/fumee.py` + `gares/config.py`             |
| régler l'attente dans le hall                | `PART_ATTENTE_HALL`, `DUREE_ATTENTE_HALL` dans `gares/config.py` (+ `RAPPORT_NOTES.md`) |
| changer une règle d'évacuation               | `gares/core/chemins.py` (`capacite_evacuation`, `TOLERANCE_DETOUR`) + `tests/test_evacuation_regles.py` |
| modifier une vue (carte, gare, incendie…)    | `gares/ui/`                                           |
| changer un algo de chemin ou de flux         | `gares/core/` + `tests/`                              |

> Complète ce tableau avec les vrais noms de fichiers dès qu'ils existent.

## Comment travailler avec nous
- On est en groupe et pas tous développeurs. **Explique tes changements simplement, en français.**
- Avant une grosse modification (refonte d'une vue, changement de modèle), propose un plan court et attends notre accord.
- Pour un retour visuel, on t'envoie souvent une capture d'écran avec un commentaire. Pars de ce qu'on voit, pas de ce que le code est censé faire.
