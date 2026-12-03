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

## Phase 2 : quais réels et accès réels (29/11/2026)

Les quais du modèle (1 à 3 « blocs » par gare) sont remplacés par les **quais réels d'OpenStreetMap**, avec leurs **accès réels**. Le reste du modèle ne change pas : halls, commerces, sanitaires, sorties et leurs couloirs.

### D'où viennent les accès

- `scripts/extraire_osm.py --quais` relève, pour chaque quai, les objets OSM qui le touchent :
  - **tête de quai** : un butoir (`railway=buffer_stop`) à moins de 35 m ;
  - **escalier** : `highway=steps` ;
  - **escalator** : `highway=steps` avec `conveying` ;
  - **ascenseur** : `highway=elevator` ou `elevator=yes` ;
  - **souterrain** : un couloir qui descend, ou `tunnel=yes` ;
  - **passerelle** : un couloir qui monte, ou `bridge=yes`.
- Les objets du même type à moins de 25 m l'un de l'autre forment un seul accès. Chaque accès garde ses identifiants OSM (`sources`) et sa position le long du quai (0 = tête).
- **SNCF élévatique** : un ascenseur ou un escalator dont le libellé nomme un quai (« Quai voies 32/33 », « Voie 27 », « Quai N ») est ajouté seulement si OSM en connaît moins pour ce quai. Sa source est le libellé SNCF.
- **Aucun accès n'est ajouté sans source.** C'est vérifié par `tests/test_plan.py`.

### Quais écartés (`gares/data/osm/journal_quais.json`)

| Gare | Quai OSM | Raison |
|---|---|---|
| Nord | 51-53 (niveau -7) | Magenta, RER E : gare distincte (la correspondance se fait au niveau Paris, voir la phase 1) |
| Nord | 1, 2, sans numéro (77-79 m, souterrains) | quais de métro |
| Nord | 1 (surface, 105 m) | aucun accès dans OSM |
| Est | 52-54 (niveau -7) | Magenta, RER E |
| Saint-Lazare | 31-33, 32-34 (niveau -7) | Haussmann-Saint-Lazare, RER E : gare distincte |
| Saint-Lazare | 24 (53 m) | morceau du quai 23-24 |

### Où mène chaque accès : règles de raccordement (`zone_cible` dans `generer_donnees.py`)

Un accès réel relie son quai à la zone de notre modèle du même niveau et du même côté. Quand le modèle n'a pas de zone à ce niveau, l'accès n'est **pas relié**. Il reste listé dans le journal : il n'est jamais rattaché « au plus près ».

| Gare | Tête de quai | Accès qui descend | Accès qui monte | Source de la règle |
|---|---|---|---|---|
| Nord | voies 30 à 36 → hall Transilien ; autres → hall grandes lignes | mezzanine RER | terminal Transmanche (+1) : non relié | SNCF « Hall 3B - Niv0 - Voies 30 à 36 » |
| Nord, RER B/D (41 à 44) | — | mezzanine | niveau 0 → hall Transilien | SNCF « Hall 3B / Hall 4 - Niv-3 - Voies 42 et 44 » |
| Est | moitié ouest → hall départs ; moitié est → hall arrivées | couloir métro (-1) | non relié | **hypothèse à vérifier** : hall départs côté rue d'Alsace |
| Saint-Lazare | salle des pas perdus (niveau des quais) | niveau rue : cour de Rome (ouest), cour du Havre (est) | — | SNCF « Hall niveau Quais », « côté Havre / côté Rome » |
| Lyon | voies à lettres → hall 2 ; voies à chiffres → hall 1 | salle d'échanges RER / métro | non relié | numérotation OSM |
| Lyon, RER A/D (1 à 4) | — | salle d'échanges | salle d'échanges | OSM |
| Montparnasse | quais 2 à 23 → mezzanine ; quais 25 à 28 (niveau 3) → hall Pasteur | mezzanine (+1) ou hall Maine (0) | niveau 3 → hall Pasteur ; niveaux 4 et 5 (jardin Atlantique) : non reliés | niveaux OSM |

Plusieurs accès d'un même quai vers une même zone forment **un seul couloir**, car le moteur de simulation travaille par paire de zones. Les capacités s'additionnent : tête = largeur du quai (8 m au plus), escalier 2 m, escalator 1 m, ascenseur 12 voyageurs/min, souterrain ou passerelle 2,5 m d'escalier. Le couloir est accessible en fauteuil s'il contient une tête de quai ou un ascenseur.

### Bilan par gare

| Gare | Quais | Accès reliés (OSM / SNCF) | Par type | Accès réels non reliés |
|---|---|---|---|---|
| Nord | 19 (dont 2 RER) | 144 (117 / 27) | 35 têtes, 42 souterrains, 30 escalators, 18 ascenseurs, 18 passerelles, 1 escalier | 10 passerelles (Transmanche), 7 passages, 2 têtes RER |
| Est | 13 | 41 (41 / 0) | 28 têtes, 12 souterrains, 1 ascenseur | 5 passerelles, 5 passages |
| Saint-Lazare | 15 | 70 (65 / 5) | 29 têtes, 35 souterrains, 4 escalators, 1 ascenseur, 1 escalier | 1 passage |
| Lyon | 18 (dont 2 RER) | 163 (135 / 28) | 40 têtes, 53 souterrains, 30 escalators, 28 passerelles, 7 ascenseurs, 5 escaliers | 4 passages, 2 passerelles, 2 têtes RER |
| Montparnasse | 15 | 120 (102 / 18) | 38 têtes, 29 souterrains, 24 passerelles, 16 escalators, 11 ascenseurs, 2 escaliers | 33 passerelles (jardin Atlantique), 3 passages, 1 escalier |

### Autres changements

- **Capacité des quais** : la capacité totale des quais du modèle de chaque gare est répartie entre les quais réels, au prorata de leur surface (longueur × largeur OSM). Le facteur d'échelle commun est recalculé : k = 0,52, toujours calé sur Montparnasse.
- **Zones qui n'étaient reliées qu'aux quais du modèle** : elles sont rattachées à un hall par un couloir du modèle, marqué `source: modèle`. C'est le cas, à Nord, de la sortie parking (hall grandes lignes) et, à l'Est, de la boutique des quais (hall départs) et de la sortie parking (hall arrivées).
- **Plan (disposition seulement)** :
  - les cours de Saint-Lazare sont remises dans le sens géographique (cour de Rome à l'ouest, cour du Havre à l'est) ;
  - la sortie du parvis de Nord est décalée ;
  - les zones du modèle sont écartées en largeur (× 1,8) pour laisser la place à leurs noms.

### Tableau incendie après la phase 2 (5 gares × 2 scénarios)

Hypothèses : midi, jour ouvré, affluence × 1, réglages par défaut. Feu dans le premier commerce de la gare, ou sur le quai le plus chargé au moment du feu.

| Gare | Scénario | Zone du feu | Présents à l'alarme | Bloqués | Durée | Où sont les bloqués |
|---|---|---|---|---|---|---|
| Nord | commerce | Presse | 1 868 | 1 (1 %) | 3 min 10 | Presse |
| Nord | quai | Quai voie 36 | 1 868 | 0 | 2 min 40 | — |
| Est | commerce | Presse | 270 | 0 | 2 min 10 | — |
| Est | quai | Quai voies 27 et 28 | 270 | 0 | 2 min 10 | — |
| Saint-Lazare | commerce | Boutiques mode | 879 | 3 (1 %) | 4 min 50 | Boutiques mode |
| Saint-Lazare | quai | Quai voie 27 | 879 | 0 | 4 min 50 | — |
| Lyon | commerce | Restaurant (étage) | 990 | 25 (3 %) | 5 min | Restaurant (étage) |
| Lyon | quai | Quai voies M et N | 990 | 9 (1 %) | 7 min 30 | salle d'échanges RER / métro |
| Montparnasse | commerce | Boutiques | 673 | 4 (1 %) | 5 min 30 | Boutiques |
| Montparnasse | quai | Quai voie 24 | 673 | 0 | 4 min 50 | — |

Pendant l'audit, avec un seul bloc de quais et un seul couloir, un feu sur les quais bloquait 20 à 30 % des voyageurs à Saint-Lazare, Lyon et Montparnasse. Avec les quais réels, un feu ne touche plus qu'**un** quai, et les autres gardent leurs accès réels. Les voyageurs bloqués restent surtout dans le commerce en feu, qui n'a qu'un couloir (le restaurant à l'étage de Lyon : 3 %).

## Sorties réelles ajoutées (01/12/2026)

Toute sortie de l'inventaire SNCF ou d'OSM (`railway=train_station_entrance`) absente du modèle est ajoutée, avec ses sources, quel que soit son effet sur les résultats. Elle mène à la zone du modèle de même niveau et du même côté (position OSM), ou à celle que cite l'inventaire SNCF. Aucune entrée de voyageurs n'y est rattachée (pas de source du macro-graphe) : ce sont des sorties en plus. Script : `SORTIES_REELLES` dans `generer_donnees.py` ; entrées OSM : `extraire_osm.py --entrees` (`gares/data/osm/entrees.json`).

### Gare du Nord

| Sortie ajoutée | Mène à | Passage | Sources |
|---|---|---|---|
| Sortie place Napoléon-III | Hall grandes lignes | couloir ×7 | 7 portes OSM |
| Sortie rue de Maubeuge | Mezzanine RER (niveaux -1 et -2) | escalator ×2 | 1 porte OSM ; SNCF : Esc mec - Maubeuge Gauche ; Esc mec - Maubeuge Droit ; Sortie 9 - Rue de Maubeuge |
| Sortie rue du Faubourg-Saint-Denis (niveau +1) | Hall Transilien | escalier ×1 | 1 porte OSM |
| Sorties 1 et 8 (niveau +1, dalle routière) | Mezzanine RER (niveaux -1 et -2) | ascenseur ×3 | SNCF : Ascenseur - Triplex EOLE / AS1A, AS1B, AS1C : Niv+1 - Sorties 1 et 8 / Hall 4 - Niv-2 - Mezzanine |
| Accès côté ouest (niveau 0) | Hall grandes lignes | couloir ×5 | 5 portes OSM |

Déjà dans le modèle : « Rue de Dunkerque » = E1 parvis ; « Gare routière – Parking vélos » = E3 bus / taxis ; « Gare du Nord » = E4 métro / RER ; « portes sans nom » = E4 (niveaux -1, -2).

### Gare de l'Est

| Sortie ajoutée | Mène à | Passage | Sources |
|---|---|---|---|
| Sortie rue du Faubourg-Saint-Martin | Hall arrivées | couloir ×3 | 3 portes OSM |
| Sortie rue du Château-Landon | Hall arrivées | couloir ×1 | 1 porte OSM ; SNCF : esc mec - Château Landon : Métro Château Landon / Sortie rue Château Landon |
| Accès côté est (niveau 0) | Hall arrivées | couloir ×1 | 1 porte OSM |

Déjà dans le modèle : « Place du 11 Novembre 1918 » = E1 parvis ; « Rue d'Alsace » = E2.
Écartée : « Sortie Perchoir » (accès au bar-terrasse du toit, pas une sortie vers la rue).

### Gare Saint-Lazare

| Sortie ajoutée | Mène à | Passage | Sources |
|---|---|---|---|
| Sortie cour de Rome - rue Saint-Lazare | Cour de Rome | couloir ×2 | 2 portes OSM |
| Sortie cour du Havre - rue Saint-Lazare | Cour du Havre | couloir ×2 | 2 portes OSM |
| Sortie rue Saint-Lazare | Cour du Havre | couloir ×1 | 1 porte OSM |
| Sortie place Georges-Berry | Cour du Havre | couloir ×1 | 1 porte OSM |
| Sortie rue du Havre | Cour du Havre | couloir ×1 | 1 porte OSM |
| Sortie rue de Rome (niveau 0) | Cour de Rome | couloir ×1 | 1 porte OSM ; SNCF : esc mec - EM 26 / EM 27 - sortie 34 rue de Rome : Souterrain / Sortie 34 Rue de Rome |
| Sortie rue de Rome (niveau des quais) | Salle des pas perdus | couloir ×2 | 2 portes OSM ; SNCF : esc mec - EM 1 - QT vers Rue 20 rue de Rome : Sortie 20 Rue de Rome / Hall Niveau Quais |
| Sortie rue d'Amsterdam (niveau des quais) | Salle des pas perdus | couloir ×4 | 4 portes OSM |
| Sortie rue de Londres (depuis la voie 27) | Quai voie 27 | escalator ×3 | 1 porte OSM ; SNCF : esc mec - EM 28 / EM 29 - sortie Londres haut : Voie 27 / Sortie Rue de Londres ; Ascenseur - 11 Sortie Londres : Voie 27 / Sortie rue de Londres |

Déjà dans le modèle : « Cour de Rome » = E2 ; « Cour du Havre » = E1 ; « Parking Saint-Lazare » = E3 ; « Parking Saint-Lazare Paris » = E3 ; « Gare Saint-Lazare » = E4 métro ; « Gare Saint-Lazare - Métro niveau -1 » = E4 métro ; « Gare Haussman Saint-Lazare » = E4 (RER E) ; « portes sans nom » = E4 (niveau -1).

### Gare de Lyon

| Sortie ajoutée | Mène à | Passage | Sources |
|---|---|---|---|
| Sortie tour de l'Horloge | Hall 1 | couloir ×1 | 1 porte OSM |
| Sortie Centre Gamma | Hall 1 | couloir ×1 | 1 porte OSM |
| Sortie cour Chalon | Hall 1 | escalier ×1 | 1 porte OSM |
| Sortie rue de Bercy | Hall 2 | escalier ×3 | 3 portes OSM |
| Sortie place Henri-Frenay | Hall 2 | couloir ×1 | 1 porte OSM |
| Sortie rue du Charolais | Hall 2 | couloir ×1 | 1 porte OSM |
| Sortie rue Van-Gogh (niveau -2) | Salle d'échanges RER / métro (niveaux -1 et -2) | couloir ×1 | 1 porte OSM |
| Accès côté est (niveau 0) | Hall 2 | escalier ×6 | 6 portes OSM |
| Accès côté est (niveau 1) | Hall 2 | couloir ×5 | 5 portes OSM |

Déjà dans le modèle : « Place Louis Armand » = E1 parvis (bd Diderot).

### Gare Montparnasse

| Sortie ajoutée | Mène à | Passage | Sources |
|---|---|---|---|
| Sortie rue du Commandant-Mouchotte | Mezzanine (niveau +1) | escalator ×2 | 1 porte OSM ; SNCF : Esc mec - AC 05 - Sortie rue du Commandant Mouchotte vers Hall 1 ; Esc mec - AC 06 - Hall 1 sortie vers rue du Commandant Mouchotte |
| Sortie boulevard de Vaugirard | Mezzanine (niveau +1) | escalator ×2 | 1 porte OSM ; SNCF : Esc mec - AC 14 - Hall 1 sortie bd de Vaugirard ; Esc mec - AC15 - Hall 1 sortie Bd de Vaugirard |
| Sortie boulevard Pasteur (niveau 4) | Hall Pasteur | escalier ×2 | 2 portes OSM |
| Sortie rue du Cotentin (niveau 4) | Hall Pasteur | escalier ×1 | 1 porte OSM |
| Accès têtes de quai (niveau 2) | Mezzanine (niveau +1) | couloir ×2 | 2 portes OSM |
| Accès dalle (niveau 4) | Hall Pasteur | escalier ×1 | 1 porte OSM |

Déjà dans le modèle : « Porte Océane » = E1 place Raoul-Dautry ; « Hall 2 - Pasteur » = E5 Pasteur / Vaugirard.
Placement sur le plan : chaque sortie ajoutée est posée à la place libre la plus proche de sa zone, sans recouvrir une zone, une étiquette, un quai ou un couloir (`place_libre`). C'est purement visuel : la longueur de son couloir est fixée à 15 m.

## Génération reproductible (01/12/2026)

Quand un couloir de quai regroupait autant d'escaliers que d'escalators, son type principal dépendait de l'ordre interne d'un `set` Python, qui change à chaque lancement. Exemple : à Nord, le couloir du quai 16 vers la mezzanine était tantôt un escalier, tantôt un escalator, ce qui faisait varier légèrement les résultats d'incendie (feu à la Presse : 49 à 100 voyageurs bloqués selon la génération). Correction : à égalité, on garde le premier type dans l'ordre des données OSM. Les JSON sont maintenant identiques d'une génération à l'autre (vérifié avec trois valeurs de `PYTHONHASHSEED`).

## Attente dans le hall et nouveau facteur commun (01/12/2026)

Une part des voyageurs qui vont vers un quai attend d'abord dans le hall principal (hypothèse : 40 %, 1 min en moyenne, `gares/config.py`). Le calibrage du générateur en tient compte : le facteur commun k passe de 0,50 (calé sur Montparnasse) à 0,41 (calé sur Lyon, 78 % de sa capacité à sa pointe). Seuls les débits du macro-graphe (`gares_paris.json`) changent ; les graphes internes sont identiques.

## Longueur des couloirs des sorties ajoutées (01/12/2026)

Les 32 sorties ajoutées avaient un couloir de 15 m, valeur fixée à la main (inventée). Il est maintenant mesuré avec la même méthode que celui des sorties d'origine : la distance sur le plan entre la zone et la sortie, au moins 5 m (`max(5, distance)`, comme dans `construire_graphe_interne`). La position de la sortie sur le plan est celle de `place_libre` : la place libre la plus proche de sa zone. Script : `sorties_reelles` dans `generer_donnees.py`.

Attente dans le hall : nos quais (noms OSM « Quai voie 36 », « Quai voies 5 et 6 »…) ne disent pas s'ils sont grandes lignes ou banlieue. La règle reste donc appliquée à tous les voyageurs qui vont vers un quai, et reste notée comme hypothèse dans `RAPPORT_NOTES.md`.

## Niveaux : noms de zones corrigés et niveau des portes (03/12/2026)

Inventaire des niveaux fait pour la vue en étages (validé par le groupe) :
- **Nord** : « Mezzanine RER (niveau -1) » devient « **Mezzanine RER (niveaux -1 et -2)** ». Sources : l'inventaire SNCF nomme cette zone « Hall 4 - Niv-2 - Mezzanine », et les accès OSM des quais y arrivent à la fois au niveau -1 (18) et au niveau -2 (47). Le modèle n'a qu'une zone pour ces deux niveaux : on ne la coupe pas (pas de zone inventée), on corrige son nom.
- **Lyon** : « Salle d'échanges RER / métro (niveau -1) » devient « **Salle d'échanges RER / métro (niveaux -1 et -2)** ». Sources : accès OSM des quais vers -1 (18) et vers -2 (23), sortie rue Van-Gogh au niveau -2 (porte OSM).
- Les noms gardent le tiret « - » des autres noms du modèle (« niveau -2 », « niveau +1 »).
- Chaque sortie ajoutée garde le niveau de sa porte (`niveau_porte`) : celui de ses entrées OSM (tag `level`), sinon celui que cite son nom (« Sorties 1 et 8 (niveau +1) », inventaire SNCF « Niv+1 »). Script : `niveau_porte` dans `generer_donnees.py`.

## Noms lisibles des sorties sans nom (03/12/2026)

Les portes OSM sans nom (« Porte(s) sans nom ») prennent un nom tiré de leur position, sans rien changer d'autre : Nord « Accès côté ouest (niveau 0) » ; Est « Accès côté est (niveau 0) » ; Lyon « Accès côté est (niveau 0) » et « Accès côté est (niveau 1) » ; Montparnasse « Accès têtes de quai (niveau 2) » et « Accès dalle (niveau 4) » (la dalle du jardin Atlantique). Le côté vient de la position OSM de la porte, le niveau de son tag `level`.
