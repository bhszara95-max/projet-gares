# Corrections apportées au JSON brouillon (`docs/ref/PROJET_GRAPH_.pdf`, document interne non publié)

| # | Problème dans le brouillon | Correction |
|---|---|---|
| 1 | JSON invalide : accolades mal fermées (`}"id":`), virgules manquantes, connexions hors du tableau | Fichiers regénérés par script (`scripts/generer_donnees.py`), donc toujours valides |
| 2 | `GARE_ST_LAZ` et `GARE_ST_LAZARE` désignent la même gare | Un seul ID : `GARE_ST_LAZARE` |
| 3 | `QUARTIER_ST_LAZ` déclaré deux fois | Doublon supprimé |
| 4 | Arête `RER_ST_LAZ → GARE_ST_LAZ` en double (capacités 50 et 20) | Une seule arête |
| 5 | `flux_generation` vide pour `ROUTIERE_ST_LAZ` | 60 pers/min (estimé) |
| 6 | Descriptions de `QUARTIER_EST`, `RER_EST` et `RER_LYON` copiées de la Gare du Nord | Descriptions générées automatiquement à partir du type et de la gare |
| 7 | Sources manquantes : `PARKING_EST`, `QUARTIER_LYON`, `PARKING_LYON`, `QUARTIER_MONTPARNASSE`, `RER_MONTPARNASSE`, `ROUTIERE_MONTPARNASSE` (alors que `PARKING_LYON` et `QUARTIER_LYON` étaient utilisés dans les connexions) | Ajoutées, avec un flux estimé (champ `origine_valeur = "estime"`) |
| 8 | `capacite_totale` de 500 000 (un nombre de voyageurs par jour) comparée à des capacités d'arêtes de 10 | Renommée en `frequentation_journaliere` (valeurs du groupe, à vérifier). Le champ `capacite_max` de la gare est maintenant le nombre de personnes simultanées, c'est-à-dire la somme des capacités de son graphe interne |
| 9 | Parkings à 180 et 150 pers/min (Saint-Lazare, Montparnasse) : irréaliste, un parking de ~500 places ne débite pas autant | Ramenés à 30 pers/min (`origine_valeur = "corrige"`) |
| 10 | `longueur` ambiguë (1.5, 12.0, 15.0 : des km ? des minutes ?) | Deux champs distincts : `longueur` en km et `temps_traversee` en min |
| 11 | Notes « quartier : accessible » mais connexions `QUARTIER_* : pmr = false` | Quartiers accessibles PMR. Les correspondances RER/métro ne le sont pas, sauf à Gare de Lyon |
| 12 | Réseau inter-gares trop pauvre pour comparer des chemins | 8 connexions : RER D, RER E, métro 4, 13 et 14, bus 91, et marche Nord ↔ Est |
| 13 | Pas de lien entre une source et l'intérieur de sa gare | Chaque sortie d'un graphe interne a un champ `connecte_a`, qui donne l'ID de la source (ou de la gare voisine) |

## Données OpenStreetMap (novembre 2026)

Source : `scripts/extraire_osm.py` → `gares/data/osm/`, puis `scripts/generer_donnees.py` les reprend. Données © contributeurs OpenStreetMap, licence ODbL. Sans le dossier `gares/data/osm/`, le générateur reprend les anciennes valeurs estimées (repli). Dans `gares_paris.json`, chaque gare, source et connexion porte un champ `origine_geo`, qui vaut `"OpenStreetMap"` ou `"estimee"`.

### Ce qui vient d'OSM

| # | Donnée | Avant (estimé) | Maintenant |
|---|---|---|---|
| 14 | Position des 5 gares | lat/lon approximatives | Nœud OSM `railway=station` de la gare SNCF (pas la station de métro) |
| 15 | Position des 20 sources | décalage fixe autour de la gare | Point OSM le plus proche de la gare, un seul par type (vol d'oiseau, Lambert-93) |
| 16 | `longueur` source → gare | 0,1 à 0,3 km selon le type | Distance à pied sur le réseau piéton OSM, avec les règles ci-dessous |
| 17 | `temps_traversee` source → gare | calculé sur la longueur estimée | longueur OSM ÷ 1,2 m/s |
| 18 | Marche Nord ↔ Est | 0,6 km, 8 min | **0,65 km, 9,0 min** (plus court chemin piéton OSM entre les deux gares) |
| 19 | Tracé de la Seine sur la carte | 20 points relevés à la main | Axe OSM (`waterway=river`), bras principal, simplifié à 12 m (26 points) ; 3 îles (Cité, Saint-Louis, île aux Cygnes) issues de la surface en eau (`water=river`). Le fichier fait à la main reste utilisé en repli |

### Règles appliquées (décisions du groupe)

- **Longueur minimale de 50 m** pour toutes les sources.
- **Détour vers l'intérieur de la gare** : si une source est à moins de 150 m à vol d'oiseau et que la marche OSM dépasse 3 fois cette distance, on prend vol d'oiseau × 1,3, parce que le réseau OSM ne connaît pas l'intérieur des gares.
- **Gare routière** : on ne garde qu'un arrêt de bus, une gare routière ou une station de taxis. Les parkings sont refusés (`amenity=parking`, `parking=*` ou « parking » dans le nom).
- **Quartier** : le point doit être hors du bâtiment de la gare (contour OSM). Les accès RER et parking situés à l'intérieur restent acceptés.
- **Parkings** privés exclus (`access=private`, `no`, `customers`).

### Cas particuliers

| Gare | Source | Point retenu | Vol d'oiseau | À pied OSM | Longueur | Pourquoi |
|---|---|---|---|---|---|---|
| Montparnasse | parking | Parking Pasteur | 4 m | 0 m | **50 m** | Parking sous la gare → minimum 50 m |
| Montparnasse | quartier | Entrée « Porte Océane » | 181 m | 203 m | 203 m | Aucun point de quartier OSM à moins de 900 m. On prend l'entrée principale de la gare côté place Raoul-Dautry, qu'OSM connaît (pas de valeur estimée gardée) |
| Montparnasse | gare routière | Arrêt de bus « Gare Montparnasse » | 128 m | 333 m | 333 m | Le « Parking dépose-minute » (tagué `amenity=taxi`) est refusé. Le détour fait 2,6 fois le vol d'oiseau, sous le seuil de 3 : on garde la marche OSM |
| Gare de Lyon | RER / métro | Bouche « Tour de l'Horloge » | 48 m | 351 m | **62 m** | Détour de plus de 3 fois → 48 × 1,3 |
| Gare de l'Est | RER / métro | Bouche « Place du 11 novembre 1918 » | 80 m | 117 m | 117 m | La bouche « Galerie marchande » (dans la gare) est écartée à la main, décision du groupe |
| Gare de l'Est | quartier | Grange aux Belles | 621 m | 827 m | 827 m | Au-dessus de la fourchette prévue (50 à 800 m), mais gardé tel quel. Le point quartier OSM représente le centre du quartier, donc une distance de 800 à 950 m est plausible |
| Saint-Lazare | quartier | Nouvelle Athènes | 716 m | 936 m | 936 m | Même raison que pour Grange aux Belles : gardé, sans plafond |

### Ce qui reste estimé

- Les **flux de voyageurs** (`flux_generation`) et la **fréquentation** des gares : ce sont nos estimations, OSM ne les donne pas.
- Les **connexions métro / RER / bus entre gares** (longueur, temps, capacité) : OSM ne donne pas les temps de trajet. Les distances à pied entre toutes les paires de gares sont tout de même enregistrées dans `gares/data/osm/distances.json`, pour information.
- Les **capacités** des connexions source → gare et l'**accessibilité PMR**.
- Le **contour des arrondissements** sur la carte : on garde le contour actuel (`gares/data/carte/`). Le contour OSM n'est plus téléchargé, puisque l'appli ne s'en servait pas (6,8 Mo en moins pour la version web).
- Les **graphes internes** des gares : inchangés.
- Sur la carte, les pictos des sources restent placés en couronne autour de leur gare, pour la lisibilité : ils ne sont pas à leur position GPS.

## Données ouvertes SNCF / IDFM (phase 1, novembre 2026)

Script : `scripts/extraire_opendata.py`. Il lit des fichiers téléchargés à la main dans `data_brut/` (non versionné) et écrit `gares/data/opendata/`. Chaque partie est facultative : sans son fichier, rien ne change (repli).

| Donnée | Effet quand le fichier est présent | Repli |
|---|---|---|
| `frequentation.json` (SNCF) | `frequentation_journaliere` = voyageurs annuels / 365. Les `flux_generation` de chaque gare sont multipliés par un même facteur, pour que le débit total de la gare soit proportionnel à sa fréquentation réelle. Le débit total des 5 gares ne change pas. Champ `origine_valeur` = « SNCF (calibré) ». | Valeurs du groupe, `origine_frequentation` = « groupe » |
| `profils_horaires.json` (IDFM) | Le débit d'entrée est multiplié par profil[h] / moyenne du profil sur 6 h – 23 h (heure simulée : `config.HEURE_DEFAUT`). | Facteur 1 : comportement d'origine |
| `lignes.json` (GTFS IDFM) | Les liaisons métro / RER de `INTER_GARES` sont remplacées par celles du GTFS (temps médian réel, longueur du tracé). La carte suit les vrais tracés. La marche Nord–Est et le Bus 91 restent ceux du modèle. Capacités par mode : RER 800, métro 500 pers/min. PMR : RER et Métro 14 seulement. | `INTER_GARES` actuelles, courbes stylisées |
| `accessibilite.json` (SNCF, IDFM) | Ascenseurs et escaliers mécaniques réels par gare (utilisés en phase 3). | Modèle actuel ; la gare est notée « manquant » |
| `osm/quais.json` (OSM, `extraire_osm.py --quais`) | Nombre et disposition des quais (utilisés en phase 2). | Quais du modèle |

Seuls les noms exacts de nos 5 gares sont retenus (`GARES` dans le script) : par exemple, « Haussmann Saint-Lazare » (RER E) n'est pas additionnée à Saint-Lazare. Un arrêt GTFS métro / RER à moins de 500 m d'une gare lui est rattaché (gare la plus proche) : Magenta (RER E) compte donc pour Nord ou Est.

### Quais OSM (extraits le 29/11/2026)

Les morceaux d'un même quai (« 27 » et « Voie 27 », un quai coupé en deux) sont regroupés. Les petits morceaux sans numéro de voie (moins de 300 m²) sont écartés.

| Gare | Quais en surface | Souterrains | Voies (OSM) |
|---|---|---|---|
| Nord | 18 | 6 | 1 à 36 (22–29 non numérotés dans OSM) |
| Est | 13 | 1 | 5 à 30 |
| Saint-Lazare | 16 | 2 | 1 à 27 |
| Lyon | 16 | 2 | 5 à 23 (hall 1) et A à N (hall 2) |
| Montparnasse | 15 | 0 | 1 à 28 |

### Résultat de l'extraction (29/11/2026, fichiers de data_brut/)

**Fréquentation 2025 (SNCF) et débits obtenus** : un seul facteur d'échelle k = 0,52, commun aux 5 gares, calé sur la gare la plus contrainte (Montparnasse) pour qu'aucune gare ne dépasse environ 80 % de sa capacité à son heure de pointe. Les proportions réelles sont conservées exactement.

| Gare | Voyageurs / an | Part réelle | Débit avant (groupe) | Débit après | Part après | Occupation max 8 h | Occupation max 18 h |
|---|---|---|---|---|---|---|---|
| Nord | 263 160 032 | 43,1 % | 290 pers/min | 414,5 | 43,1 % | 77 % | 75 % |
| Lyon | 122 546 761 | 20,1 % | 425 | 193,0 | 20,1 % | 58 % | 71 % |
| Saint-Lazare | 111 236 515 | 18,2 % | 540 | 175,2 | 18,2 % | 62 % | 72 % |
| Montparnasse | 70 170 177 | 11,5 % | 390 | 110,5 | 11,5 % | 60 % | 81 % |
| Est | 43 352 080 | 7,1 % | 215 | 68,4 | 7,1 % | 60 % | 63 % |

**Liaisons trouvées dans le GTFS IDFM** (remplacent les liaisons métro / RER estimées ; temps médian sur toutes les courses)

| Liaison | Ligne | Temps | Longueur du tracé |
|---|---|---|---|
| Nord – Est | Métro 4 | 1,1 min | 0,46 km |
| Nord – Est | Métro 5 | 1,6 min | 0,58 km |
| Nord – Lyon | RER D | 7,5 min | 5,62 km |
| Nord – Saint-Lazare | RER E (Magenta – Haussmann Saint-Lazare) | 2,7 min | 2,45 km |
| Est – Montparnasse | Métro 4 | 15,2 min | 5,17 km |
| Nord – Montparnasse | Métro 4 (direct, via l'Est) | 16,8 min | 5,63 km |
| Saint-Lazare – Lyon | Métro 14 | 7,7 min | 5,39 km |
| Saint-Lazare – Montparnasse | Métro 12 | 11,8 min | 4,24 km |
| Saint-Lazare – Montparnasse | Métro 13 | 10,2 min | 5,20 km |

Changements par rapport au modèle : le métro 4 donne trois liaisons directes, Nord – Est, Est – Montparnasse et Nord – Montparnasse (via l'Est, sans correspondance). Une première version du script ne gardait que les gares consécutives d'une course et avait perdu Nord – Montparnasse (corrigé le 29/11/2026). Nouveaux : Métro 5 Nord – Est, Métro 12 Saint-Lazare – Montparnasse. Gardés du modèle : marche Nord – Est, Bus 91 Lyon – Montparnasse. Corrections du script : arrêts rattachés par zone de correspondance (`parent_station`, sinon le Métro 4 « Montparnasse Bienvenüe », à 570 m, était manqué) ; rayon ramené à 350 m (sinon « Quai de la Rapée », Métro 5, comptait pour Lyon) ; tracé découpé entre les arrêts réellement desservis et nettoyé de ses allers-retours (forme GTFS du Métro 13).

**Accessibilité (SNCF élévatique)** : Nord 16 ascenseurs / 41 escaliers mécaniques ; Est 5 / 11 ; Saint-Lazare 7 / 29 ; Lyon 10 / 42 ; Montparnasse 14 / 60. Aucune gare manquante. Niveau IDFM des 5 gares : « train accessible sur réservation préalable (AssistenGare) ».

**Licences** (fiches officielles) : jeux SNCF sous ODbL (data.sncf.com/pages/licence) ; profils horaires et accessibilité IDFM sous Licence Ouverte 2.0 ; GTFS IDFM sous Licence Mobilités (IDFM).

### Accès aux quais dans notre modèle (avant la phase 2)

| Gare | Quai (nœud du modèle) | Accès | Détail | Réalité (OSM / SNCF) |
|---|---|---|---|---|
| Nord | Quais grandes lignes / Eurostar | 3 | couloirs vers hall grandes lignes, restauration, sortie parking | 18 quais en surface, 6 souterrains ; 16 ascenseurs, 41 escaliers mécaniques |
| Nord | Quais banlieue | 2 | hall Transilien ; sortie bus / taxis (sens unique) | |
| Nord | Quais RER B / D (niveau -2) | **1** | rampe vers la mezzanine RER | |
| Est | Quais grandes lignes | 2 | hall départs ; boutique | 13 quais ; 5 ascenseurs, 11 escaliers mécaniques |
| Est | Quais Transilien | 2 | hall arrivées ; sortie parking | |
| Saint-Lazare | Quais (27 voies) | **1** | salle des pas perdus | 16 quais ; 7 ascenseurs, 29 escaliers mécaniques |
| Lyon | Quais hall 1 | **1** | hall 1 | 16 quais (hall 1 et hall 2) ; 10 ascenseurs, 42 escaliers mécaniques |
| Lyon | Quais hall 2 | **1** | hall 2 | |
| Montparnasse | Quais grandes lignes | 2 | mezzanine (niveau +1) ; hall Pasteur | 15 quais ; 14 ascenseurs, 60 escaliers mécaniques |

Les quais à un seul accès expliquent la plupart des personnes bloquées en cas de feu près des quais (20 à 30 % à Saint-Lazare, Lyon et Montparnasse pendant l'audit) : la fumée coupe le seul couloir. La phase 2 (plan de gare) les remplacera par les quais réels.

### Les 10 paires de gares dans le GTFS (liaisons directes, sans correspondance)

| Paire | Lignes directes (temps médian) |
|---|---|
| Nord – Est | Métro 4 (1,1 min), Métro 5 (1,6 min) ; + marche rue d'Alsace (modèle, OSM) |
| Nord – Saint-Lazare | RER E (2,7 min, Magenta – Haussmann Saint-Lazare) |
| Nord – Lyon | RER D (7,5 min) |
| Nord – Montparnasse | Métro 4 (16,8 min, via l'Est) — **ajoutée** |
| Est – Saint-Lazare | aucune (le RER E à Magenta est rattaché à Nord, la gare la plus proche) |
| Est – Lyon | aucune |
| Est – Montparnasse | Métro 4 (15,2 min) |
| Saint-Lazare – Lyon | Métro 14 (7,7 min) |
| Saint-Lazare – Montparnasse | Métro 13 (10,2 min), Métro 12 (11,8 min) |
| Lyon – Montparnasse | aucune ligne métro / RER ; Bus 91 du modèle gardé |

Effet sur la page Itinéraires : 8 itinéraires sur 240 changent (20 sources × 4 gares d'arrivée × 3 critères), tous en « plus court » entre Nord et Montparnasse : le métro 4 direct remplace « marche rue d'Alsace + métro 4 depuis l'Est » (7 à 8 min de moins). Les critères « moins encombré » et PMR ne changent pas (le métro 4 n'est pas accessible).
