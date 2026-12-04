# Conventions de l'interface

Ce document fixe le vocabulaire, les formats, la palette et la légende utilisés sur **toutes** les pages. Le but : qu'une personne qui découvre le site lise la même chose de la même façon partout.

- Code : `gares/conventions.py` (noms, glossaire, formats) et `gares/style.py` (palette).
- Contrôle visuel : `python -m gares --palette` produit `docs/captures/palette_signaletique.png` et `palette_nuit.png`.
- Contrôle automatique : `tests/test_conventions.py` vérifie les formats, la palette (une couleur = un sens) et l'absence des mots bannis dans les textes de `gares/ui/`.

## 1. Glossaire

| Terme retenu | Sens | À ne plus écrire |
|---|---|---|
| **voyageurs** | les personnes simulées, dans une gare ou entre les gares | personnes, gens, usagers, pers |
| **occupation** | part de la capacité d'une zone utilisée à un instant, en % | taux, τ, densité, charge |
| **capacité** | nombre maximal de voyageurs dans une zone, ou par minute dans un couloir | cap, c_max |
| **zone** | un lieu du plan : quai, hall, commerce, sanitaires, sortie | nœud, sommet |
| **couloir** | le passage entre deux zones (escaliers, escalators, rampes, ascenseurs compris) | arête, lien |
| **quai** | là où l'on monte dans le train | voie (pour le quai) |
| **hall** | grande zone de circulation | carrefour, salle |
| **commerce** | boutique, restauration, presse | magasin, boutique |
| **sortie** | accès vers l'extérieur de la gare (rue, parking, bus, métro / RER) | issue |
| **itinéraire** | le chemin calculé d'un départ à une arrivée (pages Itinéraire) | chemin, trajet, parcours |
| **étape** | une partie de l'itinéraire faite avec un seul moyen (à pied, une ligne) | tronçon, segment |
| **liaison** | une ligne qui relie deux gares sans correspondance (métro, RER, bus, à pied) | connexion, arête |
| **accessible** | praticable en fauteuil roulant ; « PMR » (personne à mobilité réduite) entre parenthèses | adapté |
| **feu** | le départ de l'incendie | foyer, source |
| **fumée** | ce qui se propage depuis le feu | niveau f |
| **zone enfumée** | fumée présente : on passe encore, plus lentement | θ1 |
| **zone bloquée** | trop de fumée : on ne passe plus | θ2, infranchissable |
| **détecteur** | détecteur de fumée d'une zone | capteur |
| **alarme** | le moment où l'évacuation commence | déclenchement |
| **évacués** | voyageurs sortis après l'alarme | sortis |
| **bloqués** | voyageurs qui ne peuvent plus atteindre aucune sortie | piégés |

Les lettres grecques (α, θ1, θ2, δ, τ) restent dans `config.py` et dans le rapport. Elles ne s'affichent plus que dans « Réglages avancés » de la page Incendie, et elles en sortiront à la phase 3.

### Noms des gares

| Identifiant | Nom court (carte, menu, fil d'Ariane, étapes) | Nom long (titres, infobulles, arrivée) |
|---|---|---|
| `GARE_NORD` | Nord | Gare du Nord |
| `GARE_EST` | Est | Gare de l'Est |
| `GARE_ST_LAZARE` | Saint-Lazare | Gare Saint-Lazare |
| `GARE_LYON` | Lyon | Gare de Lyon |
| `GARE_MONTPARNASSE` | Montparnasse | Gare Montparnasse |

Il n'y a plus d'abréviations (« LAZ », « MONT ») ni de « Paris » devant le nom. Une source s'écrit « Type · Gare », par exemple « Parking · Nord » ou « Quartier (à pied) · Montparnasse ».

## 2. Formats

| Quoi | Format | Exemple | Fonction |
|---|---|---|---|
| nombre | espace entre les milliers | 4 257 | `nombre` |
| décimale | virgule | 1,5 | `nombre(x, 1)` |
| pourcentage | entier, espace avant % ; un total incomplet n'affiche jamais 100 % | 85 % · 99 % (1 026 sur 1 027) | `pourcent(x, strict=True)` |
| durée | min et s (arrondie aux 10 s), ou h et min | 6 min 20 · 30 s · 1 h 05 | `duree` |
| durée d'itinéraire | à la minute au-delà de 10 min | 38 min · 3 min 40 | `duree_trajet` |
| distance | m sous 1 km (arrondi à 10 m), km au-delà (1 décimale) | 650 m · 5,8 km | `distance` |
| heure | « h » | 8 h · 18 h 30 | `heure` |
| débit | voyageurs par minute | 12 voyageurs/min | `debit` |
| facteur | signe × | × 1,0 | `facteur` |
| accord | 1 voyageur, 0 ou 2 voyageurs | 1 voyageur bloqué | `voyageurs` |

**Une durée d'évacuation n'est jamais donnée sans le nombre de voyageurs bloqués** : une évacuation plus courte peut seulement vouloir dire que plus de voyageurs sont restés bloqués (bilan : `phrase_bilan`).

Un chiffre n'est jamais affiché seul. Il porte une unité (« 4 257 voyageurs ») ou il est accompagné de son repère (« 956 voyageurs sur 956 présents à l'alarme »).

## 3. Palette : une couleur = un sens

**Décor réaliste (OSM)** : parcs (`parc`), rues (`rue`), voies ferrées (`voie_ferree`) et bâtiment de la gare (`batiment`) sont des couleurs de décor, très proches du fond. Elles ne portent aucune donnée : les parcs restent loin du vert « occupation faible », et rien du décor n'est rouge, ambre, bleu d'itinéraire ou violet.


| Couleur | Sens | Où on la voit | Jamais pour |
|---|---|---|---|
| **Jaune** (`accent`) | ce sur quoi on agit (interface) | bouton principal, page courante, gare choisie, pictos des gares | une donnée |
| **Bleu foncé** (`itineraire`) | itinéraire le plus court | onglet « le plus court » : **trait plein épais** | Seine, survol, pastilles de ligne, pictos |
| **Bleu clair** (`itineraire_clair`) | itinéraire le moins encombré | onglet « le moins encombré » : **tirets** | Seine, survol |
| **Violet** (`style.PMR`) | accessible en fauteuil roulant | itinéraire PMR : **trait fin avec un rond à chaque étape** ; évacuation accessible, ascenseurs | pastilles métro |
| **Vert** (`bas`) | fluide, sûr | occupation < 40 %, sortie libre, flèches d'évacuation | pastille Bus 91 |
| **Ambre** (`moyen`) | attention | occupation de 40 à 80 % | le feu |
| **Rouge** (`haut`) | danger | occupation ≥ 80 % (page Flux) ; **sur la page Incendie, uniquement le feu et les zones bloquées** (l'occupation n'y est pas affichée ; voyageurs bloqués, chiffre « Bloqués » et repère ALARME sont en encre) | — |
| **Gris** (`fumee`) | fumée | fumée, zone enfumée | — |
| **Encre** (`couloir`, `texte`) | structure, sans état | plan, couloirs, pastilles de ligne (M4, RER D, Bus 91), pictos des sources, survol | — |
| Décor (`seine`, `arrondissement`) | aucun sens | Seine, arrondissements | — |

### Les trois itinéraires : couleur ET forme

| Itinéraire | Couleur | Forme du trait | Jeton |
|---|---|---|---|
| le plus court | bleu foncé | plein, épais (6 px) | `TRAITS_ITINERAIRE["court"]` |
| le moins encombré | bleu clair | tirets (12 px, espace 7 px) | `TRAITS_ITINERAIRE["fluide"]` |
| accessible (PMR) | violet | plein, fin (2,5 px), un rond à chaque étape | `TRAITS_ITINERAIRE["pmr"]` |

- Les formes suffisent à reconnaître les trois itinéraires en noir et blanc. L'écran de palette les montre en couleur puis en gris.
- Chaque trait a un liseré clair dessous, pour rester visible sur la carte et sur le fond Nuit.
- Contrastes vérifiés par `tests/test_conventions.py` dans les deux thèmes : les deux bleus ≥ 2, bleu clair / Seine ≥ 2, bleu foncé / arrondissements ≥ 3, bleu foncé / fond Nuit ≥ 3.
- La légende de chaque page Itinéraire montre l'échantillon du trait (forme et couleur) à côté de son nom.

Changements faits pour respecter cette règle :
- Le **feu** est rouge : avant, son orange se confondait avec l'occupation moyenne.
- Le **chemin** « moins encombré » n'est plus jaune comme l'interface : il est bleu clair, en tirets (voir ci-dessus).
- Les **pastilles de ligne** sont neutres. Avant, le métro était violet comme le PMR, le RER bleu comme l'itinéraire et le bus vert comme l'occupation faible.
- Les **pictos des sources** (P, quartier) sont des panneaux monochromes. Avant, ils étaient bleus comme l'itinéraire.
- La **Seine** du thème Nuit est un bleu-gris sourd, et non plus un cyan lumineux.
- Le **survol** est un anneau encre, et non plus bleu.
- Le **mode daltonien** est retiré pour l'instant. Sa palette (Okabe-Ito) reste dans `style.DALTONIEN`.

### « Où suis-je ? » (épingle et itinéraire vers la sortie)

- **Épingle** « Vous êtes ici » : jaune d'interface (`accent`, c'est une sélection) cerclée d'encre, posée au
  coin de la zone pour ne pas cacher son nom.
- **Itinéraire vers la sortie** : bleu foncé (`itineraire`), trait épais avec des flèches blanches qui défilent ;
  **violet** (`style.PMR`) quand la case « en fauteuil » est cochée. Jamais le vert des chevrons d'évacuation de
  la foule, qui garde son sens. La sortie visée a un anneau de la même couleur.
- Le voyageur qui marche (« Suivre ») est de la couleur de son itinéraire.
- Phrases : « Itinéraire modifié : *zone* enfumée, nouvel itinéraire par *zone* » ; « Aucune sortie accessible :
  restez dans *zone* et attendez les secours » ; en fauteuil, « … en attente d'assistance ». Distances et
  durées avec `C.distance` et `C.duree`.

### Palette 3D (visite à la première personne, `style.VISITE3D`)

Une couleur par **type d'élément**, pour comprendre ce qu'on voit. Le sens des couleurs du site est gardé :
**vert = sortie** (sûr), **violet = ascenseur** (accessible), **bleu foncé = signalétique**. Le **rouge** et
l'**ambre** ne servent jamais au décor : ils restent réservés à l'occupation et au feu (modes Flux et Incendie).
Vérifié par `tests/test_visite3d.py` (`test_palette_3d_une_couleur_un_sens`).

| Élément | Couleur | Jeton |
|---|---|---|
| Quai | béton gris clair | `beton` |
| Bande d'éveil (bord du quai) | blanc / jaune pâle | `eveil` |
| Voies | ballast brun-gris foncé, traverses brunes, rails gris métal | `ballast`, `traverse`, `rail` |
| Sols des halls et couloirs | carrelage beige chaud (motif de dalles), **une teinte par niveau** comme les plateaux de la vue Étages | `sol1` … `sol-4` |
| Murs du bâtiment | pierre crème | `pierre` |
| Verrière | arches et piliers vert-gris foncé, vitrage bleu clair semi-transparent | `metal`, `verre` (`ALPHA_VERRE`) |
| Escaliers, escalators | gris foncé, liseré jaune au nez de chaque marche | `escalier`, `lisere` |
| Ascenseurs | violet (accessible) | `ascenseur` = `style.PMR` |
| Sorties | encadrement et panneau verts, nom du lieu en blanc | `sortie` = `bas` |
| Panneaux de quai et de direction | bleu foncé, texte blanc, sans logo | `signal`, `texte_panneau` |
| Tableau des départs | presque noir, texte blanc (heures et numéros de voies, aucune destination) | `tableau` |
| Commerces | vitrines de couleurs vives (bleu, rose, cyan, brun, indigo…), avec leur nom | `vitrine_1` … `vitrine_6` |
| Trains | caisses de couleurs différentes, génériques, sans logo | `train_1` … `train_5`, `vitre_train`, `toit_train` |
| Bancs, poteaux | gris-vert, encre | `banc`, `poteau` |
| Ciel | dégradé bleu → clair à l'horizon ; brouillard de distance de la couleur de l'horizon | `ciel_haut`, `ciel_bas`, `BROUILLARD` |
| Lumière | soleil (lumière directionnelle, ombres portées) + lumière ambiante | `soleil`, `ambiante` |

## 4. La légende unique

- **Un seul composant** : `App._legende(items)`, sur une seule ligne, sur fond semi-transparent.
- **Une seule place** : en haut à gauche du visuel de la page (plan ou carte). Sur l'accueil, elle est sous le titre « PARIS ».
- **Seulement ce qui est utile à la page** :

| Page | Légende |
|---|---|
| Accueil | occupation : moins de 40 % · 40 à 80 % · 80 % et plus (libellés tirés de `config.py`) |
| Flux | occupation (les 3 classes) · accès au quai |
| Vue de la gare | accès au quai (escalier, escalator, ascenseur) |
| Incendie, avant le feu | aucune : une phrase au centre du plan |
| Incendie, après le feu | feu · fumée · zone bloquée · évacuation · évacuation accessible · accès au quai |
| Itinéraires, onglet « le plus court » | (trait plein épais bleu foncé) le plus court · départ possible (cliquez) |
| Itinéraires, onglet « le moins encombré » | (tirets bleu clair) le moins encombré · départ possible (cliquez) |
| Itinéraires, onglet « accessible » | (trait fin violet à ronds) accessible en fauteuil · départ possible (cliquez) |
