# Prompt Claude Code — Projet Graphes : les gares de Paris

> Avant de lancer : mets dans le repo un dossier `docs/ref/` avec le sujet (`projet_3.pdf`), nos notes (`PROJET_GRAPH_.pdf`) et notre carte (`carte_paris.jpg`).

---

## Contexte

On est étudiants en double diplôme ingénieur informatique + design. On a un projet de théorie des graphes. Le sujet complet est dans `docs/ref/projet_3.pdf` : **lis-le en entier avant de faire quoi que ce soit**. Il fixe le socle minimal, et on a le droit d'enrichir si on justifie nos choix.

Le sujet parle d'une « zone commerciale composée de centres ». **Notre adaptation : les 5 grandes gares parisiennes** jouent le rôle des centres :
- Gare du Nord, Gare de l'Est, Gare Saint-Lazare, Gare de Lyon, Gare Montparnasse.
- Chaque gare est un **macro-nœud** qui contient son propre graphe interne (hall, quais, commerces, sanitaires, carrefours, sorties).
- **Nœuds sources** (d'où partent les flux de voyageurs) : 4 types autour de chaque gare.
  - `parking`
  - `gare_routiere` (bus, taxi)
  - `gare_RER` (RER, métro, Transilien)
  - `quartier` (piétons, vélos)
- **Arêtes inter-gares** : les lignes de métro qui les relient (ex. ligne 4 Nord↔Est, ligne 14 Saint-Lazare↔Lyon, ligne 13 Montparnasse↔Saint-Lazare).

Nos brouillons sont dans `docs/ref/PROJET_GRAPH_.pdf` : un début de JSON avec les sources, les gares et les connexions, et des valeurs provisoires `noeud_source(distance, temps, accessibilité)`. Notre carte de Paris (`docs/ref/carte_paris.jpg`) montre les arrondissements, la Seine et chaque gare entourée de ses 4 sources avec des pictos (P, bus, RER, piéton). **C'est notre base visuelle.**

## ⚠️ Notre JSON brouillon contient des erreurs : corrige-les et liste chaque correction dans `docs/CORRECTIONS.md`

- Syntaxe invalide : accolades mal fermées (`}"id":`), virgules manquantes, connexions en dehors du tableau.
- IDs incohérents : `GARE_ST_LAZ` et `GARE_ST_LAZARE` désignent la même gare.
- Doublons : `QUARTIER_ST_LAZ` apparaît deux fois, et l'arête `RER_ST_LAZ → GARE_ST_LAZ` aussi.
- Valeur manquante : `flux_generation` de `ROUTIERE_ST_LAZ` est vide.
- Descriptions copiées-collées fausses : `QUARTIER_EST`, `RER_EST` et `RER_LYON` mentionnent la Gare du Nord.
- Sources incomplètes : Montparnasse n'a qu'un parking, il manque le parking de l'Est, et `PARKING_LYON` et `QUARTIER_LYON` sont utilisés dans les connexions sans être déclarés. **Chaque gare doit avoir ses 4 sources.**
- Unités incohérentes : `capacite_totale` vaut 500 000 (c'est un flux journalier) alors que les `capacite_max` des arêtes sont à 10. Définis des unités claires, par exemple personnes par pas de temps pour les capacités, km pour les distances inter-gares et m dans les gares, et rends les ordres de grandeur cohérents. Quand c'est possible, base-toi sur des ordres de grandeur réels de fréquentation et cite les sources dans les commentaires et dans la doc.
- Il manque des connexions inter-gares plausibles. Complète le réseau pour qu'il soit connexe et intéressant pour les plus courts chemins.

## Ce qu'il faut livrer (tout le sujet doit être couvert)

### 1. Modèle de données
- Pour le macro-graphe : sources, gares et connexions, avec capacité, longueur et accessibilité PMR sur chaque connexion.
- Pour chaque gare : un graphe interne **au format JSON imposé** par la section 2.3 du sujet. Garde exactement les clés françaises : `noeuds`, `aretes`, `capacite_max`, `occupation`, `capteur_fumee`, `niveau_fumee`, `statut`, `sens`, `pmr`, `longueur`, `largeur`.
- Les types imposés sont `magasin`, `sanitaire`, `carrefour` et `sortie`. Tu peux ajouter `quai` et `hall` si tu le justifies.
- Fais des plans de gare **simplifiés mais crédibles**, inspirés de la vraie disposition (15 à 25 nœuds chacun) : plusieurs sorties, au moins un escalier non PMR, un ascenseur ou une rampe PMR, et des nœuds sans capteur. On redessinera les plans nous-mêmes, donc fais aussi un schéma propre de chaque plan qu'on pourra reprendre.
- Ajoute un `proprietaires.json` (section 4), clairement marqué comme fictif : propriétaires et parts en %, construit pour que les questions soient non triviales (au moins une articulation, une composante non triviale et une chaîne de contrôle).

### 2. Algorithmes (dans des modules purs, séparés de l'UI, avec tests unitaires)
- Plus court chemin d'une source vers une gare, selon 3 critères :
  - le plus court : Dijkstra sur la longueur ;
  - le moins encombré : coût qui dépend du taux d'occupation τ, par exemple `longueur × (1 + β·τ²)`, ou un coût de type BPR ;
  - PMR : on filtre les arêtes `pmr = false`.

  Pour chacun, documente la fonction de coût et la complexité.
- Simulation de flux en temps discret (Δt) avec le **modèle minimal imposé** : une arête transporte au plus `c_e·Δt` personnes par pas, et un nœud accepte au plus `c_v − o_v(t)` nouvelles personnes. Les invariants `o_v ≤ c_v` et `φ_e ≤ c_e` sont vérifiés à chaque pas, avec un test dédié.
- Incendie :
  - départ de feu sur un ou plusieurs nœuds ;
  - diffusion de la fumée avec la formule du sujet (`α` réglable) ;
  - seuils θ1 (enfumé) et θ2 (bloqué) ;
  - retard δ de détection pour les nœuds sans capteur ;
  - retrait ou pénalisation des éléments bloqués ;
  - **recalcul des chemins d'évacuation à chaque pas**.
- Prends position sur les 3 questions de modélisation du sujet et implémente ces choix : les personnes déjà engagées sur une arête qui se bloque, la capacité ou la vitesse réduite sur une arête enfumée, et la connaissance locale ou globale des occupants. Si possible, rends ce dernier point basculable dans l'UI pour comparer.
- Graphe des propriétés :
  - connexité et composantes ;
  - preuve de la clique et borne sur le nombre d'arêtes ;
  - points d'articulation (Tarjan) ;
  - graphe orienté de contrôle majoritaire, CFC, graphe réduit et test d'acyclicité.
- Pour la palette d'occupation, garde les seuils vert < 0,4 ≤ orange < 0,8 ≤ rouge, et justifie-les ou ajuste-les avec un argument, par exemple les niveaux de service de Fruin pour la densité piétonne.

### 3. Interface : là, il faut aller À FOND graphiquement

C'est autant un projet de design que d'algo. Le rendu doit être digne d'un site primé sur Awwwards ou d'un vrai poste de supervision. **Rien qui ressemble à un dashboard générique.**

**Avant de coder l'UI**, propose-moi **2 ou 3 directions artistiques** sous forme de moodboards PNG générés en Python (palette, typos, un écran clé par direction). J'en choisis une, puis tu construis. Pistes de départ :
- **A. « Salle de contrôle de nuit »** : Paris en bleu nuit, arrondissements en verre dépoli, Seine lumineuse, flux en particules néon, typographie technique façon signalétique.
- **B. « Signalétique parisienne »** : on reprend notre carte (bleus clairs, contours noirs épais, pictos), poussée façon affiche RATP/SNCF éditoriale : aplats francs, grille stricte, typo grotesque très affirmée.
- **C. Une proposition à toi.**

**Expériences à réaliser, quelle que soit la direction :**
- **Vue macro** : la carte de Paris, avec ses arrondissements et la Seine, reprend notre carte. Les gares sont des halos qui pulsent selon leur occupation, et les 4 sources sont placées autour avec nos pictos (P, bus, RER, piéton).
- **Les flux sont visibles** : des particules circulent le long des arêtes. Leur densité et leur vitesse dépendent du flux réel, et l'épaisseur et la couleur de l'arête dépendent de τ.
- **Plongée dans une gare** : au clic, un zoom ou une transition fluide passe du macro-nœud à son graphe interne, avec un breadcrumb pour remonter.
- **Itinéraires** : on choisit une source, une gare et un critère (court, fluide ou PMR). Le chemin se dessine en animation, les 3 critères sont comparables côte à côte, et on affiche le coût et la complexité.
- **Mode incendie** : on clique sur un nœud pour mettre le feu. La fumée se diffuse visuellement (particules ou shader), les nœuds enfumés et bloqués ont des états graphiques distincts (texture, hachures, extinction), et les chemins d'évacuation apparaissent en vert animé et se recalculent en direct. Prévois un compteur de personnes évacuées et le temps d'évacuation.
- **Contrôles de simulation** : lecture, pause, pas à pas, vitesse réglable, timeline qu'on peut rembobiner, sliders pour α, θ1, θ2 et δ.
- **Graphe des propriétés** : une vue dédiée, en graphe force-directed, avec articulations, cliques et CFC mises en évidence.
- **Légende**, tooltips riches au survol (τ, capacité, fumée, statut) et un mode daltonien (palette alternative à vert/orange/rouge).
- **Motion design soigné** : transitions entre les vues, micro-interactions et animations d'entrée. Ça doit rester fluide à 60 fps (numpy et surfaces en cache).
- **Interdits** : look « fenêtre pygame par défaut » (fond noir, police système, rectangles bruts), widgets gris génériques et emojis en guise d'icônes.

### 5. Données réelles OpenStreetMap
On veut utiliser les vraies données d'OpenStreetMap (https://www.openstreetmap.org) pour rendre le projet crédible.

- Écris un **script d'extraction unique**, `scripts/extraire_osm.py`, qui utilise `osmnx` (ou l'API Overpass) avec `geopandas` et `shapely`. Il télécharge les données **une fois** et les enregistre en GeoJSON dans `gares/data/osm/`. L'appli lit ensuite ces fichiers locaux et ne fait **aucun appel réseau** au lancement : c'est indispensable pour pygbag et pour une démo hors ligne.
- Données à récupérer :
  - **Fond de carte** : contours des 20 arrondissements (`admin_level=9`), la Seine, éventuellement les grands axes. Ils remplacent notre carte dessinée à la main, dans le même esprit graphique.
  - **Les 5 gares** : coordonnées réelles et emprise du bâtiment.
  - **Les sources autour de chaque gare**, dans un rayon d'environ 500 m :
    - parkings (`amenity=parking`) ;
    - stations de taxi et arrêts de bus (`amenity=taxi`, `highway=bus_stop`) ;
    - entrées de métro et de RER (`railway=subway_entrance`, `public_transport=station`).

    Pour chaque type, garde le point le plus pertinent, ou agrège-les.
  - **Distances réelles** : plus court chemin piéton sur le réseau de rues OSM (`network_type="walk"`), entre chaque source et sa gare et entre les gares. Ces distances remplacent les `longueur` provisoires de notre JSON.
  - **Accessibilité PMR** : utilise les tags `wheelchair=*`, `highway=steps` et `elevator`, quand ils existent, pour remplir les attributs `pmr`. Quand le tag manque, garde une valeur par défaut et note-le.
  - **Plans intérieurs** : si OSM a des données indoor pour une gare (`indoor=*`, `level=*`), sers-t'en comme base pour son graphe interne. Sinon, garde des plans simplifiés.
- La projection se fait en Lambert-93 (EPSG:2154) pour avoir des distances en mètres, puis on la convertit en coordonnées écran.
- Projette aussi les données dans le style choisi au moodboard (contours épais, aplats, halos) : on ne veut pas que ça ressemble à une capture de Google Maps.
- **Licence ODbL : obligatoire.** Affiche « © contributeurs OpenStreetMap » dans l'appli et dans le README.
- Documente dans `docs/CORRECTIONS.md` ce qui vient d'OSM et ce qui reste estimé à la main, par exemple les flux de voyageurs, qu'OSM ne fournit pas.

### 4. Stack : 100 % Python (imposé)
- Python 3.11+. **Aucune ligne de JavaScript ni de HTML écrite à la main.**
- `gares/core/` contient les algorithmes **codés à la main** et purs (aucun import pygame), typés, avec des dataclasses. `networkx` est autorisé seulement dans les tests, pour vérifier les résultats.
- Les tests sont écrits avec `pytest`.
- L'interface est en **pygame-ce**, avec `pygame.gfxdraw` pour l'anticrénelage et `numpy` pour les particules et la fumée. Le rendu est entièrement custom : polices `.ttf` dans `assets/`, glow, surfaces semi-transparentes, easings maison.
- `osmnx`, `geopandas` et `shapely` servent uniquement dans `scripts/` : l'appli elle-même n'en dépend pas.
- Pour la version web, on utilise **pygbag** (l'appli pygame tourne dans le navigateur), déployée sur GitHub Pages : c'est le lien git du rendu.
- `requirements.txt` est propre, et un `python -m gares` suffit pour lancer l'appli.
- Dans la section design, remplace les références web par leurs équivalents pygame. Le moodboard sera généré en PNG par un script Python (`docs/moodboard/`), au lieu d'une page HTML.

## Méthode de travail
1. Lis les 3 fichiers de `docs/ref/`, puis fais-moi un plan court : arborescence, modèle de données et choix de modélisation. **Attends ma validation.**
2. Lance l'extraction OSM, puis nettoie et complète les données, avec `docs/CORRECTIONS.md`.
3. Écris `gares/core/` et les tests : tous les tests doivent passer avant de toucher à l'UI.
4. Fais le moodboard des directions artistiques. **Attends mon choix.**
5. Construis l'UI vue par vue, en vérifiant le rendu visuel à chaque étape (captures d'écran si tu peux).
6. Termine par une passe de polish : espacements, hiérarchie typographique, motion, responsive, performance.
7. Rédige le `README.md` (installation, captures, GIF) et un `CLAUDE.md` à jour et un `docs/RAPPORT_NOTES.md`. Ce dernier contient les justifications pour le rapport : fonctions de coût, complexités, seuils, réponses aux questions de modélisation et preuves de la section 4.

Commite proprement à chaque étape, avec des messages clairs.
