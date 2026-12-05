# Consignes du sujet → où elles sont remplies

Chaque exigence du sujet (*Projet : modélisation et simulation d'une zone commerciale*), avec l'endroit où
elle est remplie : **site** (l'application, en ligne : https://bhszara95-max.github.io/projet-gares/),
**rapport** (`docs/rapport/RAPPORT_NOTES.md`, base du rapport papier), **tests** (`pytest`, dossier `tests/`).
Notre adaptation : la « zone commerciale » = les 5 grandes gares de Paris ; un « centre » = une gare.

Légende : ✅ rempli · ⚠️ rempli en partie ou par une interprétation à assumer dans le rapport · ❌ rempli nulle part.

À jour au 04/12/2026. **Garder ce fichier à jour** quand une page, un test ou une section du rapport change.

## 1. Modélisation de la zone (macro-graphe)

| Exigence | Site | Rapport | Tests | État |
|---|---|---|---|---|
| Chaque nœud est un macro-nœud (une gare) qui « contient » son graphe interne | Accueil (carte de Paris) → clic sur une gare → son plan | § 1 « Zone (macro-graphe) » | `test_donnees.py` (`test_macro_graphe_valide`, `test_capacite_gare_egale_somme_interne`) | ✅ |
| Arêtes = zones de connexion, avec capacité, longueur, accessibilité | Carte de Paris (liaisons), infobulles | § 1 (arêtes : capacité, longueur, PMR, temps) | `test_donnees.py` | ✅ (nos connexions sont des liaisons métro / RER / bus et la marche Nord ↔ Est : adaptation à justifier) |
| Régions = nœuds source (quartiers, parkings, stations) d'où partent les flux | Pictos des 4 sources de chaque gare sur la carte ; page Itinéraires (« En partant de ») | § 1 (20 nœuds sources) | `test_donnees.py`, `test_osm.py` | ✅ |
| Modèle mathématique du flux entre les centres | Carte de Paris animée (particules, `ReglesMacro`) | § 2 « Simulation de flux » | `test_core.py` (`test_macro_simulation_tourne`) | ✅ |
| 1.1 Palette graduelle des arêtes selon l'occupation, seuils justifiés | Carte de Paris et page Flux (vert / ambre / rouge), légende unique | § 1 « Palette d'occupation » (Fruin) ; `docs/rapport/CONVENTIONS.md` | `test_conventions.py` | ✅ |
| 1.2 Itinéraire optimal région → centre : plus court, moins encombré, accessible PMR | Page Itinéraires (les 3 critères comparés dans l'encadré) | § 1 « Itinéraires » : fonction de coût de chaque critère | `test_core.py` (`test_dijkstra_egale_networkx`, `test_macro_pmr_evite_les_metros_non_accessibles`, `test_fluide_evite_le_noeud_sature`) | ✅ |
| 1.2 Complexité de l'algorithme pour chaque critère | — (le site ne montre que l'interactif) | § 1 : Dijkstra avec tas, O((n + m) log n) | — | ✅ |

## 2. Modélisation d'un centre (graphe interne d'une gare)

| Exigence | Site | Rapport | Tests | État |
|---|---|---|---|---|
| 2.1 Attributs des nœuds : type, capacite_max, occupation, capteur_fumee, niveau_fumee, statut | Infobulles du plan (Flux : occupation ; Incendie : fumée, statut, détecteur) | § 2 | `test_donnees.py` (`test_format_impose_section_2_3`) | ⚠️ type : nous ajoutons « quai » aux 4 types du sujet (extension à justifier) |
| 2.1 Attributs des arêtes : capacite_max, longueur / temps_traversee, statut, sens, pmr, largeur | Infobulles des couloirs | § 2, § 3 « Évacuation : règles réelles » (largeur → capacité) | `test_donnees.py`, `test_core.py` (`test_noeud_bloque_retire_et_sens_unique`), `test_evacuation_regles.py` | ✅ |
| 2.2 Taux d'occupation τ des nœuds et des arêtes | Page Flux (couleur de chaque zone et couloir, infobulle « occupation X % ») | § 2 | `test_core.py` | ✅ |
| 2.2 Invariants o ≤ c (nœuds) et φ ≤ c (arêtes) à chaque pas | — | § 2 | `test_core.py` (`test_invariants_capacite`, `test_capacite_arete_limite_le_debit`), `test_evacuation.py` | ✅ |
| 2.3 Format d'échange JSON imposé (liste d'adjacence, clés françaises) | — | § 2 | `test_core.py` (`test_aller_retour_json_format_impose`), `test_donnees.py` (`test_format_impose_section_2_3`), `scripts/valider.py` | ✅ |
| 2.4 Plan simplifié d'un centre (salles, carrefours, sorties) | Vue de la gare : plan signalétique (Plan / Étages) | § 2 ; `docs/rendu_intermediaire/` (planches) | `test_plan.py`, `test_ui.py` | ✅ |
| 2.5 Interface graphique : graphe d'un centre et son évolution | Page Flux (plan animé, timeline) | — | `test_ui.py` | ✅ |
| 2.5 Calcul du taux τ_v(t) à partir des occupants et de la capacité | Page Flux | § 2 | `test_core.py` | ✅ |
| 2.5 Modèle minimal imposé : Δt discret, ≤ c_e·Δt par arête, ≤ c_v − o_v(t) par nœud | Page Flux | § 2 (modèle) et « Extensions (justifiées) » (temps de traversée, réservation, échanges à contre-sens, attente dans le hall) | `test_core.py` (`test_temps_de_traversee_et_reservation`, `test_conservation_des_personnes`), `test_attente_hall.py` | ✅ |
| 2.5 Trois couleurs (vert < 0,4 ≤ orange < 0,8 ≤ rouge) | Page Flux + légende | § 1 « Palette d'occupation » | `test_conventions.py` | ✅ (orange affiché en ambre, même sens) |
| 2.5 Temps simulé, automatique ou pas à pas, vitesse réglable | Lecture / Pause, timeline (revenir en arrière), touches ← →, « Réglages » → vitesse de lecture ; Suivre × 0,5 / × 1 / × 2 | § 2 | `test_ui.py`, `test_guide.py` (`test_vitesse_suivre`) | ✅ |

## 3. Simulation d'incendie

| Exigence | Site | Rapport | Tests | État |
|---|---|---|---|---|
| 3.1 Départ de feu sur un ou plusieurs nœuds à t = 0 | Page Incendie : outil « Allumer un feu » (chaque clic ajoute un foyer, re-clic le retire, puis Lecture) ; 3 scénarios prêts | § 3 | `test_core.py` (`test_retard_de_detection_sans_capteur` : deux foyers), `test_guide.py` (`test_deux_foyers_simultanes`) | ⚠️ t = 0 est l'instant du feu, dans une gare déjà remplie (60 pas de mise en route) : à dire dans le rapport |
| 3.2 Propagation de la fumée (automate cellulaire, α, terme source) | Page Incendie (fumée sur le plan et en Étages) | § 3 : règle du sujet, propagation lente / moyenne / rapide | `test_core.py` (`test_regle_de_diffusion`) | ⚠️ la fumée d'une arête n'est pas un attribut : moyenne de ses deux extrémités (capacité ÷ 2 au-delà de θ1) |
| 3.3 Détection : θ1 enfumé, θ2 bloqué, retard δ sans capteur | Page Incendie (statuts ; « Réglages » → détecteurs oui / non) | § 3 | `test_core.py` (`test_retard_de_detection_sans_capteur`, `test_statuts_et_aretes`) | ✅ |
| 3.4 Nœuds et arêtes bloqués retirés (ou pénalisés) du graphe de navigation | Chevrons d'évacuation qui contournent les zones bloquées | § 1 « Itinéraires » (bloqué = retiré, enfumé × 3) | `test_core.py` (`test_noeud_bloque_retire_et_sens_unique`) | ✅ |
| 3.5 Recalcul des chemins d'évacuation à chaque mise à jour | Page Incendie : chevrons recalculés à chaque pas ; « Où suis-je ? » : itinéraire recalculé et changement expliqué | § 3, « Où suis-je ? » | `test_core.py` (`test_evacuation_recalcule_les_chemins`), `test_guide.py` (`test_recalcul_quand_une_zone_devient_bloquee`) | ✅ |
| Question : personnes engagées dans une arête qui devient bloquée | — | § 3 « Questions de modélisation » (`pieges_couloir`) | `test_core.py` (`test_evacuation_change_la_destination_des_personnes_en_route`), `test_evacuation.py` | ✅ |
| Question : capacité ou vitesse d'une arête enfumée | — | § 3 « Questions de modélisation » (capacité ÷ 2, coût × 3) | `test_evacuation_regles.py` | ✅ |
| Question : état global ou local connu des occupants | Page Incendie, « Réglages » → information locale / globale | § 3 « Information locale ou globale », « Questions de modélisation » | `test_connaissance.py`, `test_guide.py` (`test_information_locale`) | ✅ |

## 4. Graphe des propriétés

Décision du groupe : la section 4 est dans le **rapport papier**, pas sur le site.

| Exigence | Site | Rapport | Tests | État |
|---|---|---|---|---|
| 4.1 G_P connexe ? composantes connexes | — | § 4.1 (parcours en largeur) | `test_core.py` (`test_proprietes_contre_networkx`) | ✅ |
| 4.2 Les centres d'un propriétaire forment une clique ; borne sur le nombre d'arêtes | — | § 4.2 (preuve, borne Σ C(k_p, 2)) | `test_core.py` (`test_portefeuilles_sont_des_cliques`) | ✅ |
| 4.3 Points d'articulation et interprétation | — | § 4.3 (Tarjan ; centres et propriétaires) | `test_core.py` (`test_proprietes_contre_networkx`) | ✅ |
| 4.4 Graphe orienté G→P, graphe réduit, acyclicité, sources / puits / chaînes | — | § 4.4 (CFC de Tarjan, Kahn) | `test_core.py` (`test_cfc_et_graphe_reduit`) | ✅ |

## 5. Livrables

| Livrable | Où | État |
|---|---|---|
| Modélisation du graphe (JSON, format de la section 2) **à partir d'un plan de bâtiment dessiné par le groupe** | `gares/data/*.json` (générés par `scripts/generer_donnees.py`), planches `docs/rendu_intermediaire/` | ⚠️ nos plans viennent d'OpenStreetMap, de la SNCF et des choix du groupe, puis sont dessinés par le programme : **mettre dans le rapport les plans dessinés à la main par le groupe** (les esquisses de départ ne sont que dans `docs/ref/`, non publié) |
| Implémentation des algorithmes (plus court chemin, flux, diffusion de fumée…) avec tests unitaires | `gares/core/` (codés à la main), 370 tests (`pytest`) | ✅ |
| Simulation pas à pas, état du graphe visible (occupation, enfumage, blocage) | Site : pages Flux et Incendie (Plan et Étages), timeline | ✅ |
| Lien git vers le code, le rapport et les ressources | Dépôt GitHub + site en ligne (README) | ⚠️ le **rapport final** n'est pas encore dans le dépôt : seulement ses notes (`docs/rapport/RAPPORT_NOTES.md`) |

## Ce qui n'est rempli nulle part (ou pas encore)

Aucune exigence n'est ❌. Points à régler pour le rendu final :
1. **Rapport final** : à rédiger à partir de `docs/rapport/RAPPORT_NOTES.md`, puis à ajouter au dépôt (ou à lier dans le README).
2. **Plan dessiné par le groupe** : à inclure dans le rapport (livrable « à partir d'un plan de bâtiment dessiné par le groupe »).
3. **Interprétations à écrire dans le rapport** : type « quai » ajouté (2.1) ; fumée des arêtes = moyenne de leurs extrémités (3.2) ; t = 0 = instant du feu dans une gare déjà en service (3.1).
