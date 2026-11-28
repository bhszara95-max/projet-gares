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
