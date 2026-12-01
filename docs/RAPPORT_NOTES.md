# Notes pour le rapport : justifications, complexités et réponses

Ce document reprend les choix de modélisation **tels qu'ils sont implémentés dans le code**. Chaque point renvoie au fichier concerné, ce qui permet de vérifier.

## 1. Zone (macro-graphe) — `gares/core/graphe.py`, `gares/data/gares_paris.json`

- Le graphe est **non orienté** (les connexions sont à double sens) et pondéré. Il est stocké comme une liste d'adjacence, `Graphe._adj`.
- **Nœuds** :
  - 20 nœuds sources (`parking`, `quartier`, `gare_RER`, `gare_routiere`), de capacité infinie. Ils génèrent `flux_generation` personnes par minute.
  - 5 macro-nœuds `gare`. Chacun pointe vers son graphe interne et a pour capacité la somme des capacités de ses nœuds internes.
- **Arêtes** : chaque connexion a une `capacite_max` (pers/min), une `longueur` (km), une accessibilité PMR et un `temps_traversee` (min).

### Palette d'occupation (question 1.1)

| Couleur | Seuil | Lecture |
|---|---|---|
| vert | τ < 0,4 | circulation libre |
| orange | 0,4 ≤ τ < 0,8 | circulation contrainte, plus de dépassement possible |
| rouge | τ ≥ 0,8 | proche de la saturation, risque de bousculade en évacuation |

- Ces seuils correspondent à peu près aux niveaux de service piéton de Fruin (fluide → contraint → saturé).
- Ils sont centralisés dans `gares/config.py`.
- Dans l'interface, les libellés sont « moins de 40 % », « 40 à 80 % », « 80 % et plus » (le mot « occupation » remplace τ) ; le vert, l'ambre et le rouge gardent le même sens sur toutes les pages (voir `docs/CONVENTIONS.md`). Le mode daltonien (Okabe-Ito) est retiré pour l'instant.

### Itinéraires (question 1.2) — `gares/core/chemins.py`

Algorithme : **Dijkstra avec tas binaire**, de complexité **O((n + m) log n)**. On l'utilise parce que tous les coûts sont positifs.

| Critère | Fonction de coût w(e = (u, v)) | Commentaire |
|---|---|---|
| Plus court | `longueur(e)` | |
| Moins encombré | `longueur(e) · (1 + β·τ_e² + β·τ_v²)`, β = 4 | Quadratique : quasi neutre à faible charge (τ = 0,3 → +36 %), dissuasif près de la saturation (τ = 1 → ×9). Les τ sont ceux de la simulation au pas courant. |
| PMR | `longueur(e)` si `pmr(e)`, sinon +∞ (arête retirée) | Même complexité. |

Règles communes aux trois critères :
- un nœud ou une arête **bloqué** est retiré du graphe ;
- un élément **enfumé** voit son coût multiplié par 3 ;
- pour les personnes valides, un ascenseur coûte ×8 : elles prennent l'escalier, et l'ascenseur reste disponible pour les PMR.

Exemple, du quartier Saint-Lazare à Montparnasse :

| Critère | Chemin | Distance |
|---|---|---|
| Plus court | métro 12 | 5,2 km, environ 25 min |
| PMR | métro 14 jusqu'à Gare de Lyon, puis bus 91 | 11,3 km, environ 51 min (les métros 12 et 13 ne sont pas accessibles) |

(Chiffres avec les liaisons réelles du GTFS IDFM, novembre 2026 ; avant : métro 13, 3,9 km et PMR 9,9 km.)

Pour l'évacuation, on fait **un seul Dijkstra sur le graphe transposé**, en partant de toutes les sorties à la fois. On obtient ainsi, pour chaque nœud, le prochain pas vers la sortie la plus proche, en O((n + m) log n). C'est la fonction `prochains_pas_vers`.

### Quais et accès réels (phase 2)

Le graphe interne de chaque gare garde les zones de notre modèle (halls, commerces, sanitaires, sorties), mais ses **quais sont les quais réels d'OpenStreetMap** : 13 à 19 par gare, avec leurs numéros de voies. Les arêtes qui touchent un quai sont ses **accès réels** : têtes de quai (butoirs), escaliers, escalators, ascenseurs, souterrains et passerelles d'OSM, complétés par les équipements SNCF qui nomment un quai. Chaque accès cite sa source, et aucun n'est inventé. Une règle par gare, documentée dans `docs/CORRECTIONS.md`, rattache chaque accès à la zone du modèle de même niveau. Un accès vers un niveau absent du modèle n'est pas relié.

Conséquence mesurée : un feu sur un quai bloquait 20 à 30 % des voyageurs quand les quais formaient un seul bloc avec un seul couloir. Il n'en bloque plus que 0 à 1 %, puisque la fumée ne coupe plus qu'un quai parmi 13 à 19. (Mesure de la phase 2, avant l'ajout des sorties réelles. Résultats actuels : « Résultats d'incendie » plus bas.)

## 2. Simulation de flux — `gares/core/flux.py`

**Modèle minimal imposé**, à chaque pas Δt = 10 s :
- une arête transporte au plus c_e·Δt personnes, tous sens confondus ;
- un nœud accepte au plus c_v − o_v(t) nouvelles personnes.

La population est représentée par des quantités groupées par (destination, PMR). Un pas se déroule ainsi :
1. calcul des tables de routage ;
2. calcul des demandes ;
3. réduction proportionnelle par arête : s_e = min(1, c_e·Δt / demande) ;
4. réduction proportionnelle par nœud d'arrivée : s_v = min(1, place libre / entrées) ;
5. transfert simultané.

La répartition proportionnelle ne dépend pas de l'ordre de parcours des nœuds.

**Invariants testés** : `tests/test_core.py::test_invariants_capacite` vérifie o_v ≤ c_v et φ_e ≤ c_e·Δt à chaque pas, sur 200 pas et pour les 5 gares.

### Extensions (justifiées)

On peut les désactiver avec `echanges=False, deux_passes=False`.
1. **Échanges à contre-sens** : m personnes vont de u vers v pendant que m autres vont de v vers u. L'occupation des deux nœuds ne change pas. Cela évite l'interblocage de deux nœuds pleins, par exemple un quai plein de gens qui sortent et un hall plein de gens qui y vont.
2. **Seconde passe** : la place libérée par les personnes parties d'un nœud pendant le pas est réutilisable. La place libre est recalculée à partir de l'occupation réelle, donc l'invariant tient toujours.
3. **Temps de traversée** : une personne engagée sur une arête arrive au bout de ⌈temps / Δt⌉ pas. Sa place est **réservée** dans le nœud d'arrivée, ce qui préserve o_v ≤ c_v à l'arrivée. Sans cela, une évacuation de 2 000 personnes prenait moins d'une minute.

### Comportement

- **Gare** : les voyageurs entrent par les sorties reliées aux sources, au débit `flux_generation`. Leur destination est un quai (82 %), un magasin (14 %) ou des sanitaires (4 %), pondérée par la place libre. Des trains arrivent périodiquement.
- **Macro** : 80 % des voyageurs générés par une source vont vers leur gare, 20 % vers les autres gares.
- 2 % des voyageurs sont des personnes à mobilité réduite (PMR), routées avec le critère PMR.

### Données réelles (calibrage, phase 1)

- **Profil horaire** : le débit d'entrée d'une gare à l'heure h vaut `flux_generation × affluence × profil[h] / moyenne(profil[6 h…23 h])`, où `profil` est la part des validations IDFM de l'heure (jour ouvré hors vacances, `JOHV`), ramenée à 1 pour l'heure la plus chargée. La moyenne sur la journée de service reste donc égale aux débits du modèle : l'heure de pointe les dépasse, le creux les réduit. Sans données, le facteur vaut 1. Côté macro-graphe, `ReglesMacro(facteurs_gare=…)` applique le facteur de chaque gare à ses propres sources (O(S·G) par pas).
- **Fréquentation** : les débits des 4 sources d'une gare sont multipliés par un même facteur k_g = (D · F_g / ΣF) / D_g, où D est le débit total des 5 gares, F_g la fréquentation SNCF annuelle et D_g le débit actuel de la gare. La répartition entre sources et le débit total sont conservés : seul le **poids relatif** des gares change. On n'utilise pas les valeurs absolues, car nos graphes internes (quelques milliers de places) ne représentent pas toute la gare réelle.
- **Mise à l'échelle commune** : après le calibrage, tous les débits sont multipliés par **un seul facteur k**, le même pour les 5 gares : les proportions et l'ordre de la fréquentation réelle sont donc conservés exactement. k est calé par simulation : chaque gare est simulée 1 h (360 pas) à son heure la plus chargée, et k est ajusté (k ← k × 0,8 / occupation maximale) jusqu'à ce que la gare la plus contrainte atteigne 80 % de sa capacité. Résultat (01/12/2026, avec l'attente dans le hall) : k = 0,41, calé sur Lyon (78 %) ; Nord monte à 70 %. Avant l'attente dans le hall, k valait 0,50 (calé sur Montparnasse) : les voyageurs qui attendent dans le hall restent plus longtemps dans la gare, donc la même cible de 80 % est atteinte avec des débits plus faibles. Un calage sur Nord seul (k = 0,65) mettait Lyon, Saint-Lazare et Montparnasse au-dessus de 100 % à 18 h, car leurs graphes internes sont petits par rapport à leur trafic.
- **Liaisons entre gares** : toute paire de nos gares desservies par une même course est une liaison directe (sans correspondance), même si la course passe par une autre de nos gares (ex. métro 4 Nord → Montparnasse, via l'Est). Temps = médiane, sur toutes les courses du GTFS (30 jours), de (arrivée en B − départ de A). Tracé = plus court chemin (Dijkstra codé à la main) sur les polylignes de la ligne, simplifié par Douglas-Peucker (tolérance 15 m).

### Hypothèses du groupe (valeurs, `gares/config.py`)

Ces valeurs ne viennent d'aucune donnée : ce sont des choix de modélisation, à présenter comme tels.
- **Type de jour** (page Flux, `JOURS`) : multiplicateur des entrées. Normal ×1, chargé ×1,3 (veille de vacances, intempéries), exceptionnel ×1,7 (grève, grand événement).
- **Vitesse de propagation de la fumée** (page Incendie, `PROPAGATION`) : coefficient de diffusion α. Lente 0,03, moyenne 0,06 (valeur par défaut `ALPHA`), rapide 0,12.
- **Attente dans le hall** (`PART_ATTENTE_HALL`, `DUREE_ATTENTE_HALL`) : 40 % des voyageurs qui vont prendre un train attendent d'abord dans le hall principal (`HALL_PRINCIPAL`) que leur voie s'affiche, en moyenne 1 min (6 pas de 10 s). À chaque pas, 1/6 de ceux qui attendent part vers un quai tiré au sort, pondéré par la place libre. Nos quais ne disent pas s'ils sont « grandes lignes » ou « banlieue » : la part s'applique à tous les voyageurs qui vont vers un quai. Avant, le hall principal affichait 0 voyageur à la pointe : on ne faisait qu'y passer.
- **Tolérance de détour en évacuation** (`chemins.TOLERANCE_DETOUR`) : 50 % (voir « Évacuation : règles réelles »).

### Occupation à 8 h et 18 h (jour normal, comme la page Flux)

| Gare | Capacité | 8 h : voyageurs | 8 h : hall principal | 18 h : voyageurs | 18 h : hall principal | Zone la plus chargée (18 h) |
|---|---|---|---|---|---|---|
| Nord | 4 521 | 3 091 (68 %) | 152 | 3 008 (67 %) | 143 | Quai sans numéro (88 %) |
| Est | 2 766 | 493 (18 %) | 27 | 711 (26 %) | 39 | Quai voies 13 et 14 (47 %) |
| Saint-Lazare | 4 781 | 1 776 (37 %) | 79 | 2 317 (48 %) | 109 | Quai voies 12 et 13 (85 %) |
| Lyon | 4 360 | 1 518 (35 %) | 79 | 1 947 (45 %) | 122 | Quai voie 5 (78 %) |
| Montparnasse | 3 400 | 1 372 (40 %) | 60 | 1 899 (56 %) | 84 | Quai voies 16 et 17 (90 %) |

Moyenne sur 10 min, après 10 min de mise en route. « Zone la plus chargée » : son taux d'occupation maximal sur ces 10 min.

## 3. Incendie — `gares/core/fumee.py`

**Diffusion** : on utilise la règle du sujet, f_v(t+1) = min(100, f_v + α Σ (f_u − f_v)⁺ + s_v), avec une mise à jour synchrone.
- Paramètres par défaut : α = 0,06, source = 12 par pas, θ1 = 30, θ2 = 75, δ = 6 pas (1 min).
- f est croissante et bornée par 100, car (·)⁺ est positif et on prend le min avec 100.

On distingue **l'état physique et l'état connu** :
- un nœud avec f ≥ θ2 est infranchissable, **qu'il soit détecté ou non** ;
- le statut affiché (« enfumé » ou « bloqué ») n'est connu que quand le nœud est détecté : tout de suite si le nœud a un capteur, δ pas après avoir franchi θ1 sinon.

On peut donc montrer l'intérêt des capteurs : des voyageurs peuvent être envoyés vers un nœud qui n'est pas encore détecté.

**Mise à jour du graphe** : les éléments bloqués sont retirés (coût +∞), les éléments enfumés pénalisés (coût ×3). Les chemins d'évacuation sont **recalculés à chaque pas**.

**Fin du scénario et bilan** :
- À l'alarme, plus personne n'entre (ni par les sorties, ni par les trains) et on mémorise `presents_alarme`, le nombre de personnes dans la gare.
- Conservation, testée à chaque pas dans les 5 gares (`tests/test_evacuation.py`) : évacués + bloqués + encore dedans = présents à l'alarme.
- Quand toutes les personnes qui peuvent sortir sont sorties (`t_fin_evacuation`), **la fumée cesse d'évoluer** : le scénario est terminé, l'état final est figé pour le bilan. Avant, la fumée continuait jusqu'à bloquer toute la gare, sorties comprises, alors que plus personne n'y était.
- Bilan affiché : pourcentage évacué, durée (alarme → fin), nombre de personnes bloquées et la zone où elles sont le plus nombreuses.

### Évacuation : règles réelles (01/12/2026)

Avec les 32 sorties réelles, le nombre de bloqués augmentait (Nord, hall en feu : 250 → 1 256). La faute venait de la simulation de l'évacuation, pas des sorties. Trois règles réelles ont été ajoutées, sans toucher aux sorties (tests : `tests/test_evacuation_regles.py`).
- **a) Pas d'ascenseur pendant une évacuation incendie.** Un ascenseur est retiré (`chemins.capacite_evacuation` = 0). Dans un couloir de quai qui regroupe plusieurs accès, la largeur des ascenseurs est retirée de sa capacité. Un couloir n'est praticable en fauteuil que s'il l'est sans ascenseur (`pmr_evacuation`). Un voyageur en fauteuil qui ne peut sortir qu'en ascenseur reste sur place, **« en attente d'assistance »** (`Simulation.attente_assistance`), compté à part des bloqués : c'est le cas des quais RER souterrains de Nord (41 à 44) et de Lyon (1 à 4). Bilan : évacués + bloqués + en attente d'assistance = présents à l'alarme.
- **b) Un escalator compte comme un escalier** de même largeur : 55 voyageurs par mètre et par minute. C'était déjà le cas dans les données (`capacite_arete`) ; la règle est maintenant aussi dans le cœur. Effet sur les résultats : nul.
- **c) Routage au coût « moins encombré »**, le même que pour les itinéraires, avec l'état connu (en information locale, l'encombrement n'est connu que pour sa zone et ses voisines). Le coût seul ne suffisait pas : chaque zone n'avait qu'un prochain pas, donc toute sa foule basculait d'une sortie à l'autre à chaque pas. Exemple mesuré dans la cour du Havre : deux petites sorties (156 voyageurs par minute) prises tour à tour, la grande (1 092 par minute) jamais, et 204 voyageurs encore là quand la fumée est arrivée. Maintenant (`repartition_vers`), les voyageurs d'une zone se répartissent entre **tous les couloirs qui rapprochent d'une sortie sans allonger l'itinéraire de plus de 50 %**, au prorata de leur capacité. Chaque couloir retenu rapproche strictement d'une sortie : il n'y a pas de boucle.
- **Correction liée** : le taux d'encombrement d'un couloir enfumé se mesure sur sa capacité réelle (divisée par 2). Sinon, un couloir enfumé saturé paraissait à moitié vide.

**Bloqués sans les 32 sorties / avec** (mêmes données, mêmes règles ; « sans » = les 32 sorties et leurs couloirs retirés du graphe). La sortie « la plus utilisée » mise en feu n'est pas la même dans les deux cas.

| Gare | Scénario | Sans les 32 sorties | Avec |
|---|---|---|---|
| Nord | feu dans un commerce | 1 | 13 |
| Nord | feu sur le quai le plus chargé | 7 | 28 |
| Est | feu dans un commerce | 0 | 0 |
| Est | feu sur le quai le plus chargé | 0 | 0 |
| Saint-Lazare | feu dans un commerce | 73 | 6 |
| Saint-Lazare | feu sur le quai le plus chargé | 38 | 0 |
| Lyon | feu dans un commerce | 34 | 34 |
| Lyon | feu sur le quai le plus chargé | 104 | 2 |
| Montparnasse | feu dans un commerce | 12 | 7 |
| Montparnasse | feu sur le quai le plus chargé | 0 | 5 |
| Nord | hall, détecteurs, globale | 247 | 190 |
| Nord | hall, détecteurs, locale | 746 | 535 |
| Nord | hall, sans détecteurs, globale | 828 | 989 |
| Nord | hall, sans détecteurs, locale | 1128 | 1022 |
| Est | hall, détecteurs, globale | 36 | 35 |
| Est | hall, détecteurs, locale | 35 | 35 |
| Est | hall, sans détecteurs, globale | 146 | 98 |
| Est | hall, sans détecteurs, locale | 143 | 96 |
| Saint-Lazare | hall, détecteurs, globale | 53 | 21 |
| Saint-Lazare | hall, détecteurs, locale | 56 | 21 |
| Saint-Lazare | hall, sans détecteurs, globale | 279 | 214 |
| Saint-Lazare | hall, sans détecteurs, locale | 281 | 237 |
| Lyon | hall, détecteurs, globale | 230 | 225 |
| Lyon | hall, détecteurs, locale | 228 | 225 |
| Lyon | hall, sans détecteurs, globale | 521 | 396 |
| Lyon | hall, sans détecteurs, locale | 526 | 396 |
| Montparnasse | hall, détecteurs, globale | 309 | 280 |
| Montparnasse | hall, détecteurs, locale | 499 | 280 |
| Montparnasse | hall, sans détecteurs, globale | 457 | 456 |
| Montparnasse | hall, sans détecteurs, locale | 518 | 531 |
| Nord | sortie la plus utilisée, globale | 22 | 3 |
| Nord | sortie la plus utilisée, locale | 26 | 3 |
| Est | sortie la plus utilisée, globale | 15 | 0 |
| Est | sortie la plus utilisée, locale | 15 | 0 |
| Saint-Lazare | sortie la plus utilisée, globale | 1 | 0 |
| Saint-Lazare | sortie la plus utilisée, locale | 3 | 0 |
| Lyon | sortie la plus utilisée, globale | 86 | 9 |
| Lyon | sortie la plus utilisée, locale | 115 | 9 |
| Montparnasse | sortie la plus utilisée, globale | 13 | 9 |
| Montparnasse | sortie la plus utilisée, locale | 40 | 2 |

**Où ajouter des sorties augmente encore les bloqués, et pourquoi** (sans rien forcer) :
- *Nord, feu dans un commerce (1 → 13) et feu de quai (7 → 28)* : les bloqués en plus sont dans le hall grandes lignes (10) et la mezzanine RER (16). Les nouvelles sorties (place Napoléon-III, portes ouest, rue de Maubeuge) partent de ces zones, voisines du feu. Elles y attirent des voyageurs, et ces zones deviennent infranchissables pendant qu'ils les traversent.
- *Nord, hall en feu, sans détecteurs (828 → 989)* : les bloqués en plus sont dans le hall Transilien (134 → 252) et sur les quais 33 à 35. Sans détecteurs, l'alarme part 90 s après le feu. Les sorties ajoutées au hall Transilien (rue du Faubourg-Saint-Denis : un escalier, 138 voyageurs par minute) et à la mezzanine (rue de Maubeuge : 2 escalators) ont un couloir de **15 m**, fixé à la main, alors que les couloirs des sorties du modèle mesurent 25 à 146 m sur le plan (75 m en médiane). Elles paraissent donc bien plus proches, et les grandes sorties d'origine dépassent la tolérance de détour tant que les petites ne sont pas saturées.
- *Montparnasse, feu de quai (0 → 5) ; hall en feu, sans détecteurs, information locale (518 → 531)* : écarts faibles, même mécanisme (mezzanine et hall Pasteur, sorties à 15 m).
- Partout ailleurs, les sorties ajoutées **diminuent** les bloqués (par exemple Lyon, hall en feu sans détecteurs : 521 → 396 ; Saint-Lazare, feu dans un commerce : 73 → 6).
- Piste, non appliquée car elle touche aux sorties : donner aux couloirs des sorties ajoutées une longueur mesurée comme les autres (distance sur le plan, ou distance réelle de la porte OSM à la zone).

### Résultats d'incendie (8 h, version finale du 01/12/2026)

Réglages de l'appli : profils horaires réels, attente dans le hall, critère « moins encombré » (`CRITERE_DEFAUT`), règles d'évacuation ci-dessus. **Règle de lecture** : une durée d'évacuation se lit toujours avec le nombre de voyageurs bloqués.

**Feu dans un commerce ou sur le quai le plus chargé** (détecteurs, information globale)

| Gare | Présents | Commerce | Quai |
|---|---|---|---|
| Nord | 3 113 | Presse : 13 bloqués (1 %) en 8 min | Quai voie 36 : 28 bloqués (1 %) en 5 min |
| Est | 500 | Presse : aucun bloqué en 2 min | Quai voies 25 et 26 : aucun bloqué en 2 min |
| Saint-Lazare | 1 730 | Boutiques mode : 6 bloqués (1 %) en 4 min 50 | Quai voies 25 et 26 : aucun bloqué en 4 min 50 |
| Lyon | 1 480 | Restaurant (étage) : 34 bloqués (2 %), 1 en attente d'assistance en 4 min 20 | Quai voies M et N : 2 bloqués (1 %) en 6 min 10 |
| Montparnasse | 1 311 | Boutiques : 7 bloqués (1 %) en 4 min 30 | Quai voies 20 et 21 : 5 bloqués (1 %) en 7 min 20 |

**Scénario difficile : feu dans le hall principal** (`config.HALL_PRINCIPAL`)

| Gare | Hall | Présents | détecteurs, globale | détecteurs, locale | sans détecteurs, globale | sans détecteurs, locale |
|---|---|---|---|---|---|---|
| Nord | Hall grandes lignes | 3 113 | 190 bloqués (6 %) en 4 min 50 | 535 bloqués (17 %) en 5 min 10 | 989 bloqués (32 %) en 4 min 10 | 1 022 bloqués (33 %) en 4 min 10 |
| Est | Hall départs | 500 | 35 bloqués (7 %) en 2 min 10 | 35 bloqués (7 %) en 2 min 10 | 98 bloqués (20 %) en 2 min | 96 bloqués (20 %) en 2 min |
| Saint-Lazare | Salle des pas perdus | 1 730 | 21 bloqués (1 %) en 4 min 50 | 21 bloqués (1 %) en 4 min 50 | 214 bloqués (12 %) en 4 min 50 | 237 bloqués (14 %) en 4 min 50 |
| Lyon | Hall 1 | 1 480 | 225 bloqués (15 %), 1 en attente d'assistance en 3 min 30 | 225 bloqués (15 %), 1 en attente d'assistance en 3 min 30 | 396 bloqués (27 %) en 3 min 40 | 396 bloqués (27 %) en 3 min 40 |
| Montparnasse | Hall Maine (rez-de-chaussée) | 1 311 | 280 bloqués (21 %), 1 en attente d'assistance en 4 min | 280 bloqués (21 %), 1 en attente d'assistance en 3 min 50 | 456 bloqués (35 %) en 4 min | 531 bloqués (40 %) en 4 min 10 |

**Feu sur la sortie la plus utilisée en évacuation** (avec détecteurs). « La plus utilisée » : celle que vise le plus de voyageurs, sans feu, au plus court.

| Gare | Sortie en feu | Présents | Information globale | Information locale |
|---|---|---|---|---|
| Nord | Accès métro / RER | 3 113 | 3 bloqués (1 %), 4 en attente d'assistance en 3 min 40 | 3 bloqués (1 %), 4 en attente d'assistance en 3 min 40 |
| Est | Sortie rue du Faubourg-Saint-Martin | 500 | aucun bloqué en 2 min | aucun bloqué en 2 min |
| Saint-Lazare | Sortie rue de Rome (niveau des quais) | 1 730 | aucun bloqué en 4 min 50 | aucun bloqué en 4 min 50 |
| Lyon | Sortie rue de Bercy | 1 480 | 9 bloqués (1 %), 1 en attente d'assistance en 6 min 10 | 9 bloqués (1 %), 1 en attente d'assistance en 6 min 10 |
| Montparnasse | Sortie rue du Commandant-Mouchotte | 1 311 | 9 bloqués (1 %) en 4 min 30 | 2 bloqués (1 %) en 4 min 30 |

Ce qu'on en retient :
- **Détecteurs** : sans eux, l'alarme part 1 min plus tard, et il y a 1,6 à 10 fois plus de voyageurs bloqués quand le hall principal brûle (Saint-Lazare 21 → 214, Nord 190 → 989).
- **Information locale ou globale** : un écart net apparaît à Nord (hall en feu, détecteurs : 190 bloqués en globale, 535 en locale) et à Montparnasse sans détecteurs (456 / 531). En locale, les voyageurs ne voient ni l'encombrement ni l'état des zones lointaines : ils se répartissent moins bien. Ailleurs, l'écart reste faible, car nos graphes sont peu profonds.
- **Voyageurs en attente d'assistance** : 1 à 4 selon le scénario (2 % de voyageurs en fauteuil, sur les quais desservis seulement par ascenseur).

### Points d'articulation des plans de gare (Tarjan, `points_articulation`)

Graphe interne non orienté, avec un nœud « extérieur » relié à toutes les sorties. Une zone est un point d'articulation si sa perte coupe d'autres zones de **toute** sortie.

| Gare | Zone | Zones coupées de toute sortie si elle est perdue |
|---|---|---|
| Nord | Hall Transilien | Boutique |
| Nord | Hall grandes lignes | Presse, Boulangerie, Espace restauration, Sanitaires hall |
| Nord | Mezzanine RER (niveau -1) | Sanitaires RER |
| Est | Hall arrivées | Café |
| Est | Hall départs | Presse, Boutique quais, Sanitaires, Quai voies 5 et 6 |
| Saint-Lazare | Galerie commerciale (niveau -1) | Boutiques mode, Restauration, Supermarché |
| Saint-Lazare | Salle des pas perdus | Sanitaires |
| Lyon | Hall 1 | Restaurant (étage), Boutiques, Sanitaires hall 1 |
| Lyon | Hall 2 | Presse |
| Lyon | Salle d'échanges RER / métro (niveau -1) | Sanitaires RER, Quai voies 1 et 3, Quai voies 2 et 4 |
| Montparnasse | Hall Maine (rez-de-chaussée) | Boutiques, Restauration |
| Montparnasse | Hall Pasteur | Quai voies 25 et 26, Quai voies 27 et 28 |
| Montparnasse | Mezzanine (niveau +1) | Presse, Sanitaires |

Liste inchangée après l'attente dans le hall et les règles d'évacuation (le graphe ne change pas).

- Le **hall Maine** reste un point d'articulation, mais seulement pour deux commerces du modèle (« Boutiques », « Restauration ») qui n'y ont qu'un couloir. Avec les sorties réelles, ce n'est plus un passage obligé : les sorties rue du Commandant-Mouchotte et boulevard de Vaugirard partent de la mezzanine (têtes de quai).
- Points faibles venant des données réelles : quai 5-6 de l'Est (seule sa tête de quai le relie), quais RER de Lyon (seulement par la salle d'échanges), quais Vaugirard 25 à 28 de Montparnasse (seulement par le hall Pasteur).

### Information locale ou globale (correction du 01/12/2026)

- **Avant** : le coût des couloirs (`chemins.cout`) et le choix de la sortie visée (`Simulation._cibles`) relisaient l'état réel de toutes les zones. L'information locale ne cachait donc rien, et les écarts étaient exactement nuls.
- **Maintenant** : seul l'état **connu** guide les voyageurs.
  - L'état connu d'une zone est celui que les détecteurs ont signalé (avec un retard δ sans détecteur), ou « bloquée » si des voyageurs l'ont découverte en essayant d'y entrer (`Simulation.decouverts`).
  - En **information globale**, chacun connaît l'état connu de toutes les zones.
  - En **information locale**, chacun ne connaît que le sien et celui de ses voisines directes, couloirs compris.
  - Le coût des couloirs et le choix de la sortie utilisent uniquement cet état connu. L'état réel reste une contrainte physique : on ne peut pas entrer dans une zone bloquée, et on recalcule son itinéraire en la découvrant.
- **Tests** (`tests/test_connaissance.py`) : en information locale, une sortie bloquée à 2 couloirs ou plus n'est pas évitée tant qu'on n'est pas à côté ; en information globale, elle l'est tout de suite. On découvre une zone non détectée en butant dessus, et on n'entre jamais dans une zone bloquée.
- **Coût** : en information locale, un Dijkstra par zone, O(n (n + m) log n) par pas et par destination, contre O((n + m) log n) en globale.

### Questions de modélisation

- **Personnes déjà engagées dans une arête qui devient bloquée.** Elles terminent leur traversée, puisque leur place est réservée. Si le nœud d'arrivée est devenu infranchissable à leur arrivée, elles sont comptées comme **piégées dans le couloir** (`pieges_couloir`). Les autres sont re-routées au pas suivant.
- **Une arête enfumée perd-elle de la capacité ?** Oui : quand la fumée moyenne de ses deux extrémités dépasse θ1, sa capacité est divisée par 2 (visibilité réduite, ralentissement). Son coût de routage est aussi multiplié par 3.
- **Connaissance globale ou locale ?** Les deux sont implémentées, avec un sélecteur dans l'interface.
  - *Globale* : les occupants connaissent tous les statuts détectés (annonces, signalétique dynamique).
  - *Locale* : un occupant ne connaît que l'état de son nœud et de ses voisins ; ailleurs, il suppose que tout est libre. Il peut donc s'engager vers une zone bloquée et devoir rebrousser chemin. On compare les durées d'évacuation et le nombre de personnes piégées entre les deux modes.

## 4. Graphe des propriétés — `gares/core/proprietes.py`

Les données sont fictives (`gares/data/proprietaires.json`). Tous les algorithmes sont codés à la main et vérifiés contre networkx dans les tests.

1. **Connexité** : G_P est **connexe**. La recherche se fait par un parcours en largeur, en O(n + m).
2. **Cliques** : si un propriétaire p possède les centres c1, …, ck, alors chaque paire {ci, cj} vérifie la condition de définition, avec p comme propriétaire commun. Ses centres forment donc une clique K_k. Ainsi E_P est l'union de ces cliques, et **|E_P| ≤ Σ_p C(k_p, 2)**, avec égalité quand les cliques ne partagent aucune arête. Sur nos données, 6 ≤ 6.
3. **Points d'articulation** : avec l'algorithme de Tarjan (valeurs low, O(n + m)), on trouve **Gare de Lyon**. Montparnasse n'est reliée au reste que par elle, via Rive Gauche Partners.
   - Les propriétaires dont la disparition scinde le réseau sont **Rive Gauche Partners**, qui isolerait Montparnasse, et **Foncière Lumière**, qui isolerait Gare de l'Est.
4. **Graphe de contrôle G→P** :
   - Arcs : Nord → Est et Nord → Saint-Lazare (Foncière Lumière, 60 % de Nord), Saint-Lazare → Lyon (Holding Haussmann, 55 %), Lyon → Nord (Fonds Bercy, 75 %).
   - Composantes fortement connexes (Tarjan) : **{Nord, Saint-Lazare, Lyon}**, une chaîne de contrôle circulaire, puis {Est} et {Montparnasse}.
   - Le graphe réduit est **acyclique**, comme tout graphe quotient par les CFC. On le vérifie avec l'algorithme de Kahn.
   - Sa source est le bloc {Nord, Saint-Lazare, Lyon}. Son puits est {Est}, contrôlé sans rien contrôler. Montparnasse est isolée : Capital Maine la contrôle, mais ne détient rien d'autre.

## Limites

- **Accès réels → zones du modèle** : les accès viennent d'OSM et de la SNCF, mais la zone où ils mènent est une règle par gare (niveau, côté). Le partage des têtes de quai entre hall départs et hall arrivées à la gare de l'Est est une hypothèse (moitié ouest / moitié est). Les accès vers des niveaux absents du modèle ne sont pas reliés : terminal Transmanche à Nord, jardin Atlantique à Montparnasse.

- **Données ouvertes** : la fréquentation SNCF compte les voyageurs annuels de toute la gare (RER compris), alors que notre graphe interne n'en représente qu'une partie : on l'utilise pour les proportions entre gares, pas en valeur absolue. Les profils IDFM portent sur les validations (entrées), pas sur les sorties ni les correspondances internes.

- Les flux de voyageurs sont des estimations du groupe, et les plans intérieurs sont simplifiés.
- **Données OpenStreetMap** (`scripts/extraire_osm.py`, détail dans `docs/CORRECTIONS.md`). Les positions des gares et des sources, les longueurs source → gare, la marche Nord ↔ Est (0,65 km) et le tracé de la Seine viennent d'OSM. Ces données ont leurs propres limites :
  - **Une seule source par type** : le point OSM le plus proche de la gare. Une vraie gare a plusieurs parkings, arrêts et bouches de métro, et on les agrège en un seul point.
  - **Le réseau piéton OSM ne connaît pas l'intérieur des gares**. Si une source est à moins de 150 m à vol d'oiseau et que la marche dépasse 3 fois cette distance, on prend vol d'oiseau × 1,3 (cas de la Gare de Lyon, RER : 62 m au lieu de 351 m). On impose aussi un minimum de 50 m (parking sous Montparnasse : 0 m dans OSM).
  - **Le point « quartier »** est le centre du quartier OSM le plus proche, hors du bâtiment de la gare. Il peut donc être loin : 827 m pour la Gare de l'Est, 936 m pour Saint-Lazare. À Montparnasse, OSM n'a aucun point de quartier à moins de 900 m : on prend l'entrée « Porte Océane », côté place Raoul-Dautry.
  - **Deux choix faits à la main** : la bouche « Galerie marchande » (Gare de l'Est) est écartée, et les parkings sont refusés comme gare routière.
  - **Le temps de marche** se calcule à vitesse constante (1,2 m/s), sans escaliers ni foule.
  - **Ce qui reste estimé** : les connexions métro / RER / bus entre gares (OSM ne donne pas de temps de trajet), les flux de voyageurs et les capacités.
  - **Instantané figé** : les données OSM sont extraites une fois et ne se mettent pas à jour. L'appli ne fait aucun appel réseau, et sans `gares/data/osm/` elle reprend les valeurs estimées.
- **Carte** : les pictos des sources sont placés en couronne autour de leur gare, pour la lisibilité, et non à leur position GPS. Le contour des arrondissements reste le contour simplifié d'origine.
- La population est continue : on manipule des quantités réelles, pas des agents individuels. C'est un modèle macroscopique.
