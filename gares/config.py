"""Paramètres de la simulation et de l'interface (valeurs par défaut, modifiables dans l'appli)."""

# --- simulation -----------------------------------------------------------------
DT = 1 / 6                 # pas de temps Δt en minutes (10 s)
PART_PMR = 0.02            # part des voyageurs en fauteuil roulant
AFFLUENCE = 1.0            # multiplicateur des flux d'entrée (jour « normal »)
# type de jour
JOURS = {"normal": 1.0, "chargé": 1.3, "exceptionnel": 1.7}
# vitesse de propagation de la fumée (page Incendie) -> coefficient de diffusion α
PROPAGATION = {"lente": 0.03, "moyenne": 0.06, "rapide": 0.12}
HEURE_DEFAUT = 8           # heure simulée par défaut : pointe du matin
# hall principal de chaque gare : lieu du scénario d'incendie « difficile »
HALL_PRINCIPAL = {"GARE_NORD": "NORD_H1", "GARE_EST": "EST_H1", "GARE_ST_LAZARE": "LAZ_G2",
                  "GARE_LYON": "LYON_H1", "GARE_MONTPARNASSE": "MONT_H1"}
# attente dans le hall avant l'affichage de la voie (hypothèse du groupe), en minutes
PART_ATTENTE_HALL = 0.4
DUREE_ATTENTE_HALL = 1.0
JOUR_DEFAUT = "JOHV"       # jour type IDFM : jour ouvré hors vacances scolaires
CRITERE_DEFAUT = "fluide"  # critère de routage des voyageurs valides
HISTORIQUE_MAX = 3000      # nombre de pas gardés pour la timeline

# --- seuils d'occupation (section 2.5) ---------------------------------------------
SEUIL_ORANGE = 0.4
SEUIL_ROUGE = 0.8

# --- incendie (section 3) -----------------------------------------------------------
ALPHA = 0.06               # coefficient de diffusion
THETA1 = 30.0              # seuil « enfumé »
THETA2 = 75.0              # seuil « bloqué »
DELTA = 6                  # retard de détection sans capteur (pas)
SOURCE_FEU = 12.0          # terme source par pas

# --- interface -----------------------------------------------------------------------
LARGEUR, HAUTEUR = 1440, 900  # résolution logique par défaut
LARGEUR_MIN = 1280            # largeur logique minimale (fenêtres étroites : marges couleur du fond)
BARRE = 58                 # hauteur de la barre du haut
MENU = 250                 # largeur du menu latéral d'une gare
FPS = 60
PAS_PAR_SECONDE = 6        # vitesse de simulation par défaut
