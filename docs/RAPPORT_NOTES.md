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

Conséquence mesurée : un feu sur un quai bloquait 20 à 30 % des voyageurs quand les quais formaient un seul bloc avec un seul couloir. Il n'en bloque plus que 0 à 1 %, puisque la fumée ne coupe plus qu'un quai parmi 13 à 19.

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
- **Mise à l'échelle commune** : après le calibrage, tous les débits sont multipliés par **un seul facteur k**, le même pour les 5 gares : les proportions et l'ordre de la fréquentation réelle sont donc conservés exactement. k est calé par simulation : chaque gare est simulée 1 h (360 pas) à son heure la plus chargée, et k est ajusté (k ← k × 0,8 / occupation maximale) jusqu'à ce que la gare la plus contrainte atteigne 80 % de sa capacité. Résultat : k = 0,52, calé sur Montparnasse ; Nord monte à 77 %. Un calage sur Nord seul (k = 0,65) mettait Lyon, Saint-Lazare et Montparnasse au-dessus de 100 % à 18 h, car leurs graphes internes sont petits par rapport à leur trafic.
- **Liaisons entre gares** : toute paire de nos gares desservies par une même course est une liaison directe (sans correspondance), même si la course passe par une autre de nos gares (ex. métro 4 Nord → Montparnasse, via l'Est). Temps = médiane, sur toutes les courses du GTFS (30 jours), de (arrivée en B − départ de A). Tracé = plus court chemin (Dijkstra codé à la main) sur les polylignes de la ligne, simplifié par Douglas-Peucker (tolérance 15 m).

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

### Scénarios à l'heure de pointe (8 h) et scénario « difficile »

Les scénarios d'incendie se jouent par défaut à 8 h, la pointe du matin (`config.HEURE_DEFAUT`). Le scénario difficile allume un feu dans le hall principal de la gare (`config.HALL_PRINCIPAL`). Les accès réels ne changent pas. Voyageurs bloqués et durée de l'évacuation :

| Gare | Hall | Présents | détecteurs, info globale | détecteurs, info locale | sans détecteurs, globale | sans détecteurs, locale |
|---|---|---|---|---|---|---|
| Nord | Hall grandes lignes | 3 161 | 250 (8 %) · 4 min 20 | 250 (8 %) · 4 min 20 | 518 (16 %) · 4 min 10 | 518 (16 %) · 4 min 10 |
| Est | Hall départs | 564 | 39 (7 %) · 2 min 10 | 39 (7 %) · 2 min 10 | 77 (14 %) · 2 min 10 | 77 (14 %) · 2 min 10 |
| Saint-Lazare | Salle des pas perdus | 2 190 | 27 (1 %) · 4 min 50 | 27 (1 %) · 4 min 50 | 105 (5 %) · 4 min 50 | 105 (5 %) · 4 min 50 |
| Lyon | Hall 1 | 1 698 | 276 (16 %) · 3 min 30 | 276 (16 %) · 3 min 30 | 362 (21 %) · 2 min 30 | 362 (21 %) · 2 min 30 |
| Montparnasse | Hall Maine | 1 565 | 584 (36 %) · 6 min | 584 (36 %) · 6 min | 727 (46 %) · 5 min | 727 (46 %) · 5 min |

**Règle de lecture** : une durée d'évacuation se lit toujours avec le nombre de voyageurs bloqués. À Lyon, sans détecteurs, l'évacuation est plus courte (2 min 30 au lieu de 3 min 30), mais parce que 86 voyageurs de plus restent bloqués (21 % au lieu de 16 %).

- **Détecteurs** : sans eux, l'alarme part 1 min après le franchissement du seuil d'enfumage au lieu de 20 s, et il y a 1,3 à 4 fois plus de voyageurs bloqués. C'est l'effet le plus fort du modèle.
- **Information locale ou globale** : aucun écart, dans aucune gare. Ce n'est pas un réglage à forcer. En information locale, chaque zone voit son propre état et celui de ses voisines directes. Or, dans nos graphes, presque toutes les zones sont à un ou deux couloirs du hall en feu (les quais réels mènent directement aux halls) : l'information locale suffit donc à voir le hall bloqué. L'écart n'apparaîtrait que dans un graphe plus profond, où la zone bloquée serait à trois couloirs ou plus.
- Avec les mêmes réglages, à 8 h, les scénarios simples bloquent peu de voyageurs : feu dans un commerce 0 à 2 % (8 % à Montparnasse), feu sur un quai 0 à 3 %.

### Points d'articulation des plans de gare (Tarjan, `points_articulation`)

On réutilise l'algorithme de la section 4 sur le graphe interne de chaque gare, non orienté, avec un nœud « extérieur » relié à toutes les sorties. Une zone est alors un point d'articulation si sa perte coupe d'autres zones de **toute** sortie : c'est ce qui compte pour l'évacuation. Sans ce nœud, chaque hall qui dessert une sortie en impasse serait un point d'articulation, ce qui n'apprend rien.

| Gare | Points d'articulation | Zones coupées de toute sortie si elles sont perdues |
|---|---|---|
| Nord | hall grandes lignes · hall Transilien · mezzanine RER | commerces et sanitaires du hall · boutique · sanitaires RER |
| Est | hall départs · hall arrivées | presse, boutique des quais, sanitaires, **quai 5-6** · café |
| Saint-Lazare | galerie commerciale · salle des pas perdus | 3 commerces · sanitaires |
| Lyon | salle d'échanges · hall 1 · hall 2 | **quais RER 1-3 et 2-4**, sanitaires RER · restaurant, boutiques, sanitaires · presse |
| Montparnasse | mezzanine · **hall Maine** · hall Pasteur | presse, sanitaires · **boutiques, restauration** · **quais 25-26 et 27-28** |

- Le **hall Maine** est un point d'articulation, mais seulement pour deux commerces du modèle (« Boutiques », « Restauration ») qui n'y ont qu'un couloir. Il ne coupe aucun quai.
- Le scénario « feu dans le hall Maine » bloque beaucoup de voyageurs pour une autre raison : ce hall est un **passage obligé** vers les sorties place Raoul-Dautry, bus / taxis et métro. Les voyageurs bloqués (405) y entrent en évacuant, et la fumée, passée par les quais, bloque ensuite le hall Pasteur (157).
- Les vrais points faibles liés aux **données réelles** : le quai 5-6 de l'Est (seul accès relié : la tête de quai vers le hall départs), les quais RER de Lyon (seulement par la salle d'échanges), les quais Vaugirard 25 à 28 de Montparnasse (têtes vers le hall Pasteur seulement, aucun autre accès dans OSM).

### Sorties réelles absentes du modèle (OSM et inventaire SNCF, rien n'est ajouté)

Entrées de gare nommées dans OSM (`railway=train_station_entrance`), comparées aux sorties de notre modèle (relevé du 01/12/2026) :

| Gare | Sorties du modèle | Entrées OSM qui n'y figurent pas |
|---|---|---|
| Nord | parvis rue de Dunkerque, parking, bus / taxis, métro / RER, rue d'Alsace | place Napoléon III (7 portes), rue de Maubeuge, rue du Faubourg-Saint-Denis (niveau 1), gare routière – parking vélos (niveau 1) |
| Est | parvis place du 11-Novembre, rue d'Alsace, bus / taxis, métro / RER, parking | rue du Faubourg-Saint-Martin (3 portes), Château-Landon |
| Saint-Lazare | cour du Havre, cour de Rome, parking, métro / RER | rue d'Amsterdam (4 portes, niveau 1 = niveau des quais), rue de Rome (niveau 1), rue de Londres (niveau 2), place Georges-Berry, rue du Havre |
| Lyon | parvis bd Diderot, bus / taxis, parking, RER / métro | rue de Bercy (3), cour Chalon, place Henri-Frenay, place Louis-Armand, rue Van-Gogh, rue du Charolais, tour de l'Horloge |
| Montparnasse | place Raoul-Dautry, bus / taxis, parking, métro, Pasteur / Vaugirard | **porte Mouchotte**, **porte Vaugirard**, rue du Cotentin (niveau 4), boulevard Pasteur (niveau 4) |

À Montparnasse, l'inventaire SNCF le confirme : des escalators relient le **Hall 1 niveau 2** (têtes de quai) directement aux sorties « rue du Commandant Mouchotte » (AC 05, AC 06) et « boulevard de Vaugirard » (AC 14, AC 15), sans passer par le hall Maine. Le Hall 4 (niveau 0) dessert les quais Île-de-France 10 à 17 et le métro (MA 08 à MA 11). Si on les ajoute, avec leur source, le hall Maine ne sera plus un passage obligé. **Décision du groupe en attente.**

### Information locale ou globale : un défaut du modèle

Aucun écart n'apparaît entre information locale et globale, quel que soit le feu : hall principal, sortie la plus utilisée en entrée, sortie la plus utilisée en évacuation. Les tables de routage sont identiques, pas à pas.

**Cause** : en mode local, `prochains_pas_vers` reçoit l'état « connu », mais le coût des couloirs (`chemins.cout`) relit l'état **réel** de toutes les zones et de tous les couloirs, et le choix de la sortie visée (`Simulation._cibles`) écarte les sorties réellement bloquées. L'information locale ne peut donc qu'ajouter des blocages, jamais en cacher.

**Expérience (non intégrée, en attente de décision)** : avec une information vraiment locale (chaque zone ne connaît l'état réel que d'elle-même et de ses voisines, pour le coût comme pour le choix de la sortie), l'écart n'apparaît qu'à Montparnasse, le seul graphe assez profond :

| Feu, à 8 h, avec détecteurs | Information globale | Information vraiment locale |
|---|---|---|
| Montparnasse, sortie bus / taxis | 2 bloqués, en 7 min 50 | 339 bloqués (21 %), en 9 min 30 |
| Montparnasse, hall Maine | 584 bloqués (36 %), en 6 min | 1 003 bloqués (63 %), en 6 min |
| les 4 autres gares (sortie la plus utilisée, puis hall) | 0 à 276 bloqués | identique |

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
