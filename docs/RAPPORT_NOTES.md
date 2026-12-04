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
- **Mise à l'échelle commune** : après le calibrage, tous les débits sont multipliés par **un seul facteur k**, le même pour les 5 gares : les proportions et l'ordre de la fréquentation réelle sont donc conservés exactement. k est calé par simulation : chaque gare est simulée 1 h (360 pas) à son heure la plus chargée, et k est ajusté (k ← k × 0,8 / occupation maximale) jusqu'à ce que la gare la plus contrainte atteigne 80 % de sa capacité. Résultat (01/12/2026, avec l'attente dans le hall et les couloirs des sorties ajoutées mesurés) : k = 0,40, calé sur Lyon (80 %) ; Nord monte à 72 %. Avant l'attente dans le hall, k valait 0,50 (calé sur Montparnasse) : les voyageurs qui attendent dans le hall restent plus longtemps dans la gare, donc la même cible de 80 % est atteinte avec des débits plus faibles. Un calage sur Nord seul (k = 0,65) mettait Lyon, Saint-Lazare et Montparnasse au-dessus de 100 % à 18 h, car leurs graphes internes sont petits par rapport à leur trafic.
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
| Nord | 4 521 | 3 231 (71 %) | 163 | 3 158 (70 %) | 147 | Quai sans numéro (89 %) |
| Est | 2 766 | 524 (19 %) | 26 | 756 (27 %) | 38 | Quai voies 13 et 14 (46 %) |
| Saint-Lazare | 4 781 | 1 890 (40 %) | 77 | 2 442 (51 %) | 101 | Quai voies 12 et 13 (85 %) |
| Lyon | 4 360 | 1 543 (35 %) | 75 | 1 972 (45 %) | 119 | Quai voie 5 (77 %) |
| Montparnasse | 3 400 | 1 404 (41 %) | 58 | 1 938 (57 %) | 81 | Quai voies 16 et 17 (90 %) |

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
| Nord | feu dans un commerce | 1 | 1 |
| Nord | feu sur le quai le plus chargé | 5 | 4 |
| Est | feu dans un commerce | 0 | 0 |
| Est | feu sur le quai le plus chargé | 0 | 0 |
| Saint-Lazare | feu dans un commerce | 70 | 6 |
| Saint-Lazare | feu sur le quai le plus chargé | 48 | 0 |
| Lyon | feu dans un commerce | 33 | 33 |
| Lyon | feu sur le quai le plus chargé | 101 | 60 |
| Montparnasse | feu dans un commerce | 7 | 7 |
| Montparnasse | feu sur le quai le plus chargé | 0 | 0 |
| Nord | hall, détecteurs, globale | 240 | 191 |
| Nord | hall, détecteurs, locale | 724 | 673 |
| Nord | hall, sans détecteurs, globale | 813 | 702 |
| Nord | hall, sans détecteurs, locale | 1110 | 1025 |
| Est | hall, détecteurs, globale | 34 | 34 |
| Est | hall, détecteurs, locale | 34 | 34 |
| Est | hall, sans détecteurs, globale | 139 | 136 |
| Est | hall, sans détecteurs, locale | 136 | 133 |
| Saint-Lazare | hall, détecteurs, globale | 74 | 21 |
| Saint-Lazare | hall, détecteurs, locale | 69 | 23 |
| Saint-Lazare | hall, sans détecteurs, globale | 270 | 192 |
| Saint-Lazare | hall, sans détecteurs, locale | 254 | 213 |
| Lyon | hall, détecteurs, globale | 223 | 223 |
| Lyon | hall, détecteurs, locale | 222 | 221 |
| Lyon | hall, sans détecteurs, globale | 500 | 498 |
| Lyon | hall, sans détecteurs, locale | 505 | 503 |
| Montparnasse | hall, détecteurs, globale | 300 | 272 |
| Montparnasse | hall, détecteurs, locale | 486 | 350 |
| Montparnasse | hall, sans détecteurs, globale | 443 | 489 |
| Montparnasse | hall, sans détecteurs, locale | 504 | 542 |
| Nord | sortie la plus utilisée, globale | 20 | 21 |
| Nord | sortie la plus utilisée, locale | 26 | 60 |
| Est | sortie la plus utilisée, globale | 14 | 14 |
| Est | sortie la plus utilisée, locale | 14 | 14 |
| Saint-Lazare | sortie la plus utilisée, globale | 2 | 22 |
| Saint-Lazare | sortie la plus utilisée, locale | 4 | 23 |
| Lyon | sortie la plus utilisée, globale | 80 | 66 |
| Lyon | sortie la plus utilisée, locale | 111 | 66 |
| Montparnasse | sortie la plus utilisée, globale | 12 | 7 |
| Montparnasse | sortie la plus utilisée, locale | 40 | 20 |

**Où ajouter des sorties augmente encore les bloqués, et pourquoi** (couloirs des sorties ajoutées mesurés sur le plan, comme ceux des sorties d'origine ; sans rien forcer) :
- *Montparnasse, hall en feu, sans détecteurs (443 → 489 en globale, 504 → 542 en locale)* : les bloqués en plus sont **piégés dans les couloirs des sorties du niveau 4** (accès dalle : 46 ; boulevard Pasteur, rue du Cotentin). Ces sorties partent du hall Pasteur par des couloirs longs (167 à 231 m sur le plan, soit 2 à 3 min de marche). Pendant ce temps, la fumée remplit la sortie elle-même : dans le modèle, une sortie est une zone qui reçoit la fumée de sa voisine, et la fumée ne s'échappe jamais vers la rue. Les voyageurs arrivent devant une sortie devenue infranchissable. C'est une limite du modèle de fumée, pas des sorties.
- *Nord, feu sur l'accès métro / RER (20 → 21 en globale, 26 → 60 en locale)* : les bloqués en plus sont **piégés dans le couloir de l'accès métro en feu** (21 → 55). Détectée, cette sortie est d'abord « enfumée » (coût ×3), pas « bloquée » : elle reste parmi les couloirs entre lesquels les voyageurs de la mezzanine se répartissent, jusqu'à ce qu'elle devienne infranchissable. Avec la sortie rue de Maubeuge, plus de voyageurs passent par la mezzanine, donc plus s'engagent vers l'accès métro.
- *Saint-Lazare, feu sur la sortie la plus utilisée (2 → 22, 4 → 23)* : **ce n'est pas le même scénario**. Avec les sorties ajoutées, la sortie la plus utilisée devient « cour de Rome - rue Saint-Lazare », qui n'existe pas sans elles. Les 22 bloqués sont dans son propre couloir quand elle brûle.
- Partout ailleurs, les sorties ajoutées **diminuent** les bloqués ou ne changent rien. Par exemple : Saint-Lazare, feu dans un commerce, 70 → 6 ; feu de quai, 48 → 0 ; hall en feu avec détecteurs, 74 → 21 ; Nord, hall en feu sans détecteurs, 813 → 702 ; Montparnasse, hall en feu avec détecteurs, en locale, 486 → 350.
- Avec les couloirs de 15 m, les hausses de Nord (feu dans un commerce, feu de quai, hall Transilien) venaient de sorties qui paraissaient trop proches. Elles ont disparu avec la mesure.
- Les couloirs mesurés sont plus longs que ceux des sorties d'origine (88 à 231 m, contre 25 à 146 m). La position d'une sortie ajoutée sur le plan a été choisie pour que les noms ne se chevauchent pas (`place_libre`), ce qui l'éloigne de sa zone. La méthode est la même, mais ces longueurs restent schématiques, comme toutes celles du plan.

### Résultats d'incendie (8 h, version finale du 01/12/2026)

Réglages de l'appli : profils horaires réels, attente dans le hall, critère « moins encombré » (`CRITERE_DEFAUT`), règles d'évacuation ci-dessus. **Règle de lecture** : une durée d'évacuation se lit toujours avec le nombre de voyageurs bloqués.

**Feu dans un commerce ou sur le quai le plus chargé** (détecteurs, information globale)

| Gare | Présents | Commerce | Quai |
|---|---|---|---|
| Nord | 3 302 | Presse : 1 bloqué (1 %), 2 en attente d'assistance en 6 min 40 | Quai voie 36 : 4 bloqués (1 %) en 6 min 10 |
| Est | 489 | Presse : aucun bloqué en 4 min 10 | Quai voies 25 et 26 : aucun bloqué en 4 min 10 |
| Saint-Lazare | 1 832 | Boutiques mode : 6 bloqués (1 %) en 8 min | Quai voies 25 et 26 : aucun bloqué en 7 min 10 |
| Lyon | 1 518 | Restaurant (étage) : 33 bloqués (2 %), 1 en attente d'assistance en 5 min 40 | Quai voies M et N : 60 bloqués (4 %) en 10 min 10 |
| Montparnasse | 1 353 | Boutiques : 7 bloqués (1 %) en 9 min 20 | Quai voies 20 et 21 : aucun bloqué en 7 min 10 |

**Scénario difficile : feu dans le hall principal** (`config.HALL_PRINCIPAL`)

| Gare | Hall | Présents | détecteurs, globale | détecteurs, locale | sans détecteurs, globale | sans détecteurs, locale |
|---|---|---|---|---|---|---|
| Nord | Hall grandes lignes | 3 302 | 191 bloqués (6 %) en 7 min 20 | 673 bloqués (20 %) en 8 min 40 | 702 bloqués (22 %) en 7 min 20 | 1 025 bloqués (32 %) en 7 min 40 |
| Est | Hall départs | 489 | 34 bloqués (7 %) en 3 min 30 | 34 bloqués (7 %) en 3 min 30 | 136 bloqués (26 %) en 3 min 50 | 133 bloqués (26 %) en 3 min 50 |
| Saint-Lazare | Salle des pas perdus | 1 832 | 21 bloqués (1 %) en 6 min 10 | 23 bloqués (1 %) en 6 min 20 | 192 bloqués (11 %) en 6 min | 213 bloqués (12 %) en 6 min |
| Lyon | Hall 1 | 1 518 | 223 bloqués (15 %) en 5 min 50 | 221 bloqués (15 %) en 5 min 10 | 498 bloqués (34 %) en 5 min 30 | 503 bloqués (34 %) en 5 min 10 |
| Montparnasse | Hall Maine (rez-de-chaussée) | 1 353 | 272 bloqués (20 %) en 7 min 50 | 350 bloqués (26 %) en 11 min | 489 bloqués (37 %) en 7 min 30 | 542 bloqués (41 %) en 10 min |

**Feu sur la sortie la plus utilisée en évacuation** (avec détecteurs). « La plus utilisée » : celle que vise le plus de voyageurs, sans feu, au plus court.

| Gare | Sortie en feu | Présents | Information globale | Information locale |
|---|---|---|---|---|
| Nord | Accès métro / RER | 3 302 | 21 bloqués (1 %) en 5 min 50 | 60 bloqués (2 %) en 6 min 30 |
| Est | Accès métro / RER | 489 | 14 bloqués (3 %) en 3 min | 14 bloqués (3 %) en 3 min |
| Saint-Lazare | Sortie cour de Rome - rue Saint-Lazare | 1 832 | 22 bloqués (1 %) en 9 min 10 | 23 bloqués (1 %) en 10 min 50 |
| Lyon | Accès RER A / D, métro | 1 518 | 66 bloqués (4 %) en 8 min 30 | 66 bloqués (4 %) en 8 min 30 |
| Montparnasse | Sortie bus / taxis | 1 353 | 7 bloqués (1 %) en 8 min 40 | 20 bloqués (1 %) en 9 min 30 |

Ce qu'on en retient :
- **Détecteurs** : sans eux, l'alarme part 1 min plus tard, et il y a 1,8 à 9 fois plus de voyageurs bloqués quand le hall principal brûle (Montparnasse 272 → 489, Saint-Lazare 21 → 192).
- **Information locale ou globale** : écart net à Nord (hall en feu, détecteurs : 191 bloqués en globale, 673 en locale), à Montparnasse (272 / 350) et pour le feu sur l'accès métro de Nord (21 / 60). En locale, les voyageurs ne voient ni l'encombrement ni l'état des zones lointaines : ils se répartissent moins bien et s'engagent plus souvent vers une zone qui va se bloquer. Ailleurs, l'écart reste faible, car nos graphes sont peu profonds.
- **Durées** : plus longues qu'avant (jusqu'à 11 min), car les couloirs des sorties ajoutées sont mesurés au lieu de valoir 15 m.
- **Voyageurs en attente d'assistance** : 1 à 2 selon le scénario (2 % de voyageurs en fauteuil, sur les quais desservis seulement par ascenseur).

### Points d'articulation des plans de gare (Tarjan, `points_articulation`)

Graphe interne non orienté, avec un nœud « extérieur » relié à toutes les sorties. Une zone est un point d'articulation si sa perte coupe d'autres zones de **toute** sortie.

| Gare | Zone | Zones coupées de toute sortie si elle est perdue |
|---|---|---|
| Nord | Hall Transilien | Boutique |
| Nord | Hall grandes lignes | Presse, Boulangerie, Espace restauration, Sanitaires hall |
| Nord | Mezzanine RER (niveaux -1 et -2) | Sanitaires RER |
| Est | Hall arrivées | Café |
| Est | Hall départs | Presse, Boutique quais, Sanitaires, Quai voies 5 et 6 |
| Saint-Lazare | Galerie commerciale (niveau -1) | Boutiques mode, Restauration, Supermarché |
| Saint-Lazare | Salle des pas perdus | Sanitaires |
| Lyon | Hall 1 | Restaurant (étage), Boutiques, Sanitaires hall 1 |
| Lyon | Hall 2 | Presse |
| Lyon | Salle d'échanges RER / métro (niveaux -1 et -2) | Sanitaires RER, Quai voies 1 et 3, Quai voies 2 et 4 |
| Montparnasse | Hall Maine (rez-de-chaussée) | Boutiques, Restauration |
| Montparnasse | Hall Pasteur | Quai voies 25 et 26, Quai voies 27 et 28 |
| Montparnasse | Mezzanine (niveau +1) | Presse, Sanitaires |

Liste inchangée après l'attente dans le hall, les règles d'évacuation et la mesure des couloirs des sorties ajoutées (seules des longueurs changent, pas les liaisons).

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

### Vue en étages (2,5D) — `gares/ui/etages.py`, `VueGare._mise_en_page_etages`

- **Un plateau par niveau**, en perspective isométrique (projection : u = (x − y)·cos 30°, v = (x + y)·sin 30° − rang·écart), empilés du plus bas au plus haut, avec un écart vertical calculé pour que deux plateaux voisins ne se recouvrent pas. Rotation par quarts de tour, pas de 3D libre ; tout est dessiné en pygame (polygones), sans bibliothèque 3D.
- **Niveaux** : quais d'après le tag OSM `level` ; halls, mezzanines et couloirs d'après les accès OSM des quais ou le nom de la zone (`NIVEAUX_ZONES`) ; commerces, WC et sorties sur le plateau de la zone à laquelle ils sont reliés (hypothèse). La numérotation OSM est propre à chaque gare : sur chaque plateau, le nom lisible (« quais », « rue », « métro ») est plus visible que le numéro.
- **Liaisons verticales** : les couloirs qui relient deux niveaux (escaliers, escalators, ascenseurs, accès des quais). Celles qui relient les mêmes zones de deux plateaux (les quais d'un niveau comptant pour une zone) forment un **faisceau** : un trait épais avec le nombre d'accès (« 13 accès » à l'Est), coloré par l'occupation globale de ses liaisons (flux total / capacité totale) en Flux, hachuré dès qu'une de ses liaisons est bloquée en Incendie ; le détail apparaît au survol ou au zoom. En évacuation, les ascenseurs sont hachurés (ils ne sont pas utilisés).
- **Sorties dont la porte est à un autre niveau** : au bord du plateau de leur zone, avec la mention du niveau et une petite liaison verticale (pas de plateau qui ne contiendrait que des sorties).
- **Niveaux réunis** : Nord et Lyon ont un seul plateau « −1 / −2 » (une seule zone dans les données ; noms corrigés, voir `docs/CORRECTIONS.md`).
- **Hypothèses de niveau (sans source)** : le restaurant de Lyon sur un petit plateau « étage » au-dessus du hall 1 (relié par un escalier, aucun numéro de niveau) ; l'accès au parking souterrain de Lyon au niveau −1 (relié par ascenseur, niveau inconnu) ; le couloir métro de Montparnasse au niveau −1 (il descend vers Montparnasse-Bienvenüe, niveau inconnu). Le parking et le couloir métro sont dessinés avec un contour en pointillés et la mention « niveau supposé ».
- **Empilement** : l'élévation de chaque niveau est calculée pour qu'il passe juste au-dessus de chaque niveau inférieur qu'il recouvrirait à l'écran (mêmes abscisses), avec un petit écart minimal : des niveaux déjà séparés sur le plan restent proches, la pile reste compacte. Perspective un peu plus plongeante que l'isométrie (facteur vertical 0,38 au lieu de 0,5) pour gagner de la hauteur.
- **Étiquettes** : placées une seule fois, sans chevauchement entre elles ni avec les zones (noms des plateaux, nombre d'accès, numéros de voies, noms des sorties, « niveau supposé », commerces), dessinées par-dessus tout. Sans place libre, une étiquette n'apparaît qu'au survol ou au zoom.
- **Bilan** : les pastilles « N bloqués » sont arrondies par la méthode du plus fort reste : leur somme est exactement le nombre de bloqués de la phrase ; une pastille éloignée de sa zone y est reliée par un trait.
- État : l'Est (2 niveaux) et Montparnasse (5 niveaux : « métro » −1 supposé, « rue · hall Maine » 0, « mezzanine » +1, « quais » +2, « hall Pasteur » +3 ; la dalle, niveau 4, n'a pas de plateau : ses portes sont au bord du hall Pasteur avec « porte : niveau +4 »). Nord (3 plateaux : « rue · quais » 0, « mezzanine RER » −1 et −2 réunis, « quais RER B / D » −3), Lyon (5 plateaux : « étage » du restaurant, « quais · halls » 1, « parking » −1 supposé, « salle d'échanges » −1 et −2 réunis, « quais RER A / D » −3) et Saint-Lazare (4 plateaux : « quais · pas perdus » 1, « rue · cours » 0, « galerie » −1, « métro · RER E » −2). La vue Étages garde les positions du plan schématique, avec une orientation fixe par gare (la plus lisible : le moins d'étiquettes cachées, `scripts/orientation_etages.py`).

### Rendu réaliste OpenStreetMap (couche visuelle seulement)

- **Ce qui est dessiné** : sur la carte de Paris seulement, les rues principales, les rues secondaires autour des gares (au zoom × 2), les voies ferrées qui arrivent dans les gares et les parcs. Un plan de gare « réel » (vue de dessus sur le fond OSM) a été essayé puis retiré (04/12/2026) : les zones d'un autre niveau que les quais s'y superposaient aux quais ; la vue Étages montre mieux les niveaux. Données extraites une fois (`extraire_osm.py --fond-carte`, `--plans`), simplifiées par Douglas-Peucker (8 m pour la carte, 3 m pour les rues locales, 1,5 m pour les plans). L'appli ne fait aucun appel réseau ; sans ces fichiers, rendu schématique.
- **Positions réelles des zones** (`positions_reelles.py`, `positions.json`, utilisées seulement pour comparer les longueurs ci-dessous) : chaque quai sur son quai OSM, chaque sortie à ses portes OSM (moyenne si plusieurs), les sorties d'origine à la porte que le générateur leur associe. **Hypothèses** : halls, mezzanines, couloirs, commerces et WC n'ont pas de position dans OSM ; ils sont **estimés** (un peu au-delà des têtes de leurs quais, ou au milieu de leurs accès le long des voies, ou près de leurs zones voisines), puis ramenés dans le contour du bâtiment. Ces positions ne servent qu'au dessin.
- **Aucune donnée du graphe ne change** : zones, couloirs, longueurs et capacités sont les mêmes, donc aucun résultat ne bouge (`tests/test_reel.py`).
- **Longueurs** : comparaison entre la longueur de chaque couloir dans le modèle et la distance entre ses deux bouts réels (sur un quai : son point d'accès réel). Presque tous les grands écarts touchent une position estimée (un hall ou une mezzanine) : ils disent surtout que nos estimations sont approximatives. Un seul grand écart se trouve entre deux positions OSM sûres. On ne change rien pour l'instant (décision du groupe à prendre).

| Gare | Couloirs | très différents (× 2 ou ÷ 2) | dont entre deux positions OSM | rapport médian réel / modèle |
|---|---|---|---|---|
| NORD | 57 | 28 | 0 | × 1.7 |
| EST | 40 | 16 | 0 | × 1.5 |
| ST_LAZARE | 53 | 22 | 1 | × 1.6 |
| LYON | 55 | 24 | 0 | × 1.8 |
| MONTPARNASSE | 55 | 40 | 0 | × 3.8 |

Très différents entre deux positions OSM (les plus sûrs) :
| Gare | Couloir | Modèle | Réel | Rapport |
|---|---|---|---|---|
| ST_LAZARE | Quai voie 27 ↔ Sortie rue de Londres (depuis la voie 27) | 114 m | 44 m | × 0.4 |

### « Où suis-je ? » — `gares/ui/guide.py` (aucun algorithme nouveau)

- Le voyageur de l'épingle suit le même cœur que les voyageurs de la simulation : `prochains_pas_vers` (un
  Dijkstra multi-source sur le graphe transposé, O((n + m) log n)) vers les sorties.
- Sans feu : la sortie la plus proche au critère « court » (en fauteuil : « pmr », seulement des couloirs
  accessibles, jamais d'escalier ni d'escalator ; l'ascenseur reste permis hors évacuation).
- Pendant le feu : l'état CONNU (`Simulation.statut_connu` : détecté, ou découvert en butant), jamais l'état
  réel ; en information locale, seulement la zone où se trouve le voyageur et ses voisines (comme
  `Simulation._tables`). Après l'alarme, règles d'évacuation (pas d'ascenseur). Les sorties connues comme
  bloquées ne sont pas visées.
- **Choix validé par le groupe (04/12/2026) : le voyageur de l'épingle suit le plus court** (critère
  « court », « pmr » en fauteuil), même pendant l'évacuation, alors que la foule de la simulation prend le
  « moins encombré ». Justification :
  1. c'est un seul voyageur, qui ne pèse pas sur l'encombrement : il n'a pas à se répartir entre les couloirs
     comme la foule (`repartition_vers`) ;
  2. son itinéraire ne change alors que pour une raison qu'on peut lui expliquer en une phrase (une zone de
     son itinéraire devient enfumée, coût × 3, ou bloquée, retirée) ; avec « fluide », il changerait à chaque
     variation de l'encombrement, sans raison visible, et l'historique des changements deviendrait illisible ;
  3. c'est la consigne réelle donnée aux voyageurs : rejoindre la sortie la plus proche qui n'est pas enfumée ;
  4. le reste du calcul est exactement celui de la foule : même état connu, même information locale ou
     globale, mêmes règles d'évacuation (pas d'ascenseur après l'alarme).
- Recalcul à chaque pas de la simulation et à chaque zone atteinte ; si la zone vers laquelle il marche devient
  connue comme bloquée, il fait demi-tour. Sans chemin : il reste sur place (« attendez les secours » ; en
  fauteuil, « en attente d'assistance »).
- « Suivre » : vitesse de marche = temps de traversée de chaque couloir (le même que celui de la simulation),
  en temps simulé (Δt = 10 s par pas).

### Visite 3D (PC, décor seulement, bonus figé à J2) — `gares/visite3d/`

- Même graphe, autre dessin : chaque zone devient un sol à la hauteur de son niveau (6 m par niveau), chaque
  quai OSM un quai en relief, chaque arête qui change de niveau un escalier (pente au plus 32°, marches de
  18 cm environ). On marche sur une rampe invisible qui passe par le milieu des marches.
- Décor, sans effet sur aucun résultat : verrière (arche tous les 12 m, piliers sur l'axe des quais, au moins
  28 m entre deux) et murs suivant le contour OSM du bâtiment (`building=train_station`), ouverts partout où
  un sol les traverse ; trains garés seulement sur une voie libre ; bancs et tableau des départs seulement
  sur un sol plein, loin des escaliers et des points d'arrivée.
- Hypothèses : les halls, commerces et WC n'ont pas de position OSM (positions estimées) ; un quai OSM large
  est limité à 9 m ; les ascenseurs sont des colonnes de décor (on ne les prend pas).
- Correction (04/12/2026) : deux escaliers qui partaient du même bord (Nord, hall 2 vers les quais 18 et 19)
  se superposaient ; le second part maintenant à côté. Aucun sol ne passe plus au-dessus d'un escalier dans
  les 5 gares (test).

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

- **Longueurs des couloirs** : on garde les longueurs du modèle (décision du groupe). Comparées aux distances réelles entre les deux bouts de chaque couloir (positions OSM des quais et des portes ; halls et mezzanines estimés), beaucoup diffèrent du simple au double, mais presque toujours à cause d'une position estimée. Un seul écart est sûr (deux positions OSM) : à Saint-Lazare, **voie 27 ↔ sortie rue de Londres : 114 m dans le modèle, 44 m en réalité** (× 0,4). Résumé :

| Gare | Couloirs | très différents (× 2 ou ÷ 2) | dont entre deux positions OSM | rapport médian réel / modèle |
|---|---|---|---|---|
| Nord | 57 | 28 | 0 | × 1,7 |
| Est | 40 | 16 | 0 | × 1,5 |
| Saint-Lazare | 53 | 22 | 1 | × 1,6 |
| Lyon | 55 | 24 | 0 | × 1,8 |
| Montparnasse | 55 | 40 | 0 | × 3,8 |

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
