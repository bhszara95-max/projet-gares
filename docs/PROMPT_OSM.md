# Prompt Claude Code — brancher les données OpenStreetMap

Lis d'abord `CLAUDE.md` et `README.md`. Le projet fonctionne : ne le refais pas, ne change pas la navigation (accueil Paris → plan de la gare → Flux, Incendie, 3 chemins) et ne touche pas au style.

## Objectif

Remplacer les données approximatives par les **vraies données OpenStreetMap**, sans casser l'appli :
- la position exacte des 5 gares (aujourd'hui, les lat/lon dans `scripts/generer_donnees.py` sont approximatives) ;
- la position réelle des sources autour de chaque gare : parking, arrêt de bus ou taxi, entrée de métro / RER, quartier ;
- les **vraies distances à pied**, calculées sur le réseau OSM :
  - de chaque source à sa gare, ce qui remplace les `longueur` provisoires (0,1 à 0,3 km) ;
  - pour la connexion « à pied » entre Gare du Nord et Gare de l'Est ;
- le **tracé exact de la Seine**, à la place du tracé fait à la main dans `gares/data/carte/seine.json`. Garde le contour actuel des arrondissements s'il est correct.

## Contraintes

- Python, environnement `C:\venvs\gares` (Windows, hors OneDrive). Installe avec :
  `uv pip install --python C:\venvs\gares osmnx geopandas shapely`
- **L'appli ne doit jamais appeler internet.** Seul `scripts/extraire_osm.py` télécharge, une fois, et enregistre dans `gares/data/osm/`. L'appli lit ces fichiers.
- **Repli obligatoire** : si `gares/data/osm/` n'existe pas, l'appli et les tests marchent exactement comme aujourd'hui.
- Les lignes de métro / RER / bus entre gares gardent leurs valeurs (OSM ne donne pas les temps de trajet en métro). Les flux de voyageurs restent nos estimations.
- Mention obligatoire (licence ODbL) : « © contributeurs OpenStreetMap », visible sur la carte de l'accueil et des itinéraires, et dans le README.
- `pytest` doit passer à la fin. Ajoute des tests pour le chargement OSM et pour le repli.

## Étapes (arrête-toi et explique-moi à la fin de chacune)

1. **Lancer l'extraction** : `C:\venvs\gares\Scripts\python scripts\extraire_osm.py`. Le script n'a jamais été testé : corrige-le s'il plante (noms de tags, version d'osmnx, géocodage des gares). Pour chaque gare et chaque type de source, garde **un seul point** : le plus proche de la gare. Montre-moi ce qui a été trouvé (un petit tableau par gare).
2. **Vérifier les données** : distances plausibles (de 50 m à 800 m pour une source, environ 600 m entre Nord et Est). Signale-moi tout ce qui est bizarre avant de continuer.
3. **Brancher** : `scripts/generer_donnees.py` utilise les données OSM quand elles existent (positions, longueurs, temps de marche à 1,2 m/s), puis régénère les JSON. La carte utilise le tracé OSM de la Seine. Note chaque changement dans `docs/CORRECTIONS.md` (ce qui vient d'OSM, ce qui reste estimé).
4. **Vérifier le rendu** : `C:\venvs\gares\Scripts\python -m gares --captures`, puis regarde les images de `docs/captures/`. Les étiquettes des gares et les pictos des sources ne doivent pas se chevaucher. Si c'est le cas, ajuste `ANGLES` / `ETIQUETTE` dans `gares/ui/vue_carte.py`. Montre-moi les captures de l'accueil et d'un itinéraire.
5. **Finir** : `pytest`, puis mets à jour `README.md`, `CLAUDE.md` et `docs/RAPPORT_NOTES.md` (section Limites). Fais un commit propre en français.

Explique simplement ce que tu fais : je ne suis pas développeuse à plein temps.
