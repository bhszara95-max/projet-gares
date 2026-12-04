# Rendu intermédiaire : modélisation des graphes

**Projet** : modélisation et simulation d'une zone commerciale. Notre adaptation porte sur les 5 grandes gares de Paris.

## Contenu du rendu

| Fichier | Rôle |
|---|---|
| `gares/data/gares_paris.json` | Macro-graphe : 20 nœuds sources, 5 gares (macro-nœuds), 28 connexions |
| `gares/data/gare_*_interne.json` | Graphe interne de chaque gare, au **format imposé (section 2.3)** |
| `gares/data/proprietaires.json` | Relation de propriété (fictive, section 4) |
| `docs/rendu_intermediaire/*.png` | Planches : macro-graphe et plan de chaque gare |
| `scripts/generer_donnees.py` | Génère tous les JSON (source unique des données) |
| `scripts/valider.py` | Contrôle de cohérence et résumé |
| `tests/test_donnees.py` | 20 tests unitaires (`pytest`) |
| `docs/rapport/CORRECTIONS.md` | Corrections apportées à notre brouillon |

```bash
pip install -r requirements.txt
python scripts/generer_donnees.py   # régénérer les JSON
python scripts/valider.py           # vérifier
python scripts/visualiser.py        # régénérer les planches PNG
pytest                              # tests
```

## 1. Macro-graphe (section 1)

- **Nœuds sources** : 4 types par gare (`parking`, `quartier`, `gare_RER`, `gare_routiere`), avec un `flux_generation` en personnes par minute. Le champ `origine_valeur` indique si la valeur vient du groupe, a été estimée ou corrigée.
- **Macro-nœuds** : les 5 gares. Chacune pointe vers son graphe interne (`fichier_graphe_interne`). Sa `capacite_max` est la somme des capacités de ses nœuds internes.
- **Connexions** : on donne pour chacune les trois attributs demandés, **capacité** (pers/min), **longueur** (km) et **accessibilité PMR**, plus `temps_traversee`, `type_transport`, `ligne`, `sens` et `statut`.
  - Sources → gare : courts trajets à pied ou correspondances.
  - Gare ↔ gare : RER D, RER E, métro 4, 13 et 14, bus 91, et le trajet à pied Nord ↔ Est par la rue d'Alsace.
- Les lignes non accessibles PMR (métro 4 et 13) font apparaître des itinéraires PMR différents des plus courts. Par exemple, Saint-Lazare → Montparnasse en PMR doit passer par la ligne 14 puis le bus 91.

## 2. Graphes internes (section 2)

- **Nœuds** : tous les attributs imposés (`type`, `capacite_max`, `occupation`, `capteur_fumee`, `niveau_fumee`, `statut`), plus `nom`, `x`, `y` (position sur le plan en m) et `connecte_a` pour les sorties.
- **Extension justifiée : le type `quai`.** Dans une gare, les quais sont les zones qui accueillent le plus de monde. Ils ne sont ni des magasins ni de simples carrefours, et leur forte capacité pèse beaucoup dans l'évacuation.
- **Arêtes** : tous les attributs imposés (`capacite_max`, `longueur`, `statut`, `sens`, `pmr`, `largeur`), plus `type_passage` (couloir, rampe, escalier, escalator, ascenseur, tapis roulant) et `temps_traversee` (en s).
- **La capacité d'une arête est calculée à partir de sa largeur**, avec des débits piétons de référence :
  - couloir ou rampe : 78 pers/(m·min), soit environ 1,3 pers/(m·s), le débit maximal d'un flux piéton (ordre de grandeur classique, Fruin) ;
  - escalier ou escalator : 55 pers/(m·min) ;
  - ascenseur : 12 pers/min (une cabine d'environ 8 personnes toutes les 40 s).
- **PMR** : un passage est praticable s'il s'agit d'un couloir, d'une rampe, d'un ascenseur ou d'un tapis roulant. Il ne l'est pas pour un escalier ou un escalator.
- **Cas intéressants volontairement inclus** :
  - des nœuds **sans capteur de fumée** (marqués ✕ sur les planches), pour le retard de détection δ ;
  - une arête à **sens unique** (Gare du Nord : quais banlieue → sortie bus/taxis) ;
  - à Gare de Lyon, le **restaurant à l'étage** n'est accessible que par escalier : une personne en fauteuil ne peut pas en être évacuée seule ;
  - à Saint-Lazare et Montparnasse, l'accès métro passe par un escalator ou un escalier, donc il n'y a pas d'évacuation PMR par le métro.
- **Occupation initiale** : on fixe des valeurs variées pour montrer les 3 niveaux de couleur. La simulation de flux les fera évoluer.

## 3. Palette d'occupation

| Couleur | Seuil | Justification |
|---|---|---|
| Vert | τ < 0,4 | Circulation libre, chacun choisit sa vitesse |
| Orange | 0,4 ≤ τ < 0,8 | Circulation contrainte, les dépassements deviennent difficiles |
| Rouge | τ ≥ 0,8 | Proche de la saturation, risque de bousculade en évacuation |

On garde les seuils indicatifs du sujet. Ils correspondent à peu près au passage des niveaux de service piéton « fluide » → « contraint » → « saturé ».

## 4. Propriétaires (section 4), données fictives

Les noms et les parts sont inventés. Les données sont construites pour que les questions de la section 4 ne soient pas triviales :
- une clique de taille 3 ;
- une gare qui fait point d'articulation ;
- une composante fortement connexe de taille supérieure à 1 dans le graphe orienté de contrôle majoritaire.

Les réponses seront calculées et démontrées dans le rapport final.

## 5. Contrôles automatiques

Le script `scripts/valider.py` et les tests vérifient :
- les clés imposées et les valeurs autorisées ;
- l'unicité des IDs ;
- que les arêtes pointent vers des nœuds existants ;
- `0 ≤ occupation ≤ capacite_max` ;
- qu'**il existe un chemin vers une sortie depuis chaque nœud**, en respectant le `sens` (BFS sur le graphe inversé) ;
- l'évacuation PMR (BFS restreint aux arêtes `pmr`) ;
- les 4 sources par gare ;
- la connexité du macro-graphe ;
- que la somme des parts vaut 100 % pour chaque gare.

## Limites et suite

- Coordonnées GPS et distances **approximatives** : remplacement prévu par les données OpenStreetMap.
- Plans intérieurs **simplifiés**, inspirés de la vraie disposition, à redessiner par le groupe.
- Flux et fréquentations : ce sont des estimations du groupe, à sourcer.
- Prochaines étapes :
  - algorithmes de chemins (le plus court, le moins encombré, PMR) ;
  - simulation de flux ;
  - incendie ;
  - interface pygame.
